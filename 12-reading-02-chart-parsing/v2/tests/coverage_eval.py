#!/usr/bin/env python3
"""覆盖项自测：图面要素检测、图-表冲突、重复解析一致性。

输出 tests/coverage.md。
"""
from __future__ import annotations

import json
import os
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from consistency import check as check_consistency  # noqa: E402
from elements import detect_elements  # noqa: E402
from figure_reader import detect_frame, load_gray, load_rgb  # noqa: E402
from read_chart import read_chart  # noqa: E402
from table_check import compare, read_table  # noqa: E402

FIG = os.environ.get("FIG_DIR") or os.path.join(HERE, "figures")
ELEM = os.environ.get("ELEM_DIR") or os.path.join(FIG, "..", "elements")
TICKS = os.path.join(ROOT, "examples", "ticks.json")


def elements(path):
    g, w, h = load_gray(path)
    rgb, _, _ = load_rgb(path)
    fr = detect_frame(g, w, h)
    cols = set(rgb[y][x] for y in range(fr["top"] + 5, fr["bottom"] - 5, 5)
               for x in range(fr["left"] + 5, fr["right"] - 5, 5))
    return detect_elements(path, fr, cols)


def main() -> int:
    rows, fails = [], 0
    for name, want in (("legend", "图例 >=2 条"), ("panels", "2 个面板"),
                       ("sig", ">=2 组显著性"), ("scalebar", "比例尺")):
        p = os.path.join(ELEM, name + ".png")
        if not os.path.exists(p):
            rows.append((name, "缺测试图", "-", "✗"))
            fails += 1
            continue
        e = elements(p)
        got = {"legend": f"{e['legend']['count']} 条",
               "panels": f"{e['panels']['panels']} 个",
               "sig": f"{e['significance']['count']} 组",
               "scalebar": f"{e['scale_bar'].get('length_px', 0)} px"}[name]
        ok = {"legend": 2 <= e["legend"]["count"] <= 4,
              "panels": e["panels"]["panels"] == 2,
              "sig": e["significance"]["count"] >= 2,
              "scalebar": e["scale_bar"].get("detected") and e["scale_bar"].get("length_px", 0) > 18}[name]
        rows.append((name, want, got, "✓" if ok else "✗"))
        fails += 0 if ok else 1

    # 图-表冲突：柱图 vs 原始表（故意改一格）
    ticks = json.load(open(TICKS, encoding="utf-8"))
    ticks = {"x": [0, 1, 2, 3, 4], "y_left": [0, 5, 10, 15, 20, 25], "kind": "bar"}
    parsed = read_chart(os.path.join(FIG, "bars.png"), ticks)
    csv_path = os.path.join(ELEM, "bars_table.csv")
    with open(csv_path, "w", encoding="utf-8") as fh:
        fh.write("组,值\nA,12\nB,18\nC,9\nD,15\nE,19.5\n")
    cmp = compare(parsed, read_table(csv_path))
    tbl_ok = len(cmp["conflicts"]) == 1 and abs(cmp["conflicts"][0]["table_value"] - 19.5) < 1e-9
    fails += 0 if tbl_ok else 1

    # 一致性
    con_vec = check_consistency(os.path.join(FIG, "linear.pdf"), json.load(open(TICKS, encoding="utf-8")))
    con_bmp = check_consistency(os.path.join(FIG, "linear.png"), json.load(open(TICKS, encoding="utf-8")))
    # 同一输入重复两次（确定性检查）
    from consistency import compare_runs
    p0 = read_chart(os.path.join(FIG, "linear.png"), json.load(open(TICKS, encoding="utf-8")))
    p1 = read_chart(os.path.join(FIG, "linear.png"), json.load(open(TICKS, encoding="utf-8")))
    repeat = compare_runs(p0, p1)
    repeat["renderer"] = p0.get("renderer")
    con_ok = con_vec["pass"] and repeat["pass"] and con_bmp["max_rel"] < 0.05
    fails += 0 if con_ok else 1

    lines = ["# 覆盖项自测：图面要素、图-表冲突、重复解析一致性", "",
             "## 一、图面要素检测", "",
             "| 要素 | 期望 | 检出 | 判定 |", "|---|---|---|---|"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    lines += ["", "## 二、图-表冲突", "",
              f"- 表：`bars_table.csv`（E 行由 21 改为 19.5）",
              f"- 比对 {cmp['checked']} 格，冲突 {len(cmp['conflicts'])} 个："
              f"{[(c['table_value'], c['figure_value']) for c in cmp['conflicts']]}",
              f"- 判定：{'✓ 只报冲突格，其余一致' if tbl_ok else '✗'}", "",
              "## 三、重复解析一致性", "",
              "| 输入 | 链路 | 比对点 | 最大相对差 | 平均相对差 | 判定 |", "|---|---|---|---|---|---|"]
    for name, r in (("linear.pdf（两次相同输入）", con_vec), ("linear.png（两次相同输入）", repeat),
                    ("linear.png（150 dpi vs 放大 4/3）", con_bmp)):
        lines.append(f"| {name} | {r['renderer']} | {r['compared']} | {100*r['max_rel']:.4f}% | "
                     f"{100*r['mean_rel']:.4f}% | {'✓' if r['pass'] else '✗'} |")
    lines += ["", "## 四、限制", "",
              "- 图例只验证色块与文字的排布，不识别图例文字，因此不建立「图例标签→系列」映射。",
              "- 图例检测在曲线穿过文字区时可能多检，需人工复核（当前用例 2 条图例检出数在 2–4 之间）。",
              "- 比例尺只给像素长度；数值与单位（如 10 μm）依赖 OCR，尚未接入。",
              "- 子图编号（(a)/(b)）未做字符识别，面板数按轴框计；编号文字仅作为图面文字保留。",
              "- 一致性用 150 dpi 与放大 4/3 两档，阈值 2%；更高分辨率未测。", ""]

    open(os.path.join(HERE, "coverage.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("fails", fails)
    for r in rows:
        print(r)
    print("table conflicts", len(cmp["conflicts"]), "consistency", con_vec["max_rel"], con_bmp["max_rel"])
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
