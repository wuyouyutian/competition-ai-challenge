#!/usr/bin/env python3
"""多面板回归：两面板 y 轴范围不同（0-100 / 0-1），逐面板比真值。"""
from __future__ import annotations
import os, sys, tempfile
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from figure_reader import detect_panels, load_gray, read_figure_panels  # noqa: E402

TRUTH = {"P1": [10, 25, 40, 60, 75, 90], "P2": [0.1, 0.2, 0.35, 0.5, 0.75, 0.95]}


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="panels-")
    png = os.path.join(tmp, "multi.png")
    x = np.arange(6)
    fig, ax = plt.subplots(1, 2, figsize=(8, 3.4), dpi=150)
    ax[0].plot(x, TRUTH["P1"], color="#2F6DB3", lw=2)
    ax[0].set_ylim(0, 100); ax[0].set_xticks(x); ax[0].set_yticks([0, 25, 50, 75, 100])
    ax[1].plot(x, TRUTH["P2"], color="#2F6DB3", lw=2)
    ax[1].set_ylim(0, 1); ax[1].set_xticks(x); ax[1].set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    fig.tight_layout(); fig.savefig(png, dpi=150); plt.close(fig)

    g, w, h = load_gray(png)
    panels = detect_panels(g, w, h)
    ticks = {"panels": {
        "P1": {"x": list(range(6)), "y_left": [0, 25, 50, 75, 100], "kind": "line"},
        "P2": {"x": list(range(6)), "y_left": [0, 0.25, 0.5, 0.75, 1.0], "kind": "line"}}}
    res = read_figure_panels(png, ticks)

    rows, fails = [], 0
    for pid in ("P1", "P2"):
        pts = [s for s in res["series"] if s.get("panel_id") == pid]
        if not pts:
            rows.append((pid, "未解析", "-", "-", "✗")); fails += 1; continue
        xy = pts[0]["points"]
        got = []
        for tx in range(6):
            near = min(xy, key=lambda p: abs(p[0] - tx))
            got.append(near[1])
        span = 100 if pid == "P1" else 1
        errs = [abs(a - b) / span for a, b in zip(got, TRUTH[pid])]
        mx = max(errs) * 100
        ok = mx <= 2.0
        fails += 0 if ok else 1
        rows.append((pid, f"{len(pts[0]['points'])} 点", f"{mx:.2f}%", "✓" if ok else "✗", ""))

    left, right = [p for p in panels if p["id"] == "P1"][0], [p for p in panels if p["id"] == "P2"][0]
    order_ok = left["left"] < right["left"]
    fails += 0 if order_ok else 1
    lines = ["# 多面板回归", "", f"- 检出面板：{len(panels)}，编号按阅读顺序：{[p['id'] for p in panels]}",
             f"- 左右顺序正确：{'是' if order_ok else '否'}", "",
             "| 面板 | 解析 | 最大相对误差（按轴跨度归一） | 判定 |", "|---|---|---|---|"]
    lines += [f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} |" for r in rows]
    lines += ["", f"结论：**{'PASS' if fails == 0 else 'FAIL'}**（{fails} 项失败）", ""]
    open(os.path.join(HERE, "panels.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
