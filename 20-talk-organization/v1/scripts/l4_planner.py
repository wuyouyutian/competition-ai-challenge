#!/usr/bin/env python3
"""L4：规则化选页、排序、预算；不调 LLM。"""
from __future__ import annotations
import hashlib, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from textutil import split_sentences

WEIGHTS = {"audience": 0.5, "strength": 0.3, "criticality": 0.2}
STRENGTH = {"descriptive": 0.4, "inferential": 0.75, "causal": 0.9, "mechanistic": 1.0, "n/a": 0.35}
CRIT = {"core": 1.0, "supporting": 0.6, "context": 0.2}
PHASE = {
    "lab_10min": {"claim": 1, "definition": 2, "method": 2, "result": 3, "figure": 3, "limitation": 4},
    "defense_15min": {"claim": 0, "definition": 1, "method": 2, "result": 3, "figure": 3, "limitation": 5},
    "review_8min": {"result": 0, "figure": 1, "claim": 1, "definition": 2, "method": 2, "limitation": 3},
}
PAGE_WEIGHT = {"claim": 0.9, "method": 0.9, "result": 1.3, "limitation": 0.85, "definition": 0.6, "figure": 1.0}
QUOTA = {
    "lab_10min": {"claim": 1, "method": 1, "result": 4, "limitation": 2},
    "defense_15min": {"claim": 3, "method": 2, "result": 4, "limitation": 3},
    "review_8min": {"claim": 1, "method": 1, "result": 2, "limitation": 2},
}


def score(u: dict) -> float:
    aud = 0.0 if not u.get("audience_links") else min(len(u["audience_links"]), 3) / 3.0
    return round(WEIGHTS["audience"] * aud + WEIGHTS["strength"] * STRENGTH.get(u["strength"], 0.3)
                 + WEIGHTS["criticality"] * CRIT.get(u["criticality"], 0.2), 6)


def allocate(pages: list[dict], minutes: int, qna: int) -> tuple[list[int], dict]:
    available = max(0, minutes * 60 - qna * 60 - 30)  # 30 s 固定转场
    raw = [PAGE_WEIGHT.get(p["page_type"], 1.0) for p in pages]
    total = sum(raw) or 1
    secs = [max(20, int(round(available * w / total))) for w in raw]
    while sum(secs) > available:
        i = max(range(len(secs)), key=lambda k: secs[k])
        if secs[i] <= 20:
            break
        secs[i] -= 1
    return secs, {"available_seconds": available, "total_seconds": sum(secs),
                  "slack_seconds": available - sum(secs), "qna_seconds": qna * 60,
                  "transition_seconds": 30}


def claim_title(text: str) -> str:
    t = text.strip().rstrip("。；;")
    return t if len(t) <= 22 else t[:21] + "…"


def make_page(u: dict, aud: dict, idx: int) -> dict:
    sents = split_sentences(u["text"])
    claim = sents[0] if sents else u["text"]
    links = [x for x in u.get("audience_links", []) if isinstance(x, int)]
    q = next((aud["questions"][i] for i in links if 0 <= i < len(aud["questions"])), None)
    if q is None and "decision" in u.get("audience_links", []):
        q = {"text": aud["decision"]["value"], "source_ref": aud["decision"]["source_ref"]}
    if q is None:
        q = {"text": aud["questions"][0]["text"], "source_ref": aud["questions"][0]["source_ref"]}
    refs = [{"kind": "source", "id": u["locator"], "quote": u["text"][:80]}]
    for d in u.get("depends_on", []):
        refs.append({"kind": "figure", "id": d, "quote": d})
    notes = (f"回答：{q['text']} 一句话：{claim} 完整依据：{u['text']} "
             f"证据：{u['locator']}。" + (" 这是边界页，先讲限制再讲下一步。" if u["unit_type"] == "limitation" else ""))
    return {"slide_id": f"s{idx:02d}", "order": idx, "layout": "Content",
            "title": claim_title(claim), "one_sentence_claim": claim,
            "audience_question": q["text"], "audience_question_ref": q.get("source_ref"),
            "evidence_refs": refs, "notes": notes, "page_type": u["unit_type"],
            "primary_unit": u["unit_id"], "strength": u["strength"], "score": score(u),
            "criticality": u["criticality"], "source_locators": [u["locator"]],
            "critical_omission": False, "seconds": 0}


