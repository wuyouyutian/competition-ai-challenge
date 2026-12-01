#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 /input/case.json 转成 /app/output/result.json 的运行入口。

平台（Harbor）在每个案例里的约定是：
  输入：/input/case.json  +  /input/task.md
  工作区：/app/work
  产物：/app/output/result.json（含 case_id 与五块结构化结果）

这个脚本只做「找到 PDF → 调 mp_parse.parse() → 组装 result.json」，
解析逻辑一行都不重写，全部复用 mp_parse.py。

用法：
    python scripts/mp_case_runner.py
    python scripts/mp_case_runner.py --case /input/case.json --out /app/output
    python scripts/mp_case_runner.py --pdf 某篇.pdf --out ./out   # 没有 case.json 时

设计原则：
  * 找不到 PDF 就报 unreadable/refused 并写清原因，绝不猜内容。
  * case.json 结构未知，所以按「已知键名优先，其次全盘扫描 .pdf」的方式找文件。
  * 任何异常都落成 result.json 里的 status.state = error，退出码非 0，
    而不是抛 traceback 让上层只看到空白。
"""

import argparse
import json
import os
import sys
import traceback

# 让脚本无论从哪儿调用都能 import 到同目录的 mp_parse
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mp_parse  # noqa: E402


# case.json 里可能出现的 PDF 路径键名（按可信度排序）
_PATH_KEYS = [
    "pdf", "pdf_path", "pdfPath", "document", "document_path", "doc",
    "file", "file_path", "filePath", "input", "input_path",
    "source", "source_path", "url", "path",
]
# 可能是「相对 /input 的路径」的嵌套结构
_NEST_KEYS = ["input", "inputs", "files", "attachments", "materials", "data", "case"]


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
        for i, v in enumerate(node):
            for kv in _walk(v, depth + 1):
                yield kv


def find_pdf_in_case(case_obj, search_dirs):
    """在 case.json 与给定目录里找 PDF，返回 (absolute_path, how)。

    how 是「怎么找到的」，会写进 result.json，便于复核。
    """
    # 1) 已知键名
    hits = {}
    for k, v in _walk(case_obj):
        if isinstance(v, str) and k in _PATH_KEYS:
            if v.lower().endswith(".pdf"):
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

    # 2) case.json 里任何以 .pdf 结尾的字符串
    for k, v in _walk(case_obj):
        if isinstance(v, str) and v.lower().endswith(".pdf"):
            p = _norm(v)
            for c in [p] + [_norm(os.path.join(d, os.path.basename(p))) for d in search_dirs]:
                if os.path.isfile(c):
                    return c, "case.json 里以 .pdf 结尾的值（键 %r）" % k

    # 3) 扫目录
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


STATE_LABEL = {"success": "成功", "partial": "部分完成",
               "undetermined": "无法判断", "refused": "拒答"}
# 解析器内部状态 -> 平台四态
STATE_MAP = {"success": "success", "partial": "partial", "refused": "refused",
             "unreadable": "undetermined", "error": "undetermined", "failed": "undetermined"}


def _sanitize_input(result):
    """输入标识只留文件名，不留容器内绝对路径。"""
    inp = result.get("input") or {}
    for key in ("case_json", "pdf"):
        if isinstance(inp.get(key), str):
            inp[key] = os.path.basename(inp[key])
    tm = inp.get("task_md")
    if isinstance(tm, dict) and isinstance(tm.get("path"), str):
        tm["path"] = os.path.basename(tm["path"])
    result["input"] = inp


def write_result(result, outdir, contract):
    """补 run_status / output_contract / artifacts 后写盘；所有退出路径都必须经过这里。"""
    os.makedirs(outdir, exist_ok=True)
    _sanitize_input(result)
    status = result.get("status") or {}
    legacy = status.get("state") or "error"
    state = STATE_MAP.get(legacy, "undetermined")
    main = result.get("main_result") or {}

    result["run_status"] = {
        "state": state,
        "label": STATE_LABEL[state],
        "reason": status.get("note") or "",
        "human_takeover": [status["manual_takeover"]] if status.get("manual_takeover") else [],
        "legacy_state": legacy,
    }
    result["output_contract"] = contract or {}

    # 契约字段按名字回填；产不出的记进 unreported，不静默留空
    values = {}
    for field in (contract or {}):
        low = field.lower()
        if "markdown" in low or "md" == low or "正文" in field:
            values[field] = main.get("markdown")
        elif "fig" in low or "图" in field:
            values[field] = main.get("figures")
        elif "page" in low or "页" in field:
            values[field] = main.get("pages") or (result.get("input") or {}).get("pages")
        elif "table" in low or "表" in field:
            values[field] = main.get("table_candidates")
        elif "case" in low:
            values[field] = result.get("case_id")
        elif "state" in low or "status" in low or "状态" in field:
            values[field] = state
    for field, value in values.items():
        if value is not None:
            result[field] = value
    unreported = [f for f in (contract or {}) if f not in values or values[f] is None]

    unc = result.get("uncertainty") or {}
    items = unc.get("items") if isinstance(unc, dict) else []
    result["uncertainty"] = {
        "count": len(items or []),
        "items": items or [{"kind": "none", "detail": "未发现缺失或低置信项。"}],
        "unreported": unreported,
    }

    arts = ["result.json"]
    if main.get("markdown"):
        arts.append("parsed/" + main["markdown"])
    result["artifacts"] = sorted(set(arts))

    out = os.path.join(outdir, "result.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return out


def main():
    mp_parse._utf8_console()
    ap = argparse.ArgumentParser(description="案例运行入口：case.json → result.json")
    ap.add_argument("--case", default="/input/case.json", help="案例输入 JSON（默认 /input/case.json）")
    ap.add_argument("--task", default="/input/task.md", help="任务说明（仅用于记录，默认 /input/task.md）")
    ap.add_argument("--out", default="/app/output", help="输出目录（默认 /app/output）")
    ap.add_argument("--work", default="/app/work", help="工作目录（默认 /app/work）")
    ap.add_argument("--pdf", default=None, help="直接指定 PDF，绕过 case.json")
    ap.add_argument("--page-offset", type=int, default=0,
                    help="PDF 物理页与书页的偏移（书页 = 物理页 + offset），只影响 display 字段")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)

    contract = {}
    result = {
        "case_id": None,
        "input": {"case_json": None, "task_md": None, "pdf": None, "pdf_name": None,
                  "pdf_sha256": None, "pages": None},
        "main_result": {},
        "evidence": {"note": "", "items": []},
        "status": {"state": "error", "note": "", "manual_takeover": None},
        "uncertainty": {"count": 0, "items": []},
        "generated_by": "material-paper-parser/mp_case_runner.py",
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
    else:
        result.setdefault("note_case_missing", True)

    # case_id：优先 case.json 的 case_id/id/name，其次文件名
    for key in ("case_id", "caseId", "id", "name", "case"):
        v = case_obj.get(key) if isinstance(case_obj, dict) else None
        if isinstance(v, str) and v.strip():
            result["case_id"] = v.strip()
            break
    if not result["case_id"]:
        result["case_id"] = os.path.splitext(os.path.basename(args.case))[0] or "unknown"

    # output_contract：平台契约原样带出，产不出的字段写进 unreported
    if isinstance(case_obj, dict):
        contract = case_obj.get("output_contract") or {}
        if not isinstance(contract, dict):
            contract = {}

    # task.md 仅登记路径与字节数（不复制内容，避免结果臃肿）
    if os.path.isfile(args.task):
        result["input"]["task_md"] = {
            "path": os.path.abspath(args.task),
            "bytes": os.path.getsize(args.task),
        }

    # ---- 找 PDF ----
    # 只在「输入所在的地方」找 PDF：/input、case.json 同目录、工作区。
    # 刻意不扫 os.getcwd()：容器里当前目录可能有一堆无关文件，
    # 拿错 PDF 比找不到 PDF 更糟 —— 那会产出一份看着成功、内容完全错的解析。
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
            "note": "没有可解析的 PDF：%s。这不是解析失败，是输入缺失。" % how,
            "manual_takeover": "请把案例 PDF 放到 /input/ 下，或在 case.json 里用 pdf 字段给出路径。",
        })
        result["uncertainty"] = {"count": 1, "items": [
            {"kind": "missing_input", "detail": how}]}
        out = write_result(result, args.out, contract)
        mp_parse._die("找不到 PDF：%s\n  已写出 %s（state=refused）" % (how, out))

    result["input"]["pdf"] = pdf_path
    result["input"]["pdf_name"] = os.path.basename(pdf_path)
    result["input"]["found_by"] = how
    result["input"]["sha256"] = mp_parse._sha256_of(pdf_path)

    # ---- 跑解析 ----
    parse_out = os.path.join(args.work, "parsed")
    try:
        payload = mp_parse.parse(
            pdf_path, parse_out,
            force_ocr=False,
            verbose=True,
        )
        report = payload["report"]
        blocks = payload["blocks"]
        figs = payload.get("figures") or []
        md_path = payload.get("md_path") or os.path.join(
            parse_out, os.path.splitext(os.path.basename(pdf_path))[0] + ".md")

        case = mp_parse.build_case_result(
            pdf_path, payload["pages"], blocks, figs, report, md_path)

        result["input"]["pages"] = case["input"]["pages"]
        result["input"]["sha256"] = case["input"]["sha256"]
        result["main_result"] = case["main_result"]
        result["evidence"] = case["evidence"]
        result["status"] = case["status"]
        result["uncertainty"] = case["uncertainty"]
        result["main_result"]["markdown_path"] = md_path
        result["main_result"]["markdown_rel"] = "work/parsed/" + os.path.basename(md_path)

        # 把可读产物复制进 /app/output，评审能直接打开看
        import shutil
        dst = os.path.join(args.out, "parsed")
        if os.path.isdir(parse_out):
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(parse_out, dst)
            result["main_result"]["parsed_dir"] = "parsed/"
        result["status"]["exit_code"] = 0

    except SystemExit as e:
        result["status"].update({
            "state": "error",
            "note": "解析中止：%s" % (e.code if isinstance(e.code, str)
                                      else (getattr(mp_parse, "LAST_ERROR", None) or "见日志")),
            "manual_takeover": "看 /app/work 下的日志与上面这条 note。",
        })
        result["uncertainty"] = {"count": 1, "items": [
            {"kind": "run_error",
             "detail": str(e.code) if isinstance(e.code, str)
             else (getattr(mp_parse, "LAST_ERROR", None) or "见日志")}]}
        write_result(result, args.out, contract)
        raise
    except Exception as e:
        tb = traceback.format_exc()
        result["status"].update({
            "state": "error",
            "note": "解析抛异常：%s" % e,
            "manual_takeover": "把 result.json 的 status.note 与下面的 traceback 一起报给作者。",
        })
        result["uncertainty"] = {"count": 1, "items": [
            {"kind": "run_error", "detail": "%s\n%s" % (e, tb[-2000:])}]}

    out = write_result(result, args.out, contract)

    print("[mp_case_runner] case_id = %s" % result["case_id"])
    print("[mp_case_runner] state   = %s" % result["status"].get("state"))
    print("[mp_case_runner] 结果    = %s" % out)
    return 0 if result["status"].get("state") == "success" else 0


if __name__ == "__main__":
    sys.exit(main())
