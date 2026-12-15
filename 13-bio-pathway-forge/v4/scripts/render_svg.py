#!/usr/bin/env python3
"""把图规格渲染为分层可编辑 SVG（v2：六层、italic 基因、语义端点、按行图例）。"""
from __future__ import annotations

import json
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


def src_ref(src: dict | int | None, default: int = 1) -> str:
    """data-source value: L<line> when a line exists, else the provenance tag."""
    if isinstance(src, dict):
        line = src.get("line")
        if line:
            try:
                return f"L{int(line)}"
            except (TypeError, ValueError):
                pass
        if src.get("provenance"):
            return str(src["provenance"])
    if isinstance(src, int) and src:
        return f"L{src}"
    return f"L{default}"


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

    def sr(src):
        line = _source_line(src, 1)
        return {"source_line": line, "source_ref": src_ref(src, line)}

    for ed in spec.get("edges", []):
        t = ed["type"]
        if t not in seen:
            seen.append(t)
            items.append({"key": f"edge:{t}", "kind": "edge", "label": EDGE_CN.get(t, t),
                          "color": EDGE_COLOR.get(t, "#6B7280"),
                          "line_width": 2.4, "line_style": "solid",
                          **sr(ed.get("source"))})
    enc = spec.get("encodings", {})
    if enc.get("color"):
        c = enc["color"]
        s = sr(enc_src.get("color"))
        for k, v, cn in (("low", 0.0, "低"), ("mid", 0.5, "中"), ("high", 1.0, "高")):
            items.append({"key": f"color:{k}", "kind": "color", "label": f"表达量 {cn}",
                          "color": lerp("#DCE9F7", "#1F4E79", v), **s})
        items.append({"key": "color:range", "kind": "text",
                      "label": f'表达量范围 {c["min"]:g}–{c["max"]:g}', **s})
    if enc.get("size"):
        s = sr(enc_src.get("size"))
        items.append({"key": "size:title", "kind": "text", "label": "节点大小=表达量", **s})
        for k, v, cn in (("low", 0.0, "低"), ("mid", 0.5, "中"), ("high", 1.0, "高")):
            items.append({"key": f"size:{k}", "kind": "size", "label": f"表达量 {cn}",
                          "node_scale": round(SIZE_MIN + (SIZE_MAX - SIZE_MIN) * v, 3), **s})
    if enc.get("significance"):
        items.append({"key": "significance", "kind": "text",
                      "label": "边框=显著性（***/**/*）",
                      **sr(enc_src.get("significance"))})
    if enc.get("time"):
        items.append({"key": "time", "kind": "text", "label": "虚线框=时间点",
                      **sr(enc_src.get("time"))})
    if enc.get("width"):
        s = sr(enc_src.get("width"))
        items.append({"key": "width:title", "kind": "text", "label": "线宽=证据强度", **s})
        for ev in enc["width"].get("values", []):
            items.append({"key": f"width:{ev}", "kind": "width",
                          "label": f"证据 {ev}",
                          "line_width": EVIDENCE_WIDTH.get(ev, 2.2),
                          "color": "#374151", **s})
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


