#!/usr/bin/env python3
"""Export the SVG to PNG and PDF.

The renderer reads the SVG we just wrote rather than re-deriving the geometry, so the
bitmap and the vector file cannot drift apart from the source of truth.

Two renderers, and the report always says which one ran:

    cairosvg   true vector PDF, text stays selectable
    builtin    pure-Pillow fallback; PNG is exact, PDF is rasterised and marked as such

Usage:
    python export_assets.py --svg figure.svg --out-dir out --width-mm 180 --dpi 300
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageDraw, ImageFont

NS = "{http://www.w3.org/2000/svg}"

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/PingFang.ttc",
]

_font_cache: dict[int, ImageFont.FreeTypeFont] = {}


def pick_font_path() -> str | None:
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def font_for(size_px: int) -> ImageFont.FreeTypeFont:
    size_px = max(6, int(round(size_px)))
    if size_px in _font_cache:
        return _font_cache[size_px]
    path = pick_font_path()
    f = ImageFont.truetype(path, size_px) if path else ImageFont.load_default()
    _font_cache[size_px] = f
    return f


def parse_color(value: str | None, default: tuple[int, int, int] = (31, 41, 51)):
    if not value or value == "none":
        return None
    v = value.strip()
    if v.startswith("#") and len(v) >= 7:
        return tuple(int(v[i:i + 2], 16) for i in (1, 3, 5))
    if v.startswith("#") and len(v) == 4:
        return tuple(int(c * 2, 16) for c in v[1:4])
    named = {"white": (255, 255, 255), "black": (0, 0, 0)}
    return named.get(v.lower(), default)


def draw_dashed(d, x1, y1, x2, y2, color, width, scale, dash=5.0, gap=3.0):
    """Pillow has no dash pattern, so the segments are laid out by hand.

    Dashed connectors carry relations that were read out of a multi-clause sentence and
    still need a human check; losing the dash in the bitmap would lose that signal.
    """
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length <= 0:
        return
    ux, uy = dx / length, dy / length
    dash_px, gap_px = dash * scale, gap * scale
    pos = 0.0
    while pos < length:
        end = min(pos + dash_px, length)
        d.line([x1 + ux * pos, y1 + uy * pos, x1 + ux * end, y1 + uy * end],
               fill=color, width=width)
        pos = end + gap_px


def draw_svg(svg_path: Path, scale: float) -> Image.Image:
    root = ET.parse(svg_path).getroot()
    W = float(root.get("width", "680"))
    H = float(root.get("height", "449"))
    img = Image.new("RGB", (max(1, round(W * scale)), max(1, round(H * scale))), "white")
    d = ImageDraw.Draw(img)

    def px(v: str | float | None, default=0.0) -> float:
        if v is None:
            return default
        return float(str(v).replace("px", "")) * scale

    def walk(node, inherited_source: str = "canvas"):
        tag = node.tag.replace(NS, "")
        if tag in ("rect", "line", "polygon", "text"):
            draw_node(node, tag)
        for child in node:
            walk(child, inherited_source)

    def draw_node(node, tag):
        if tag == "rect":
            x, y = px(node.get("x")), px(node.get("y"))
            w, h = px(node.get("width")), px(node.get("height"))
            fill = parse_color(node.get("fill"), (255, 255, 255))
            stroke = parse_color(node.get("stroke"))
            sw = max(1, round(px(node.get("stroke-width"), 1.0)))
            d.rectangle([x, y, x + w, y + h], fill=fill, outline=stroke, width=sw)
        elif tag == "line":
            stroke = parse_color(node.get("stroke")) or (0, 0, 0)
            sw = max(1, round(px(node.get("stroke-width"), 1.0)))
            x1, y1 = px(node.get("x1")), px(node.get("y1"))
            x2, y2 = px(node.get("x2")), px(node.get("y2"))
            if node.get("stroke-dasharray"):
                draw_dashed(d, x1, y1, x2, y2, stroke, sw, scale)
            else:
                d.line([x1, y1, x2, y2], fill=stroke, width=sw)
        elif tag == "polygon":
            pts = []
            for pair in (node.get("points") or "").split():
                if "," in pair:
                    a, b = pair.split(",")
                    pts.append((px(a), px(b)))
            if len(pts) >= 3:
                d.polygon(pts, fill=parse_color(node.get("fill"), (0, 0, 0)))
        elif tag == "text":
            s = node.text or ""
            if not s:
                return
            size = px(node.get("font-size"), 9)
            f = font_for(size)
            anchor = node.get("text-anchor", "middle")
            fill = parse_color(node.get("fill"), (31, 41, 51))
            pil_anchor = {"middle": "mm", "start": "lm", "end": "rm"}.get(anchor, "mm")
            d.text((px(node.get("x")), px(node.get("y"))), s, font=f, fill=fill, anchor=pil_anchor)

    walk(root)
    return img


def write_png_dpi(img: Image.Image, path: Path, dpi: int) -> None:
    img.save(path, format="PNG", dpi=(dpi, dpi), optimize=True)


def try_cairosvg(svg_path: Path, pdf_path: Path) -> bool:
    try:
        import cairosvg  # type: ignore
    except Exception:
        return False
    try:
        cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path))
        return True
    except Exception:
        return False


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--svg", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--width-mm", type=float, default=180.0)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--name", default="figure")
    args = ap.parse_args()

    info = ET.parse(args.svg).getroot()
    svg_w = float(info.get("width", "680"))
    target_px = args.width_mm / 25.4 * args.dpi
    scale = target_px / svg_w

    args.out_dir.mkdir(parents=True, exist_ok=True)
    img = draw_svg(args.svg, scale)

    png_path = args.out_dir / f"{args.name}.png"
    pdf_path = args.out_dir / f"{args.name}.pdf"
    write_png_dpi(img, png_path, args.dpi)

    vector = try_cairosvg(args.svg, pdf_path)
    if not vector:
        # Honest fallback: a rasterised PDF still opens and prints, but the text is not
        # selectable, so the report must not call it vector.
        img.save(pdf_path, format="PDF", resolution=args.dpi)

    font_path = pick_font_path() or "(PIL default)"
    meta = {
        "png": png_path.name,
        "pdf": pdf_path.name,
        "png_px": [img.width, img.height],
        "png_dpi": args.dpi,
        "pdf_mode": "vector" if vector else "raster",
        "renderer": "cairosvg" if vector else "builtin-pil",
        "font": os.path.basename(font_path),
    }
    (args.out_dir / "export.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                              encoding="utf-8")
    print(f"export: {img.width}x{img.height}px @ {args.dpi}dpi | pdf {meta['pdf_mode']} "
          f"({meta['renderer']}) | 字体 {meta['font']}")


if __name__ == "__main__":
    main()
