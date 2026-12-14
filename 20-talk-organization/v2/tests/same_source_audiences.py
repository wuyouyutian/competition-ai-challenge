#!/usr/bin/env python3
"""同一源材料，换三套听众/时长/页数，比较 L4 页序。"""
from __future__ import annotations
import json, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
CASES = ("lab_10min", "defense_15min", "review_8min")


def main() -> int:
    base = tempfile.mkdtemp(prefix="same-")
    src = os.path.join(ROOT, "examples", "defense_15min", "source.md")
    rows = []
    for c in CASES:
        d = os.path.join(base, c); os.makedirs(d)
        shutil.copy(src, os.path.join(d, "source.md"))
        case = json.load(open(os.path.join(ROOT, "examples", c, "case.json"), encoding="utf-8"))
        case["source"] = "source.md"; case["title"] = "同一源材料 · " + c
        json.dump(case, open(os.path.join(d, "case.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        subprocess.run([sys.executable, os.path.join(SCRIPTS, "l1_intake.py"), os.path.join(d, "case.json"), "--out", d], check=True, capture_output=True)
        subprocess.run([sys.executable, os.path.join(SCRIPTS, "l2_audience.py"), os.path.join(d, "case.json"),
                        "--source-index", os.path.join(d, "source_index.json"), "--out", d], check=True, capture_output=True)
        subprocess.run([sys.executable, os.path.join(SCRIPTS, "l3_units.py"), os.path.join(d, "case.json"),
                        "--source-index", os.path.join(d, "source_index.json"), "--audience", os.path.join(d, "audience.json"),
                        "--constraints", os.path.join(d, "constraints.json"), "--out", d], check=True, capture_output=True)
        subprocess.run([sys.executable, os.path.join(SCRIPTS, "l4_planner.py"), c,
                        "--units", os.path.join(d, "units.json"), "--audience", os.path.join(d, "audience.json"),
                        "--constraints", os.path.join(d, "constraints.json"), "--ledger", os.path.join(d, "cut_ledger.json"),
                        "--out", d], check=True, capture_output=True)
        s = json.load(open(os.path.join(d, "storyboard.json"), encoding="utf-8"))
        rows.append({"audience": c, "source": "defense_15min/source.md",
                     "minutes": s["budget"]["available_seconds"] // 60,
                     "pages": s.get("main_page_count", s["page_count"]),
                     "appendix_pages": s.get("appendix_page_count", 0),
                     "total_pages": s["page_count"],
                     "page_types": [p["page_type"] for p in s["pages"] if not p.get("is_appendix")],
                     "claims": [p["one_sentence_claim"] for p in s["pages"] if not p.get("is_appendix")]})
    page_type_sets = {tuple(r["page_types"]) for r in rows}
    out = {"source": "examples/defense_15min/source.md（同一份）", "rows": rows,
           "distinct_page_type_orders": len(page_type_sets),
           "assertions": {"at_least_two_distinct_page_type_orders": len(page_type_sets) >= 2,
                          "all_three_page_counts_distinct": len({r["pages"] for r in rows}) == 3}}
    out["pass"] = all(out["assertions"].values())
    json.dump(out, open(os.path.join(ROOT, "tests", "same_source_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    for r in rows:
        print(r["audience"], r["minutes"], "min", r["pages"], "pages", " -> ".join(r["page_types"]))
        for i, x in enumerate(r["claims"], 1): print(" ", i, x[:55])
    print("assertions:", out["assertions"])
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
