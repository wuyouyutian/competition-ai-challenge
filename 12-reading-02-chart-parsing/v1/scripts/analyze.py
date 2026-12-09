#!/usr/bin/env python3
"""完整解析入口：数值 + 图面要素 + 图-表比对 + 重复一致性。

用法：
  python analyze.py figure.png --ticks ticks.json [--table data.csv] [--elements]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from consistency import check as check_consistency  # noqa: E402
from elements import detect_elements  # noqa: E402
from figure_reader import detect_frame, load_gray, load_rgb  # noqa: E402
from read_chart import read_chart  # noqa: E402
from table_check import compare, read_table  # noqa: E402


def analyze(path: str, ticks: dict, table=None, with_elements=False, with_consistency=False) -> dict:
    res = read_chart(path, ticks)
    if with_elements and path.lower().endswith((".png", ".jpg", ".jpeg", ".tif", ".tiff")):
        g, w, h = load_gray(path)
        rgb, _, _ = load_rgb(path)
        fr = detect_frame(g, w, h)
        cols = set(rgb[y][x] for y in range(fr["top"] + 5, fr["bottom"] - 5, 5)
                   for x in range(fr["left"] + 5, fr["right"] - 5, 5))
        res["elements"] = detect_elements(path, fr, cols)
    if table:
        res["table_check"] = compare(res, read_table(table))
    if with_consistency:
        res["consistency"] = check_consistency(path, ticks)
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--ticks", required=True)
    ap.add_argument("--table")
    ap.add_argument("--elements", action="store_true")
    ap.add_argument("--consistency", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    ticks = json.load(open(a.ticks, encoding="utf-8"))
    res = analyze(a.image, ticks, a.table, a.elements, a.consistency)
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    print(json.dumps({"status": res["status"], "renderer": res["renderer"],
                      "elements": "elements" in res, "table": (res.get("table_check") or {}).get("status"),
                      "consistency": (res.get("consistency") or {}).get("pass")}, ensure_ascii=False))
    return 0 if res["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