def run(case_id: str, units_path: str, audience_path: str, constraints_path: str, ledger_path: str, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    units = json.load(open(units_path, encoding="utf-8"))
    aud = json.load(open(audience_path, encoding="utf-8"))
    cons = json.load(open(constraints_path, encoding="utf-8"))
    ledger = json.load(open(ledger_path, encoding="utf-8"))
    n_pages = cons["slide_limit"]
    phase = PHASE.get(case_id, PHASE["lab_10min"])

    # 只选有听众链接、非 figure 的 unit；figure 作为证据，不单独占页
    cands = [u for u in units if u["unit_type"] != "figure" and u.get("audience_links")
             and u.get("decision") in ("on_stage", "backup")]
    # 选页先保 core，再按分数；叙事顺序在选完之后再排
    cands.sort(key=lambda u: (0 if u["criticality"] == "core" else 1, -score(u), u["locator"]))
    # 先按页型保底，避免 8 页全是结果页；再按 core/分数补足
    selected, seen = [], set()
    for t, q in QUOTA.get(case_id, {}).items():
        for u in [x for x in cands if x["unit_type"] == t][:q]:
            if u["unit_id"] not in seen:
                selected.append(u); seen.add(u["unit_id"])
    for u in cands:
        if len(selected) >= n_pages:
            break
        if u["unit_id"] not in seen:
            selected.append(u); seen.add(u["unit_id"])
    # 超额时先删 backup，再删低分
    if len(selected) > n_pages:
        selected.sort(key=lambda u: (0 if u["criticality"] == "core" else 1, -score(u), u["locator"]))
        selected = selected[:n_pages]
    omitted = [u for u in cands if u["unit_id"] not in seen]
    # 如果不够，用 figure unit 的 caption 补页（仍须有链接；没有就明确不补）
    if len(selected) < n_pages:
        for u in units:
            if len(selected) >= n_pages:
                break
            if u["unit_type"] == "figure" and u.get("audience_links") and u not in selected:
                selected.append(u)

    pages = [make_page(u, aud, i + 1) for i, u in enumerate(selected)]
    secs, budget = allocate(pages, cons["minutes"], cons.get("qna_minutes", 0))
    for p, s in zip(pages, secs):
        p["seconds"] = s
    # 排序：phase 稳定，再按分数与源顺序
    pages.sort(key=lambda p: (phase.get(p["page_type"], 3), -score(next(u for u in selected if u["unit_id"] == p["primary_unit"])), p["source_locators"][0]))
    for i, p in enumerate(pages, 1):
        p["order"] = i; p["slide_id"] = f"s{i:02d}"

    # 核心被挤掉的记录
    critical_omissions = [{"unit_id": u["unit_id"], "text": u["text"],
                           "reason": "page_budget", "locator": u["locator"]}
                          for u in omitted if u["criticality"] == "core"]
    for p in pages:
        p["critical_omission"] = False
    ledger_rows = ledger["rows"]
    omitted_ids = {x["unit_id"] for x in critical_omissions}
    for r in ledger_rows:
        if r["unit_id"] in omitted_ids:
            r["decision"] = "cut"; r["reason_code"] = "time_budget"; r["critical_omission"] = True

    story = {"case_id": case_id, "title": cons.get("title", case_id), "page_count": len(pages),
             "pages": pages, "budget": budget,
             "critical_omissions": critical_omissions,
             "uncertainty": ([{"kind": "critical_omission", "unit_id": x["unit_id"],
                               "reason": "hard_page_budget", "locator": x["locator"]}
                              for x in critical_omissions]),
             "selection": {"candidates_with_links": len(cands), "selected": len(selected),
                           "omitted": len(omitted), "weights": WEIGHTS}}
    contracts = {"case_id": case_id, "page_count": len(pages),
                 "pages": [{k: p[k] for k in ("slide_id", "order", "audience_question", "one_sentence_claim",
                                               "evidence_refs", "seconds", "page_type", "critical_omission")}
                           for p in pages],
                 "budget": budget, "critical_omissions": critical_omissions,
                 "uncertainty": ([{"kind": "critical_omission", "unit_id": x["unit_id"],
                                   "reason": "hard_page_budget", "locator": x["locator"]}
                                  for x in critical_omissions])}
    structure = json.dumps([{k: p[k] for k in ("order", "one_sentence_claim", "audience_question", "evidence_refs", "page_type")}
                            for p in pages], ensure_ascii=False, sort_keys=True)
    story["structure_sha256"] = hashlib.sha256(structure.encode("utf-8")).hexdigest()
    contracts["structure_sha256"] = story["structure_sha256"]
    json.dump(story, open(os.path.join(outdir, "storyboard.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    json.dump(contracts, open(os.path.join(outdir, "page_contracts.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    json.dump(ledger, open(os.path.join(outdir, "cut_ledger_final.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    report = {"case_id": case_id, "page_count": len(pages), "budget": budget,
              "critical_omissions": critical_omissions, "structure_sha256": story["structure_sha256"],
              "selected": [{"slide": p["slide_id"], "unit": p["primary_unit"], "claim": p["one_sentence_claim"],
                            "seconds": p["seconds"]} for p in pages]}
    json.dump(report, open(os.path.join(outdir, "l4_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return report


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case_id"); ap.add_argument("--units", required=True); ap.add_argument("--audience", required=True)
    ap.add_argument("--constraints", required=True); ap.add_argument("--ledger", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(json.dumps(run(a.case_id, a.units, a.audience, a.constraints, a.ledger, a.out), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
