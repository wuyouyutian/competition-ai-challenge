#!/usr/bin/env python3
"""spec.json -> 分层 SVG。

五个固定图层：background / entities / relations / labels / legend。
每个可见图元带 data-source（L<行号> 或 canvas），所有文字用 <text>。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import layout_plan
import scene

FONT = "'Noto Sans CJK SC','Source Han Sans SC','DejaVu Sans',sans-serif"
INK = "#1B1F24"
SUB = "#5A6472"
FRAME = "#3C4A5A"
GRID = "#E3E6EB"
PALETTE = ["#2F6DB3", "#C0392B", "#2E8B57", "#8E44AD",
           "#D68910", "#16788C", "#7F8C8D", "#B03A6D"]
TINT = {"#2F6DB3": "#EAF1F9", "#C0392B": "#FBECEA", "#2E8B57": "#E9F5EE",
        "#8E44AD": "#F3ECF7", "#D68910": "#FCF3E3", "#16788C": "#E6F2F5",
        "#7F8C8D": "#F1F3F4", "#B03A6D": "#F9EAF0"}
TYPE_COLOR = {"activation": "#2F6DB3", "inhibition": "#4B5563",
              "containment": "#6B7280", "sequence": "#8E44AD",
              "membership": "#D68910", "unknown": "#7F8C8D"}
TYPE_LABEL = {"activation": "促进/激活", "inhibition": "抑制", "containment": "包含",
              "sequence": "时序", "membership": "并列", "unknown": "未定"}


def esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def cjk(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef"


def text_w(s: str, size: float) -> float:
    w = 0.0
    for ch in s:
        w += size if cjk(ch) else size * 0.55
    return w


def wrap(s: str, size: float, max_w: float) -> list[str]:
    lines, cur = [], ""
    for ch in s:
        if text_w(cur + ch, size) > max_w and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines or [""]


def draw_title(out: list[str], spec: dict, w: float, source: str = "canvas") -> int:
    """标题按宽度折行，最多两行，超出以省略号收束；返回占用高度。"""
    title = spec["figure"].get("title") or ""
    if not title:
        return 0
    size = 28
    lines = wrap(title, size, w - 160)
    if len(lines) > 2:
        lines = lines[:2]
        lines[1] = lines[1][:-1] + "…"
    for i, ln in enumerate(lines):
        out.append(text_el(w / 2, 44 + i * 34, ln, size, "middle", INK, "bold",
                           source=source, role="title"))
    return 44 + (len(lines) - 1) * 34


def draw_caption(out: list[str], spec: dict, w: float, y: float, source: str = "L1") -> None:
    cap = (spec.get("caption") or "").strip()
    if not cap:
        return
    size = 15
    lines = wrap(cap, size, w - 120)
    if len(lines) > 2:
        lines = lines[:2]
        lines[1] = lines[1][:-1] + "…"
    for i, ln in enumerate(lines):
        out.append(text_el(w / 2, y + i * 20, ln, size, "middle", SUB,
                           source=source, role="caption"))


def svg_open(w: int, h: int) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}" font-family="{FONT}" role="img">',
        "<defs>",
    ]


def marker_defs() -> list[str]:
    out = []
    for i, color in enumerate(PALETTE):
        out.append(
            f'<marker id="act-{i}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="10" '
            f'markerHeight="10" orient="auto-start-reverse">'
            f'<path d="M0,0 L10,5 L0,10 z" fill="{color}" data-source="canvas"/></marker>')
        out.append(
            f'<marker id="inh-{i}" viewBox="0 0 12 12" refX="11" refY="6" markerWidth="12" '
            f'markerHeight="12" orient="auto-start-reverse">'
            f'<path d="M1,1 L1,11" stroke="{color}" stroke-width="2.4" fill="none" '
            f'data-source="canvas"/></marker>')
    return out


def color_index(color: str) -> int:
    return PALETTE.index(color) if color in PALETTE else 0


def text_el(x, y, s, size, anchor="middle", color=INK, weight="normal",
            source="canvas", role="label", extra="", span="") -> str:
    sp = f' data-span="{esc(span)}"' if span else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" '
            f'font-weight="{weight}" text-anchor="{anchor}" data-source="{esc(source)}"'
            f'{sp} data-role="{role}"{extra}>{esc(s)}</text>')


def rect_el(x, y, w, h, fill, stroke, sw=1.4, rx=6, source="canvas", role="shape",
            extra="", span="") -> str:
    sp = f' data-span="{esc(span)}"' if span else ""
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}" '
            f'data-source="{esc(source)}"{sp} data-role="{role}"{extra}/>')


def _span_of(source: dict | None) -> str:
    return str((source or {}).get("span_id") or "")


def _src_of(source: dict | None) -> str:
    source = source or {}
    if source.get("line"):
        return f"L{source.get('line')}"
    if source.get("line_start"):
        return f"L{source.get('line_start')}"
    return "canvas"


# ---------------------------------------------------------------- 机制图

def layout_mechanism(spec: dict) -> dict:
    """兼容旧 verify 的只读视图；真实布局在 layout_plan.build。"""
    plan = layout_plan.build(spec)
    return {"W": plan["canvas"]["width"], "H": plan["canvas"]["height"],
            "boxes": plan["boxes"], "levels": len({b.get("entity_id") for b in plan["boxes"].values()}),
            "cols": 0, "rows": 0, "plan": plan}


def _layout_mechanism_legacy(spec: dict) -> dict:
    """旧网格布局，仅保留作对照，不再进入渲染路径。"""
    ents = spec["entities"]
    W = spec["figure"]["canvas"]["width"]
    H = spec["figure"]["canvas"]["height"]
    ml, mr, mt, mb = 70, 70, 110, 150
    levels: dict[int, list] = {}
    for e in ents:
        levels.setdefault(int(e.get("level", 0)), []).append(e)
    n = max(levels) + 1 if levels else 1
    cols = min(max(n, 1), 6)
    rows = (n + cols - 1) // cols
    row_levels = [list(range(r * cols, min((r + 1) * cols, n))) for r in range(rows)]
    weights = [max(len(levels.get(i, [])), 1) for idxs in row_levels for i in idxs] if False else \
              [max((len(levels.get(i, [])) for i in idxs), default=1) for idxs in row_levels]
    avail = H - mt - mb
    total_w = sum(weights) or 1
    colw = (W - ml - mr) / cols
    boxw = max(90.0, min(230.0, colw * 0.8))
    boxes: dict[str, dict] = {}
    offset = mt
    for r, idxs in enumerate(row_levels):
        band = avail * weights[r] / total_w
        for col, lv in enumerate(idxs):
            group = levels.get(lv, [])
            k = len(group)
            gap = min(46.0, band / max(k, 1) * 0.22)
            boxh = min(104.0, (band - gap * (k + 1)) / max(k, 1))
            boxh = max(58.0, boxh)
            total = k * boxh + (k - 1) * gap
            top = offset + (band - total) / 2
            cx = ml + colw * col + colw / 2
            for i, e in enumerate(group):
                boxes[e["id"]] = {"x": cx - boxw / 2, "y": top + i * (boxh + gap),
                                  "w": boxw, "h": boxh}
        offset += band
    return {"W": W, "H": H, "boxes": boxes, "levels": n, "cols": cols, "rows": rows}


TYPE_CN = {"gene": "基因", "protein": "蛋白", "cell": "细胞",
           "compound": "化合物", "process": "过程", "other": ""}


def edge_geometry(a: dict, b: dict, idx: int, gap: int = 1, floor: float = 690.0) -> tuple[str, float, float]:
    """同列上下直连；相邻层前向走直线贝塞尔；跨层/反向/同层走底部回环。"""
    if abs(b["x"] - a["x"]) < 2 and b["y"] > a["y"] + a["h"] * 0.5:
        x1, y1 = a["x"] + a["w"] / 2, a["y"] + a["h"]
        x2, y2 = b["x"] + b["w"] / 2, b["y"]
        d = f"M{x1:.1f},{y1:.1f} L{x2:.1f},{y2:.1f}"
        return d, x1 + 10, (y1 + y2) / 2
    if gap == 1 and b["x"] > a["x"] + a["w"] * 0.5:
        x1, y1 = a["x"] + a["w"], a["y"] + a["h"] / 2
        x2, y2 = b["x"], b["y"] + b["h"] / 2
        dx = max(36.0, (x2 - x1) * 0.45)
        d = f"M{x1:.1f},{y1:.1f} C{x1 + dx:.1f},{y1:.1f} {x2 - dx:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
        return d, (x1 + x2) / 2, (y1 + y2) / 2 - 8
    x1, y1 = a["x"] + a["w"] / 2, a["y"] + a["h"]
    x2, y2 = b["x"] + b["w"] / 2, b["y"] + b["h"]
    drop = min(64.0 + 16.0 * (idx % 3), max(30.0, floor - max(y1, y2) - 18))
    d = (f"M{x1:.1f},{y1:.1f} C{x1:.1f},{y1 + drop:.1f} "
         f"{x2:.1f},{y2 + drop:.1f} {x2:.1f},{y2:.1f}")
    return d, (x1 + x2) / 2, max(y1, y2) + drop * 0.62


def render_mechanism(spec: dict) -> str:
    """C 层入口：布局由 LayoutPlan 决定，Scene 只负责出图。"""
    return scene.render_mechanism(spec)


def _render_mechanism_legacy(spec: dict) -> str:
    lay = layout_mechanism(spec)
    W, H = lay["W"], lay["H"]
    out = svg_open(W, H) + marker_defs() + ["</defs>"]

    out.append('<g id="layer-background" data-source="canvas">')
    out.append(rect_el(0, 0, W, H, "#FFFFFF", "#FFFFFF", sw=0, rx=0, source="canvas", role="canvas"))
    zones = spec.get("zones") or []
    if zones:
        names = {"extracellular": "膜外", "membrane": "膜上", "intracellular": "胞内", "nucleus": "核内"}
        tints = {"extracellular": "#F2F6FB", "membrane": "#F7F4EF",
                 "intracellular": "#F3F8F4", "nucleus": "#F6F3F9"}
        top, bottom = 96, H - 130
        band = (bottom - top) / len(zones)
        for i, z in enumerate(zones):
            y0 = top + i * band
            out.append(f'<rect x="40" y="{y0:.1f}" width="{W - 80:.1f}" height="{band - 6:.1f}" '
                       f'fill="{tints.get(z["zone"], "#F5F7FA")}" stroke="none" '
                       f'data-source="L{z["line"]}" data-role="zone"/>')
            out.append(text_el(52, y0 + 22, names.get(z["zone"], z["zone"]), 14, "start", SUB,
                               source=f'L{z["line"]}', role="zone-label"))
    out.append("</g>")

    out.append('<g id="layer-entities" data-source="canvas">')
    for e in spec["entities"]:
        b = lay["boxes"][e["id"]]
        color = PALETTE[color_index(color_for_entity(e, spec))]
        tint = TINT.get(color, "#F5F7FA")
        kind = e.get("type", "other")
        label = e.get("label", "")
        if kind in ("process", "phenotype"):
            rx, sw, stroke = b["h"] / 2, 0.0, "none"
        elif kind == "complex":
            rx, sw, stroke = 6, 3.0, FRAME
        elif label.endswith("酶") or label.lower().endswith("kinase"):
            rx, sw, stroke = 3, 2.0, FRAME
        else:
            rx, sw, stroke = 8, 2.0, FRAME
        out.append(rect_el(b["x"], b["y"], b["w"], b["h"], tint, stroke, sw=sw, rx=rx,
                           source=f"L{e['source']['line']}", role="entity",
                           extra=f' data-entity="{e["id"]}" data-certainty="{e.get("certainty","direct")}"'))
    out.append("</g>")

    out.append('<g id="layer-relations" data-source="canvas">')
    labels = []
    for i, r in enumerate(spec["relations"]):
        a, b = lay["boxes"].get(r["from"]), lay["boxes"].get(r["to"])
        if not a or not b:
            continue
        color = TYPE_COLOR.get(r["type"], "#7F8C8D")
        ci = color_index(color)
        src = f"L{r['source']['line']}"
        ea = next((e for e in spec["entities"] if e["id"] == r["from"]), {})
        eb = next((e for e in spec["entities"] if e["id"] == r["to"]), {})
        gap = abs(int(eb.get("level", 0)) - int(ea.get("level", 0)))
        d, lx, ly = edge_geometry(a, b, i, gap, floor=H - 120)
        dash = ' stroke-dasharray="6 4"' if r["type"] == "containment" else ""
        marker = ""
        if r["arrow"] == "normal":
            marker = f' marker-end="url(#act-{ci})"'
        elif r["arrow"] == "inhibition":
            marker = f' marker-end="url(#inh-{ci})"'
        out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.2"{dash}'
                   f' data-source="{src}" data-role="relation" data-rel="{r["id"]}"{marker}/>')
        labels.append((r, lx, ly))
    out.append("</g>")

    out.append('<g id="layer-labels" data-source="canvas">')
    draw_title(out, spec, W, source="L1" if spec["material"].get("lines") else "canvas")
    for e in spec["entities"]:
        b = lay["boxes"][e["id"]]
        size = 20
        maxw = b["w"] - 18
        lines = wrap(e["label"], size, maxw)
        if len(lines) * size * 1.25 > b["h"] - 18:
            size = 16
            lines = wrap(e["label"], size, maxw)
        lh = size * 1.25
        start = b["y"] + b["h"] / 2 - (len(lines) - 1) * lh / 2 + size * 0.35 - 4
        for i, ln in enumerate(lines):
            out.append(text_el(b["x"] + b["w"] / 2, start + i * lh, ln, size, "middle", INK,
                               source=f"L{e['source']['line']}", role="entity-label"))
        tcn = TYPE_CN.get(e.get("type", "other"), "")
        if tcn:
            out.append(text_el(b["x"] + b["w"] / 2, b["y"] + b["h"] - 8, tcn, 12, "middle", SUB,
                               source=f"L{e['source']['line']}", role="entity-type"))
    for r, mx, my in labels:
        label = r["verb"]
        tw = text_w(label, 17) + 12
        out.append(f'<rect x="{mx - tw / 2:.1f}" y="{my - 13:.1f}" width="{tw:.1f}" height="22" '
                   f'rx="5" fill="#FFFFFF" stroke="#FFFFFF" data-source="L{r["source"]["line"]}" '
                   f'data-role="label-bg"/>')
        out.append(text_el(mx, my + 3, label, 17, "middle", INK,
                           source=f"L{r['source']['line']}", role="relation-label"))
    out.append("</g>")

    out.append('<g id="layer-legend" data-source="canvas">')
    lx, ly = 70, H - 88
    out.append(text_el(lx, ly - 18, "图例", 16, "start", SUB, source="canvas", role="legend-title"))
    cx = lx
    for item in spec["legend"]:
        color = item["color"]
        if item["marker"] == "arrow":
            out.append(f'<line x1="{cx:.1f}" y1="{ly:.1f}" x2="{cx + 34:.1f}" y2="{ly:.1f}" '
                       f'stroke="{color}" stroke-width="2.2" data-source="L{item.get("line", 1)}" data-role="legend-mark"/>')
            if item["key"] == "inhibition":
                out.append(f'<line x1="{cx + 34:.1f}" y1="{ly - 6:.1f}" x2="{cx + 34:.1f}" y2="{ly + 6:.1f}" '
                           f'stroke="{color}" stroke-width="2.4" data-source="L{item.get("line", 1)}" data-role="legend-mark"/>')
            else:
                out.append(f'<polygon points="{cx + 34:.1f},{ly - 5:.1f} {cx + 44:.1f},{ly:.1f} '
                           f'{cx + 34:.1f},{ly + 5:.1f}" fill="{color}" data-source="L{item.get("line", 1)}" data-role="legend-mark"/>')
        else:
            out.append(rect_el(cx, ly - 8, 16, 16, color, color, sw=0, rx=3,
                               source=f"L{item.get('line', 1)}", role="legend-mark"))
        out.append(text_el(cx + 50, ly + 5, f'{item["label"]}（{item["count"]}）', 16, "start", INK,
                           source=f"L{item.get('line', 1)}", role="legend-label"))
        cx += 50 + text_w(f'{item["label"]}（{item["count"]}）', 16) + 34
    draw_caption(out, spec, W, H - 30, source="L1")
    out.append("</g>")
    out.append("</svg>")
    return "\n".join(out)


def color_for_entity(e: dict, spec: dict) -> str:
    for r in spec["relations"]:
        if r["from"] == e["id"]:
            return TYPE_COLOR.get(r["type"], PALETTE[0])
    return PALETTE[0]


# ---------------------------------------------------------------- 图表

def nice_ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    if hi <= lo:
        hi = lo + 1
    span = hi - lo
    raw = span / (n - 1)
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if span / step <= n:
            break
    start = math.floor(lo / step) * step
    ticks = []
    v = start
    while v <= hi + step * 0.5:
        ticks.append(round(v, 6))
        v += step
    return ticks


def render_chart(spec: dict) -> str:
    W = spec["figure"]["canvas"]["width"]
    H = spec["figure"]["canvas"]["height"]
    table = spec["data"]["table"]
    chart = spec["data"]["chart"]
    dom = chart.get("domain", {"y_min": 0, "y_max": 1})
    out = svg_open(W, H) + marker_defs() + ["</defs>"]
    ml, mr, mt, mb = 120, 200, 120, 100
    plot_w, plot_h = W - ml - mr, H - mt - mb

    columns = table.get("columns") or []
    rows = table.get("rows") or []
    lines = table.get("line_map") or list(range(2, len(rows) + 2))
    cells = (spec.get("data") or {}).get("cells") or []
    cell_map = {(c.get("row"), c.get("column")): c for c in cells}
    axis = (spec.get("data") or {}).get("axis_sources") or {}
    col_sources = axis.get("columns") or {}

    def cell_for(ri: int, column: str) -> dict | None:
        return cell_map.get((ri, column))

    def source_of_cell(ri: int, column: str, fallback_line: int | None = None) -> dict:
        cell = cell_for(ri, column)
        if cell and cell.get("source"):
            return dict(cell["source"])
        return {"line": fallback_line or 1}

    def axis_source(column: str) -> dict:
        src = dict(col_sources.get(column) or axis.get("header") or {})
        return src if src.get("line") else {"line": table.get("header_line") or 1}

    # ---- background / axes ----
    out.append('<g id="layer-background" data-source="canvas">')
    out.append(rect_el(0, 0, W, H, "#FFFFFF", "#FFFFFF", sw=0, rx=0, source="canvas", role="canvas"))
    ticks = nice_ticks(dom["y_min"], dom["y_max"], 5)
    lo, hi = ticks[0], ticks[-1]
    y_of = lambda v: mt + plot_h - (v - lo) / (hi - lo) * plot_h
    for t in ticks:
        out.append(f'<line x1="{ml}" y1="{y_of(t):.1f}" x2="{ml + plot_w}" y2="{y_of(t):.1f}" '
                   f'stroke="{GRID}" stroke-width="0.8" data-source="canvas" data-role="grid"/>')
    out.append(f'<line x1="{ml}" y1="{mt + plot_h}" x2="{ml + plot_w}" y2="{mt + plot_h}" '
               f'stroke="{FRAME}" stroke-width="1.4" data-source="canvas" data-role="axis"/>')
    out.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt + plot_h}" '
               f'stroke="{FRAME}" stroke-width="1.4" data-source="canvas" data-role="axis"/>')
    out.append("</g>")

    # ---- data marks ----
    out.append('<g id="layer-entities" data-source="canvas">')
    if chart["type"] == "bar":
        xi = columns.index(chart["x"])
        yi = columns.index(chart["y"])
        cats = chart["categories"]
        series = chart.get("legend_keys") or []
        slot = plot_w / max(len(cats), 1)
        n_ser = max(len(series), 1)
        bw = min(72.0 / n_ser, slot * 0.62 / n_ser) if series else min(72.0, slot * 0.62)
        for ri, (row, ln) in enumerate(zip(rows, lines)):
            if not row[xi] or row[xi] not in cats or not _isnum(row[yi]):
                continue
            v = float(row[yi])
            k = cats.index(row[xi])
            ser = ""
            if series and chart.get("series") in columns:
                si = columns.index(chart["series"])
                ser = str(row[si])
                sidx = series.index(ser) if ser in series else 0
                color = PALETTE[sidx % len(PALETTE)]
                offset = (sidx - (n_ser - 1) / 2) * bw
            else:
                color = PALETTE[k % len(PALETTE)]
                offset = 0.0
            x = ml + slot * k + slot / 2 + offset - bw / 2
            y = y_of(max(v, 0))
            h = abs(y_of(v) - y_of(0))
            src = source_of_cell(ri, chart["y"], ln)
            ser_attr = f' data-series="{esc(ser)}"' if ser else ""
            out.append(rect_el(x, y, bw, h, color, color, sw=0, rx=2,
                               source=_src_of(src), span=_span_of(src), role="bar",
                               extra=f' data-value="{v:g}" data-category="{esc(row[xi])}"'
                                     f'{ser_attr} data-row="{ri}" data-column="{esc(chart["y"])}"'))
    elif chart["type"] == "line":
        xi = columns.index(chart["x"])
        yi = columns.index(chart["y"])
        pts = []
        for ri, (row, ln) in enumerate(zip(rows, lines)):
            if not row[xi] or not row[yi] or not _isnum(row[xi]) or not _isnum(row[yi]):
                continue
            pts.append((float(row[xi]), float(row[yi]), ln, ri, row[xi]))
        if pts:
            xs = [p[0] for p in pts]
            xmin, xmax = min(xs), max(xs)
            spanx = (xmax - xmin) or 1.0
            px = lambda v: ml + (v - xmin) / spanx * plot_w
            first_src = source_of_cell(pts[0][3], chart["y"], pts[0][2])
            poly = " ".join(f"{px(p[0]):.1f},{y_of(p[1]):.1f}" for p in pts)
            out.append(f'<polyline points="{poly}" fill="none" stroke="{PALETTE[0]}" stroke-width="2.6" '
                       f'data-source="{_src_of(first_src)}" data-span="{_span_of(first_src)}" '
                       f'data-role="series"/>')
            for xv, yv, ln, ri, xraw in pts:
                src = source_of_cell(ri, chart["y"], ln)
                out.append(f'<circle cx="{px(xv):.1f}" cy="{y_of(yv):.1f}" r="5" '
                           f'fill="#FFFFFF" stroke="{PALETTE[0]}" stroke-width="2" '
                           f'data-source="{_src_of(src)}" data-span="{_span_of(src)}" data-role="point" '
                           f'data-value="{yv:g}" data-x="{xv:g}" data-category="{esc(xraw)}" '
                           f'data-row="{ri}" data-column="{esc(chart["y"])}"/>')
    else:  # heatmap
        xi = columns.index(chart["x"])
        si = columns.index(chart["series"])
        yi = columns.index(chart["y"])
        xs, ys = [], []
        for row in rows:
            if row[xi] not in xs:
                xs.append(row[xi])
            if row[si] not in ys:
                ys.append(row[si])
        cw, ch = plot_w / max(len(xs), 1), plot_h / max(len(ys), 1)
        vmin, vmax = dom["y_min"], dom["y_max"]
        for ri, (row, ln) in enumerate(zip(rows, lines)):
            if row[xi] not in xs or row[si] not in ys or not _isnum(row[yi]):
                continue
            v = float(row[yi])
            ci, rj = xs.index(row[xi]), ys.index(row[si])
            src = source_of_cell(ri, chart["y"], ln)
            out.append(rect_el(ml + ci * cw + 1, mt + rj * ch + 1, cw - 2, ch - 2,
                               heat_color(v, vmin, vmax), "none", sw=0, rx=2,
                               source=_src_of(src), span=_span_of(src), role="cell",
                               extra=f' data-value="{v:g}" data-x="{esc(row[xi])}" '
                                     f'data-series="{esc(row[si])}" data-row="{ri}" '
                                     f'data-column="{esc(chart["y"])}"'))
        for i, ylab in enumerate(ys):
            src = {}
            for k, row in enumerate(rows):
                if row[si] == ylab:
                    src = source_of_cell(k, chart["series"], lines[k] if k < len(lines) else 1)
                    break
            out.append(text_el(ml - 10, mt + i * ch + ch / 2 + 5, ylab, 15, "end", INK,
                               source=_src_of(src), span=_span_of(src), role="tick",
                               extra=f' data-axis="y-category" data-category="{esc(ylab)}"'))
        for i, xlab in enumerate(xs):
            src = {}
            for k, row in enumerate(rows):
                if row[xi] == xlab:
                    src = source_of_cell(k, chart["x"], lines[k] if k < len(lines) else 1)
                    break
            out.append(text_el(ml + i * cw + cw / 2, mt + plot_h + 22, xlab, 15, "middle", INK,
                               source=_src_of(src), span=_span_of(src), role="tick",
                               extra=f' data-axis="x-category" data-category="{esc(xlab)}"'))
    out.append("</g>")

    # ---- axis ticks / labels ----
    out.append('<g id="layer-relations" data-source="canvas">')
    for t in ticks:
        out.append(f'<line x1="{ml - 6}" y1="{y_of(t):.1f}" x2="{ml}" y2="{y_of(t):.1f}" '
                   f'stroke="{FRAME}" stroke-width="1.4" data-source="canvas" data-role="tick"/>')
    if chart["type"] == "bar":
        xi = columns.index(chart["x"])
        slot = plot_w / max(len(chart["categories"]), 1)
        for i, cat in enumerate(chart["categories"]):
            out.append(f'<line x1="{ml + slot * i + slot / 2:.1f}" y1="{mt + plot_h}" '
                       f'x2="{ml + slot * i + slot / 2:.1f}" y2="{mt + plot_h + 6}" '
                       f'stroke="{FRAME}" stroke-width="1.4" data-source="canvas" data-role="tick"/>')
    out.append("</g>")

    out.append('<g id="layer-labels" data-source="canvas">')
    draw_title(out, spec, W, source=_src_of(spec.get("figure", {}).get("title_source")))
    ysrc = axis_source(chart["y"])
    unit = chart.get("y_unit") or table["units"].get(chart["y"], "")
    ylabel = f'{chart.get("y_label") or chart["y"]}' + (f'（{unit}）' if unit else "")
    out.append(text_el(34, mt + plot_h / 2, ylabel, 17, "middle", INK,
                       source=_src_of(ysrc), span=_span_of(ysrc), role="axis-label",
                       extra=' data-axis="y"',
                       ) .replace(f'x="34.0"', f'x="34.0" transform="rotate(-90 34 {mt + plot_h / 2:.1f})"'))
    for t in ticks:
        out.append(text_el(ml - 12, y_of(t) + 5, f"{t:g}", 15, "end", SUB,
                           source="canvas", role="tick", extra=f' data-axis="y-tick" data-tick="{t:g}"'))
    xsrc = axis_source(chart["x"])
    xunit = chart.get("x_unit") or ""
    xlabel = f'{chart.get("x_label") or chart["x"]}' + (f'（{xunit}）' if xunit else "")
    out.append(text_el(ml + plot_w / 2, H - 48, xlabel, 17, "middle", INK,
                       source=_src_of(xsrc), span=_span_of(xsrc), role="axis-label",
                       extra=' data-axis="x"'))
    if chart["type"] != "heatmap":
        xi = columns.index(chart["x"])
        if chart["type"] == "bar":
            cats = chart["categories"]
            slot = plot_w / max(len(cats), 1)
            positions = [ml + slot * i + slot / 2 for i in range(len(cats))]
        else:
            # line: x labels at true numeric positions (v4 的等距槽位会掩盖不均匀 x）
            xs = sorted({float(r[xi]) for r in rows if _isnum(r[xi])})
            xmin, xmax = min(xs), max(xs)
            spanx = (xmax - xmin) or 1.0
            positions = [ml + (x - xmin) / spanx * plot_w for x in xs]
            cats = [f"{x:g}" for x in xs]
        for cat, xpos in zip(cats, positions):
            src = {}
            for k, row in enumerate(rows):
                if str(row[xi]) == str(cat):
                    src = source_of_cell(k, chart["x"], lines[k] if k < len(lines) else 1)
                    break
            out.append(text_el(xpos, mt + plot_h + 24, str(cat), 15, "middle", INK,
                               source=_src_of(src), span=_span_of(src), role="tick",
                               extra=f' data-axis="x-category" data-category="{esc(cat)}"'))
    if chart["type"] == "bar":
        yi = columns.index(chart["y"])
        cats = chart["categories"]
        series = chart.get("legend_keys") or []
        n_ser = max(len(series), 1)
        slot = plot_w / max(len(cats), 1)
        bw = min(72.0 / n_ser, slot * 0.62 / n_ser) if series else min(72.0, slot * 0.62)
        for ri, (row, ln) in enumerate(zip(rows, lines)):
            if row[xi] not in cats or not _isnum(row[yi]):
                continue
            v = float(row[yi])
            offset = 0.0
            ser = ""
            if series and chart.get("series") in columns:
                si = columns.index(chart["series"])
                ser = str(row[si])
                sidx = series.index(ser) if ser in series else 0
                offset = (sidx - (n_ser - 1) / 2) * bw
            x = ml + slot * cats.index(row[xi]) + slot / 2 + offset
            src = source_of_cell(ri, chart["y"], ln)
            ser_attr = f' data-series="{esc(ser)}"' if ser else ""
            out.append(text_el(x, y_of(max(v, 0)) - 8, f"{v:g}", 14, "middle", SUB,
                               source=_src_of(src), span=_span_of(src), role="value-label",
                               extra=f' data-value="{v:g}" data-category="{esc(row[xi])}"'
                                     f'{ser_attr} data-row="{ri}" data-column="{esc(chart["y"])}"'))
    elif chart["type"] == "line":
        xi = columns.index(chart["x"])
        yi = columns.index(chart["y"])
        for ri, (row, ln) in enumerate(zip(rows, lines)):
            if not (_isnum(row[xi]) and _isnum(row[yi])):
                continue
            xv, yv = float(row[xi]), float(row[yi])
            xs = [float(r[xi]) for r in rows if _isnum(r[xi])]
            xmin, xmax = min(xs), max(xs)
            spanx = (xmax - xmin) or 1.0
            xpos = ml + (xv - xmin) / spanx * plot_w
            src = source_of_cell(ri, chart["y"], ln)
            out.append(text_el(xpos, y_of(yv) - 12, f"{yv:g}", 14, "middle", SUB,
                               source=_src_of(src), span=_span_of(src), role="value-label",
                               extra=f' data-value="{yv:g}" data-x="{xv:g}" data-category="{esc(row[xi])}"'
                                     f' data-row="{ri}" data-column="{esc(chart["y"])}"'))
    out.append("</g>")

    # ---- legend ----
    out.append('<g id="layer-legend" data-source="canvas">')
    lx, ly = ml + plot_w + 30, mt + 10
    legend_title_src = axis.get("header") or {"line": table.get("header_line") or 1}
    out.append(text_el(lx, ly, "图例", 16, "start", SUB,
                       source=_src_of(legend_title_src), span=_span_of(legend_title_src),
                       role="legend-title"))
    for i, item in enumerate(spec["legend"]):
        yy = ly + 30 + i * 28
        src = item.get("source") or {"line": item.get("line", 1)}
        key = str(item.get("key", ""))
        out.append(rect_el(lx, yy - 11, 16, 16, item["color"], item["color"], sw=0, rx=3,
                           source=_src_of(src), span=_span_of(src), role="legend-mark",
                           extra=f' data-key="{esc(key)}" data-marker="swatch" '
                                 f'data-line-style="solid" data-count="{item.get("count", 0)}"'))
        out.append(text_el(lx + 24, yy + 2, f'{item["label"]}（{item.get("count", 0)}）', 15, "start", INK,
                           source=_src_of(src), span=_span_of(src), role="legend-label",
                           extra=f' data-key="{esc(key)}" data-count="{item.get("count", 0)}"'))
    if chart["type"] == "heatmap":
        bx, by, bw, bh = lx, ly + 26 + len(spec["legend"]) * 28 + 14, 18, 150
        for i in range(50):
            v = dom["y_min"] + (dom["y_max"] - dom["y_min"]) * i / 49
            out.append(rect_el(bx + i * bw / 50, by, bw / 50 + 0.6, bh, heat_color(v, dom["y_min"], dom["y_max"]),
                               "none", sw=0, rx=0, source="canvas", role="colorbar"))
        out.append(text_el(bx, by + bh + 18, f'{dom["y_min"]:g}', 13, "start", SUB,
                           source="canvas", role="tick", extra=' data-axis="colorbar-min"'))
        out.append(text_el(bx, by + bh + 40, f'{dom["y_max"]:g}', 13, "start", SUB,
                           source="canvas", role="tick", extra=' data-axis="colorbar-max"'))
    draw_caption(out, spec, W, H - 24, source=_src_of(spec.get("caption_source")))
    out.append("</g>")
    out.append("</svg>")
    return "\n".join(out)


def _isnum(s: str) -> bool:
    try:
        float(s)
        return True
    except (TypeError, ValueError):
        return False


def heat_color(v: float, lo: float, hi: float) -> str:
    if hi <= lo:
        t = 0.5
    else:
        t = max(0.0, min(1.0, (v - lo) / (hi - lo)))
    a = (244, 248, 252)
    b = (47, 109, 179)
    rgb = tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return "#%02X%02X%02X" % rgb


# ---------------------------------------------------------------- 入口

def build(spec: dict) -> str:
    kind = spec["figure"]["kind"]
    if kind == "chart" or spec.get("material_type") == "data_table":
        return render_chart(spec)
    return render_mechanism(spec)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    with open(args.spec, encoding="utf-8") as fh:
        spec = json.load(fh)
    svg = build(spec)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(svg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
