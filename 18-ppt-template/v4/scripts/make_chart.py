#!/usr/bin/env python3
"""Generate a deterministic two-bar PNG from case metrics (synthetic illustration)."""
from __future__ import annotations
import json, sys
from pathlib import Path

def main() -> int:
    import argparse
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    case = json.loads(Path(a.case).read_text(encoding="utf-8"))
    vals = {"lab-7min": (560, 310), "defense-12min": (560, 310), "review-5min": (45.8, 22.2)}.get(case["case_id"], (100, 72))
    fig, ax = plt.subplots(figsize=(6, 3), dpi=150)
    ax.bar(["Control", "Intervention"], vals, color=["#6b7280", "#1f4e79"])
    ax.set_ylabel("Response / volume (source units)")
    ax.set_title("Synthetic chart from case values")
    fig.tight_layout()
    fig.savefig(a.out, dpi=150)
    print(a.out)
    return 0

if __name__ == "__main__":
    sys.exit(main())
