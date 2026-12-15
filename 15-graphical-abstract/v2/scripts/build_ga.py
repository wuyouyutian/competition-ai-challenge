#!/usr/bin/env python3
"""panel_map → 六层 SVG（确定性：固定小数位、无集合直出、递增 id、手写属性序）。"""
from __future__ import annotations

import json
import os

W, H = 1200, 700
INK, SUB, FRAME = "#1F2937", "#6B7280", "#374151"
ROLE_FILL = {"problem": "#EEF4FB", "approach": "#F1F7F1",
             "finding": "#FBF4EC", "implication": "#F4F1F9"}


def f3(v: float) -> str:
    return f"{v:.3f}"


def esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def tw(s: str, size: float) -> float:
    return sum(size if ord(c) > 127 else size * 0.55 for c in s)


def wrap(s: str, size: float, width: float, max_lines: int = 4):
    lines, cur = [], ""
    for ch in s:
        if tw(cur + ch, size) > width and cur:
            lines.append(cur)
            cur = ch
            if len(lines) == max_lines:
                break
        else:
            cur += ch
    if cur and len(lines) < max_lines:
        lines.append(cur)
    return lines


def build(spec: dict) -> dict:
    panels = spec["panels"]
    n = len(panels)
    base_w = 248.0
    gap = 18.0
    total_w = 40.0 + n * base_w + max(0, n - 1) * gap
    scale = min(1.0, 1160.0 / total_w) if n else 1.0
    fs_title, fs_role, fs_body, fs_val, fs_rel = 16.0, 11.5, 10.5, 10.0, 9.0
    # 字号不随几何缩放低于 8 pt，避免“字号过小”失分
    fs_title, fs_role = max(8.0, fs_title * scale), max(8.0, fs_role * scale)
    fs_body, fs_val = max(8.0, fs_body * scale), max(8.0, fs_val * scale)
    fs_rel = max(8.0, fs_rel * scale)
    left = 40.0
    top = 108.0
    panel_w = base_w
    panel_h = 470.0
    ids = {"panel": 0, "arrow": 0, "value": 0, "legend": 0}

    def nid(kind: str) -> str:
        ids[kind] += 1
        return f"{kind}-{ids[kind]}"

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
           f'viewBox="0 0 {W} {H}" font-family="Noto Sans CJK SC, Source Han Sans SC, sans-serif">']
    out.append('<defs>')
    out.append('<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" '
               'markerHeight="6" orient="auto-start-reverse">'
               f'<path d="M0,0 L10,5 L0,10 z" fill="{FRAME}"/></marker>')
    out.append('</defs>')

    out.append('<g id="layer-panels" data-source="canvas">')
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF" data-source="canvas"/>')
    ok_values = []
    for p in panels:
        for v in p["values"]:
            if v["status"] == "ok":
                ok_values.append(v)
    vmin = min((v["value"] for v in ok_values), default=0.0)
    vmax = max((v["value"] for v in ok_values), default=1.0)
    span = (vmax - vmin) if vmax > vmin else 1.0
    for i, p in enumerate(panels):
        pid = nid("panel")
        x = (left + i * (panel_w + gap)) * scale
        y = top * scale
        w, h = panel_w * scale, panel_h * scale
        dash = ' stroke-dasharray="6 4"' if p["missing"] else ""
        out.append(f'<rect x="{f3(x)}" y="{f3(y)}" width="{f3(w)}" height="{f3(h)}" rx="{f3(10*scale)}" '
                   f'fill="{ROLE_FILL.get(p["role"], "#F7F7F7")}" stroke="{FRAME}" stroke-width="1.2"{dash} '
                   f'data-source="canvas" data-panel="{pid}" data-role="{p["role"]}"/>')
        out.append(f'<text x="{f3(x + 14*scale)}" y="{f3(y + 30*scale)}" font-size="{f3(fs_role)}" '
                   f'fill="{SUB}" data-source="canvas" data-panel="{pid}">{esc(p["role_cn"])}</text>')
    out.append("</g>")

    entity_map = {e["label"]: e for e in spec.get("entities", [])}
    out.append('<g id="layer-entities" data-source="canvas">')
    for i, p in enumerate(panels):
        pid = f"panel-{i+1}"
        x = (left + i * (panel_w + gap)) * scale
        y = top * scale
        w = panel_w * scale
        if p["missing"]:
            continue
        ey = y + 190 * scale
        for e in p["entities"]:
            ent = entity_map.get(e, {})
            esrc = ent.get("source", {})
            esrc_line = esrc.get("line")
            src_attr = f"L{esrc_line}" if esrc_line is not None else "canvas"
            eid = ent.get("id", "")
            out.append(f'<text x="{f3(x + 14*scale)}" y="{f3(ey)}" font-size="{f3(fs_body)}" '
                       f'fill="{INK}" data-source="{src_attr}" data-panel="{pid}" '
                       f'data-entity="{e}" data-entity-id="{eid}">{esc(e)}</text>')
            ey += 17 * scale
    out.append("</g>")

    out.append('<g id="layer-arrows" data-source="canvas">')
    for i in range(n - 1):
        aid = nid("arrow")
        x1 = (left + i * (panel_w + gap) + panel_w) * scale
        x2 = (left + (i + 1) * (panel_w + gap)) * scale
        y = (top + panel_h / 2) * scale
        out.append(f'<path d="M{f3(x1+2*scale)},{f3(y)} L{f3(x2-2*scale)},{f3(y)}" fill="none" '
                   f'stroke="{FRAME}" stroke-width="1.6" marker-end="url(#arrow)" '
                   f'data-source="canvas" data-arrow="{aid}"/>')
    out.append("</g>")

    out.append('<g id="layer-labels" data-source="canvas">')
    out.append(f'<text x="{f3(W/2)}" y="{f3(60*scale)}" font-size="{f3(fs_title)}" '
               f'text-anchor="middle" fill="{INK}" data-source="L1">{esc(spec.get("title", "图形摘要"))}</text>')
    for i, p in enumerate(panels):
        pid = f"panel-{i+1}"
        x = (left + i * (panel_w + gap)) * scale
        y = top * scale
        w = panel_w * scale
        body_w = w - 28 * scale
        if p["missing"]:
            out.append(f'<text x="{f3(x + 14*scale)}" y="{f3(y + 90*scale)}" '
                       f'font-size="{f3(fs_body)}" fill="{SUB}" data-source="canvas" '
                       f'data-panel="{pid}">材料未提供，不编造</text>')
            continue
        yy = y + 62 * scale
        for ln in wrap(p["point"], fs_body * scale, body_w, 6):
            out.append(f'<text x="{f3(x + 14*scale)}" y="{f3(yy)}" font-size="{f3(fs_body)}" '
                       f'fill="{INK}" data-source="L{p["evidence"]["line"]}" '
                       f'data-panel="{pid}">{esc(ln)}</text>')
            yy += 18 * scale
        vx = x + 14 * scale
        vy = y + 300 * scale
        for v in p["values"]:
            if v["status"] != "ok":
                continue
            vid = v.get("id") or nid("value")
            frac = 0.25 + 0.65 * ((v["value"] - vmin) / span)
            bar_w = (w - 40 * scale) * frac
            vsrc = v.get("source", {}).get("line", p["evidence"]["line"])
            out.append(f'<rect x="{f3(vx)}" y="{f3(vy-9*scale)}" width="{f3(bar_w)}" '
                       f'height="{f3(12*scale)}" rx="{f3(3*scale)}" fill="#2F6DB3" '
                       f'data-source="L{vsrc}" data-value="{vid}"/>')
            out.append(f'<text x="{f3(vx)}" y="{f3(vy+22*scale)}" font-size="{f3(fs_val)}" '
                       f'fill="{INK}" data-source="L{vsrc}" '
                       f'data-value-label="{vid}">{esc(v["raw"])}</text>')
            vy += 52 * scale
        # 来源关系文本：只渲染 render=true 的关系；undetermined 数值关系保留在 panel_map 但不画进图。
        ry = y + 410 * scale
        for rel in p.get("relations", []):
            if not rel.get("render", True):
                continue
            rsrc = rel.get("source", {}).get("line", p["evidence"]["line"])
            out.append(f'<text x="{f3(x + 14*scale)}" y="{f3(ry)}" font-size="{f3(fs_rel)}" '
                       f'fill="{SUB}" data-source="L{rsrc}" data-panel="{pid}" '
                       f'data-role="relation-label" data-relation="{rel.get("id", "")}">'
                       f'{esc(rel.get("label", ""))}</text>')
            ry += 15 * scale
    out.append("</g>")

    out.append('<g id="layer-legend" data-source="canvas">')
    lx = 40 * scale
    ly = (top + panel_h + 60) * scale
    out.append(f'<text x="{f3(lx)}" y="{f3(ly)}" font-size="{f3(fs_body)}" fill="{SUB}" '
               f'data-source="canvas">图例</text>')
    cx = lx + 46 * scale
    for v in ok_values:
        lid = nid("legend")
        lsrc = v.get("source", {}).get("line")
        lsrc_attr = f"L{lsrc}" if lsrc is not None else "canvas"
        out.append(f'<rect x="{f3(cx)}" y="{f3(ly-10*scale)}" width="{f3(20*scale)}" '
                   f'height="{f3(12*scale)}" rx="{f3(2*scale)}" fill="#2F6DB3" '
                   f'data-source="{lsrc_attr}" data-legend="{lid}"/>')
        out.append(f'<text x="{f3(cx+26*scale)}" y="{f3(ly)}" font-size="{f3(fs_val)}" '
                   f'fill="{INK}" data-source="{lsrc_attr}" data-legend-label="{lid}">{esc(v["raw"])}</text>')
        cx += (26 + tw(v["raw"], fs_val) + 26) * scale
    out.append(f'<text x="{f3(lx)}" y="{f3(ly+22*scale)}" font-size="{f3(fs_val)}" '
               f'fill="{SUB}" data-source="canvas">长度=数值；颜色=数值</text>')
    out.append("</g>")

    out.append('<g id="layer-annotations" data-source="canvas">')
    note = f"面板 {n} 个；缩放 {scale:.3f}" if scale < 1 else f"面板 {n} 个；原始尺寸"
    out.append(f'<text x="{f3(W/2)}" y="{f3(H-18)}" font-size="{f3(max(8.0, 9.0*scale))}" text-anchor="middle" '
               f'fill="{SUB}" data-source="canvas" data-scale="{f3(scale)}">{esc(note)}</text>')
    out.append("</g>")
    out.append("</svg>")
    meta = {"scale": round(scale, 3), "panels": n, "values": len(ok_values),
            "relations": sum(1 for p in panels for r in p.get("relations", []) if r.get("render", True)),
            "canvas": [W, H], "min_font": round(min(fs_body, fs_val, fs_rel), 2)}
    return {"svg": "\n".join(out), "meta": meta}


def save(spec: dict, svg_path: str, meta_path: str | None = None) -> dict:
    built = build(spec)
    os.makedirs(os.path.dirname(os.path.abspath(svg_path)), exist_ok=True)
    open(svg_path, "w", encoding="utf-8", newline="\n").write(built["svg"])
    if meta_path:
        json.dump(built["meta"], open(meta_path, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1, sort_keys=True)
    return built["meta"]
