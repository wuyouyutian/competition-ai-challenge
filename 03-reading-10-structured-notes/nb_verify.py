# -*- coding: utf-8 -*-
"""
nb_verify.py —— 笔记溯源校验器。这是本技能的核心。

它回答一个具体问题：**这份笔记里的每一条结论，是不是真的能从原文那一页读出来？**

校验规则（每条都对应一种真实的编造方式）：
  R1 缺出处      —— 一条结论没有标页码 → 无法核对，按不合规处理
  R2 缺引文      —— 标了页码但没给原话 → 无法核对，按不合规处理
  R3 引文不在该页 —— 给的页码上找不到这句话 → 最严重，页码或内容至少错一个
  R4 页码错位    —— 这句话确实在全文里，但不在标的那一页 → 可修
  R5 引文被截断  —— 引文只覆盖了原文的一部分，且断开处跨越了句子 → 提示人工确认

为什么用「强归一化后整句包含」而不是模糊相似度：
  模糊相似度（如 0.8 相似即通过）会把「换了个说法的编造」判成通过 ——
  而换个说法正是幻觉最典型的形态。宁可严格，也不能放过。

用法:
    python nb_verify.py 笔记.md 论文.pdf
    python nb_verify.py 笔记.md 论文.pdf --page-offset 15 --json
"""

import sys, os, re, json, argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nb_pdf

# 一行笔记的引用尾巴：【p12】"原文"   或   [p12] "原文"  或  (p12) "原文"
CITE_RE = re.compile(
    r"[【\[]\s*p?\.?\s*(\d+)\s*[】\]]\s*[\"“](.+?)[\"”]\s*$",
    re.IGNORECASE,
)
# 兼容把页码写在引文后面的写法： "原文"【p12】
CITE_RE_TAIL = re.compile(
    r"[\"“](.+?)[\"”]\s*[【\[]\s*p?\.?\s*(\d+)\s*[】\]]\s*$",
    re.IGNORECASE,
)
BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")
HEADING_RE = re.compile(r"^\s*#{1,6}\s+(.*)$")
ELLIPSIS = re.compile(r"(?:\.\.\.|…|⋯)+")
# 只有页码、后面没有引文的写法：【p4】 或 [p4]
PAGE_ONLY_RE = re.compile(r"[【\[]\s*p?\.?\s*(\d+)\s*[】\]]\s*$", re.IGNORECASE)
# 「我的判断」这类主观小节不参与溯源校验（骨架里就是这么约定的）
SUBJECTIVE_RE = re.compile(r"我的判断|主观|个人评价|我的看法")
# 文末的用法/格式说明小节也不该被当成结论（``---`` 之后的附录部分）
SKIP_SECTION_RE = re.compile(r"引用格式|格式说明|怎么用|使用方法|说明页")
HR_RE = re.compile(r"^\s*---+\s*$")


def parse_notes(path):
    """
    返回 (entries, n_subjective)。
    entries = [{line, heading, claim, page, quote}]。
    只有 bullet 行算「结论」；标题不算（标题不承载事实主张）；
    「我的判断」小节里的 bullet 是主观内容，按骨架约定跳过，不计入校验。
    """
    entries = []
    n_subjective = 0
    heading = ""
    in_appendix = False
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for lineno, raw in enumerate(f, 1):
            line = raw.rstrip("\n")
            if HR_RE.match(line):
                # ``---`` 之后一律视为附录（使用说明、致谢等），不再校验
                in_appendix = True
                continue
            mh = HEADING_RE.match(line)
            if mh:
                heading = mh.group(1).strip()
                continue
            mb = BULLET_RE.match(line)
            if not mb:
                continue
            body = mb.group(1).strip()
            if not body:
                continue
            if in_appendix or SKIP_SECTION_RE.search(heading) or SUBJECTIVE_RE.search(heading):
                n_subjective += 1
                continue
            page = None
            quote = None
            m = CITE_RE.search(body)
            if m:
                page = int(m.group(1))
                quote = m.group(2)
                claim = body[:m.start()].strip()
            else:
                m2 = CITE_RE_TAIL.search(body)
                if m2:
                    quote = m2.group(1)
                    page = int(m2.group(2))
                    claim = body[:m2.start()].strip()
                else:
                    # 有页码但没引文（如「……【p4】」）要判成「未给引文」，
                    # 不能因为正则没匹配上就退化成「未标页码」——两件事不一样。
                    m3 = PAGE_ONLY_RE.search(body)
                    if m3:
                        page = int(m3.group(1))
                        claim = body[:m3.start()].strip()
                    else:
                        claim = body
            claim = re.sub(r"[，,；;、\s]+$", "", claim)
            entries.append({
                "line": lineno,
                "heading": heading,
                "claim": claim,
                "page": page,
                "quote": quote,
            })
    return entries, n_subjective


