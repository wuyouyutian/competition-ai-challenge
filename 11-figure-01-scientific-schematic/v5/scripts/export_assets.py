#!/usr/bin/env python3
"""SVG -> PNG(>=300dpi) + PDF。

优先 cairosvg（矢量 PDF）；环境缺 cairosvg 时退化到内置 SVG 子集渲染器，
PNG 仍由 SVG 几何重绘，PDF 由该 PNG 嵌入，并在返回值里如实标注 renderer/pdf_mode。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def svg_size(svg_text: str) -> tuple[float, float]:
    m = re.search(r'viewBox="\s*([-\d.]+)[,\s]+([-\d.]+)[,\s]+([-\d.]+)[,\s]+([-\d.]+)', svg_text)
    if m:
        return float(m.group(3)), float(m.group(4))
    w = re.search(r'width="([\d.]+)"', svg_text)
    h = re.search(r'height="([\d.]+)"', svg_text)
    return (float(w.group(1)) if w else 1200.0, float(h.group(1)) if h else 800.0)


def target_pixels(vb_w: float, vb_h: float, dpi: int, width_mm: float) -> tuple[int, int, float]:
    """按物理宽度折算像素：px = mm / 25.4 * dpi，高度按 viewBox 比例。"""
    px_w = int(round(width_mm / 25.4 * dpi))
    scale = px_w / vb_w
    px_h = int(round(vb_h * scale))
    return px_w, px_h, scale


def export_cairosvg(svg_path, png_path, pdf_path, dpi, width_mm):
    import cairosvg
    with open(svg_path, encoding="utf-8") as fh:
        vb_w, vb_h = svg_size(fh.read())
    px_w, px_h, scale = target_pixels(vb_w, vb_h, dpi, width_mm)
    cairosvg.svg2png(url=svg_path, write_to=png_path, scale=scale, background_color="white")
    cairosvg.svg2pdf(url=svg_path, write_to=pdf_path)
    return {"renderer": "cairosvg", "pdf_mode": "vector", "scale": scale,
            "target_px": [px_w, px_h]}


# ---------------------------------------------------------------- 内置渲染器

def _parse_path(d: str):
    toks = re.findall(r"[MLCZHVmlczhv]|-?\d*\.?\d+(?:e[-+]?\d+)?", d)
    pts, cur, i, start = [], (0.0, 0.0), 0, (0.0, 0.0)
    cmd = None
    segs = []
    while i < len(toks):
        t = toks[i]
        if len(t) == 1 and t.upper() in "MLCZHV":
            cmd = t.upper()
            i += 1
            continue
        if cmd in ("M", "L"):
            x, y = float(toks[i]), float(toks[i + 1])
            i += 2
            if cmd == "M":
                start = (x, y)
                segs.append(("M", (x, y)))
            else:
                segs.append(("L", (x, y)))
            cur = (x, y)
        elif cmd == "C":
            x1, y1, x2, y2, x, y = [float(v) for v in toks[i:i + 6]]
            i += 6
            segs.append(("C", (cur, (x1, y1), (x2, y2), (x, y))))
            cur = (x, y)
        elif cmd == "H":
            x = float(toks[i])
            i += 1
            segs.append(("L", (x, cur[1])))
            cur = (x, cur[1])
        elif cmd == "V":
            y = float(toks[i])
            i += 1
            segs.append(("L", (cur[0], y)))
            cur = (cur[0], y)
        elif cmd == "Z":
            segs.append(("L", start))
            cur = start
            i += 1
        else:
            i += 1
    return segs


def _flatten_cubic(p0, p1, p2, p3, n=24):
    out = []
    for k in range(1, n + 1):
        t = k / n
        mt = 1 - t
        x = mt ** 3 * p0[0] + 3 * mt ** 2 * t * p1[0] + 3 * mt * t ** 2 * p2[0] + t ** 3 * p3[0]
        y = mt ** 3 * p0[1] + 3 * mt ** 2 * t * p1[1] + 3 * mt * t ** 2 * p2[1] + t ** 3 * p3[1]
        out.append((x, y))
    return out


def _find_font(bold=False):
    from PIL import ImageFont
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, 16), path
            except Exception:
                continue
    return ImageFont.load_default(), "default"


def render_internal(svg_path, png_path, dpi, width_mm: float = 180.0):
    from lxml import etree
    from PIL import Image, ImageDraw, ImageFont

    with open(svg_path, encoding="utf-8") as fh:
        text = fh.read()
    root = etree.fromstring(text.encode("utf-8"))
    vb_w, vb_h = svg_size(text)
    W, H, scale = target_pixels(vb_w, vb_h, dpi, width_mm)
    img = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(img)
    font_path = None

    def px(v):
        return float(v) * scale

    def color_of(el, attr="fill"):
        c = el.get(attr)
        if not c or c in ("none", "transparent"):
            return None
        return c

    def font_for(size, bold):
        nonlocal font_path
        f, path = _find_font(bold)
        font_path = font_path or path
        return ImageFont.truetype(path, max(1, int(round(size * scale)))) if path != "default" else f

    for el in root.iter():
        tag = etree.QName(el).localname
        if tag == "rect":
            x, y = px(el.get("x", 0)), px(el.get("y", 0))
            w, h = px(el.get("width", 0)), px(el.get("height", 0))
            fill = color_of(el)
            stroke = color_of(el, "stroke")
            sw = int(round(float(el.get("stroke-width", 1)) * scale)) if stroke else 0
            radius = px(el.get("rx", 0))
            if radius > 0:
                dr.rounded_rectangle([x, y, x + w, y + h], radius=radius,
                                     fill=fill, outline=stroke, width=max(sw, 1) if stroke else 0)
            else:
                dr.rectangle([x, y, x + w, y + h], fill=fill, outline=stroke,
                             width=max(sw, 1) if stroke else 0)
        elif tag == "line":
            dr.line([px(el.get("x1", 0)), px(el.get("y1", 0)),
                     px(el.get("x2", 0)), px(el.get("y2", 0))],
                    fill=color_of(el, "stroke") or "black",
                    width=max(1, int(round(float(el.get("stroke-width", 1)) * scale))))
        elif tag == "polygon":
            pts = [tuple(map(float, p.split(","))) for p in (el.get("points") or "").split()]
            dr.polygon([(px(a), px(b)) for a, b in pts], fill=color_of(el),
                       outline=color_of(el, "stroke"))
        elif tag == "polyline":
            pts = [tuple(map(float, p.split(","))) for p in (el.get("points") or "").split()]
            dr.line([(px(a), px(b)) for a, b in pts], fill=color_of(el, "stroke") or "black",
                    width=max(1, int(round(float(el.get("stroke-width", 1)) * scale))), joint="curve")
        elif tag == "circle":
            cx, cy, r = px(el.get("cx", 0)), px(el.get("cy", 0)), px(el.get("r", 0))
            fill = color_of(el)
            stroke = color_of(el, "stroke")
            sw = max(1, int(round(float(el.get("stroke-width", 1)) * scale))) if stroke else 0
            dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill, outline=stroke,
                       width=sw if stroke else 1)
        elif tag == "path":
            d = el.get("d") or ""
            segs = _parse_path(d)
            cur = (0, 0)
            fill = color_of(el)
            stroke = color_of(el, "stroke")
            sw = max(1, int(round(float(el.get("stroke-width", 1)) * scale))) if stroke else 1
            poly = []
            for kind, val in segs:
                if kind == "M":
                    cur = val
                    poly = [cur]
                elif kind == "L":
                    poly.append(val)
                    cur = val
                elif kind == "C":
                    p0, p1, p2, p3 = val
                    poly.extend(_flatten_cubic(p0, p1, p2, p3))
                    cur = p3
            if len(poly) >= 2:
                dr.line([(px(a), px(b)) for a, b in poly], fill=stroke or "black", width=sw, joint="curve")
            if fill and len(poly) >= 3 and segs and segs[-1][0] == "L" and d.strip().upper().endswith("Z"):
                dr.polygon([(px(a), px(b)) for a, b in poly], fill=fill)
        elif tag == "text":
            content = "".join(el.itertext())
            if not content.strip():
                continue
            size = float(el.get("font-size", 16))
            bold = (el.get("font-weight") or "").lower() in ("bold", "700")
            f = font_for(size, bold)
            x, y = px(el.get("x", 0)), px(el.get("y", 0))
            anchor = el.get("text-anchor", "start")
            bbox = dr.textbbox((0, 0), content, font=f)
            tw = bbox[2] - bbox[0]
            if anchor == "middle":
                x -= tw / 2
            elif anchor == "end":
                x -= tw
            dr.text((x, y - bbox[3]), content, font=f, fill=color_of(el) or "black")
    img.save(png_path, dpi=(dpi, dpi))
    return {"renderer": "internal", "font": font_path, "scale": scale}


def export_matplotlib(svg_path, png_path, pdf_path, dpi, width_mm):
    """SVG -> matplotlib 矢量 PDF + PNG。图元与 cairosvg 路线同源，PDF 为真矢量。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon as MplPolygon, Rectangle, FancyBboxPatch, Circle
    from lxml import etree

    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["font.sans-serif"] = ["Noto Sans CJK JP", "Noto Sans CJK SC",
                                              "Source Han Sans SC", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False
    matplotlib.rcParams["pdf.fonttype"] = 42

    with open(svg_path, encoding="utf-8") as fh:
        text = fh.read()
    vb_w, vb_h = svg_size(text)
    root = etree.fromstring(text.encode("utf-8"))
    px_w, px_h, _scale = target_pixels(vb_w, vb_h, dpi, width_mm)
    fig = plt.figure(figsize=(px_w / dpi, px_h / dpi), dpi=dpi)
    fig.patch.set_facecolor("white")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, vb_w)
    ax.set_ylim(vb_h, 0)
    ax.axis("off")

    def color(el, attr="fill"):
        c = el.get(attr)
        return "none" if (not c or c in ("none", "transparent")) else c

    def lw(el):
        try:
            return float(el.get("stroke-width", 1))
        except ValueError:
            return 1.0

    for el in root.iter():
        tag = etree.QName(el).localname
        common = dict(zorder=3)
        if tag == "rect":
            x, y = float(el.get("x", 0)), float(el.get("y", 0))
            w, h = float(el.get("width", 0)), float(el.get("height", 0))
            rx = float(el.get("rx", 0) or 0)
            edge = color(el, "stroke")
            if rx > 0:
                patch = FancyBboxPatch((x + rx, y + rx), max(w - 2 * rx, 0.1), max(h - 2 * rx, 0.1),
                                       boxstyle=f"round,pad={rx},rounding_size={rx}",
                                       linewidth=lw(el) if edge != "none" else 0,
                                       edgecolor=edge if edge != "none" else "none",
                                       facecolor=color(el), **common)
            else:
                patch = Rectangle((x, y), w, h, linewidth=lw(el) if edge != "none" else 0,
                                  edgecolor=edge if edge != "none" else "none",
                                  facecolor=color(el), **common)
            if el.get("stroke-dasharray"):
                patch.set_linestyle((0, (6, 4)))
            ax.add_patch(patch)
        elif tag == "line":
            ax.plot([float(el.get("x1", 0)), float(el.get("x2", 0))],
                    [float(el.get("y1", 0)), float(el.get("y2", 0))],
                    color=color(el, "stroke") or "black", linewidth=lw(el),
                    solid_capstyle="butt", **common)
        elif tag in ("polygon", "polyline"):
            pts = [tuple(map(float, p.split(","))) for p in (el.get("points") or "").split()]
            if tag == "polygon":
                ax.add_patch(MplPolygon(pts, closed=True, facecolor=color(el),
                                        edgecolor=color(el, "stroke") if color(el, "stroke") != "none" else "none",
                                        linewidth=lw(el), **common))
            else:
                ax.plot([p[0] for p in pts], [p[1] for p in pts],
                        color=color(el, "stroke") or "black", linewidth=lw(el), **common)
        elif tag == "circle":
            ax.add_patch(Circle((float(el.get("cx", 0)), float(el.get("cy", 0))),
                                float(el.get("r", 0)), facecolor=color(el),
                                edgecolor=color(el, "stroke") if color(el, "stroke") != "none" else "none",
                                linewidth=lw(el), **common))
        elif tag == "path":
            d = el.get("d") or ""
            segs = _parse_path(d)
            pts, cur, start = [], (0, 0), (0, 0)
            for kind, val in segs:
                if kind == "M":
                    if len(pts) > 1:
                        ax.plot([p[0] for p in pts], [p[1] for p in pts],
                                color=color(el, "stroke") or "black", linewidth=lw(el),
                                solid_capstyle="round", **common)
                    cur = val
                    start = val
                    pts = [cur]
                elif kind == "L":
                    pts.append(val)
                    cur = val
                elif kind == "C":
                    p0, p1, p2, p3 = val
                    pts.extend(_flatten_cubic(p0, p1, p2, p3))
                    cur = p3
            if len(pts) > 1:
                stroke = color(el, "stroke")
                ax.plot([p[0] for p in pts], [p[1] for p in pts],
                        color=stroke or "black", linewidth=lw(el),
                        solid_capstyle="round", **common)
                marker = el.get("marker-end") or ""
                if marker and len(pts) >= 2:
                    (x1, y1), (x2, y2) = pts[-2], pts[-1]
                    dx, dy = x2 - x1, y2 - y1
                    norm = math.hypot(dx, dy) or 1.0
                    ux, uy = dx / norm, dy / norm
                    if "inh-" in marker:
                        px_, py_ = -uy, ux
                        ax.plot([x2 - px_ * 6, x2 + px_ * 6], [y2 - py_ * 6, y2 + py_ * 6],
                                color=stroke or "black", linewidth=lw(el) + 0.4, **common)
                    else:
                        tip = (x2, y2)
                        b1 = (x2 - ux * 10 - uy * 5, y2 - uy * 10 + ux * 5)
                        b2 = (x2 - ux * 10 + uy * 5, y2 - uy * 10 - ux * 5)
                        ax.add_patch(MplPolygon([tip, b1, b2], closed=True, facecolor=stroke or "black",
                                                edgecolor=stroke or "black", linewidth=0, **common))
        elif tag == "text":
            content = "".join(el.itertext())
            if not content.strip():
                continue
            size = float(el.get("font-size", 16))
            anchor = el.get("text-anchor", "start")
            ha = {"middle": "center", "end": "right"}.get(anchor, "left")
            weight = "bold" if (el.get("font-weight") or "").lower() in ("bold", "700") else "normal"
            rot = 0.0
            mt = re.search(r"rotate\(\s*(-?[\d.]+)", el.get("transform") or "")
            if mt:
                rot = -float(mt.group(1))   # SVG 正角为顺时针，matplotlib 为逆时针
            # SVG 的 font-size 是 viewBox 用户单位；换算成物理 pt，不能直接用 72/96。
            font_pt = size * (px_w / vb_w) * 72.0 / dpi
            ax.text(float(el.get("x", 0)), float(el.get("y", 0)), content,
                    fontsize=font_pt, ha=ha, va="baseline",
                    rotation=rot, rotation_mode="anchor",
                    color=color(el) or "black", fontweight=weight, zorder=5)

    fig.savefig(png_path, dpi=dpi, facecolor="white")
    fig.savefig(pdf_path, format="pdf", facecolor="white")
    plt.close(fig)
    return {"renderer": "matplotlib", "pdf_mode": "vector", "scale": px_w / vb_w,
            "target_px": [px_w, px_h]}


