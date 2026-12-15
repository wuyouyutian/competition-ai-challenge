#!/usr/bin/env python3
"""v3 判据 2：固定同一案例/同一 constraints，只换 audience，测 claim 重合与同一 unit 差异。"""
from __future__ import annotations
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from audience_audit import claim_overlap, same_unit_audit

CASES = ("lab_10min", "defense_15min", "review_8min")
ROLES = ("mentor", "reviewer", "peer")
PROFILE = {
    "mentor": ("课题组组会导师（同一实验室）", "熟悉本领域与常用模型，不需要从基础讲起", "高；术语共享，无需解释"),
    "reviewer": ("基金评审组（临床肿瘤、统计学）", "不熟悉本团队前期数据，需要背景", "低；首次出现术语需解释"),
    "peer": ("同行研究者（肿瘤免疫会议）", "熟悉本领域常用方法", "高；同行共享术语，无需解释"),
}


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def run_case(case_name: str, kind: str, base: Path) -> dict:
    d = base / f"{case_name}-{kind}"
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "examples" / case_name / "source.md", d / "source.md")
    case = json.load(open(ROOT / "examples" / case_name / "case.json", encoding="utf-8"))
    case["source"] = "source.md"
    role, prior, term = PROFILE[kind]
    case["audience"]["role"] = {"value": role, "source_ref": "case:audience.role"}
    case["audience"]["prior_knowledge"] = {"value": prior, "source_ref": "case:audience.prior_knowledge"}
    case["audience"]["terminology_tolerance"] = {"value": term, "source_ref": "case:audience.terminology"}
    (d / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    for cmd in ([sys.executable, str(SCRIPTS / "l1_intake.py"), str(d / "case.json"), "--out", str(d)],
                [sys.executable, str(SCRIPTS / "l2_audience.py"), str(d / "case.json"),
                 "--source-index", str(d / "source_index.json"), "--out", str(d)],
                [sys.executable, str(SCRIPTS / "l3_units.py"), str(d / "case.json"),
                 "--source-index", str(d / "source_index.json"), "--audience", str(d / "audience.json"),
                 "--constraints", str(d / "constraints.json"), "--out", str(d)],
                [sys.executable, str(SCRIPTS / "l4_planner.py"), case_name,
                 "--units", str(d / "units.json"), "--audience", str(d / "audience.json"),
                 "--constraints", str(d / "constraints.json"), "--ledger", str(d / "cut_ledger.json"),
                 "--out", str(d)]):
        run(cmd)
    return json.load(open(d / "storyboard.json", encoding="utf-8"))


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="talk-v3-claim-") as td:
        base = Path(td)
        rows, failures = [], []
        for c in CASES:
            stories = {a: run_case(c, a, base) for a in ROLES}
            claims = {a: [p["one_sentence_claim"] for p in stories[a]["pages"]] for a in ROLES}
            co = claim_overlap(claims, 0.25)
            su = same_unit_audit(stories)
            example = su["rows"][0] if su["rows"] else None
            pages = {a: stories[a]["page_count"] for a in ROLES}
            if any(n > stories[a]["budget"]["slide_limit"] for a, n in pages.items()):
                failures.append(f"page_limit:{c}")
            if not co["ok"] or co["max_pair_rate"] > 0.25:
                failures.append(f"overlap:{c}:{co['max_pair_rate']}")
            if not su["ok"]:
                failures.append(f"claims_not_distinct:{c}")
            rows.append({"case": c, "pages": pages,
                         "slide_limit": stories["mentor"]["budget"]["slide_limit"],
                         "claim_overlap": co, "same_unit": {k: su[k] for k in (
                             "common_units", "all_claims_distinct", "support_distinct_units",
                             "question_distinct_units", "notes_distinct_units")},
                         "same_unit_example": example})
        report = {"schema": "talk-v3-audience-claim/v1", "threshold": 0.25,
                  "baseline_v2_pair_rates": {"lab-review": "6/12", "lab-defense": "8/15", "defense-review": "9/15"},
                  "rows": rows, "failures": failures,
                  "status": "PASS" if not failures else "FAIL"}
        (ROOT / "tests" / "audience_claim_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"status": report["status"], "failures": failures,
                          "rows": [{"case": r["case"], "pages": r["pages"],
                                    "max_pair_rate": r["claim_overlap"]["max_pair_rate"],
                                    "common": r["claim_overlap"]["common_count"],
                                    "support_distinct": r["same_unit"]["support_distinct_units"],
                                    "common_units": r["same_unit"]["common_units"]} for r in rows]},
                         ensure_ascii=False))
        return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
