#!/usr/bin/env python3
"""panel_map → 六层 SVG（v3：实体节点 + 有向关系箭头 + 数值编码 + 图例）。

保留 v2 的固定 P1–P4、六层 id、<text>、确定性属性顺序、固定小数位与图例；
把实体从“面板里的文字行”升级为带边框的节点，并在同面板/跨面板实体之间、
实体到数值条之间画出带 direction/type 的关系箭头。每个节点/关系箭头/数值条
都带 data-source="L<n>"，关系箭头另带 data-relation-arrow 与 data-relation-type。
"""
from __future__ import annotations

import json
import os

W, H = 1200, 700
INK, SUB, FRAME = "#1F2937", "#6B7280", "#374151"
ROLE_FILL = {"problem": "#EEF4FB", "approach": "#F1F7F1",
             "finding": "#FBF4EC", "implication": "#F4F1F9"}
REL_COLOR = {
    "increase": "#2F6DB3", "decrease": "#B45309", "reach": "#2F6DB3",
    "inhibit": "#B91C1C", "enhance": "#2F6DB3", "deliver": "#047857",
    "limit": "#B91C1C", "activate": "#7C3AED", "bind": "#7C3AED",
    "promote": "#047857", "mediate": "#7C3AED", "target": "#7C3AED",
}


def f3(v: float) -> str:
    return f"{v:.3f}"


def esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def tw(s: str, size: float) -> float:
    return sum(size if ord(c) > 127 else size * 0.55 for c in s)


