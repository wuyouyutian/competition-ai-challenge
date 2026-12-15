#!/usr/bin/env python3
"""notes 去重验收：逐页字符集 Jaccard <=0.35；复制标题/正文必须 FAIL。"""
from __future__ import annotations
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from l6_verify import deck_slides, notes_overlap


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def build_one(case_name: str, tpl: Path):
    d = Path(tempfile.mkdtemp(prefix=f"notes-{case_name}-"))
    shutil.copy(ROOT / "examples" / case_name / "source.md", d / "source.md")
    case = json.load(open(ROOT / "examples" / case_name / "case.json", encoding="utf-8"))
    case["source"] = "source.md"
    (d / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    run([sys.executable, str(SCRIPTS / "l1_intake.py"), str(d / "case.json"), "--out", str(d)])
    run([sys.executable, str(SCRIPTS / "l2_audience.py"), str(d / "case.json"),
         "--source-index", str(d / "source_index.json"), "--out", str(d)])
    run([sys.executable, str(SCRIPTS / "l3_units.py"), str(d / "case.json"),
         "--source-index", str(d / "source_index.json"), "--audience", str(d / "audience.json"),
         "--constraints", str(d / "constraints.json"), "--out", str(d)])
    run([sys.executable, str(SCRIPTS / "l4_planner.py"), case_name,
         "--units", str(d / "units.json"), "--audience", str(d / "audience.json"),
         "--constraints", str(d / "constraints.json"), "--ledger", str(d / "cut_ledger.json"),
         "--out", str(d)])
    run([sys.executable, str(SCRIPTS / "build_deck.py"), "--storyboard", str(d / "storyboard.json"),
         "--template", str(tpl), "--out", str(d / "deck.pptx"), "--meta", str(d / "deck_meta.json")])
    slides = deck_slides(str(d / "deck.pptx"))
    return notes_overlap(slides, len(slides), 0.35), slides


def main() -> int:
    tpl = Path(tempfile.mkdtemp(prefix="notes-tpl-")) / "template.pptx"
    run([sys.executable, str(SCRIPTS / "make_template.py"), str(tpl)])
    rows = {}
    for c in ("lab_10min", "defense_15min", "review_8min"):
        rep, slides = build_one(c, tpl)
        rows[c] = {k: rep[k] for k in ("threshold", "min", "max", "mean", "ok")}
        # 负例：把第一张 notes 设成页面标题，应被 title_copy 捕获并 FAIL。
        bad = json.loads(json.dumps(slides))
        bad[0]["notes"] = bad[0]["title"]
        neg = notes_overlap(bad, len(bad), 0.35)
        rows[c]["negative_title_copy"] = {
            "ok": neg["ok"], "title_copy": neg["rows"][0]["title_copy"],
            "failed_as_expected": not neg["ok"] and neg["rows"][0]["title_copy"],
        }
    out = {
        "metric": "character-set Jaccard of all page slide text vs notes text; plus exact title/body copy flags",
        "threshold": 0.35,
        "cases": rows,
        "pass": all(r["ok"] and r["negative_title_copy"]["failed_as_expected"] for r in rows.values()),
    }
    json.dump(out, open(ROOT / "tests" / "notes_report.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
