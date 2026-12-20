#!/usr/bin/env python3
"""Compatibility entrypoint for the A-gate template/export test."""
from __future__ import annotations
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from template_e2e import main  # noqa: E402

if __name__ == "__main__":
    rc = main()
    # Keep the historical report filename in sync with the A-gate report.
    src = HERE / "template_e2e.md"
    if src.exists():
        (HERE / "e2e.md").write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    raise SystemExit(rc)