def rel_luminance(color: str) -> float:
    """WCAG relative luminance of #RRGGBB."""
    c = [int(color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    lin = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast_ratio(c1: str, c2: str) -> float:
    a, b = rel_luminance(c1), rel_luminance(c2)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def label_ink(fill: str) -> str:
    """Pick white or black text so contrast against the entity fill is >= 4.5."""
    white = contrast_ratio(fill, "#FFFFFF")
    if white >= 4.5:
        return "#FFFFFF"
    black = contrast_ratio(fill, "#000000")
    if black >= 4.5:
        return "#000000"
    # Fallback: whichever is stronger (should not happen for the data ramp).
    return "#FFFFFF" if white >= black else "#000000"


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
    """Compartment bands with dynamic column width and vertical capacity.

    - col_w = min(210, 1000/n_lev); when the column is narrower than the
      150px base box, base_w/base_h shrink proportionally (size encoding keeps
      its relative scale).
    - a band grows when one (level, compartment) cell holds more boxes than
      floor(band_h/74) fits.
    """
    levels = spec["layout"]["levels"]
    comps = spec["compartments"]
    n_band = max(1, len(comps))
    top, bottom = 100, 670  # base band area; extra height is for grown bands
    base_band_h = (bottom - top) / n_band
    n_lev = max(levels.values()) + 1 if levels else 1
    col_w = min(210.0, (W - 200) / max(n_lev, 1))
    base_w = min(150.0, max(40.0, col_w - 20.0))
    base_h = base_w * 62.0 / 150.0

    counts = {}
    for e in spec["entities"]:
        key = (levels.get(e["id"], 0), e["compartment"])
        counts[key] = counts.get(key, 0) + 1
    cap_base = max(1, int(base_band_h // 74))
    band_heights = {}
    for c in comps:
        need = max([n for (lev, cc), n in counts.items() if cc == c] or [0])
        band_heights[c] = (need * 74 + 8.0) if need > cap_base else base_band_h
    band_tops = {}
    y = top
    for c in comps:
        band_tops[c] = y
        y += band_heights[c]
    total_bottom = y

    boxes = {}
    per = {}
    for e in spec["entities"]:
        key = (levels.get(e["id"], 0), e["compartment"])
        idx = per.get(key, 0)
        n = counts[key]
        per[key] = idx + 1
        c = e["compartment"] if e["compartment"] in comps else comps[0]
        yc = band_tops[c] + band_heights[c] / 2.0 + (idx - (n - 1) / 2.0) * 74
        x = 110 + levels.get(e["id"], 0) * col_w
        scale = entity_size_scale(spec, e)
        w, h = base_w * scale, base_h * scale
        cx = x + base_w / 2.0
        boxes[e["id"]] = {"x": cx - w / 2, "y": yc - h / 2, "w": w, "h": h,
                          "cx": cx, "cy": yc, "scale": scale}
    return {"boxes": boxes, "top": top, "band_h": base_band_h,
            "band_heights": band_heights, "band_tops": band_tops,
            "bottom": total_bottom, "comps": comps,
            "col_w": col_w, "base_w": base_w, "base_h": base_h}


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
    lay = layout(spec)
    legend_top = max(700.0, lay["bottom"] + 30.0)
    H = int(round(legend_top + 140 + max(0, len(rows) - 1) * 28))
    fixed = spec.get("fixed_boxes") or {}
    for fid, fb in fixed.items():
        if fid in lay["boxes"]:
            lay["boxes"][fid] = fb
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
           f'viewBox="0 0 {W} {H}" font-family="Noto Sans CJK SC, Source Han Sans SC, sans-serif">']
    meta = {"schema": "bio-pathway-forge/spec-meta/1",
            "title": spec.get("title", ""),
            "metrics": spec.get("metrics") or {},
            "metric_sources": spec.get("metric_sources") or {},
            "encoding_source": spec.get("encoding_source") or {},
            "aliases": spec.get("aliases") or {},
            "alias_sources": spec.get("alias_sources") or {},
            "missing": spec.get("missing") or [],
            "compartment_conflicts": spec.get("compartment_conflicts") or []}
    meta_txt = (json.dumps(meta, ensure_ascii=False, separators=(",", ":"))
                .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    out.append(f'<metadata id="bio-spec-meta">{meta_txt}</metadata>')
    out += markers()

    # 1 背景
    out.append('<g id="layer-background" data-source="canvas">')
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF" data-source="canvas"/>')
    out.append("</g>")

    # 2 区室
    out.append('<g id="layer-compartments" data-source="canvas">')
    for z in lay["comps"]:
        fill, name = BAND.get(z, ("#F5F7FA", z))
        y = lay["band_tops"][z]
        bh = lay["band_heights"][z]
        out.append(f'<rect x="40" y="{y:.1f}" width="{W-80}" height="{bh-6:.1f}" '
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
                   f'stroke-width="{sw}" data-source="{src_ref(e.get("source"))}" data-role="entity" '
                   f'data-entity="{e["id"]}" data-type="{e["type"]}" '
                   f'data-node-scale="{b["scale"]:.3f}" '
                   f'data-bbox="{b["x"]!r},{b["y"]!r},{b["w"]!r},{b["h"]!r}" '
                   f'data-center="{b["cx"]!r},{b["cy"]!r}" '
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
                   f'data-source="{src_ref(ed.get("source"))}" data-role="relation" '
                   f'data-rel="{ed["id"]}" data-rel-type="{ed["type"]}" '
                   f'data-from="{ed["from"]}" data-to="{ed["to"]}" '
                   f'data-label="{esc(str(ed.get("label", "")))}" '
                   f'data-verb="{esc(str(ed.get("verb") or ""))}" '
                   f'data-evidence="{ed["evidence"]}"/>')
        if ed["type"] == "inhibition":
            out.append(f'<line x1="{b["cx"]-8:.1f}" y1="{b["y"]:.1f}" x2="{b["cx"]+8:.1f}" '
                       f'y2="{b["y"]:.1f}" stroke="{color}" stroke-width="3" '
                       f'data-source="{src_ref(ed.get("source"))}" data-role="tbar"/>')
        if ed["type"] == "binding":
            for cx, cy in ((a["cx"], a["y"] + a["h"]), (b["cx"], b["y"])):
                out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="{color}" '
                           f'data-source="{src_ref(ed.get("source"))}" data-role="bind-dot"/>')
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
        v_lab = (spec.get("encodings", {}).get("color", {}).get("map", {}) or {}).get(
            e.get("core") or e["label"], 0.5)
        ink = label_ink(lerp("#DCE9F7", "#1F4E79", float(v_lab)))
        out.append(f'<text x="{b["cx"]:.1f}" y="{b["cy"]-4:.1f}" font-size="{size}"{style} '
                   f'text-anchor="middle" fill="{ink}" data-source="{src_ref(e.get("source"))}" '
                   f'data-role="entity-label" data-entity="{e["id"]}">{prefix}{esc(e["core"])}</text>')
        out.append(f'<text x="{b["cx"]:.1f}" y="{b["cy"]+14:.1f}" font-size="11" '
                   f'text-anchor="middle" fill="{ink}" data-source="{src_ref(e.get("source"))}" '
                   f'data-role="entity-type">{TYPE_CN.get(e["type"], "未定")}</text>')
        if e["type"] == "undetermined":
            out.append(f'<text x="{b["x"]+b["w"]-10:.1f}" y="{b["y"]+14:.1f}" font-size="14" '
                       f'text-anchor="middle" fill="#B91C1C" data-source="{src_ref(e.get("source"))}" '
                       f'data-role="type-unknown">?</text>')
    for ed, lx, ly, feedback in labels:
        label = ed["label"] + ("（反馈）" if feedback else "")
        w = tw(label, 13) + 10
        out.append(f'<rect x="{lx-w/2:.1f}" y="{ly-11:.1f}" width="{w:.1f}" height="19" rx="4" '
                   f'fill="#FFFFFF" data-source="{src_ref(ed.get("source"))}" data-role="label-bg"/>')
        out.append(f'<text x="{lx:.1f}" y="{ly+3:.1f}" font-size="13" text-anchor="middle" '
                   f'fill="{INK}" data-source="{src_ref(ed.get("source"))}" '
                   f'data-role="relation-label">{esc(label)}</text>')
    out.append("</g>")

    # 6 图例（关系类型 + 数据编码；按宽度换行，绝不横向裁切）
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
            src = item.get("source_ref") or f"L{_source_line(item.get('source_line'), 1)}"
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
