#!/usr/bin/env python3
"""Render a chart only from explicit source-bound data; never fabricate values.

Inputs:
  --data JSON  {"labels": [...], "values": [...], "title": "...", "ylabel": "..."}
  --case CASE  optional; only uses CASE["chart_data"] if present (no defaults,
               no case-id lookup and no fallback values).
  --out PNG
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--language", default="zh")
    a = ap.parse_args()
    data = None
    if a.data:
        data = json.loads(Path(a.data).read_text(encoding="utf-8"))
    elif a.case:
        case = json.loads(Path(a.case).read_text(encoding="utf-8"))
        data = case.get("chart_data")
    if not isinstance(data, dict):
        raise SystemExit("chart_data_required: no source-bound chart data; refusing to synthesize")
    labels = [str(x) for x in data.get("labels", [])]
    values = [float(x) for x in data.get("values", [])]
    if not labels or len(labels) != len(values):
        raise SystemExit("chart_data_invalid: labels/values must be non-empty and equal length")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["Noto Sans CJK JP", "Noto Sans CJK SC", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    fig, ax = plt.subplots(figsize=(6, 3), dpi=150)
    ax.bar(labels, values, color="#1f4e79")
    ax.set_title(str(data.get("title", "")))
    ax.set_ylabel(str(data.get("ylabel", "")))
    fig.tight_layout()
    fig.savefig(a.out, dpi=150)
    plt.close(fig)
    print(a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
