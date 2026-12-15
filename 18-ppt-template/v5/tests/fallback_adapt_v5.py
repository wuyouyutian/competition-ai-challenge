#!/usr/bin/env python3
"""Extra combined case: starting deck adapted into a template missing body layout."""
from __future__ import annotations
import json
import shutil
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import fixtures_v5
import run_case

def main() -> int:
    base = Path("/tmp/v5-fallback-adapt-perm")
    if base.exists():
        shutil.rmtree(base)
    inp = base / "input"; out = base / "output"
    fixtures_v5.make_input("lab_7min", inp, starting_deck=True, fallback=True)
    r = run_case.run(str(inp), str(out))
    ok = (r["status"] == "PASS" and r["input_mode"] == "starting_deck" and
          "no standard title+body layout" in r["layout_fallback"] and
          len(r["free_placeholders"]) == r["page_count"] and
          any(d.get("page") == 3 and d.get("type") == "image" for d in r["dropped_content"]))
    report = {"schema": "pptx-fallback-adapt/v5", "status": r["status"],
              "input_mode": r["input_mode"], "page_count": r["page_count"],
              "layout_fallback": r["layout_fallback"],
              "free_placeholders": len(r["free_placeholders"]),
              "dropped_content": r["dropped_content"],
              "content_audit": r["content_audit"], "evidence_audit": r["evidence_audit"],
              "visible_audit": r["visible_audit"], "font_fidelity": r["font_fidelity"],
              "pass": ok}
    (ROOT / "tests" / "v5_fallback_adapt_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"status": r["status"], "free_placeholders": len(r["free_placeholders"]),
                      "dropped": r["dropped_content"], "pass": ok}, ensure_ascii=False))
    return 0 if ok else 1

if __name__ == "__main__":
    raise SystemExit(main())
