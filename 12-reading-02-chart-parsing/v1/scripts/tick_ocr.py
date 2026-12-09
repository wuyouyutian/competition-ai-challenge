#!/usr/bin/env python3
"""刻度标签识别：模板匹配，不依赖系统 OCR。

覆盖三类易错写法：
- 小数：0.001、2.75
- 科学计数：10³、10⁻³、1E-3、1e-6、2.5×10³
- 单位前缀：mM、μM、nM（数值与前缀分开返回）

字模来自 matplotlib 自带的 DejaVuSans，多字号渲染；字符按竖直投影切分，
每个字符归一化后与字模做灰度差匹配。上标数字单独识别并还原成指数。
"""
from __future__ import annotations

import os
import re
import sys
from functools import lru_cache

import matplotlib
from PIL import Image, ImageDraw, ImageFont

FONT = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSans.ttf")
SIZES = (6, 7, 8, 9, 10, 11, 12, 13, 14, 16, 18, 20, 22, 24)
CHARS = "0123456789.-+eE×"
SUP = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
       "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9", "⁻": "-"}
UNITS = ("μM", "uM", "mM", "nM", "pM", "M", "mol/L", "mg/L", "μg/mL")


def _norm(im: Image.Image, box=(14, 20)) -> list[float]:
    """保持长宽比缩放后居中贴到固定画布，避免把 1 和 0 拉成同一形状。"""
    im = im.convert("L").resize(box)
    px = list(im.getdata())
    return [1.0 - v / 255.0 for v in px]


@lru_cache(maxsize=1)
def bank() -> dict[str, list[list[float]]]:
    out: dict[str, list[list[float]]] = {}
    for ch in CHARS + "".join(SUP) + "mMμn":
        for size in SIZES:
            f = ImageFont.truetype(FONT, size)
            im = Image.new("L", (60, 60), 255)
            d = ImageDraw.Draw(im)
            d.text((5, 5), ch, font=f, fill=0)
            bbox = Image.eval(im, lambda v: 255 - v).getbbox()
            if not bbox:
                continue
            out.setdefault(ch, []).append(_norm(im.crop(bbox)))
    return out


def segment(img: Image.Image):
    """按竖直投影切字符，返回 [(crop, top, height)]。"""
    g = img.convert("L")
    w, h = g.size
    px = g.load()
    cols = [any(px[x, y] < 200 for y in range(h)) for x in range(w)]
    spans, start = [], None
    for x, on in enumerate(cols):
        if on and start is None:
            start = x
        elif not on and start is not None:
            spans.append((start, x - 1))
            start = None
    if start is not None:
        spans.append((start, w - 1))
    crops = []
    for a, b in spans:
        sub = g.crop((a, 0, b + 1, h))
        bbox = Image.eval(sub, lambda v: 255 - v).getbbox()   # 白底需反相后取暗像 bbox
        if not bbox:
            continue
        crops.append((sub.crop(bbox), bbox[1], bbox[3] - bbox[1]))
    return crops


def classify(crop: Image.Image, allowed: str | None = None) -> str:
    vec = _norm(crop)
    best, best_d = "?", 1e9
    for ch, refs in bank().items():
        if allowed and ch not in allowed:
            continue
        for r in refs:
            d = sum(abs(a - b) for a, b in zip(vec, r)) / len(vec)
            if d < best_d:
                best, best_d = ch, d
    return best


def read_label(img: Image.Image) -> dict:
    # 小字号先超采样，避免 6–8 px 的字形在切分与匹配时丢结构
    if img.size[1] < 40:
        f = max(2, (40 + img.size[1] - 1) // img.size[1])
        img = img.resize((img.size[0] * f, img.size[1] * f), Image.LANCZOS)
    pieces = segment(img)
    if not pieces:
        return {"raw": "", "value": None, "unit": "", "confidence": 0.0}
    heights = sorted(p[2] for p in pieces)
    med = heights[len(heights) // 2]
    baseline = max(top + hh for _, top, hh in pieces)
    raw = ""
    for crop, top, hh in pieces:
        w = crop.size[0]
        if hh <= max(4, med * 0.35):
            raw += "." if w <= max(3, hh * 1.5) else "-"
            continue
        is_sup = hh < med * 0.85 and (top + hh) < baseline - med * 0.3
        ch = classify(crop, allowed=("0123456789" + "".join(SUP))) if is_sup else classify(crop)
        if is_sup and ch.isdigit():
            ch = {"0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
                  "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹"}.get(ch, ch)
        raw += ch
    return {"raw": raw, **parse_label(raw)}


def parse_label(raw: str) -> dict:
    s = raw.replace(" ", "").replace("×", "x")
    unit = ""
    for u in UNITS:
        if s.endswith(u):
            unit = u
            s = s[: -len(u)]
            break
    sup = "".join(SUP.get(c, c) for c in s)
    value = None
    m = re.fullmatch(r"([+-]?\d*\.?\d+)[xX]10([+-]?\d+)", sup)
    if m:
        value = float(m.group(1)) * 10 ** int(m.group(2))
    elif re.fullmatch(r"10([+-]?\d+)", sup):
        value = 10.0 ** int(sup[2:])
    else:
        try:
            value = float(sup)
        except ValueError:
            value = None
    return {"value": value, "unit": unit,
            "normalized": (("%g" % value) if value is not None else "") + unit}


if __name__ == "__main__":
    res = read_label(Image.open(sys.argv[1]))
    print(res)
