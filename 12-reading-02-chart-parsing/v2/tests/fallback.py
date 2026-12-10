#!/usr/bin/env python3
"""图片型 PDF 回退回归：整页只有一张位图，应走 bitmap-fallback 且写明原因。"""
from __future__ import annotations
import json, os, sys, tempfile
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from read_chart import read_chart  # noqa: E402


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="fallback-")
    png = os.path.join(tmp, "plot.png")
    fig, ax = plt.subplots(figsize=(4, 3), dpi=120)
    ax.plot([0, 1, 2, 3], [1, 3, 2, 5], color="#2F6DB3")
    ax.set_xticks([0, 1, 2, 3]); ax.set_yticks([0, 2, 4])
    fig.tight_layout(); fig.savefig(png, dpi=120); plt.close(fig)
    img = np.asarray(Image.open(png).convert("RGB"))
    pdf = os.path.join(tmp, "image_only.pdf")
    fig, ax = plt.subplots(figsize=(4, 3), dpi=120)
    ax.imshow(img); ax.axis("off")
    fig.subplots_adjust(0, 0, 1, 1); fig.savefig(pdf, dpi=120); plt.close(fig)

    ticks = {"x": [0, 1, 2, 3], "y_left": [0, 2, 4], "kind": "line"}
    res = read_chart(pdf, ticks)
    ok_renderer = res.get("renderer") == "bitmap-fallback"
    ok_status = res.get("status") in ("ok", "partial")
    ok_reason = bool(res.get("fallback_reason"))
    fails = sum(not x for x in (ok_renderer, ok_status, ok_reason))
    lines = ["# 图片型 PDF 回退回归", "",
             f"- renderer：`{res.get('renderer')}`（期望 bitmap-fallback）",
             f"- status：`{res.get('status')}`",
             f"- fallback_reason：{res.get('fallback_reason', '')[:120]}",
             f"- 检出点数：{sum(s.get('n', 0) for s in res.get('series', []))}",
             "", f"结论：**{'PASS' if fails == 0 else 'FAIL'}**", ""]
    open(os.path.join(HERE, "fallback.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
