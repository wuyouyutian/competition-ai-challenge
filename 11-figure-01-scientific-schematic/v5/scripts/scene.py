#!/usr/bin/env python3
"""C 层 Scene：只把 LayoutPlan 的 bbox 转成 SVG，不再自行计算布局。

所有可见元素都来自 plan；Scene 只负责颜色、图层、marker 和文字 baseline。
"""
from __future__ import annotations

from typing import Any

from text_metrics import font, text_bbox, text_width

INK = "#1B1F24"
SUB = "#5A6472"
FRAME = "#3C4A5A"
PALETTE = ["#2F6DB3", "#C0392B", "#2E8B57", "#8E44AD",
           "#D68910", "#16788C", "#7F8C8D", "#B03A6D"]
TINT = {"#2F6DB3": "#EAF1F9", "#C0392B": "#FBECEA", "#2E8B57": "#E9F5EE",
        "#8E44AD": "#F3ECF7", "#D68910": "#FCF3E3", "#16788C": "#E6F2F5",
        "#7F8C8D": "#F1F3F4", "#B03A6D": "#F9EAF0"}
TYPE_COLOR = {"activation": "#2F6DB3", "inhibition": "#4B5563",
              "containment": "#6B7280", "sequence": "#8E44AD",
              "membership": "#D68910", "unknown": "#7F8C8D"}
TYPE_CN = {"gene": "基因", "protein": "蛋白", "cell": "细胞",
           "compound": "化合物", "process": "过程", "unknown": ""}
FONT = "'Noto Sans CJK SC','Source Han Sans SC','DejaVu Sans',sans-serif"


def esc(s: Any) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _src(source: dict | None) -> str:
    source = source or {}
    if source.get("line"):
        return f"L{source.get('line')}"
    if source.get("line_start"):
        return f"L{source.get('line_start')}"
    return "canvas"


def _span_attr(source: dict | None) -> str:
    source = source or {}
    if source.get("span_id"):
        return f' data-span="{esc(source["span_id"])}"'
    return ""


def _baseline_from_bbox(box: tuple[float, float, float, float], size: int) -> float:
    _, descent = font(size).getmetrics()
    return box[3] - descent


def _text(x: float, y: float, s: str, size: int, color: str = INK,
          anchor: str = "middle", weight: str = "normal", source: dict | None = None,
          role: str = "label", extra: str = "") -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" '
            f'font-weight="{weight}" text-anchor="{anchor}" data-source="{_src(source)}"'
            f'{_span_attr(source)} data-role="{role}"{extra}>{esc(s)}</text>')


def _rect(box: tuple[float, float, float, float], fill: str, stroke: str,
          sw: float = 1.4, rx: float = 6, source: dict | None = None,
          role: str = "shape", extra: str = "") -> str:
    return (f'<rect x="{box[0]:.1f}" y="{box[1]:.1f}" width="{box[2] - box[0]:.1f}" '
            f'height="{box[3] - box[1]:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{sw}" data-source="{_src(source)}"{_span_attr(source)} '
            f'data-role="{role}"{extra}/>')


def _type_label(entity: dict) -> str:
    typ = entity.get("type", "unknown")
    return TYPE_CN.get(typ, "") if entity.get("type_evidence") else ""


def _color_for_entity(entity: dict, spec: dict) -> str:
    for r in spec.get("relations") or []:
        if r.get("from") == entity["id"]:
            return TYPE_COLOR.get(r.get("type"), PALETTE[0])
    return PALETTE[0]


def _markers() -> list[str]:
    out = []
    colors = set(PALETTE) | set(TYPE_COLOR.values())
    for color in sorted(colors):
        key = color.lstrip("#")
        out.append(
            f'<marker id="act-{key}" viewBox="0 0 10 10" refX="9" refY="5" '
            f'markerWidth="9" markerHeight="9" orient="auto-start-reverse">'
            f'<path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>')
        out.append(
            f'<marker id="inh-{key}" viewBox="0 0 12 12" refX="11" refY="6" '
            f'markerWidth="10" markerHeight="10" orient="auto-start-reverse">'
            f'<path d="M1,1 L1,11" stroke="{color}" stroke-width="2.4" fill="none"/></marker>')
    return out


