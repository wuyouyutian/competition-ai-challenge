#!/usr/bin/env python3
"""L6：六项验收，wording 直接调 strength.check_wording。"""
from __future__ import annotations
import glob, html, json, os, re, sys, zipfile
from pypdf import PdfReader

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strength import check_wording


def deck_slides(path: str) -> list[dict]:
    out = []
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    # v4：按 presentation.xml 的 sldIdLst 顺序读取；起始 deck 可能反序命名。
    try:
        from deck_edit import slide_order
        names = slide_order(parts)
    except Exception:
        names = sorted((n for n in parts if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                       key=lambda n: int(re.search(r"slide(\d+)\.xml", n).group(1)))
    for n in names:
        if n not in parts:
            continue
        xml = parts[n].decode("utf-8")
        texts = [html.unescape(x) for x in re.findall(r"<a:t>([^<]*)</a:t>", xml)]
        num = int(re.search(r"slide(\d+)\.xml", n).group(1))
        notes = ""
        np = f"ppt/notesSlides/notesSlide{num}.xml"
        if np in parts:
            nxml = parts[np].decode("utf-8")
            notes = " ".join(html.unescape(x) for x in re.findall(r"<a:t>([^<]*)</a:t>", nxml))
        out.append({"title": texts[0] if texts else "",
                    "body": texts[1:] if len(texts) > 1 else [], "notes": notes})
    return out


def ledger_page_consistency(pages: list[dict], ledger: dict) -> dict:
    rows = ledger.get("rows", [])
    include_ids = {r["unit_id"] for r in rows if r.get("decision") == "include"}
    page_ids = [p.get("primary_unit") for p in pages]
    page_not_include = sorted(set(page_ids) - include_ids)
    include_not_page = sorted(include_ids - set(page_ids))
    duplicate_pages = len(page_ids) != len(set(page_ids))
    return {"selected_pages": len(page_ids), "include_rows": len(include_ids),
            "page_not_include": page_not_include,
            "include_not_page": include_not_page,
            "duplicate_pages": duplicate_pages,
            "ok": not page_not_include and not include_not_page and not duplicate_pages}


def _chars_jaccard(a: str, b: str) -> float:
    aa, bb = set(a or ""), set(b or "")
    return len(aa & bb) / len(aa | bb) if (aa | bb) else 0.0


def _norm_note_text(s: str) -> str:
    return re.sub(r"[\s，。；：、！？,.;:!?（）()\[\]【】]", "", s or "")


def notes_overlap(slides: list[dict], page_count: int, threshold: float = 0.35) -> dict:
    rows = []
    for i in range(min(len(slides), page_count)):
        s = slides[i]
        page_text = s.get("title", "") + "".join(s.get("body", []))
        notes = s.get("notes", "")
        j = _chars_jaccard(page_text, notes)
        nt, nn = _norm_note_text(s.get("title", "")), _norm_note_text(notes)
        title_copy = bool(nt and nt in nn)
        body_copy = any(_norm_note_text(x) and _norm_note_text(x) in nn
                        and len(_norm_note_text(x)) >= 12 for x in s.get("body", []))
        rows.append({"slide_n": i + 1, "jaccard": round(j, 6),
                     "has_notes": bool(notes.strip()),
                     "title_copy": title_copy, "body_copy": body_copy,
                     "ok": bool(notes.strip()) and j <= threshold and not title_copy and not body_copy})
    return {"threshold": threshold, "rows": rows,
            "min": min((r["jaccard"] for r in rows), default=1.0),
            "max": max((r["jaccard"] for r in rows), default=1.0),
            "mean": (sum(r["jaccard"] for r in rows) / len(rows)) if rows else 1.0,
            "ok": bool(rows) and all(r["ok"] for r in rows)}


def qna_page_consistency(storyboard: dict) -> dict:
    pages = {p["slide_id"]: p for p in storyboard.get("pages", [])}
    qna = storyboard.get("qna") or []
    issues = []
    if not qna:
        issues.append("qna_empty")
    for item in qna:
        refs = item.get("page_refs") or []
        bad = [r for r in refs if r not in pages]
        if not refs:
            issues.append(f"question_{item.get('question_index')}:no_page_ref")
        if bad:
            issues.append(f"question_{item.get('question_index')}:missing_pages={bad}")
        points = item.get("answer_points") or []
        if not points:
            issues.append(f"question_{item.get('question_index')}:no_answer_points")
        # 每个答案要点必须能在至少一个引用页的标题/claim/问题里找到
        ref_pages = [pages[r] for r in refs if r in pages]
        for pt in points:
            hay = " ".join((p.get("title", "") + " " + p.get("one_sentence_claim", "") + " " +
                            p.get("audience_question", "")) for p in ref_pages)
            if pt and pt not in hay:
                issues.append(f"question_{item.get('question_index')}:point_not_in_page")
    return {"qna_count": len(qna), "issues": issues, "ok": not issues}


def verify(storyboard: dict, units: list[dict], ledger: dict, constraints: dict,
           deck: str, pdf: str, page_map: dict | None = None,
           verify_page_orders: set | None = None) -> list[dict]:
    res = []

    def add(cid, ok, detail, expected=None, actual=None):
        x = {"id": cid, "status": "pass" if ok else "fail", "detail": detail}
        if expected is not None: x["expected"] = expected
        if actual is not None: x["actual"] = actual
        res.append(x)

    pages = storyboard["pages"]
    main_pages = [p for p in pages if not p.get("is_appendix") and p.get("page_role") != "appendix"]
    appendix_pages = [p for p in pages if p.get("is_appendix") or p.get("page_role") == "appendix"]
    n = len(pages)
    main_n = len(main_pages)
    target_pages = int(storyboard.get("budget", {}).get("target_pages", constraints.get("slide_limit", main_n)))
    min_pages = int(storyboard.get("budget", {}).get("min_pages", target_pages))
    source_limited = any(u.get("kind") == "page_shortfall" for u in storyboard.get("uncertainty", []))
    slide_limit = constraints.get("slide_limit")
    if slide_limit is not None:
        try:
            slide_limit = int(slide_limit)
        except Exception:
            slide_limit = None
    if slide_limit is not None:
        main_limit_ok = main_n <= slide_limit
        total_limit_ok = n <= slide_limit
    else:
        main_limit_ok = total_limit_ok = True
    page_count_ok = ((main_n == target_pages) or (
        source_limited and 0 < main_n < target_pages)) and main_limit_ok and total_limit_ok
    add("page_count", page_count_ok,
        f"主线 {main_n} 页 <= slide_limit {slide_limit if slide_limit is not None else '无'} ; "
        f"总页数 {n} <= slide_limit {slide_limit if slide_limit is not None else '无'} ; "
        f"minutes 目标 {target_pages}（下限 {min_pages}）; source_limited={source_limited}",
        "main<=slide_limit 且 total<=slide_limit", f"main={main_n}, total={n}, slide_limit={slide_limit}")
    add("slide_limit", main_limit_ok and total_limit_ok,
        f"main={main_n}, total={n}, slide_limit={slide_limit}; main_ok={main_limit_ok}, total_ok={total_limit_ok}",
        "main<=slide_limit 且 total<=slide_limit", f"main={main_n}, total={n}")
    add("appendix_pages", len(appendix_pages) == 0,
        f"v3 用硬页数上限，不把附录页计入 deck；appendix={len(appendix_pages)}",
        "0 页（可选的 Q&A 只保留在 storyboard）", str(len(appendix_pages)))

    missing = [(p["slide_id"], [k for k in ("audience_question", "one_sentence_claim", "evidence_refs") if not p.get(k)])
               for p in pages if not p.get("audience_question") or not p.get("one_sentence_claim") or not p.get("evidence_refs")]
    add("page_fields", not missing, f"缺字段页 {missing or '无'}", "每页三字段非空", str(missing or '无'))

    minutes = constraints.get("minutes") or 0
    try:
        available = float(minutes) * 60 - float(constraints.get("qna_minutes") or 0) * 60 - 30
    except Exception:
        available = 0.0
    available = max(0, available)
    total = sum(int(p["seconds"]) for p in pages)
    add("budget", total <= available, f"总秒数 {total} / 可用 {available}", str(available), str(total))

    rows = ledger.get("rows", [])
    ids = {u["unit_id"] for u in units}
    row_ids = {r["unit_id"] for r in rows}
    coverage_ok = (ledger.get("ledger_coverage") == 1.0 and len(rows) == len(units)
                   and ids == row_ids and not ledger.get("unclassified"))
    add("ledger_coverage", coverage_ok, f"coverage={ledger.get('ledger_coverage')} rows={len(rows)} units={len(units)} unclassified={ledger.get('unclassified')}",
        "1.0 且行=候选", f"{ledger.get('ledger_coverage')}")
    lc = ledger_page_consistency(pages, ledger)
    add("ledger_page_consistency", lc["ok"],
        f"selected_without_include={lc['page_not_include'] or '无'}; include_without_page={lc['include_not_page'] or '无'}; duplicate_pages={lc['duplicate_pages']}",
        "selected==include 且无重复",
        f"page_not_include={lc['page_not_include'] or '无'}, include_not_page={lc['include_not_page'] or '无'}")

    by_id = {u["unit_id"]: u for u in units}
    slides = deck_slides(deck)
    wbad, tbad = [], []
    checked = 0
    for p in pages:
        u = by_id.get(p.get("primary_unit"))
        if u is None:
            wbad.append((p["slide_id"], "unit_missing")); continue
        v = check_wording(p["one_sentence_claim"], u)
        if v:
            wbad.append((p["slide_id"], v))
        order = int(p["order"])
        if verify_page_orders is not None and order not in verify_page_orders:
            continue
        deck_order = page_map.get(order, order) if page_map else order
        body_claim = slides[deck_order - 1]["body"][0] if 0 <= deck_order - 1 < len(slides) and slides[deck_order - 1]["body"] else ""
        checked += 1
        if body_claim != p["one_sentence_claim"]:
            tbad.append((p["slide_id"], p["one_sentence_claim"], body_claim))
    add("wording_permissions", not wbad, f"实际 deck claim 越权 {wbad or '无'}", "无 violation", str(wbad or '无'))
    add("deck_claim_consistency", not tbad, f"deck 正文与 contract 不一致 {tbad or '无'}；checked={checked}", "逐页相同", str(tbad or '无'))

    pdf_pages = len(PdfReader(pdf).pages) if os.path.exists(pdf) else 0
    add("deck_pdf_pages", len(slides) == pdf_pages == n, f"deck {len(slides)} 页 / PDF {pdf_pages} 页 / storyboard {n} 页",
        str(n), f"deck={len(slides)},pdf={pdf_pages}")
    pngs = glob.glob(os.path.join(os.path.dirname(pdf), "render", "png", "page-*.png"))
    add("render_png_pages", len(pngs) == n and n > 0,
        f"渲染 PNG {len(pngs)} 页 / storyboard {n} 页", str(n), str(len(pngs)))
    no = notes_overlap(slides, n)
    add("notes_overlap", no["ok"] and len(slides) == n,
        f"notes/页面字符集 Jaccard 阈值 {no['threshold']}；max={no['max']:.3f} mean={no['mean']:.3f}",
        f"每页 <= {no['threshold']}", f"max={no['max']:.3f}, mean={no['mean']:.3f}")
    qc = qna_page_consistency(storyboard)
    add("qna_page_refs", qc["ok"],
        f"qna={qc['qna_count']} issues={qc['issues'] or '无'}", "每题至少一个真实页号且要点在页内", str(qc["issues"] or "无"))
    return res


def trace(storyboard: dict, units: list[dict], ledger: dict) -> list[dict]:
    by_id = {u["unit_id"]: u for u in units}
    rows = {r["unit_id"]: r for r in ledger.get("rows", [])}
    out = []
    for p in storyboard["pages"]:
        u = by_id.get(p["primary_unit"], {})
        r = rows.get(p["primary_unit"], {})
        out.append({"slide_id": p["slide_id"], "primary_unit": p["primary_unit"],
                    "ledger_decision": r.get("decision"), "ledger_reason": r.get("reason_code"),
                    "criticality": r.get("criticality"), "source_locator": u.get("locator"),
                    "source_refs": u.get("source_refs", []), "claim": p["one_sentence_claim"],
                    "score": p.get("score"),
                    "why": f"unit {p['primary_unit']} score={p.get('score')}，ledger={r.get('decision')}/{r.get('reason_code')}，"
                           f"criticality={r.get('criticality')}，locator={u.get('locator')}"})
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", required=True); ap.add_argument("--units", required=True)
    ap.add_argument("--ledger", required=True); ap.add_argument("--constraints", required=True)
    ap.add_argument("--deck", required=True); ap.add_argument("--pdf", required=True)
    a = ap.parse_args()
    s = json.load(open(a.storyboard, encoding="utf-8")); u = json.load(open(a.units, encoding="utf-8"))
    l = json.load(open(a.ledger, encoding="utf-8")); c = json.load(open(a.constraints, encoding="utf-8"))
    checks = verify(s, u, l, c, a.deck, a.pdf)
    print(json.dumps(checks, ensure_ascii=False, indent=1))
    sys.exit(0 if all(x["status"] == "pass" for x in checks) else 1)