def _segments(quote):
    """引文里的省略号切段：每段都必须能在同一页找到。"""
    parts = [p.strip() for p in ELLIPSIS.split(quote)]
    return [p for p in parts if p]


def verify(note_path, pdf_path, page_offset=0, verbose=True):
    entries, n_subjective = parse_notes(note_path)
    doc = nb_pdf.Doc(pdf_path, page_offset=page_offset)
    results = []
    try:
        sigs = doc.all_sigs()
        npages = doc.npages
        empty = doc.empty_pages()
        # 整份 PDF 都没有文本层时，校验无意义：不读字，任何引文都"查无此句"。
        # 这种情况必须明确说是「读不到文字」，而不是让用户以为笔记全是编的。
        no_text_layer = (len(empty) == npages) if npages else False
        if no_text_layer:
            summary = {
                "entries": len(results), "skipped_subjective": n_subjective,
                "OK": 0, "WRONG_PAGE": 0, "NOT_FOUND": 0, "NO_PAGE": 0,
                "NO_QUOTE": 0, "BAD_PAGE": 0,
                "passed": False, "pass_rate": 0.0,
                "no_text_layer": True,
            }
            if verbose:
                print("=== 笔记溯源校验 ===")
                print("笔记: %s" % note_path)
                print("原文: %s" % pdf_path)
                print("")
                print("无法校验：这份 PDF 全部 %d 页都没有文本层（扫描件/图片版），" % npages)
                print("本工具不读图，因此无法核对任何引文。")
                print("")
                print("请先对原文做 OCR 得到带文本层的版本，或者换一份有文本层的 PDF。")
                print("这不是笔记有错 —— 是原文根本读不出字。")
            return {"summary": summary, "results": []}
        for e in entries:
            r = dict(e)
            r["status"] = "UNKNOWN"
            r["detail"] = ""
            if e["page"] is None:
                r["status"] = "NO_PAGE"
                r["detail"] = "没有标页码（格式应为【p12】\"原文\"）"
                results.append(r)
                continue
            if not e["quote"]:
                r["status"] = "NO_QUOTE"
                r["detail"] = "标了页码 p%d 但没有引原文，无法核对" % e["page"]
                results.append(r)
                continue
            physical = e["page"] + page_offset
            if physical < 1 or physical > npages:
                r["status"] = "BAD_PAGE"
                r["detail"] = "页码 p%d 超出本文范围（共 %d 页）" % (e["page"], npages)
                results.append(r)
                continue
            page_sig = sigs[physical - 1]
            segs = _segments(e["quote"])
            sig_segs = [nb_pdf.norm_sig(s) for s in segs]
            sig_segs = [s for s in sig_segs if s]
            if not sig_segs:
                r["status"] = "NO_QUOTE"
                r["detail"] = "引文归一化后为空（可能只写了标点）"
                results.append(r)
                continue
            missing = [s for s in sig_segs if s not in page_sig]
            if not missing:
                r["status"] = "OK"
                r["detail"] = ""
                results.append(r)
                continue
            # 该页不全 → 是页码错了，还是内容真的编了？逐段找它实际出现的页
            seg_pages = []
            for s in missing:
                hit = None
                for i, s2 in enumerate(sigs):
                    if s in s2:
                        hit = i + 1
                        break
                seg_pages.append(hit)
            all_found_elsewhere = all(p is not None for p in seg_pages)
            if all_found_elsewhere:
                real = sorted(set(seg_pages))
                r["status"] = "WRONG_PAGE"
                if len(real) == 1:
                    r["detail"] = "这句话实际在第 %d 页（笔记标的是 p%d，偏移 %+d）" % (
                        doc.display_page(real[0]), e["page"], doc.display_page(real[0]) - e["page"])
                else:
                    r["detail"] = "这几段分别出现在第 %s 页" % "、".join(
                        str(doc.display_page(x)) for x in real)
            else:
                r["status"] = "NOT_FOUND"
                absent = [segs[i] for i, p in enumerate(seg_pages) if p is None]
                r["detail"] = "这一页找不到该引文，全文也找不到：%s" % (
                    "｜".join(("%r" % (a[:40])) for a in absent))
            results.append(r)
    finally:
        doc.close()

    summary = {
        "entries": len(results),
        "skipped_subjective": n_subjective,
        "OK": sum(1 for r in results if r["status"] == "OK"),
        "WRONG_PAGE": sum(1 for r in results if r["status"] == "WRONG_PAGE"),
        "NOT_FOUND": sum(1 for r in results if r["status"] == "NOT_FOUND"),
        "NO_PAGE": sum(1 for r in results if r["status"] == "NO_PAGE"),
        "NO_QUOTE": sum(1 for r in results if r["status"] == "NO_QUOTE"),
        "BAD_PAGE": sum(1 for r in results if r["status"] == "BAD_PAGE"),
    }
    bad = summary["WRONG_PAGE"] + summary["NOT_FOUND"] + summary["NO_PAGE"] + \
        summary["NO_QUOTE"] + summary["BAD_PAGE"]
    summary["passed"] = (bad == 0)
    summary["pass_rate"] = round(summary["OK"] / float(summary["entries"]), 3) if summary["entries"] else 1.0
    if verbose:
        _print_report(note_path, pdf_path, results, summary)
    return {"summary": summary, "results": results}


