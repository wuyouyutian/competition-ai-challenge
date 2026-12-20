#!/usr/bin/env python3
"""Cross-process full-pipeline determinism: two clean dirs, independent run_case processes."""
from __future__ import annotations
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run_one(out: Path) -> None:
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_case.py"),
                        "--input", str(ROOT / "examples"), "--output", str(out),
                        "--audiences", "mentor,reviewer,peer", "--dpi", "100"], capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        raise RuntimeError("run_case failed: " + (r.stderr or r.stdout)[-1000:])


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="pptx-v4-cross-") as td:
        base = Path(td)
        a, b = base / "clean_a", base / "clean_b"
        run_one(a)
        run_one(b)
        rows, mismatches = [], []
        for case_dir in sorted([p for p in a.iterdir() if p.is_dir()]):
            for aud in ("mentor", "reviewer", "peer"):
                ad, bd = case_dir / aud, b / case_dir.name / aud
                for rel in ("deck.pptx", "render/deck.pdf"):
                    pa, pb = ad / rel, bd / rel
                    same = pa.exists() and pb.exists() and sha(pa) == sha(pb)
                    rows.append({"case": case_dir.name, "audience": aud, "file": rel,
                                 "sha256": sha(pa) if pa.exists() else "",
                                 "same": same})
                    if not same:
                        mismatches.append(f"{case_dir.name}/{aud}/{rel}")
                pngs_a = sorted((ad / "render" / "png").glob("page-*.png"))
                pngs_b = sorted((bd / "render" / "png").glob("page-*.png"))
                same_png = len(pngs_a) == len(pngs_b) and all(
                    sha(x) == sha(y) for x, y in zip(pngs_a, pngs_b))
                rows.append({"case": case_dir.name, "audience": aud,
                             "file": "render/png/page-*.png", "count": len(pngs_a),
                             "same": same_png})
                if not same_png:
                    mismatches.append(f"{case_dir.name}/{aud}/png")
        report = {"schema": "pptx-v4-cross-process/v1",
                  "processes": 2, "clean_dirs": [str(a), str(b)],
                  "files_checked": len(rows), "rows": rows,
                  "mismatches": mismatches,
                  "status": "PASS" if not mismatches else "FAIL"}
        (HERE / "cross_process_v4_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"status": report["status"], "files_checked": len(rows),
                          "mismatches": mismatches[:5]}, ensure_ascii=False))
        return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
