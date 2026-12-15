#!/usr/bin/env python3
"""Cross-process build comparison for v3: deck, canonical PDF, rendered PNG."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compare_run_dirs(a: str, b: str) -> dict:
    a_root, b_root = Path(a), Path(b)
    cases = sorted([p for p in a_root.iterdir() if p.is_dir()]) if a_root.exists() else []
    rows, mismatches = [], []
    for c in cases:
        ac, bc = a_root / c.name, b_root / c.name
        if not bc.exists():
            mismatches.append(f"{c.name}:missing_second")
            continue
        for rel in ("deck.pptx", "deck.pdf"):
            pa, pb = ac / rel, bc / rel
            same = pa.exists() and pb.exists() and sha(pa) == sha(pb)
            rows.append({"case": c.name, "file": rel, "same": same,
                         "sha_a": sha(pa) if pa.exists() else "",
                         "sha_b": sha(pb) if pb.exists() else ""})
            if not same:
                mismatches.append(f"{c.name}/{rel}")
        pa_png = sorted((ac / "render" / "png").glob("page-*.png"))
        pb_png = sorted((bc / "render" / "png").glob("page-*.png"))
        same_png = len(pa_png) == len(pb_png) and all(sha(x) == sha(y) for x, y in zip(pa_png, pb_png))
        rows.append({"case": c.name, "file": "render/png/page-*.png",
                     "count": len(pa_png), "same": same_png})
        if not same_png:
            mismatches.append(f"{c.name}/png")
    return {"files_checked": len(rows), "rows": rows, "mismatches": mismatches,
            "status": "PASS" if not mismatches else "FAIL"}
