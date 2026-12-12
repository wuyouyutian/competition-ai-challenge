#!/usr/bin/env python3
"""L5 导出：SVG → PDF（矢量、字体嵌入）/ PNG（300 DPI、RGB 可选透明）。"""
from __future__ import annotations
import io, json, os, sys
import cairosvg
from PIL import Image
from pypdf import PdfReader, PdfWriter


def svg_to_pdf(svg: str, out: str) -> dict:
    raw = cairosvg.svg2pdf(bytestring=svg.encode("utf-8"), dpi=72)
    r = PdfReader(io.BytesIO(raw))
    w = PdfWriter()
    for p in r.pages:
        w.add_page(p)
    w.add_metadata({"/Producer": "source-value-figure", "/Creator": "source-value-figure"})
    with open(out, "wb") as fh:
        w.write(fh)
    r2 = PdfReader(out)
    box = r2.pages[0].mediabox
    return {"pages": len(r2.pages), "width_pt": float(box.width), "height_pt": float(box.height)}


def svg_to_png(svg: str, out: str, dpi: int = 300, transparent: bool = False) -> dict:
    bg = None if transparent else "white"
    import re
    mw = re.search(r'width="(\d+)"', svg)
    mh = re.search(r'height="(\d+)"', svg)
    ow = round(int(mw.group(1)) * dpi / 96) if mw else None
    oh = round(int(mh.group(1)) * dpi / 96) if mh else None
    raw = cairosvg.svg2png(bytestring=svg.encode("utf-8"), dpi=dpi, background_color=bg,
                           output_width=ow, output_height=oh)
    im = Image.open(io.BytesIO(raw))
    if not transparent and im.mode != "RGB":
        im = im.convert("RGB")
    im.save(out, format="PNG", dpi=(dpi, dpi), optimize=True)
    im2 = Image.open(out)
    return {"mode": im2.mode, "size": list(im2.size), "dpi": im2.info.get("dpi")}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--stem", default="figure")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--transparent", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    svg = open(a.svg, encoding="utf-8").read()
    info = {"pdf": svg_to_pdf(svg, os.path.join(a.outdir, a.stem + ".pdf")),
            "png": svg_to_png(svg, os.path.join(a.outdir, a.stem + ".png"), a.dpi, a.transparent)}
    json.dump(info, open(os.path.join(a.outdir, a.stem + "_export.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps(info, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
