#!/usr/bin/env python3
"""重复解析一致性：同一图在不同渲染分辨率下解析两次，比较数值差异。

位图链路按 150/200 dpi 渲染同一 PDF（或直接对 PNG 做 1x/1.33x 缩放）；
矢量链路跑两次应逐位相同。输出最大相对差与是否通过。
"""
from __future__ import annotations

import os
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from read_chart import read_chart, render_pdf  # noqa: E402


def _series_map(parsed):
    out = {}
    for s in parsed.get("series") or []:
        out[s["axis"]] = {round(p[0], 2): p[1] for p in s["points"]}
    return out


def compare_runs(a: dict, b: dict) -> dict:
    diffs = []
    for axis, pts in _series_map(a).items():
        other = _series_map(b).get(axis, {})
        for x, y in pts.items():
            if x in other and abs(y) > 1e-9:
                diffs.append(abs(other[x] - y) / abs(y))
    for ba, bb in zip(a.get("bars") or [], b.get("bars") or []):
        if abs(ba["value"]) > 1e-9:
            diffs.append(abs(bb["value"] - ba["value"]) / abs(ba["value"]))
    return {"compared": len(diffs),
            "max_rel": max(diffs) if diffs else 0.0,
            "mean_rel": (sum(diffs) / len(diffs)) if diffs else 0.0,
            "pass": bool(diffs) and max(diffs) <= 0.02}


def check(path: str, ticks: dict) -> dict:
    a = read_chart(path, ticks, dpi=150)
    if path.lower().endswith(".pdf") and a.get("renderer") == "vector":
        b = read_chart(path, ticks, dpi=150)
    elif path.lower().endswith(".pdf"):
        b = read_chart(path, ticks, dpi=200)
    else:
        im = Image.open(path)
        tmp = os.path.join(os.path.dirname(path), "_scaled_tmp.png")
        im.resize((int(im.width * 4 / 3), int(im.height * 4 / 3)), Image.LANCZOS).save(tmp)
        b = read_chart(tmp, ticks, dpi=200)
    res = compare_runs(a, b)
    res.update({"renderer": a.get("renderer"), "run_a": a.get("status"), "run_b": b.get("status")})
    return res
