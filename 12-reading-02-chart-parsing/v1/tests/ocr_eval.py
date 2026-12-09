#!/usr/bin/env python3
"""刻度标签识别评测：三类写法 × 三档字号，统计识别率。

类别：
- decimal  小数：0.001 等
- sci      科学计数：10³ / 1E-3 / 1e-6 / 2.5×10³
- prefix   单位前缀：mM / μM / nM
"""
from __future__ import annotations

import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from tick_ocr import FONT, read_label  # noqa: E402

CASES = {
    "decimal": ["0.001", "0.01", "0.1", "1.5", "2.75", "0.005", "12.34", "0.0001"],
    "sci": ["10³", "10⁻³", "1E-3", "1e-6", "1E6", "2.5×10³", "10⁶", "1e-9"],
    "prefix": ["10 mM", "5 μM", "0.5 mM", "100 μM", "2 μM", "1 mM", "50 nM", "0.1 μM"],
}
TRUTH = {
    "10³": 1e3, "10⁻³": 1e-3, "1E-3": 1e-3, "1e-6": 1e-6, "1E6": 1e6,
    "2.5×10³": 2.5e3, "10⁶": 1e6, "1e-9": 1e-9,
}
SIZES = (9, 11, 14)


def render(text: str, size: int) -> Image.Image:
    f = ImageFont.truetype(FONT, size)
    im = Image.new("L", (400, 80), 255)
    ImageDraw.Draw(im).text((10, 10), text, font=f, fill=0)
    return im.crop(im.getbbox())


def truth_value(text: str):
    if text in TRUTH:
        return TRUTH[text]
    core = text.rsplit(" ", 1)[0]
    if core in TRUTH:
        return TRUTH[core]
    try:
        return float(core)
    except ValueError:
        return None


def main() -> int:
    rows = {}
    total_ok = total = 0
    for cls, items in CASES.items():
        ok = 0
        detail = []
        for text in items:
            tv = truth_value(text)
            tus = text.rsplit(" ", 1)[1] if " " in text else ""
            for size in SIZES:
                got = read_label(render(text, size))
                num_ok = (got["value"] is not None and tv is not None
                          and abs(got["value"] - tv) <= max(1e-9, abs(tv) * 1e-6))
                us_ok = (got["unit"] == tus) if tus else True
                total += 1
                total_ok += int(num_ok and us_ok)
                ok += int(num_ok and us_ok)
                detail.append((text, size, got["raw"], got["value"], got["unit"], num_ok and us_ok))
        rows[cls] = (ok, len(items) * len(SIZES), detail)

    lines = ["# 刻度标签识别率（模板匹配，无系统 OCR）", "",
             "| 项目 | 说明 |", "|---|---|",
             "| 字模 | matplotlib 自带 DejaVuSans，9–20 pt 多字号 |",
             "| 切分 | 竖直投影切字符；高度低于中位数 0.8 的数字判为上标 |",
             "| 解析 | 上标还原指数、×10ⁿ 展开、单位前缀与数值分离 |",
             "| 判对 | 数值相对误差 ≤1e-6 且单位一致 |", "",
             "## 一、分类识别率", "",
             "| 类别 | 正确/总数 | 识别率 |", "|---|---|---|"]
    for cls, (ok, n, _) in rows.items():
        lines.append(f"| {cls} | {ok}/{n} | {100*ok/n:.1f}% |")
    lines += [f"| **合计** | **{total_ok}/{total}** | **{100*total_ok/total:.1f}%** |", "",
              "## 二、逐条结果", "",
              "| 标签 | 字号 | 识别原文 | 数值 | 单位 | 判定 |", "|---|---|---|---|---|---|"]
    for cls, (_, _, detail) in rows.items():
        for text, size, raw, val, us, ok in detail:
            lines.append(f"| {text} | {size} | `{raw}` | {val} | {us or '-'} | {'✓' if ok else '✗'} |")
    lines += ["", "## 三、限制", "",
              "- 输入是干净的单行黑字白底标签；真实图的旋转、反色、低分辨率、粘连字符未覆盖。",
              "- 中文字模未评测；轴名与单位若为中文，仍走平台 ocr-tool。",
              "- 上标识别依赖字号差异，字号一致的上标（如 10^3 用同号字）会退化成普通数字。", ""]

    out = os.path.join(HERE, "ocr.md")
    open(out, "w", encoding="utf-8").write("\n".join(lines))
    print(f"合计 {total_ok}/{total} = {100*total_ok/total:.1f}%")
    for cls, (ok, n, _) in rows.items():
        print(cls, f"{ok}/{n}", f"{100*ok/n:.1f}%")
    return 0 if total_ok == total else 1


if __name__ == "__main__":
    sys.exit(main())
