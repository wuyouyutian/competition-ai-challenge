#!/usr/bin/env python3
"""把图规格渲染为分层可编辑 SVG（v2：六层、italic 基因、语义端点、按行图例）。"""
from __future__ import annotations

import os

W, H = 1200, 840
INK, SUB, FRAME = "#1F2937", "#6B7280", "#374151"
EDGE_COLOR = {"activation": "#2F6DB3", "inhibition": "#4B5563",
              "phosphorylation": "#B45309", "ubiquitination": "#7C3AED",
              "binding": "#6B7280", "recruitment": "#0F766E",
              "transport": "#0369A1", "containment": "#9CA3AF"}
EVIDENCE_WIDTH = {"inferred": 1.6, "direct": 2.2, "strong": 2.8}
BAND = {"extracellular": ("#F2F6FB", "膜外"), "membrane": ("#F7F4EF", "膜上"),
        "intracellular": ("#F3F8F4", "胞内"), "nucleus": ("#F6F3F9", "核内")}
TYPE_CN = {"gene": "基因", "protein": "蛋白", "complex": "复合物",
           "family": "家族", "process": "过程"}
EDGE_CN = {"activation": "激活", "inhibition": "抑制",
           "phosphorylation": "磷酸化", "ubiquitination": "泛素化",
           "binding": "结合", "recruitment": "募集",
           "transport": "转运", "containment": "包含"}


SIZE_MIN = 0.78
SIZE_MAX = 1.00


def _source_line(src: dict | int | None, default: int = 1) -> int:
    try:
        if isinstance(src, int):
            return src or default
        return int((src or {}).get("line") or default)
    except (TypeError, ValueError):
        return default


def entity_size_scale(spec: dict, e: dict) -> float:
    """Node scale for size=表达量; entities without a value use the neutral midpoint."""
    size_enc = (spec.get("encodings") or {}).get("size")
    if not size_enc:
        return 1.0
    smap = size_enc.get("map") or {}
    v = smap.get(e.get("core") or e.get("label"))
    if v is None:
        v = 0.5
    v = max(0.0, min(1.0, float(v)))
    return SIZE_MIN + (SIZE_MAX - SIZE_MIN) * v


def build_legend(spec: dict) -> list[dict]:
    """Stable legend items, also used by verify.py for rendered-style checks."""
    items = []
    seen = []
    enc_src = spec.get("encoding_source") or {}
    for ed in spec.get("edges", []):
        t = ed["type"]
        if t not in seen:
            seen.append(t)
            items.append({"key": f"edge:{t}", "kind": "edge", "label": EDGE_CN.get(t, t),
                          "color": EDGE_COLOR.get(t, "#6B7280"),
                          "line_width": 2.4, "line_style": "solid",
                          "source_line": _source_line(ed.get("source"), 1)})
    enc = spec.get("encodings", {})
    if enc.get("color"):
        c = enc["color"]
        src_line = _source_line(enc_src.get("color"), 1)
        for k, v, cn in (("low", 0.0, "低"), ("mid", 0.5, "中"), ("high", 1.0, "高")):
            items.append({"key": f"color:{k}", "kind": "color", "label": f"表达量 {cn}",
                          "color": lerp("#DCE9F7", "#1F4E79", v),
                          "source_line": src_line})
        items.append({"key": "color:range", "kind": "text",
                      "label": f'表达量范围 {c["min"]:g}–{c["max"]:g}',
                      "source_line": src_line})
    if enc.get("size"):
        src_line = _source_line(enc_src.get("size"), 1)
        items.append({"key": "size:title", "kind": "text", "label": "节点大小=表达量",
                      "source_line": src_line})
        for k, v, cn in (("low", 0.0, "低"), ("mid", 0.5, "中"), ("high", 1.0, "高")):
            items.append({"key": f"size:{k}", "kind": "size", "label": f"表达量 {cn}",
                          "node_scale": round(SIZE_MIN + (SIZE_MAX - SIZE_MIN) * v, 3),
                          "source_line": src_line})
    if enc.get("significance"):
        items.append({"key": "significance", "kind": "text",
                      "label": "边框=显著性（***/**/*）",
                      "source_line": _source_line(enc_src.get("significance"), 1)})
    if enc.get("time"):
        items.append({"key": "time", "kind": "text", "label": "虚线框=时间点",
                      "source_line": _source_line(enc_src.get("time"), 1)})
    if enc.get("width"):
        src_line = _source_line(enc_src.get("width"), 1)
        items.append({"key": "width:title", "kind": "text", "label": "线宽=证据强度",
                      "source_line": src_line})
        for ev in enc["width"].get("values", []):
            items.append({"key": f"width:{ev}", "kind": "width",
                          "label": f"证据 {ev}",
                          "line_width": EVIDENCE_WIDTH.get(ev, 2.2),
                          "color": "#374151", "source_line": src_line})
    return items

def esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def tw(s: str, size: float) -> float:
    return sum(size if ord(c) > 127 else size * 0.56 for c in s)


def lerp(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{int(x + (y - x) * t):02X}" for x, y in zip(a, b))


def markers() -> list[str]:
    out = ['<defs>']
    for key, color in EDGE_COLOR.items():
        cid = color.lstrip("#")
        out.append(f'<marker id="m-{cid}" viewBox="0 0 10 10" refX="9" refY="5" '
                   f'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                   f'<path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>')
    out.append('</defs>')
    return out


def layout(spec: dict, height: int = H) -> dict:
    levels = spec["layout"]["levels"]
    comps = spec["compartments"]
    n_band = len(comps)
    top, bottom = 100, 670  # fixed band area; extra height is reserved for legend
    band_h = (bottom - top) / n_band
    n_lev = max(levels.values()) + 1 if levels else 1
    col_w = min(210, (W - 200) / max(n_lev, 1))
    boxes = {}
    per = {}
    counts = {}
    for e in spec["entities"]:
        key = (levels.get(e["id"], 0), e["compartment"])
        counts[key] = counts.get(key, 0) + 1
    for e in spec["entities"]:
        key = (levels.get(e["id"], 0), e["compartment"])
        idx = per.get(key, 0)
        n = counts[key]
        per[key] = idx + 1
        band = comps.index(e["compartment"]) if e["compartment"] in comps else 0
        y = top + band * band_h + band_h / 2 + (idx - (n - 1) / 2) * 74
        x = 110 + levels.get(e["id"], 0) * col_w
        scale = entity_size_scale(spec, e)
        w, h = 150 * scale, 62 * scale
        cx = x + 75
        boxes[e["id"]] = {"x": cx - w / 2, "y": y - h / 2, "w": w, "h": h,
                          "cx": cx, "cy": y, "scale": scale}
    return {"boxes": boxes, "top": top, "band_h": band_h, "comps": comps}


def _item_width(item: dict) -> float:
    if item["kind"] == "edge":
        return 48 + tw(item["label"], 13) + 40
    if item["kind"] == "color":
        return 30 + tw(item["label"], 13) + 40
    if item["kind"] == "width":
        return 48 + tw(item["label"], 13) + 40
    if item["kind"] == "size":
        return 30 + tw(item["label"], 13) + 40
    return tw(item["label"], 13) + 50


def _legend_rows(items: list[dict]) -> list[list[dict]]:
    # One item per row.  This is deliberately conservative: a biological
    # legend is easier to audit when every swatch has its own line.
    return [[item] for item in items]


def render(spec: dict) -> str:
    items = spec.get("legend_items") or build_legend(spec)
    rows = _legend_rows(items)
    H = 840 + max(0, len(rows) - 1) * 28
    lay = layout(spec, H)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
           f'viewBox="0 0 {W} {H}" font-family="Noto Sans CJK SC, Source Han Sans SC, sans-serif">']
    out += markers()

    # 1 背景
    out.append('<g id="layer-background" data-source="canvas">')
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF" data-source="canvas"/>')
    out.append("</g>")

    # 2 区室
    out.append('<g id="layer-compartments" data-source="canvas">')
    for i, z in enumerate(lay["comps"]):
        fill, name = BAND.get(z, ("#F5F7FA", z))
        y = lay["top"] + i * lay["band_h"]
        out.append(f'<rect x="40" y="{y:.1f}" width="{W-80}" height="{lay["band_h"]-6:.1f}" '
                   f'fill="{fill}" stroke="none" data-source="canvas" data-role="compartment"/>')
        out.append(f'<text x="52" y="{y+22:.1f}" font-size="14" fill="{SUB}" '
                   f'data-source="canvas">{name}</text>')
    times = (spec.get("encodings", {}).get("time", {}) or {}).get("groups") or {}
    grouped = {}
    for e in spec["entities"]:
        if e["label"] in times:
            grouped.setdefault(str(times[e["label"]]), []).append(e)
    for tval, members in grouped.items():
        bs = [lay["boxes"][e["id"]] for e in members]
        x0 = min(b["x"] for b in bs) - 12
        y0 = min(b["y"] for b in bs) - 12
        x1 = max(b["x"] + b["w"] for b in bs) + 12
        y1 = max(b["y"] + b["h"] for b in bs) + 12
        out.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{x1-x0:.1f}" height="{y1-y0:.1f}" '
                   f'rx="10" fill="none" stroke="#6B7280" stroke-dasharray="6 4" '
                   f'data-source="canvas" data-role="time-group"/>')
        out.append(f'<text x="{x0:.1f}" y="{y0-5:.1f}" font-size="12" fill="{SUB}" '
                   f'data-source="canvas">t={tval}</text>')
    out.append("</g>")

    # 3 实体
    out.append('<g id="layer-entities" data-source="canvas">')
    for e in spec["entities"]:
        b = lay["boxes"][e["id"]]
        v = (spec.get("encodings", {}).get("color", {}).get("map", {}) or {}).get(
            e.get("core") or e["label"], 0.5)
        fill = lerp("#DCE9F7", "#1F4E79", float(v))
        stroke = "#1F4E79" if e["type"] in ("complex", "family") else FRAME
        sw = 3.0 if e["type"] in ("complex", "family") else 1.8
        sig = (spec.get("encodings", {}).get("significance", {}) or {}).get("width", {}) or {}
        sw = sig.get(e["label"], sw)
        out.append(f'<rect x="{b["x"]:.1f}" y="{b["y"]:.1f}" width="{b["w"]}" height="{b["h"]}" '
                   f'rx="{b["h"]/2 if e["type"]=="process" else 8}" fill="{fill}" stroke="{stroke}" '
                   f'stroke-width="{sw}" data-source="L{e["source"]["line"]}" data-role="entity" '
                   f'data-entity="{e["id"]}" data-type="{e["type"]}" '
                   f'data-node-scale="{b["scale"]:.3f}" '
                   f'data-compartment="{e["compartment"]}"/>')
    out.append("</g>")

    # 4 关系
    out.append('<g id="layer-relations" data-source="canvas">')
    labels = []
    for ed in spec["edges"]:
        a, b = lay["boxes"].get(ed["from"]), lay["boxes"].get(ed["to"])
        if not a or not b:
            continue
        color = EDGE_COLOR.get(ed["type"], "#6B7280")
        cid = color.lstrip("#")
        width = EVIDENCE_WIDTH.get(ed["evidence"], 2.2)
        dash = ' stroke-dasharray="7 4"' if ed["evidence"] == "inferred" else ""
        feedback = ed["id"] in spec["layout"]["feedback_edges"]
        if feedback:
            d = (f'M{a["x"]+a["w"]:.1f},{a["cy"]:.1f} C{W-70},{a["cy"]:.1f} '
                 f'{W-70},{b["cy"]:.1f} {b["x"]+b["w"]:.1f},{b["cy"]:.1f}')
            lx, ly = W - 85, (a["cy"] + b["cy"]) / 2
            dash = ' stroke-dasharray="7 4"'
        else:
            d = (f'M{a["cx"]:.1f},{a["y"]+a["h"]:.1f} C{a["cx"]:.1f},{(a["cy"]+b["cy"])/2:.1f} '
                 f'{b["cx"]:.1f},{(a["cy"]+b["cy"])/2:.1f} {b["cx"]:.1f},{b["y"]:.1f}')
            lx, ly = (a["cx"] + b["cx"]) / 2, (a["cy"] + b["cy"]) / 2
        end = ""
        if ed["type"] in ("activation", "phosphorylation", "ubiquitination",
                          "recruitment", "transport"):
            end = f' marker-end="url(#m-{cid})"'
        out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"{dash}{end} '
                   f'data-source="L{ed["source"]["line"]}" data-role="relation" '
                   f'data-rel="{ed["id"]}" data-rel-type="{ed["type"]}" '
                   f'data-evidence="{ed["evidence"]}"/>')
        if ed["type"] == "inhibition":
            out.append(f'<line x1="{b["cx"]-8:.1f}" y1="{b["y"]:.1f}" x2="{b["cx"]+8:.1f}" '
                       f'y2="{b["y"]:.1f}" stroke="{color}" stroke-width="3" '
                       f'data-source="L{ed["source"]["line"]}" data-role="tbar"/>')
        if ed["type"] == "binding":
            for cx, cy in ((a["cx"], a["y"] + a["h"]), (b["cx"], b["y"])):
                out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="{color}" '
                           f'data-source="L{ed["source"]["line"]}" data-role="bind-dot"/>')
        labels.append((ed, lx, ly, feedback))
    out.append("</g>")

    # 5 文本与标注
    out.append('<g id="layer-labels" data-source="canvas">')
    out.append(f'<text x="{W/2}" y="42" font-size="24" font-weight="bold" text-anchor="middle" '
               f'fill="{INK}" data-source="L1">{esc(spec["title"] or "机制示意图")}</text>')
    for e in spec["entities"]:
        b = lay["boxes"][e["id"]]
        style = ' font-style="italic"' if e["italic"] else ""
        prefix = (f'<tspan font-size="11" font-style="normal" fill="{SUB}">{e["species"]}</tspan>'
                  if e.get("species") else "")
        size = 16
        out.append(f'<text x="{b["cx"]:.1f}" y="{b["cy"]-4:.1f}" font-size="{size}"{style} '
                   f'text-anchor="middle" fill="#FFFFFF" data-source="L{e["source"]["line"]}" '
                   f'data-role="entity-label" data-entity="{e["id"]}">{prefix}{esc(e["core"])}</text>')
        out.append(f'<text x="{b["cx"]:.1f}" y="{b["cy"]+14:.1f}" font-size="11" '
                   f'text-anchor="middle" fill="#E5E7EB" data-source="L{e["source"]["line"]}" '
                   f'data-role="entity-type">{TYPE_CN.get(e["type"], "未定")}</text>')
        if e["type"] == "undetermined":
            out.append(f'<text x="{b["x"]+b["w"]-10:.1f}" y="{b["y"]+14:.1f}" font-size="14" '
                       f'text-anchor="middle" fill="#B91C1C" data-source="L{e["source"]["line"]}" '
                       f'data-role="type-unknown">?</text>')
    for ed, lx, ly, feedback in labels:
        label = ed["label"] + ("（反馈）" if feedback else "")
        w = tw(label, 13) + 10
        out.append(f'<rect x="{lx-w/2:.1f}" y="{ly-11:.1f}" width="{w:.1f}" height="19" rx="4" '
                   f'fill="#FFFFFF" data-source="L{ed["source"]["line"]}" data-role="label-bg"/>')
        out.append(f'<text x="{lx:.1f}" y="{ly+3:.1f}" font-size="13" text-anchor="middle" '
                   f'fill="{INK}" data-source="L{ed["source"]["line"]}" '
                   f'data-role="relation-label">{esc(label)}</text>')
    out.append("</g>")

    # 6 图例（关系类型 + 数据编码；按宽度换行，绝不横向裁切）
    legend_top = 700
    max_right = 70 + tw("图例", 15)
    for row in rows:
        xright = 70 + sum(_item_width(it) for it in row)
        max_right = max(max_right, xright)
    bbox_top = legend_top - 44
    bbox_bottom = legend_top + max(0, len(rows) - 1) * 28 + 8
    out.append(f'<g id="layer-legend" data-source="canvas" data-legend-rows="{len(rows)}" '
               f'data-legend-bbox="70,{bbox_top:.1f},{max_right:.1f},{bbox_bottom:.1f}">')
    out.append(f'<text x="70" y="{legend_top-28}" font-size="15" fill="{SUB}" '
               f'data-source="canvas" data-role="legend-title">图例</text>')
    for ri, row in enumerate(rows):
        ly = legend_top + ri * 28
        cx = 70
        for item in row:
            key = esc(item["key"])
            src_line = _source_line(item.get("source_line"), 1)
            src = f"L{src_line}"
            if item["kind"] == "edge":
                color = item["color"]
                out.append(f'<line x1="{cx}" y1="{ly}" x2="{cx+38}" y2="{ly}" stroke="{color}" '
                           f'stroke-width="{item["line_width"]}" data-source="{src}" '
                           f'data-role="legend-mark" data-legend-key="{key}" '
                           f'data-legend-color="{color}" data-legend-width="{item["line_width"]}"/>')
                out.append(f'<text x="{cx+48}" y="{ly+5}" font-size="13" fill="{INK}" '
                           f'data-source="{src}" data-role="legend-text">{esc(item["label"])}</text>')
                cx += _item_width(item)
            elif item["kind"] == "color":
                out.append(f'<rect x="{cx}" y="{ly-8}" width="22" height="16" rx="3" '
                           f'fill="{item["color"]}" data-source="{src}" '
                           f'data-role="legend-swatch" data-legend-key="{key}" '
                           f'data-legend-color="{item["color"]}"/>')
                out.append(f'<text x="{cx+30}" y="{ly+5}" font-size="13" fill="{INK}" '
                           f'data-source="{src}" data-role="legend-text">{esc(item["label"])}</text>')
                cx += _item_width(item)
            elif item["kind"] == "size":
                scale = float(item.get("node_scale", 1.0))
                side = 8 + 8 * scale
                x = cx + 11 - side / 2
                y = ly - side / 2
                out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{side:.1f}" height="{side:.1f}" '
                           f'rx="3" fill="#1F4E79" data-source="{src}" '
                           f'data-role="size-sample" data-legend-key="{key}" '
                           f'data-node-scale="{scale:.3f}"/>')
                out.append(f'<text x="{cx+30}" y="{ly+5}" font-size="13" fill="{INK}" '
                           f'data-source="{src}" data-role="legend-text">{esc(item["label"])}</text>')
                cx += _item_width(item)
            elif item["kind"] == "width":
                out.append(f'<line x1="{cx}" y1="{ly}" x2="{cx+38}" y2="{ly}" '
                           f'stroke="{item["color"]}" stroke-width="{item["line_width"]}" '
                           f'data-source="{src}" data-role="width-sample" data-legend-key="{key}" '
                           f'data-legend-width="{item["line_width"]}"/>')
                out.append(f'<text x="{cx+48}" y="{ly+5}" font-size="13" fill="{INK}" '
                           f'data-source="{src}" data-role="legend-text">{esc(item["label"])}</text>')
                cx += _item_width(item)
            else:
                out.append(f'<text x="{cx}" y="{ly+5}" font-size="13" fill="{INK}" '
                           f'data-source="{src}" data-role="legend-text" data-legend-key="{key}">'
                           f'{esc(item["label"])}</text>')
                cx += _item_width(item)
    out.append(f'<text x="{W/2}" y="{H-34}" font-size="13" text-anchor="middle" fill="{SUB}" '
               f'data-source="L1" data-role="caption">{esc(spec["caption"])}</text>')
    out.append("</g>")
    out.append("</svg>")
    return "\n".join(out)


def save(spec: dict, path: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    text = render(spec)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


if __name__ == "__main__":
    import sys
    from parse_case import load
    spec = load(sys.argv[1])
    print(save(spec, sys.argv[2] if len(sys.argv) > 2 else "/tmp/figure.svg"))