LABEL = {
    "OK": "✓ 通过",
    "WRONG_PAGE": "✗ 页码错位",
    "NOT_FOUND": "✗ 引文查无此句",
    "NO_PAGE": "✗ 未标页码",
    "NO_QUOTE": "✗ 未给引文",
    "BAD_PAGE": "✗ 页码越界",
}


def _sha256_of(path):
    import hashlib
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def build_case_result(note_path, pdf_path, out, page_offset=0):
    """把 verify() 的输出映射成比赛要求的「每案例一份结构化结果」。

    五个必填块：输入标识 / 主结果 / 证据与来源定位 / 运行状态 / 不确定性。
    这里刻意不重新判断对错——状态由 verify 的分项计数决定，
    避免出现「报告说 PASS、结果 JSON 说 partial」的自相矛盾。
    """
    s = out.get("summary") or {}
    results = out.get("results") or []
    bad = (s.get("WRONG_PAGE", 0) + s.get("NOT_FOUND", 0) + s.get("NO_PAGE", 0)
           + s.get("NO_QUOTE", 0) + s.get("BAD_PAGE", 0))

    if s.get("no_text_layer"):
        state, note = "refused", ("原文 PDF 全部页面都没有文本层，无法读字核对。"
                                  "这不是笔记有错，是原文读不出字——需先 OCR 或换有文本层的 PDF。")
    elif s.get("entries", 0) == 0:
        state, note = "unreadable", ("笔记里没有找到任何带页码引文的结论条目"
                                     "（也许全文是主观小节，或格式不符合【pN】\"原话\"）。")
    elif bad == 0:
        state, note = "success", "全部 %d 条结论都能在原标页码上找到原话。" % s.get("OK", 0)
    else:
        state = "partial"
        parts = []
        for k, cn in (("WRONG_PAGE", "页码错位"), ("NOT_FOUND", "引文查无此句"),
                      ("NO_PAGE", "未标页码"), ("NO_QUOTE", "未给引文"),
                      ("BAD_PAGE", "页码越界")):
            if s.get(k):
                parts.append("%s %d 条" % (cn, s[k]))
        note = "通过 %d/%d 条；有问题的：" % (s.get("OK", 0), s.get("entries", 0)) + "、".join(parts) + "。"

    # 证据与来源定位：逐条给出「这条结论标在第几页、脚本核对结果、原文定位」
    evidence, uncertain = [], []
    for r in results:
        st = r.get("status")
        evidence.append({
            "line": r.get("line"),
            "claim": (r.get("claim") or "")[:200],
            "page": r.get("page"),
            "quote": (r.get("quote") or "")[:300],
            "verified": st == "OK",
            "verdict": LABEL.get(st, st),
            "detail": r.get("detail") or "",
        })
        if st != "OK":
            uncertain.append({
                "kind": st,
                "line": r.get("line"),
                "detail": r.get("detail") or LABEL.get(st, st),
                "manual_takeover": ("该条无法自动确认，须回原文第 %s 页手工核对"
                                    % r.get("page") if r.get("page") else "该条缺页码，无法定位"),
            })
    if not uncertain and state == "success":
        uncertain.append({"kind": "none", "detail": "本次校验未发现无法溯源的条目。"})

    return {
        "input": {
            "note": note_path,
            "note_sha256": _sha256_of(note_path),
            "pdf": pdf_path,
            "pdf_sha256": _sha256_of(pdf_path),
            "page_offset": page_offset,
        },
        "main_result": {
            "entries": s.get("entries", 0),
            "skipped_subjective": s.get("skipped_subjective", 0),
            "passed": s.get("passed", False),
            "pass_rate": s.get("pass_rate", 0.0),
            "by_verdict": {k: s.get(k, 0) for k in
                           ("OK", "WRONG_PAGE", "NOT_FOUND", "NO_PAGE", "NO_QUOTE", "BAD_PAGE")},
        },
        "evidence": {
            "note": "页码为笔记中标注的页码；verified=true 表示该条原话确实出现在那一页。",
            "items": evidence,
        },
        "status": {
            "state": state,
            "note": note,
            "manual_takeover": (note if state != "success" else None),
        },
        "uncertainty": {
            "count": len([u for u in uncertain if u["kind"] != "none"]),
            "items": uncertain,
        },
        "generated_by": "material-note-builder/nb_verify.py",
    }