def export_internal(svg_path, png_path, pdf_path, dpi, width_mm=None):
    meta = render_internal(svg_path, png_path, dpi, width_mm or 180.0)
    from PIL import Image
    img = Image.open(png_path).convert("RGB")
    img.save(pdf_path, "PDF", resolution=float(dpi))
    meta["pdf_mode"] = "raster"
    return meta


def _optimize_png(png_path: str, limit: int = 150_000) -> dict:
    """PNG 超过 limit 时降为自适应调色板并压缩；返回优化信息。"""
    from PIL import Image
    before = os.path.getsize(png_path)
    if before <= limit:
        return {"png_bytes_before": before, "png_optimized": False}
    with Image.open(png_path) as im:
        rgb = im.convert("RGB")
    for colors in (256, 192, 128, 96):
        tmp = png_path + ".tmp.png"
        rgb.convert("P", palette=Image.ADAPTIVE, colors=colors).save(
            tmp, optimize=True, compress_level=9, dpi=(300, 300))
        size = os.path.getsize(tmp)
        if size <= limit or colors == 96:
            os.replace(tmp, png_path)
            return {"png_bytes_before": before, "png_bytes_after": size,
                    "png_optimized": True, "palette_colors": colors}
        os.remove(tmp)
    return {"png_bytes_before": before, "png_optimized": False}


