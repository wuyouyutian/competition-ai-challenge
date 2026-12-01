# -*- coding: utf-8 -*-
"""Harbor 运行入口：把 /input/case.json 转成 /app/output/result.json。

本题（阅读10｜文献总结与结构化笔记）的运行契约：
  输入：/input/case.json  +  /input/task.md
  工作区：/app/work
  产物：/app/output/result.json（含 case_id 与五块结构化结果）

这个脚本只做「找 PDF → 生成结构化笔记草稿 → 逐条溯源校验 → 组装 result.json」，
笔记生成与校验逻辑一行不重写，全部复用 nb_quote.py / nb_verify.py。

用法：
    python scripts/nb_case_runner.py
    python scripts/nb_case_runner.py --case /input/case.json --out /app/output
    python scripts/nb_case_runner.py --pdf 某篇.pdf --out ./out   # 没有 case.json 时

设计原则：
  * 找不到 PDF 就报 refused 并写清原因，绝不编内容。
  * 草稿的「结论」是占位符，引文是原文原句、页码已对齐 —— 这是本技能的定位：
    把「哪句能当引文、在哪一页」替用户/Agent 找好，结论由 Agent 或人填，填完再校验。
  * 任何异常都落成 result.json 里的 status.state = error，退出码非 0，
    而不是抛 traceback 让上层只看到空白。
"""

import argparse
import json
import os
import sys
import shutil
import traceback

# 让脚本无论从哪儿调用都能 import 到同目录的 nb_* 模块
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import nb_pdf
import nb_quote
import nb_verify

# case.json 里可能出现的 PDF 路径键名（按可信度排序，与 mp_case_runner 一致）
_PATH_KEYS = [
    "pdf", "pdf_path", "pdfPath", "document", "document_path", "doc",
    "file", "file_path", "filePath", "input", "input_path",
    "source", "source_path", "url", "path",
]


def _norm(p):
    return os.path.normpath(os.path.expanduser(str(p)))


def _walk(node, depth=0):
    """递归遍历 case.json，产出 (key_path, value)。"""
    if depth > 6:
        return
    if isinstance(node, dict):
        for k, v in node.items():
            yield (k, v)
            for kv in _walk(v, depth + 1):
                yield kv
    elif isinstance(node, list):
        for v in node:
            for kv in _walk(v, depth + 1):
                yield kv


def find_pdf_in_case(case_obj, search_dirs):
    """在 case.json 与给定目录里找 PDF，返回 (absolute_path, how)。"""
    hits = {}
    for k, v in _walk(case_obj):
        if isinstance(v, str) and k in _PATH_KEYS and v.lower().endswith(".pdf"):
            hits.setdefault(k, []).append(v)
    for k in _PATH_KEYS:
        for raw in hits.get(k, []):
            p = _norm(raw)
            cands = [p]
            for d in search_dirs:
                cands.append(_norm(os.path.join(d, raw)))
                cands.append(_norm(os.path.join(d, os.path.basename(raw))))
            for c in cands:
                if os.path.isfile(c):
                    return c, "case.json 的键 %r" % k
    for k, v in _walk(case_obj):
        if isinstance(v, str) and v.lower().endswith(".pdf"):
            p = _norm(v)
            for c in [p] + [_norm(os.path.join(d, os.path.basename(p))) for d in search_dirs]:
                if os.path.isfile(c):
                    return c, "case.json 里以 .pdf 结尾的值（键 %r）" % k
    for d in search_dirs:
        if not os.path.isdir(d):
            continue
        pdfs = sorted(
            os.path.join(d, f) for f in os.listdir(d)
            if f.lower().endswith(".pdf") and os.path.isfile(os.path.join(d, f))
        )
        if pdfs:
            return pdfs[0], "目录 %s 下的 PDF" % d
    return None, "case.json 与 /input 目录里都没有 PDF"


def _sections_list(pdf_path, page_offset):
    """返回 [(label, page), ...]，供 main_result 记录章节对齐。"""
    import nb_scaffold
    try:
        secs = nb_scaffold.guess_sections(pdf_path, page_offset=page_offset,
                                          with_pages=True)
    except Exception:
        return []
    if secs and isinstance(secs[0], tuple):
        return [(str(nm), int(st)) for nm, st in secs]
    return [(str(nm), None) for nm in secs]


