#!/usr/bin/env python3
"""判据 3 负例：最终 ledger 的 include 集合必须与 storyboard 页面完全一致。

正例：L4 生成的 cut_ledger_final.json 中 decision=include 的 unit 与页面 primary_unit 相等。
负例：人为删掉 storyboard 的一页，但 ledger 仍保留该 unit 的 include，检查必须 FAIL。
"""
from __future__ import annotations
import copy, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from l6_verify import ledger_page_consistency


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def main() -> int:
    d = Path(tempfile.mkdtemp(prefix="ledger-"))
    shutil.copy(ROOT / "examples" / "lab_10min" / "source.md", d / "source.md")
    case = json.load(open(ROOT / "examples" / "lab_10min" / "case.json", encoding="utf-8"))
    case["source"] = "source.md"
    (d / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    run([sys.executable, str(SCRIPTS / "l1_intake.py"), str(d / "case.json"), "--out", str(d)])
    run([sys.executable, str(SCRIPTS / "l2_audience.py"), str(d / "case.json"),
         "--source-index", str(d / "source_index.json"), "--out", str(d)])
    run([sys.executable, str(SCRIPTS / "l3_units.py"), str(d / "case.json"),
         "--source-index", str(d / "source_index.json"), "--audience", str(d / "audience.json"),
         "--constraints", str(d / "constraints.json"), "--out", str(d)])
    run([sys.executable, str(SCRIPTS / "l4_planner.py"), "ledger-test",
         "--units", str(d / "units.json"), "--audience", str(d / "audience.json"),
         "--constraints", str(d / "constraints.json"), "--ledger", str(d / "cut_ledger.json"),
         "--out", str(d)])
    story = json.load(open(d / "storyboard.json", encoding="utf-8"))
    ledger = json.load(open(d / "cut_ledger_final.json", encoding="utf-8"))

    positive = ledger_page_consistency(story["pages"], ledger)

    broken = copy.deepcopy(story)
    removed = broken["pages"].pop()
    broken["page_count"] = len(broken["pages"])
    negative = ledger_page_consistency(broken["pages"], ledger)

    out = {
        "case": "lab_10min",
        "positive": positive,
        "negative": {
            "mutation": f"remove page {removed['slide_id']} (unit {removed['primary_unit']}) from storyboard, keep ledger include",
            "consistency": negative,
            "failed_as_expected": not negative["ok"] and removed["primary_unit"] in negative["include_not_page"],
        },
        "pass": positive["ok"] and not negative["ok"] and removed["primary_unit"] in negative["include_not_page"],
    }
    json.dump(out, open(ROOT / "tests" / "ledger_consistency_report.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
