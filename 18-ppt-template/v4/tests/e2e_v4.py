#!/usr/bin/env python3
"""Small v4 smoke test for the single-entry runner (not an official score)."""
from __future__ import annotations
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "examples"))
import make_template
import run_case


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="v4-e2e-") as td:
        base = Path(td)
        inp = base / "input"
        inp.mkdir()
        shutil.copy(ROOT / "examples/lab_7min/case.json", inp / "case.json")
        shutil.copy(ROOT / "examples/lab_7min/source.md", inp / "source.md")
        make_template.main(str(inp / "template.pptx"))
        r = run_case.run(str(inp), str(base / "output"))
        ok = (r["status"] == "PASS" and r["page_count"] == 6
              and r["visible_audit"]["placeholder_blue_pixels"] == 0
              and r["font_fidelity"]["violations"] == 0
              and r["content_audit"]["pass"])
        print(json.dumps({"status": r["status"], "pages": r["page_count"],
                          "placeholder_blue": r["visible_audit"]["placeholder_blue_pixels"],
                          "font_violations": r["font_fidelity"]["violations"],
                          "content_pass": r["content_audit"]["pass"],
                          "test": "PASS" if ok else "FAIL"}, ensure_ascii=False))
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
