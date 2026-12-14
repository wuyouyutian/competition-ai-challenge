#!/usr/bin/env python3
"""3 cases x 3 audiences: audience profiles and source-bound selection.

Acceptance checked here:
- every page keeps two source points and moves the third to notes;
- dropped text has a line locator and a reason;
- each page's claim differs across mentor/reviewer/peer;
- both source points selected for the page are source-bound.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
import plan_deck  # noqa: E402

CASES = [("lab-7min", ROOT / "examples" / "lab_7min" / "case.json"),
         ("defense-12min", ROOT / "examples" / "defense_12min" / "case.json"),
         ("review-5min", ROOT / "examples" / "review_5min" / "case.json")]
PROFILES = ["mentor", "reviewer", "peer"]
PASS, FAIL = 0, 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def main() -> int:
    summary = {"cases": [], "matrix": [], "before_after": None}
    for case_id, case_path in CASES:
        plans = {p: plan_deck.plan(str(case_path), p) for p in PROFILES}
        print(f"\n=== {case_id}")
        rows = []
        for i in range(plans["mentor"]["page_count"]):
            page = plans["mentor"]["pages"][i]
            role = page["role"]
            claims = [plans[p]["pages"][i]["one_sentence_claim"] for p in PROFILES]
            check(f"{case_id} p{i+1} role={role} 页面主张三方不同",
                  len(set(claims)) == 3, str(claims))
            for p in PROFILES:
                pg = plans[p]["pages"][i]
                check(f"{case_id} p{i+1} {p} 三点", len(pg["points"]) == 3,
                      str(len(pg["points"])))
                check(f"{case_id} p{i+1} {p} 选二", len(pg["selected_points"]) == 2,
                      str(len(pg["selected_points"])))
                check(f"{case_id} p{i+1} {p} 删一", len(pg["dropped_points"]) == 1,
                      str(len(pg["dropped_points"])))
                dropped = pg["dropped_points"][0]
                check(f"{case_id} p{i+1} {p} 删除内容有行号",
                      dropped["source_locator"].startswith("line:"),
                      dropped["source_locator"])
                check(f"{case_id} p{i+1} {p} 删除内容进备注",
                      dropped["text"] in pg["notes"] and dropped["source_locator"] in pg["notes"])
                check(f"{case_id} p{i+1} {p} 删除有原因",
                      bool(dropped.get("reason")) and dropped["reason"] in pg["notes"])
                check(f"{case_id} p{i+1} {p} 保留项有来源",
                      all(x["source_locator"].startswith("line:") for x in pg["selected_points"]))
            rows.append({"page": i + 1, "role": role,
                         "claims": dict(zip(PROFILES, claims))})
        summary["cases"].append({"case_id": case_id, "audience": plans["mentor"]["audience"],
                                 "page_count": plans["mentor"]["page_count"],
                                 "rules": plans["mentor"]["profile_rules"],
                                 "pages": rows})
        # Capture one concrete before/after page for the report: a result page
        # with three distinct selected point sets.
        if case_id == "lab-7min":
            summary["before_after"] = {
                "page": 3,
                "before_v2": "v2: 一句 claim，无 selected/dropped 字段，正文=claim+证据",
                "audiences": {
                    p: {
                        "claim": plans[p]["pages"][2]["one_sentence_claim"],
                        "selected": [{"text": x["text"], "kind": x["kind"],
                                      "source_locator": x["source_locator"]}
                                     for x in plans[p]["pages"][2]["selected_points"]],
                        "dropped": [{"text": x["text"], "kind": x["kind"],
                                     "source_locator": x["source_locator"],
                                     "reason": x.get("reason", "")}
                                    for x in plans[p]["pages"][2]["dropped_points"]],
                        "notes": plans[p]["pages"][2]["notes"],
                    } for p in PROFILES
                },
            }
    summary["summary"] = {"pass": PASS, "fail": FAIL}
    (HERE / "audience_matrix_report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