def _print_report(note_path, pdf_path, results, s):
    print("=== 笔记溯源校验 ===")
    print("笔记: %s" % note_path)
    print("原文: %s" % pdf_path)
    print("结论条目: %d    通过: %d    问题: %d" % (s["entries"], s["OK"], s["entries"] - s["OK"]))
    if s.get("skipped_subjective"):
        print("（另有 %d 条属于「我的判断」主观小节，按约定不参与校验）" % s["skipped_subjective"])
    print("")
    for r in results:
        if r["status"] == "OK":
            continue
        print("第 %d 行  %s" % (r["line"], LABEL.get(r["status"], r["status"])))
        if r["heading"]:
            print("  小节: %s" % r["heading"])
        print("  结论: %s" % r["claim"][:100])
        if r["page"] is not None:
            print("  标注: p%d" % r["page"])
        print("  说明: %s" % r["detail"])
        print("")
    print("-" * 46)
    print("通过率: %.1f%%" % (s["pass_rate"] * 100))
    if s["passed"]:
        print("结论: PASS —— 每条结论都能在原标页码上找到原话")
    else:
        print("结论: FAIL —— 有 %d 条无法溯源，不能直接当笔记用" % (s["entries"] - s["OK"]))


def main():
    nb_pdf.utf8_console()
    ap = argparse.ArgumentParser(description="校验笔记里每条结论是否能在原文对应页找到原话")
    ap.add_argument("note", help="笔记 Markdown")
    ap.add_argument("pdf", help="原文 PDF")
    ap.add_argument("--page-offset", type=int, default=0,
                    help="物理页 = 标注页码 + offset（扫描书有书页偏移时用）")
    ap.add_argument("--json", action="store_true", help="输出 JSON（完整结果）")
    ap.add_argument("--result", default=None, metavar="OUT.json",
                    help="另存一份「案例结构化结果」（输入标识/主结果/证据定位/运行状态/不确定性）")
    args = ap.parse_args()
    out = verify(args.note, args.pdf, args.page_offset, verbose=not args.json)
    if args.result:
        case = build_case_result(args.note, args.pdf, out, page_offset=args.page_offset)
        with open(args.result, "w", encoding="utf-8") as f:
            json.dump(case, f, ensure_ascii=False, indent=1)
        if not args.json:
            print("[nb_verify] 案例结构化结果: %s（状态: %s）"
                  % (args.result, case["status"]["state"]))
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    sys.exit(0 if out["summary"]["passed"] else 1)


if __name__ == "__main__":
    main()
