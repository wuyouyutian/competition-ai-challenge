#!/usr/bin/env python3
"""问答准备验收：至少 2 个真实附录页；每题答案要点回指真实页号。

负例：把一条 Q&A 的 page_refs 指向不存在的 s999，qna_page_consistency 必须 FAIL。
"""
from __future__ import annotations
import copy, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from l6_verify import qna_page_consistency


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def main() -> int:
    d = Path(tempfile.mkdtemp(prefix="qna-"))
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
    run([sys.executable, str(SCRIPTS / "l4_planner.py"), "qna-test",
         "--units", str(d / "units.json"), "--audience", str(d / "audience.json"),
         "--constraints", str(d / "constraints.json"), "--ledger", str(d / "cut_ledger.json"),
         "--out", str(d)])
    story = json.load(open(d / "storyboard.json", encoding="utf-8"))
    appendix = [p for p in story["pages"] if p.get("is_appendix") or p.get("page_role") == "appendix"]
    positive = qna_page_consistency(story)

    broken = copy.deepcopy(story)
    broken["qna"][0]["page_refs"] = ["s999"]
    negative = qna_page_consistency(broken)

    out = {
        "case": "lab_10min",
        "appendix_count": len(appendix),
        "appendix_pages": [{"slide_id": p["slide_id"], "title": p["title"],
                            "unit": p["primary_unit"], "claim": p["one_sentence_claim"]}
                           for p in appendix],
        "qna": story.get("qna", []),
        "positive": positive,
        "negative": {
            "mutation": "qna[0].page_refs=['s999']",
            "result": negative,
            "failed_as_expected": not negative["ok"] and any("missing_pages" in x or "s999" in x for x in negative["issues"]),
        },
        "pass": len(appendix) >= 2 and positive["ok"] and not negative["ok"],
    }
    json.dump(out, open(ROOT / "tests" / "qna_report.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
