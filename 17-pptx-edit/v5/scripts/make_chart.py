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
    ap.add_argument("--language", default="zh")
    a = ap.parse_args()
    case = json.loads(Path(a.case).read_text(encoding="utf-8"))
    vals = {"lab-7min": (560, 310), "defense-12min": (560, 310), "review-5min": (45.8, 22.2)}.get(case["case_id"], (100, 72))
    en = str(a.language).lower().startswith("en")
    fig, ax = plt.subplots(figsize=(6, 3), dpi=150)
    ax.bar(["Control" if en else "对照", "Intervention" if en else "干预"], vals, color=["#6b7280", "#1f4e79"])
    ax.set_ylabel("Response / volume (source units)" if en else "响应 / 体积（源文单位）")
    ax.set_title("Synthetic chart from case values" if en else "根据案例数值生成的示意图")
    fig.tight_layout()
    fig.savefig(a.out, dpi=150)
    print(a.out)
    return 0

if __name__ == "__main__":
    sys.exit(main())
