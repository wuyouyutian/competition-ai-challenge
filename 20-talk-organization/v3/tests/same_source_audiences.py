#!/usr/bin/env python3
"""v3 同一源材料、同一约束，只换三受众，测 claim 重合与同 unit 差异。"""
from __future__ import annotations
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from audience_audit import claim_overlap, same_unit_audit

ROLES = ("mentor", "reviewer", "peer")
PROFILE = {
    "mentor": ("课题组组会导师（同一实验室）", "熟悉本领域与常用模型，不需要从基础讲起", "高；术语共享，无需解释"),
    "reviewer": ("基金评审组（临床肿瘤、统计学）", "不熟悉本团队前期数据，需要背景", "低；首次出现术语需解释"),
    "peer": ("同行研究者（肿瘤免疫会议）", "熟悉本领域常用方法", "高；同行共享术语，无需解释"),
}


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def main() -> int:
    base = tempfile.mkdtemp(prefix="same-v3-")
    src = ROOT / "examples" / "defense_15min" / "source.md"
    rows, stories = [], {}
    for role in ROLES:
        d = Path(base) / role; d.mkdir()
        shutil.copy(src, d / "source.md")
        case = json.load(open(ROOT / "examples" / "defense_15min" / "case.json", encoding="utf-8"))
        case["source"] = "source.md"
        r, p, t = PROFILE[role]
        case["audience"]["role"] = {"value": r, "source_ref": "case:audience.role"}
        case["audience"]["prior_knowledge"] = {"value": p, "source_ref": "case:audience.prior_knowledge"}
        case["audience"]["terminology_tolerance"] = {"value": t, "source_ref": "case:audience.terminology"}
        (d / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        for cmd in ([sys.executable, str(SCRIPTS / "l1_intake.py"), str(d / "case.json"), "--out", str(d)],
                    [sys.executable, str(SCRIPTS / "l2_audience.py"), str(d / "case.json"),
                     "--source-index", str(d / "source_index.json"), "--out", str(d)],
                    [sys.executable, str(SCRIPTS / "l3_units.py"), str(d / "case.json"),
                     "--source-index", str(d / "source_index.json"), "--audience", str(d / "audience.json"),
                     "--constraints", str(d / "constraints.json"), "--out", str(d)],
                    [sys.executable, str(SCRIPTS / "l4_planner.py"), "defense_15min",
                     "--units", str(d / "units.json"), "--audience", str(d / "audience.json"),
                     "--constraints", str(d / "constraints.json"), "--ledger", str(d / "cut_ledger.json"),
                     "--out", str(d)]):
            run(cmd)
        s = json.load(open(d / "storyboard.json", encoding="utf-8"))
        stories[role] = s
        rows.append({"audience": role, "source": "defense_15min/source.md",
                     "pages": s["main_page_count"], "total_pages": s["page_count"],
                     "appendix_pages": s["appendix_page_count"],
                     "slide_limit": s["budget"]["slide_limit"],
                     "page_types": [p["page_type"] for p in s["pages"]],
                     "claims": [p["one_sentence_claim"] for p in s["pages"]]})
    co = claim_overlap({r["audience"]: r["claims"] for r in rows}, 0.25)
    su = same_unit_audit(stories)
    out = {"source": "examples/defense_15min/source.md（同一份、同一 slide_limit）",
           "rows": rows, "claim_overlap": co,
           "same_unit": {k: su[k] for k in ("common_units", "all_claims_distinct",
                                            "support_distinct_units", "question_distinct_units",
                                            "notes_distinct_units")},
           "assertions": {"max_pair_rate_le_0.25": co["max_pair_rate"] <= 0.25,
                          "common_claims_zero": co["common_count"] == 0,
                          "all_claims_distinct": su["all_claims_distinct"]},
           "pass": co["ok"] and su["ok"]}
    (ROOT / "tests" / "same_source_report.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"pass": out["pass"], "overlap": co["pairs"],
                      "common": co["common_count"], "same_unit": out["same_unit"]},
                     ensure_ascii=False))
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
