#!/usr/bin/env python3
"""Produce a page-level v2 -> v3 diff that shows selection, not truncation.

The v2 planner is run in a subprocess from the frozen v2 tree; v3 is imported
normally. The diff keeps full source sentences and shows where each removed
point goes (notes + line locator).
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CASE = ROOT / "examples" / "lab_7min" / "case.json"
PAGE = 3
V2 = ROOT.parent / "v2"

spec = importlib.util.spec_from_file_location("v3plan", ROOT / "scripts" / "plan_deck.py")
v3plan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v3plan)


def v2_page() -> dict:
    code = (
        "import json,sys; sys.path.insert(0,'scripts');"
        "import plan_deck; s=plan_deck.plan('examples/lab_7min/case.json');"
        "print(json.dumps(s['pages'][2],ensure_ascii=False))"
    )
    out = subprocess.check_output([sys.executable, "-c", code], cwd=str(V2), text=True)
    return json.loads(out)


def main() -> int:
    before = v2_page()
    source = (ROOT / "examples" / "lab_7min" / "source.md").read_text(encoding="utf-8")
    after = {}
    for profile in ("mentor", "reviewer", "peer"):
        page = v3plan.plan(str(CASE), profile)["pages"][PAGE - 1]
        after[profile] = {
            "claim": page["one_sentence_claim"],
            "retained": [{"text": p["text"], "kind": p["kind"],
                          "source_locator": p["source_locator"]} for p in page["selected_points"]],
            "removed": [{"text": p["text"], "kind": p["kind"],
                         "source_locator": p["source_locator"],
                         "reason": p["reason"]} for p in page["dropped_points"]],
            "notes": page["notes"],
            "body": page["body"],
        }
    checks = {}
    for profile, row in after.items():
        checks[profile] = {
            "retained_are_full_source_sentences": all(x["text"] in source for x in row["retained"]),
            "removed_is_full_source_sentence": all(x["text"] in source for x in row["removed"]),
            "removed_has_locator": all(x["source_locator"].startswith("line:") for x in row["removed"]),
            "removed_in_notes": all(x["text"] in row["notes"] for x in row["removed"]),
            "two_retained": len(row["retained"]) == 2,
            "one_removed": len(row["removed"]) == 1,
        }
    report = {
        "case": "lab-7min", "page": PAGE,
        "before_v2": {"claim": before["one_sentence_claim"], "body": before["body"],
                      "notes": before["notes"], "source_locator": before["source_locator"]},
        "after_v3": after,
        "checks": checks,
        "status": "PASS" if all(all(v.values()) for v in checks.values()) else "FAIL",
    }
    (HERE / "audience_diff_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"status": report["status"],
                      "checks": {k: all(v.values()) for k, v in checks.items()}},
                     ensure_ascii=False))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
