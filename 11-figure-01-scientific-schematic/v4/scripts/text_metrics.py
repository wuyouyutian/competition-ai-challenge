#!/usr/bin/env python3
"""真实字体度量：布局和裁切检查共用同一套 bbox，不再用 0.55*size 估算。"""
from __future__ import annotations

import os
from functools import lru_cache

from PIL import ImageFont

FONT_REGULAR = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
FONT_BOLD = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def _font_path(bold: bool) -> str:
    for path in (FONT_BOLD if bold else FONT_REGULAR):
        if os.path.exists(path):
            return path
    return ""


@lru_cache(maxsize=128)
def font(size: int, bold: bool = False):
    path = _font_path(bold)
    if path:
        try:
            return ImageFont.truetype(path, max(1, int(round(size))))
        except Exception:  # noqa: BLE001
            pass
    return ImageFont.load_default()


@lru_cache(maxsize=4096)
def text_width(text: str, size: int, bold: bool = False) -> float:
    return float(font(size, bold).getlength(text))


def text_height(size: int, bold: bool = False) -> float:
    ascent, descent = font(size, bold).getmetrics()
    return float(ascent + descent)


def text_bbox(x: float, baseline: float, text: str, size: int,
              anchor: str = "start", bold: bool = False) -> tuple[float, float, float, float]:
    """SVG 的 y 是 baseline；这里用字体 ascent/descent 给保守 bbox。"""
    w = text_width(text, size, bold)
    ascent, descent = font(size, bold).getmetrics()
    if anchor == "middle":
        x0 = x - w / 2
    elif anchor == "end":
        x0 = x - w
    else:
        x0 = x
    return (x0, baseline - ascent, x0 + w, baseline + descent)


def wrap(text: str, size: int, max_width: float, bold: bool = False) -> list[str]:
    """按字符折行；中文和英文都走同一路径，调用方用真实宽度决定行数。"""
    if not text:
        return [""]
    lines: list[str] = []
    cur = ""
    for ch in text:
        candidate = cur + ch
        if cur and text_width(candidate, size, bold) > max_width:
            lines.append(cur)
            cur = ch
        else:
            cur = candidate
    if cur:
        lines.append(cur)
    return lines or [""]


def ellipsize(text: str, size: int, max_width: float, bold: bool = False) -> str:
    if text_width(text, size, bold) <= max_width:
        return text
    suffix = "…"
    while text and text_width(text + suffix, size, bold) > max_width:
        text = text[:-1]
    return text + suffix