class Scene:
    def __init__(self, plan: dict):
        self.plan = plan
        self.items = list(plan.get("items") or [])

    def svg(self, spec: dict) -> str:
        plan = self.plan
        W, H = plan["canvas"]["width"], plan["canvas"]["height"]
        out = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H:.0f}" '
            f'viewBox="0 0 {W:.0f} {H:.0f}" font-family="{FONT}" role="img">',
            "<defs>",
            *_markers(),
            "</defs>",
        ]

        # background
        out.append('<g id="layer-background" data-source="canvas">')
        out.append(_rect((0, 0, W, H), "#FFFFFF", "#FFFFFF", sw=0, rx=0,
                         role="canvas"))
        out.append("</g>")

        # 区域背景（膜外/膜上/胞内/核内），保留原材料的 zone 语义
        zone_names = {"extracellular": "膜外", "membrane": "膜上",
                      "intracellular": "胞内", "nucleus": "核内"}
        zone_tints = {"extracellular": "#F2F6FB", "membrane": "#F7F4EF",
                      "intracellular": "#F3F8F4", "nucleus": "#F6F3F9"}
        for z in plan.get("zones") or []:
            zz = z.get("zone") or {}
            out.append(_rect(z["bbox"], zone_tints.get(zz.get("zone"), "#F5F7FA"),
                             "none", sw=0, rx=8, source=z.get("source"), role="zone"))
            lb = z.get("label_bbox")
            if lb:
                out.append(_text(lb[0], _baseline_from_bbox(lb, 14),
                                 zone_names.get(zz.get("zone"), zz.get("zone", "")), 14,
                                 SUB, "start", "normal", z.get("source"), "zone-label"))

        # groups behind entities
        out.append('<g id="layer-entities" data-source="canvas">')
        for gb in plan.get("groups") or []:
            g = gb["group"]
            kind = g.get("kind")
            fill = "#F4F6F9" if kind == "containment" else "#FAF7F1"
            stroke_key = "membership" if kind == "parallel" else kind
            stroke = TYPE_COLOR.get(stroke_key if stroke_key in TYPE_COLOR else "containment", "#6B7280")
            rel_ids = ",".join(str(x) for x in (g.get("relation_ids") or []))
            out.append(_rect(gb["bbox"], fill, stroke, sw=1.1, rx=10,
                             source=gb.get("source"), role="group",
                             extra=f' data-group="{esc(g.get("id"))}" data-relation-ids="{esc(rel_ids)}"'))
            if gb.get("label_bbox"):
                lb = gb["label_bbox"]
                out.append(_text(lb[0], _baseline_from_bbox(lb, 14),
                                 _container_label(g, spec), 14, FRAME, "start",
                                 "bold", gb.get("source"), "group-label",
                                 extra=f' data-group="{esc(g.get("id"))}" data-entity="{esc(g.get("container") or "")}"'))

        # entity boxes
        entities = {e["id"]: e for e in spec.get("entities") or []}
        for eid, b in (plan.get("boxes") or {}).items():
            if b.get("kind") == "group-label":
                continue
            e = entities.get(eid, {})
            color = _color_for_entity(e, spec)
            out.append(_rect((b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]),
                             TINT.get(color, "#F4F6F9"), FRAME, sw=1.6, rx=7,
                             source=e.get("source"), role="entity",
                             extra=f' data-entity="{eid}"'))
        out.append("</g>")

        # relations
        out.append('<g id="layer-relations" data-source="canvas">')
        for edge in plan.get("edges") or []:
            color = TYPE_COLOR.get(edge.get("type"), "#7F8C8D")
            key = color.lstrip("#")
            etype = edge.get("type")
            if etype == "inhibition":
                marker = f' marker-end="url(#inh-{key})"'
                marker_kind = "inhibition"
            elif etype in ("containment", "membership"):
                marker = ""
                marker_kind = "swatch"
            elif etype == "activation" or etype in ("sequence", "unknown"):
                marker = f' marker-end="url(#act-{key})"'
                marker_kind = "arrow"
            else:
                marker = ""
                marker_kind = "arrow" if edge.get("arrow") == "normal" else "none"
            # v5: 关系带稳定 data-type / data-marker / data-line-style，供图例形状一致性核对。
            out.append(f'<path d="{edge["path"]}" fill="none" stroke="{color}" stroke-width="2.2"'
                       f' data-source="{_src(edge.get("source"))}"{_span_attr(edge.get("source"))}'
                       f' data-role="relation" data-rel="{esc(edge.get("id"))}"'
                       f' data-type="{esc(etype or "unknown")}" data-marker="{marker_kind}"'
                       f' data-line-style="solid"{marker}/>')
        out.append("</g>")

        # labels: title, entity labels, edge labels
        out.append('<g id="layer-labels" data-source="canvas">')
        title = plan["title"]
        for i, line in enumerate(title.get("lines") or []):
            y = title["baseline"] + i * 32
            out.append(_text(W / 2, y, line, 28, INK, "middle", "bold",
                             title.get("source"), "title"))
        for eid, b in (plan.get("boxes") or {}).items():
            if b.get("kind") == "group-label":
                continue
            e = entities.get(eid, {})
            lines = b.get("lines") or [e.get("label", "")]
            typ = _type_label(e)
            size = 20 if len(lines) <= 2 else 16
            line_h = size * 1.25
            usable_h = b["h"] - (18 if typ else 0)
            start = b["y"] + usable_h / 2 - (len(lines) - 1) * line_h / 2 + size * 0.35 - 2
            for i, line in enumerate(lines):
                out.append(_text(b["x"] + b["w"] / 2, start + i * line_h, line, size,
                                 INK, "middle", "normal", e.get("source"), "entity-label",
                                 extra=f' data-entity="{eid}"'))
            if typ:
                out.append(_text(b["x"] + b["w"] / 2, b["y"] + b["h"] - 7, typ, 12,
                                 SUB, "middle", "normal", e.get("type_evidence", {}).get("source")
                                 if e.get("type_evidence") else e.get("source"), "entity-type",
                                 extra=f' data-entity="{eid}"'))
        for edge in plan.get("edges") or []:
            lb = edge.get("label_bbox")
            if not lb:
                continue
            out.append(_text(lb[0], _baseline_from_bbox(lb, 17), edge.get("label", ""), 17,
                             INK, "start", "normal", edge.get("source"), "relation-label",
                             extra=f' data-rel="{esc(edge.get("id"))}"'))
        out.append("</g>")

        # legend + caption
        out.append('<g id="layer-legend" data-source="canvas">')
        lb = plan["legend"].get("title_bbox")
        if lb:
            lt_src = {"line": 1} if int(spec.get("material", {}).get("lines") or 0) > 0 else None
            out.append(_text(lb[0], _baseline_from_bbox(lb, 16), "图例", 16, SUB,
                             "start", "normal", lt_src, "legend-title"))
        for row in plan["legend"].get("rows") or []:
            for cell in row:
                item = cell["item"]
                sym = cell["symbol_bbox"]
                color = item.get("color", PALETTE[0])
                key = str(item.get("key", ""))
                marker = item.get("marker", "swatch")
                src = item.get("source") or {"line": item.get("line")}
                src_line = _src(src)
                src_span = _span_attr(src)
                if marker == "arrow":
                    out.append(f'<line x1="{sym[0]:.1f}" y1="{(sym[1] + sym[3]) / 2:.1f}" '
                               f'x2="{sym[2] - 8:.1f}" y2="{(sym[1] + sym[3]) / 2:.1f}" '
                               f'stroke="{color}" stroke-width="2.2" data-source="{src_line}"{src_span} '
                               f'data-role="legend-mark" data-key="{esc(key)}" data-marker="arrow" '
                               f'data-line-style="solid"/>')
                    if key == "inhibition":
                        out.append(f'<line x1="{sym[2] - 8:.1f}" y1="{sym[1] + 2:.1f}" '
                                   f'x2="{sym[2] - 8:.1f}" y2="{sym[3] - 2:.1f}" '
                                   f'stroke="{color}" stroke-width="2.2" data-source="{src_line}"{src_span} '
                                   f'data-role="legend-mark" data-key="{esc(key)}" data-marker="inhibition" '
                                   f'data-line-style="solid"/>')
                    else:
                        out.append(f'<polygon points="{sym[2] - 8:.1f},{(sym[1] + sym[3]) / 2 - 5:.1f} '
                                   f'{sym[2]:.1f},{(sym[1] + sym[3]) / 2:.1f} '
                                   f'{sym[2] - 8:.1f},{(sym[1] + sym[3]) / 2 + 5:.1f}" '
                                   f'fill="{color}" data-source="{src_line}"{src_span} '
                                   f'data-role="legend-mark" data-key="{esc(key)}" data-marker="arrow" '
                                   f'data-line-style="solid"/>')
                else:
                    out.append(_rect(sym, color, color, sw=0, rx=3,
                                     source=src, role="legend-mark",
                                     extra=f' data-key="{esc(key)}" data-marker="swatch" data-line-style="solid"'))
                out.append(_text(cell["label_bbox"][0], _baseline_from_bbox(cell["label_bbox"], 16),
                                 cell["label"], 16, INK, "start", "normal", src, "legend-label",
                                 extra=f' data-key="{esc(key)}"'))
        caption = plan["caption"]
        for i, line in enumerate(caption.get("lines") or []):
            out.append(_text(W / 2, caption["baseline"] + i * 18, line, 14, SUB,
                             "middle", "normal", caption.get("source"), "caption"))
        out.append("</g>")
        out.append("</svg>")
        return "\n".join(out)


def _container_label(group: dict, spec: dict) -> str:
    cid = group.get("container")
    for e in spec.get("entities") or []:
        if e["id"] == cid:
            return e.get("label", "")
    return ""


def render_mechanism(spec: dict) -> str:
    from layout_plan import build
    plan = build(spec)
    return Scene(plan).svg(spec)
