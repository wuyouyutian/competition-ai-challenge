#!/usr/bin/env python3
"""生成四张自造图与真值：线性折线、对数 Y、双 Y、带误差线柱图。

真值与刻度值写在 truth.json；刻度像素位置由解析器自己检测，不从真值读取。
只用 matplotlib 生成图像，解析端不依赖 numpy。
"""
from __future__ import annotations

import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIG = os.environ.get("FIG_DIR") or os.path.join(HERE, "figures")
DPI = 150


def base(figsize=(6.4, 4.8)):
    fig, ax = plt.subplots(figsize=figsize, dpi=DPI)
    ax.grid(False)
    for side in ("top", "right"):
        ax.spines[side].set_visible(True)
    return fig, ax


def save(fig, name):
    """同时存 PNG（位图链路）与 PDF（矢量链路）。"""
    os.makedirs(FIG, exist_ok=True)
    path = os.path.join(FIG, name)
    fig.savefig(path, dpi=DPI)
    fig.savefig(path.replace(".png", ".pdf"))
    plt.close(fig)
    return path


def main():
    truth = {"dpi": DPI, "figures": []}

    # 1 线性折线
    fig, ax = base()
    xs = list(range(0, 11))
    ys = [2 * x + 3 for x in xs]
    ax.plot(xs, ys, color="C0", marker="o", ms=3, lw=1.4)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 25)
    ax.set_xticks(list(range(0, 11, 2)))
    ax.set_yticks(list(range(0, 26, 5)))
    save(fig, "linear.png")
    truth["figures"].append({
        "id": "linear", "png": "linear.png", "pdf": "linear.pdf", "kind": "line", "axes": 2,
        "x": {"ticks": list(range(0, 11, 2))},
        "y": [{"side": "left", "ticks": list(range(0, 26, 5)), "scale": "linear"}],
        "points": [[x, y] for x, y in zip(xs, ys)],
    })

    # 2 对数 Y
    fig, ax = base()
    ys = [10 ** (0.3 * x) for x in xs]
    ax.plot(xs, ys, color="C0", marker="o", ms=3, lw=1.4)
    ax.set_yscale("log")
    ax.set_xlim(0, 10)
    ax.set_ylim(1, 1000)
    ax.set_xticks(list(range(0, 11, 2)))
    ax.set_yticks([1, 10, 100, 1000])
    save(fig, "logy.png")
    truth["figures"].append({
        "id": "logy", "png": "logy.png", "pdf": "logy.pdf", "kind": "line", "axes": 2,
        "x": {"ticks": list(range(0, 11, 2))},
        "y": [{"side": "left", "ticks": [1, 10, 100, 1000], "scale": "log"}],
        "points": [[x, y] for x, y in zip(xs, ys)],
    })

    # 3 双 Y
    fig, ax = base()
    ax2 = ax.twinx()
    y1 = [x ** 2 for x in xs]
    y2 = [100 - 5 * x for x in xs]
    ax.plot(xs, y1, color="C0", marker="o", ms=3, lw=1.4)
    ax2.plot(xs, y2, color="C1", marker="s", ms=3, lw=1.4)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 100)
    ax2.set_ylim(50, 100)
    ax.set_xticks(list(range(0, 11, 2)))
    ax.set_yticks(list(range(0, 101, 25)))
    ax2.set_yticks([50, 60, 70, 80, 90, 100])
    save(fig, "dual.png")
    truth["figures"].append({
        "id": "dual", "png": "dual.png", "pdf": "dual.pdf", "kind": "line", "axes": 3,
        "x": {"ticks": list(range(0, 11, 2))},
        "y": [
            {"side": "left", "ticks": list(range(0, 101, 25)), "scale": "linear"},
            {"side": "right", "ticks": [50, 60, 70, 80, 90, 100], "scale": "linear"},
        ],
        "points": [[x, y] for x, y in zip(xs, y1)],
        "points2": [[x, y] for x, y in zip(xs, y2)],
    })

    # 4 带误差线柱图
    fig, ax = base()
    cats = ["A", "B", "C", "D", "E"]
    vals = [12, 18, 9, 15, 21]
    errs = [1.2, 1.8, 0.9, 1.5, 2.1]
    pos = list(range(len(cats)))
    ax.bar(pos, vals, color="C0", width=0.6, yerr=errs, capsize=4,
           error_kw={"ecolor": "black", "lw": 1.0})
    ax.set_xlim(-0.6, 4.6)
    ax.set_ylim(0, 25)
    ax.set_xticks(pos)
    ax.set_xticklabels(cats)
    ax.set_yticks(list(range(0, 26, 5)))
    save(fig, "bars.png")
    truth["figures"].append({
        "id": "bars", "png": "bars.png", "pdf": "bars.pdf", "kind": "bar", "axes": 2,
        "x": {"ticks": pos, "labels": cats},
        "y": [{"side": "left", "ticks": list(range(0, 26, 5)), "scale": "linear"}],
        "bars": [{"x": p, "value": v, "err": e} for p, v, e in zip(pos, vals, errs)],
    })

    with open(os.path.join(FIG, "truth.json"), "w", encoding="utf-8") as fh:
        json.dump(truth, fh, ensure_ascii=False, indent=1)
    print("wrote", len(truth["figures"]), "figures to", FIG)


if __name__ == "__main__":
    main()
