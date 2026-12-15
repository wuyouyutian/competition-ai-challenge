#!/usr/bin/env python3
"""v3 跨进程：两个干净目录独立跑三案例，比较 deck/PDF/逐页 PNG 字节。"""
from __future__ import annotations
import json, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from build_compare import compare_run_dirs

CASES = ("lab_10min", "defense_15min", "review_8min")


def run_case(out: Path) -> None:
    for c in CASES:
        d = out / c
        r = subprocess.run([sys.executable, str(SCRIPTS / "run_l6.py"),
                            str(ROOT / "examples" / c), "--out", str(d), "--dpi", "60"],
                           capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise RuntimeError(r.stderr[-1000:] or r.stdout[-1000:])


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="talk-v3-cross-") as td:
        base = Path(td)
        a, b = base / "clean_a", base / "clean_b"
        run_case(a)
        run_case(b)
        cmp = compare_run_dirs(str(a), str(b))
        report = {"schema": "talk-v3-cross-process/v1", "processes": 2,
                  "clean_dirs": [str(a), str(b)], **cmp}
        (ROOT / "tests" / "cross_process_v3_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"status": report["status"], "files_checked": report["files_checked"],
                          "mismatches": report["mismatches"][:5]}, ensure_ascii=False))
        return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