def wrap(s: str, size: float, width: float, max_lines: int = 6):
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
    base_w, gap = 248.0, 18.0
    total_w = 40.0 + n * base_w + max(0, n - 1) * gap
    scale = min(1.0, 1160.0 / total_w) if n else 1.0
    fs_title, fs_role, fs_body, fs_val, fs_rel, fs_node = (
        16.0, 11.5, 10.5, 10.0, 8.5, 8.5)
    fs_title, fs_role = max(8.0, fs_title * scale), max(8.0, fs_role * scale)
    fs_body, fs_val = max(8.0, fs_body * scale), max(8.0, fs_val * scale)
    fs_rel, fs_node = max(8.0, fs_rel * scale), max(8.0, fs_node * scale)
    left, top, panel_w, panel_h = 40.0, 108.0, base_w, 470.0
    ids = {"panel": 0, "arrow": 0, "value": 0, "legend": 0, "node": 0}
    node_positions, value_positions = {}, {}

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

    # ---- 面板背景 ----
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

    # ---- 实体节点 ----
    entity_by_label = {e["label"]: e for e in spec.get("entities", [])}
    out.append('<g id="layer-entities" data-source="canvas">')
    panel_node_end = {}
    for i, p in enumerate(panels):
        pid = f"panel-{i+1}"
        x = (left + i * (panel_w + gap)) * scale
        y = top * scale
        w = panel_w * scale
        panel_node_end[pid] = y + 112 * scale
        if p["missing"]:
            continue
        content_w = w - 28 * scale
        node_h = 24.0 * scale
        col_gap = 22.0 * scale
        row_gap = 7.0 * scale
        node_w2 = (content_w - col_gap) / 2.0
        # 先按行打包：长标签独占一行，其余两列。
        rows, cur = [], []
        for label in p["entities"]:
            full = tw(label, fs_node) + 10 * scale > node_w2
            if full:
                if cur:
                    rows.append(cur)
                    cur = []
                rows.append([label])
            else:
                cur.append(label)
                if len(cur) == 2:
                    rows.append(cur)
                    cur = []
        if cur:
            rows.append(cur)
        ny = y + 108 * scale
        for row in rows:
            nrow = len(row)
            nw = content_w if nrow == 1 and tw(row[0], fs_node) + 10 * scale > node_w2 else node_w2
            for j, label in enumerate(row):
                ent = entity_by_label.get(label, {})
                eid = ent.get("id", f"entity-missing-{ids['node']+1}")
                src = ent.get("source", {})
                src_attr = f"L{src.get('line')}" if src.get("line") is not None else "canvas"
                nx = x + 14 * scale + (j * (nw + col_gap) if nrow > 1 else 0)
                # 长标签独占行时使用全宽；否则两列。
                if nrow == 1 and tw(label, fs_node) + 10 * scale > node_w2:
                    nx = x + 14 * scale
                out.append(f'<rect x="{f3(nx)}" y="{f3(ny)}" width="{f3(nw)}" height="{f3(node_h)}" '
                           f'rx="{f3(4*scale)}" fill="#FFFFFF" stroke="#9CA3AF" stroke-width="0.9" '
                           f'data-source="{src_attr}" data-entity-node="{eid}" data-entity-id="{eid}" '
                           f'data-panel="{pid}"/>')
                out.append(f'<text x="{f3(nx + 5*scale)}" y="{f3(ny + 16*scale)}" '
                           f'font-size="{f3(fs_node)}" fill="{INK}" data-source="{src_attr}" '
                           f'data-panel="{pid}" data-entity="{label}" data-entity-id="{eid}">{esc(label)}</text>')
                node_positions[eid] = (nx, ny, nw, node_h)
                ids["node"] += 1
            ny += node_h + row_gap
        panel_node_end[pid] = ny
    out.append("</g>")

    # 预先按与 layer-labels 相同的布局计算数值条位置，供关系箭头落点。
    for i, p in enumerate(panels):
        if p["missing"]:
            continue
        pid = f"panel-{i+1}"
        x = (left + i * (panel_w + gap)) * scale
        w = panel_w * scale
        vy = max((top + 300) * scale, panel_node_end[pid] + 14 * scale)
        vx = x + 14 * scale
        for v in p["values"]:
            if v["status"] != "ok":
                continue
            vid = v.get("id")
            frac = 0.25 + 0.65 * ((v["value"] - vmin) / span)
            bar_w = (w - 40 * scale) * frac
            value_positions[vid] = (vx, vy - 8 * scale, bar_w, 12.0 * scale)
            vy += 52 * scale

    # ---- 关系箭头 + 面板阅读顺序箭头 ----
    out.append('<g id="layer-arrows" data-source="canvas">')
    for i in range(n - 1):
        aid = nid("arrow")
        x1 = (left + i * (panel_w + gap) + panel_w) * scale
        x2 = (left + (i + 1) * (panel_w + gap)) * scale
        y = (top + panel_h / 2) * scale
        next_p = panels[i + 1]
        src_line = next_p.get("evidence", {}).get("line") if next_p.get("evidence") else None
        src_attr = f"L{src_line}" if src_line is not None else "canvas"
        out.append(f'<path d="M{f3(x1+2*scale)},{f3(y)} L{f3(x2-2*scale)},{f3(y)}" fill="none" '
                   f'stroke="{FRAME}" stroke-width="1.6" marker-end="url(#arrow)" '
                   f'data-source="{src_attr}" data-panel-arrow="{aid}"/>')
    # 关系箭头：实体节点 → 实体节点，或实体节点 → 数值编码条。
    for r in spec.get("relations", []):
        if not r.get("render", True):
            continue
        src = r.get("source", {})
        src_attr = f"L{src.get('line')}" if src.get("line") is not None else "canvas"
        from_id, to_id = r.get("from_id"), r.get("to_id")
        if from_id not in node_positions:
            continue
        fx, fy, fw, fh = node_positions[from_id]
        if to_id in node_positions:
            tx, ty, tw_, th = node_positions[to_id]
            target_kind = "entity"
        elif to_id in value_positions:
            tx, ty, tw_, th = value_positions[to_id]
            target_kind = "value"
        else:
            continue
        sx = fx + (fw if tx >= fx else 0)
        sy = fy + fh / 2
        ex = tx + (0 if tx >= fx else tw_)
        ey = ty + th / 2
        dx, dy = ex - sx, ey - sy
        dist = (dx * dx + dy * dy) ** 0.5 or 1.0
        # 在终点前留出 marker 空间，同时保证相邻节点之间的短箭头不为零长度。
        trim = min(4.0 * scale, dist * 0.25)
        ex2 = ex - dx / dist * trim
        ey2 = ey - dy / dist * trim
        color = REL_COLOR.get(r.get("type", ""), FRAME)
        direction = f"{r.get('from_label', '')}→{r.get('to_label', '')}"
        out.append(f'<path d="M{f3(sx)},{f3(sy)} L{f3(ex2)},{f3(ey2)}" fill="none" '
                   f'stroke="{color}" stroke-width="1.35" marker-end="url(#arrow)" '
                   f'data-source="{src_attr}" data-relation-arrow="{r.get("id", "")}" '
                   f'data-relation-type="{esc(str(r.get("type", "")))}" '
                   f'data-direction="{esc(direction)}" data-from-id="{from_id}" '
                   f'data-to-id="{to_id}" data-to-kind="{target_kind}"/>')
    out.append("</g>")

    # ---- 标签：要点、数值条与标签、关系文字 ----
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
        yy = y + 56 * scale
        for ln in wrap(p["point"], fs_body * scale, body_w, 3):
            out.append(f'<text x="{f3(x + 14*scale)}" y="{f3(yy)}" font-size="{f3(fs_body)}" '
                       f'fill="{INK}" data-source="L{p["evidence"]["line"]}" '
                       f'data-panel="{pid}">{esc(ln)}</text>')
            yy += 17 * scale
        # 数值编码条放在实体节点下方；记录位置供关系箭头落点。
        vy = max(y + 300 * scale, panel_node_end[pid] + 14 * scale)
        vx = x + 14 * scale
        for v in p["values"]:
            if v["status"] != "ok":
                continue
            vid = v.get("id") or nid("value")
            frac = 0.25 + 0.65 * ((v["value"] - vmin) / span)
            bar_w = (w - 40 * scale) * frac
            vsrc = v.get("source", {}).get("line", p["evidence"]["line"])
            out.append(f'<rect x="{f3(vx)}" y="{f3(vy-8*scale)}" width="{f3(bar_w)}" '
                       f'height="{f3(12*scale)}" rx="{f3(3*scale)}" fill="#2F6DB3" '
                       f'data-source="L{vsrc}" data-value="{vid}" data-value-encoding="bar"/>')
            out.append(f'<text x="{f3(vx)}" y="{f3(vy+20*scale)}" font-size="{f3(fs_val)}" '
                       f'fill="{INK}" data-source="L{vsrc}" '
                       f'data-value-label="{vid}">{esc(v["raw"])}</text>')
            value_positions[vid] = (vx, vy - 8 * scale, bar_w, 12.0 * scale)
            vy += 52 * scale
        # 关系文字（保留 v2 的 data-relation，供旧校验逐条匹配）。
        ry = y + panel_h - 72 * scale
        for rel in p.get("relations", []):
            if not rel.get("render", True):
                continue
            rsrc = rel.get("source", {}).get("line", p["evidence"]["line"])
            out.append(f'<text x="{f3(x + 14*scale)}" y="{f3(ry)}" font-size="{f3(fs_rel)}" '
                       f'fill="{SUB}" data-source="L{rsrc}" data-panel="{pid}" '
                       f'data-role="relation-label" data-relation="{rel.get("id", "")}">'
                       f'{esc(rel.get("label", ""))}</text>')
            ry += 14 * scale
    out.append("</g>")

    # ---- 图例 ----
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
    out.append(f'<text x="{f3(W/2)}" y="{f3(H-18)}" font-size="{f3(max(8.0, 9.0*scale))}" '
               f'text-anchor="middle" fill="{SUB}" data-source="canvas" data-scale="{f3(scale)}">'
               f'{esc(note)}</text>')
    out.append("</g>")
    out.append("</svg>")
    meta = {"scale": round(scale, 3), "panels": n, "values": len(ok_values),
            "relations": sum(1 for p in panels for r in p.get("relations", []) if r.get("render", True)),
            "nodes": len(node_positions),
            "arrows": sum(1 for r in spec.get("relations", []) if r.get("render", True)
                          and r.get("from_id") in node_positions
                          and (r.get("to_id") in node_positions or r.get("to_id") in value_positions)),
            "canvas": [W, H], "min_font": round(min(fs_body, fs_val, fs_rel, fs_node), 2)}
    return {"svg": "\n".join(out), "meta": meta}


def dx_positive(a, b):
    return a >= b


def save(spec: dict, svg_path: str, meta_path: str | None = None) -> dict:
    built = build(spec)
    os.makedirs(os.path.dirname(os.path.abspath(svg_path)), exist_ok=True)
    open(svg_path, "w", encoding="utf-8", newline="\n").write(built["svg"])
    if meta_path:
        json.dump(built["meta"], open(meta_path, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1, sort_keys=True)
    return built["meta"]
