#!/usr/bin/env python3
"""v3 受众内容审计：claim 重合率 + 同一 unit 的 claim/证据/notes 差异。"""
from __future__ import annotations
import json
import os
from pathlib import Path

AUDIENCES = ("mentor", "reviewer", "peer")


def claim_overlap(claims_by_aud: dict, threshold: float = 0.25) -> dict:
    """对三受众 claim 集合做两两重合；分母为较大集合大小（与 v2 报告口径一致）。"""
    sets = {a: set(claims_by_aud.get(a, [])) for a in AUDIENCES}
    pairs = []
    for i, a in enumerate(AUDIENCES):
        for b in AUDIENCES[i + 1:]:
            inter = len(sets[a] & sets[b])
            denom = max(len(sets[a]), len(sets[b]), 1)
            pairs.append({"pair": [a, b], "intersection": inter,
                          "denominator": denom, "rate": round(inter / denom, 6),
                          "jaccard": round(inter / len(sets[a] | sets[b]), 6) if (sets[a] | sets[b]) else 0.0})
    common = set.intersection(*[sets[a] for a in AUDIENCES]) if sets else set()
    max_rate = max((p["rate"] for p in pairs), default=0.0)
    return {"threshold": threshold, "sets_size": {a: len(sets[a]) for a in AUDIENCES},
            "pairs": pairs, "max_pair_rate": max_rate,
            "common_claims": sorted(common), "common_count": len(common),
            "ok": max_rate <= threshold and len(common) == 0}


def same_unit_audit(storyboards: dict) -> dict:
    by_aud = {a: {p["primary_unit"]: p for p in s.get("pages", [])} for a, s in storyboards.items()}
    common_units = set.intersection(*[set(v) for v in by_aud.values()]) if by_aud else set()
    rows = []
    all_claim_distinct = True
    support_distinct = 0
    question_distinct = 0
    notes_distinct = 0
    for uid in sorted(common_units):
        ps = [by_aud[a][uid] for a in AUDIENCES]
        claims = [p.get("one_sentence_claim", "") for p in ps]
        supports = [tuple(p.get("support_refs") or ()) for p in ps]
        questions = [p.get("audience_question", "") for p in ps]
        notes = [p.get("notes", "") for p in ps]
        cdistinct = len(set(claims)) == 3
        all_claim_distinct = all_claim_distinct and cdistinct
        support_distinct += int(len(set(supports)) == 3)
        question_distinct += int(len(set(questions)) == 3)
        notes_distinct += int(len(set(notes)) == 3)
        rows.append({"unit_id": uid, "claim_distinct": cdistinct,
                     "claims": {a: by_aud[a][uid].get("one_sentence_claim", "") for a in AUDIENCES},
                     "support_refs": {a: list(supports[i]) for i, a in enumerate(AUDIENCES)},
                     "question_distinct": len(set(questions)) == 3,
                     "notes_distinct": len(set(notes)) == 3})
    return {"common_units": len(common_units), "rows": rows,
            "all_claims_distinct": all_claim_distinct,
            "support_distinct_units": support_distinct,
            "question_distinct_units": question_distinct,
            "notes_distinct_units": notes_distinct,
            "ok": bool(common_units) and all_claim_distinct}


def audit_dirs(case_root: str, threshold: float = 0.25) -> dict:
    root = Path(case_root)
    stories = {}
    claims = {}
    for a in AUDIENCES:
        sp = root / a / "storyboard.json"
        if not sp.exists():
            return {"status": "FAIL", "reason": f"missing {sp}"}
        s = json.loads(sp.read_text(encoding="utf-8"))
        stories[a] = s
        claims[a] = [p.get("one_sentence_claim", "") for p in s.get("pages", [])]
    co = claim_overlap(claims, threshold)
    su = same_unit_audit(stories)
    return {"status": "PASS" if (co["ok"] and su["ok"]) else "FAIL",
            "claim_overlap": co, "same_unit": su}


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("usage: audience_audit.py CASE_ROOT [THRESHOLD]")
        raise SystemExit(2)
    threshold = float(sys.argv[2]) if len(sys.argv) > 2 else 0.25
    print(json.dumps(audit_dirs(sys.argv[1], threshold), ensure_ascii=False, indent=1))