def export(svg_path, out_dir, stem="figure", dpi=300, width_mm=180.0):
    os.makedirs(out_dir, exist_ok=True)
    png_path = os.path.join(out_dir, f"{stem}.png")
    pdf_path = os.path.join(out_dir, f"{stem}.pdf")
    errors = []
    meta = None
    for fn in (export_cairosvg, export_matplotlib):
        try:
            meta = fn(svg_path, png_path, pdf_path, dpi, width_mm)
            break
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{fn.__name__}: {type(exc).__name__}: {exc}"[:180])
    if meta is None:
        meta = export_internal(svg_path, png_path, pdf_path, dpi)
        meta["fallback_reason"] = " | ".join(errors)[:300]

    with open(svg_path, encoding="utf-8") as fh:
        w, h = svg_size(fh.read())
    from PIL import Image
    # cairosvg/matplotlib 不写 pHYs；补写 DPI 元数据
    if meta.get("renderer") in ("cairosvg", "matplotlib"):
        with Image.open(png_path) as im:
            im.save(png_path, dpi=(dpi, dpi))
    opt = _optimize_png(png_path)
    meta.update(opt)
    if meta.get("png_optimized"):
        with Image.open(png_path) as im:
            im.save(png_path, dpi=(dpi, dpi))
    with Image.open(png_path) as im:
        meta["png_px"] = list(im.size)
        meta["png_dpi"] = [round(float(v), 2) for v in im.info.get("dpi", (0, 0))]
    px_w, px_h, _ = target_pixels(w, h, dpi, width_mm)
    meta["expected_px"] = [px_w, px_h]
    meta["viewBox"] = [w, h]
    meta["dpi"] = dpi
    meta["width_mm"] = width_mm
    meta["svg_bytes"] = os.path.getsize(svg_path)
    meta["png_bytes"] = os.path.getsize(png_path)
    meta["pdf_bytes"] = os.path.getsize(pdf_path)
    return meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stem", default="figure")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--width-mm", type=float, default=180.0)
    ap.add_argument("--meta", default="")
    args = ap.parse_args()
    meta = export(args.svg, args.out, args.stem, args.dpi, args.width_mm)
    if args.meta:
        with open(args.meta, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=2)
    print(json.dumps(meta, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