def main():
    nb_pdf.utf8_console()
    ap = argparse.ArgumentParser(description="案例运行入口：case.json → result.json")
    ap.add_argument("--case", default="/input/case.json", help="案例输入 JSON（默认 /input/case.json）")
    ap.add_argument("--task", default="/input/task.md", help="任务说明（仅用于记录，默认 /input/task.md）")
    ap.add_argument("--out", default="/app/output", help="输出目录（默认 /app/output）")
    ap.add_argument("--work", default="/app/work", help="工作目录（默认 /app/work）")
    ap.add_argument("--pdf", default=None, help="直接指定 PDF，绕过 case.json")
    ap.add_argument("--page-offset", type=int, default=0,
                    help="PDF 物理页与书页的偏移（书页 = 物理页 + offset），只影响 display 字段")
    ap.add_argument("--per-section", type=int, default=3,
                    help="每节挑几条候选引文（默认 3）")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)

    result = {
        "case_id": None,
        "input": {"case_json": None, "task_md": None, "pdf": None, "pdf_name": None,
                  "pdf_sha256": None, "pages": None, "page_offset": args.page_offset},
        "main_result": {},
        "evidence": {"note": "", "items": []},
        "status": {"state": "error", "note": "", "manual_takeover": None},
        "uncertainty": {"count": 0, "items": []},
        "generated_by": "material-note-builder/nb_case_runner.py",
    }

    # ---- 读 case.json ----
    case_obj = {}
    if os.path.isfile(args.case):
        try:
            with open(args.case, "r", encoding="utf-8") as f:
                case_obj = json.load(f)
            result["input"]["case_json"] = os.path.abspath(args.case)
        except Exception as e:
            result["status"]["note"] = "case.json 存在但读不出来：%s" % e
            result["uncertainty"] = {"count": 1, "items": [
                {"kind": "input_error", "detail": "case.json 解析失败：%s" % e}]}

    for key in ("case_id", "caseId", "id", "name", "case"):
        v = case_obj.get(key) if isinstance(case_obj, dict) else None
        if isinstance(v, str) and v.strip():
            result["case_id"] = v.strip()
            break
    if not result["case_id"]:
        result["case_id"] = os.path.splitext(os.path.basename(args.case))[0] or "unknown"

    if os.path.isfile(args.task):
        result["input"]["task_md"] = {
            "path": os.path.abspath(args.task),
            "bytes": os.path.getsize(args.task),
        }

    # ---- 找 PDF ----
    # 只在「输入所在的地方」找：/input、case.json 同目录、工作区。刻意不扫 cwd。
    search_dirs = ["/input", os.path.dirname(os.path.abspath(args.case)), args.work]
    if args.pdf:
        if os.path.isfile(args.pdf):
            pdf_path, how = os.path.abspath(args.pdf), "命令行 --pdf 指定"
        else:
            pdf_path, how = None, "命令行 --pdf 指定的文件不存在：%s" % args.pdf
    else:
        pdf_path, how = find_pdf_in_case(case_obj, search_dirs)

    if not pdf_path:
        result["status"].update({
            "state": "refused",
            "note": "没有可处理的 PDF：%s。这不是失败，是输入缺失。" % how,
            "manual_takeover": "请把案例 PDF 放到 /input/ 下，或在 case.json 里用 pdf 字段给出路径。",
        })
        result["uncertainty"] = {"count": 1, "items": [
            {"kind": "missing_input", "detail": how}]}
        out = os.path.join(args.out, "result.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        nb_pdf.die("找不到 PDF：%s\n  已写出 %s（state=refused）" % (how, out))

    result["input"]["pdf"] = pdf_path
    result["input"]["pdf_name"] = os.path.basename(pdf_path)
    result["input"]["found_by"] = how
    result["input"]["pdf_sha256"] = nb_verify._sha256_of(pdf_path)

    try:
        doc = nb_pdf.Doc(pdf_path, page_offset=args.page_offset)
        npages = doc.npages
        doc.close()
        result["input"]["pages"] = npages
    except Exception as e:
        result["status"].update({
            "state": "unreadable",
            "note": "PDF 打不开或读不出页数：%s" % e,
            "manual_takeover": "换一份能打开的 PDF。",
        })
        result["uncertainty"] = {"count": 1, "items": [
            {"kind": "unreadable", "detail": str(e)}]}
        out = os.path.join(args.out, "result.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        nb_pdf.die("PDF 打不开：%s" % e)

    # ---- 生成结构化笔记草稿 ----
    notes_dir = os.path.join(args.work, "notes")
    os.makedirs(notes_dir, exist_ok=True)
    draft_path = os.path.join(notes_dir, os.path.splitext(os.path.basename(pdf_path))[0] + ".notes.md")
    try:
        path, total = nb_quote.build_draft(
            pdf_path, draft_path, args.page_offset, args.per_section)
    except Exception as e:
        result["status"].update({
            "state": "error",
            "note": "生成草稿抛异常：%s" % e,
            "manual_takeover": "把 result.json 的 status.note 与 traceback 一起报给作者。",
        })
        result["uncertainty"] = {"count": 1, "items": [
            {"kind": "run_error", "detail": "%s\n%s" % (e, traceback.format_exc()[-2000:])}]}
        out = os.path.join(args.out, "result.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        nb_pdf.die("生成草稿失败：%s" % e)

    if path is None:
        result["status"].update({
            "state": "refused",
            "note": "这份 PDF 抽不出可当引文的句子（可能是纯扫描件、表单类文档，或全文过短）。"
                    "本工具不读图、不编句子，所以如实拒答。",
            "manual_takeover": "纯扫描件请先 OCR 得到带文本层的 PDF；表单类文档本就不适合做笔记。",
        })
        result["uncertainty"] = {"count": 1, "items": [
            {"kind": "no_citable_sentences",
             "detail": "build_draft 返回 None：候选引文 0 句"}]}
        out = os.path.join(args.out, "result.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print("[nb_case_runner] case_id = %s" % result["case_id"])
        print("[nb_case_runner] state   = refused（抽不出可引用的句子）")
        return 2

    # ---- 逐条溯源校验草稿 ----
    # 草稿的引文是原文原句、页码已对齐，校验应当全过；过不了说明章节切块或页码有问题。
    vout = nb_verify.verify(path, pdf_path, page_offset=args.page_offset, verbose=False)
    case = nb_verify.build_case_result(path, pdf_path, vout, page_offset=args.page_offset)

    secs = _sections_list(pdf_path, args.page_offset)

    result["main_result"] = {
        "note_path": path,
        "note_rel": "work/notes/" + os.path.basename(path),
        "quote_candidates": total,
        "sections": secs,
        "sections_count": len(secs),
        "per_section": args.per_section,
        # 校验结果（来自 nb_verify，草稿引文溯源情况）
        "verify": {
            "entries": case["main_result"]["entries"],
            "passed": case["main_result"]["passed"],
            "pass_rate": case["main_result"]["pass_rate"],
            "by_verdict": case["main_result"]["by_verdict"],
        },
    }
    result["evidence"] = case["evidence"]
    result["status"] = case["status"]
    result["status"]["exit_code"] = 0
    result["uncertainty"] = case["uncertainty"]

    # 把草稿笔记与产物复制进 /app/output，评审能直接打开看
    dst = os.path.join(args.out, "notes")
    if os.path.isdir(notes_dir):
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(notes_dir, dst)
        result["main_result"]["notes_dir"] = "notes/"

    out = os.path.join(args.out, "result.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print("[nb_case_runner] case_id = %s" % result["case_id"])
    print("[nb_case_runner] state   = %s" % result["status"].get("state"))
    print("[nb_case_runner] 候选引文 = %d 句 / %d 节，校验通过率 %s" % (
        total, len(secs), case["main_result"]["pass_rate"]))
    print("[nb_case_runner] 结果    = %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
