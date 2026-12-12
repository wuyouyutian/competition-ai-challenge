#!/usr/bin/env python3
"""L6：六项验收，wording 直接调 strength.check_wording。"""
from __future__ import annotations
import html, json, os, re, sys, zipfile
from pypdf import PdfReader

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strength import check_wording


def deck_slides(path: str) -> list[dict]:
    out = []
    with zipfile.ZipFile(path) as z:
        names = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                       key=lambda n: int(re.search(r"slide(\d+)\.xml", n).group(1)))
        for n in names:
            xml = z.read(n).decode("utf-8")
            texts = [html.unescape(x) for x in re.findall(r"<a:t>([^<]*)</a:t>", xml)]
            out.append({"title": texts[0] if texts else "", "body": texts[1:] if len(texts) > 1 else []})
    return out


def verify(storyboard: dict, units: list[dict], ledger: dict, constraints: dict,
           deck: str, pdf: str) -> list[dict]:
    res = []

    def add(cid, ok, detail, expected=None, actual=None):
        x = {"id": cid, "status": "pass" if ok else "fail", "detail": detail}
        if expected is not None: x["expected"] = expected
        if actual is not None: x["actual"] = actual
        res.append(x)

    pages = storyboard["pages"]
    n = storyboard["page_count"]
    add("page_count", n == constraints["slide_limit"] and len(pages) == constraints["slide_limit"],
        f"storyboard {n} 页 / 给定 {constraints['slide_limit']} 页", str(constraints["slide_limit"]), str(n))

    missing = [(p["slide_id"], [k for k in ("audience_question", "one_sentence_claim", "evidence_refs") if not p.get(k)])
               for p in pages if not p.get("audience_question") or not p.get("one_sentence_claim") or not p.get("evidence_refs")]
    add("page_fields", not missing, f"缺字段页 {missing or '无'}", "每页三字段非空", str(missing or '无'))

    available = constraints["minutes"] * 60 - constraints.get("qna_minutes", 0) * 60 - 30
    total = sum(int(p["seconds"]) for p in pages)
    add("budget", total <= available, f"总秒数 {total} / 可用 {available}", str(available), str(total))

    rows = ledger.get("rows", [])
    ids = {u["unit_id"] for u in units}
    row_ids = {r["unit_id"] for r in rows}
    coverage_ok = (ledger.get("ledger_coverage") == 1.0 and len(rows) == len(units)
                   and ids == row_ids and not ledger.get("unclassified"))
    add("ledger_coverage", coverage_ok, f"coverage={ledger.get('ledger_coverage')} rows={len(rows)} units={len(units)} unclassified={ledger.get('unclassified')}",
        "1.0 且行=候选", f"{ledger.get('ledger_coverage')}")

    by_id = {u["unit_id"]: u for u in units}
    slides = deck_slides(deck)
    wbad, tbad = [], []
    for p in pages:
        u = by_id.get(p.get("primary_unit"))
        if u is None:
            wbad.append((p["slide_id"], "unit_missing")); continue
        v = check_wording(p["one_sentence_claim"], u)
        if v:
            wbad.append((p["slide_id"], v))
        body_claim = slides[int(p["order"]) - 1]["body"][0] if int(p["order"]) - 1 < len(slides) and slides[int(p["order"]) - 1]["body"] else ""
        if body_claim != p["one_sentence_claim"]:
            tbad.append((p["slide_id"], p["one_sentence_claim"], body_claim))
    add("wording_permissions", not wbad, f"实际 deck claim 越权 {wbad or '无'}", "无 violation", str(wbad or '无'))
    add("deck_claim_consistency", not tbad, f"deck 正文与 contract 不一致 {tbad or '无'}", "逐页相同", str(tbad or '无'))

    pdf_pages = len(PdfReader(pdf).pages) if os.path.exists(pdf) else 0
    add("deck_pdf_pages", len(slides) == pdf_pages == n, f"deck {len(slides)} 页 / PDF {pdf_pages} 页 / storyboard {n} 页",
        str(n), f"deck={len(slides)},pdf={pdf_pages}")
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
