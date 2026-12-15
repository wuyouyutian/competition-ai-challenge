#!/usr/bin/env python3
"""Editable fault-diagnosis matrix: fault / symptom / cause / check / action."""
from __future__ import annotations

import os

W = 1380
INK, SUB, LINE = "#1F2937", "#6B7280", "#374151"
BLUE, ORANGE, GREEN = "#1F4E79", "#B45309", "#047857"
COLS = [
    ("faults", "故障", 50, 210),
    ("symptoms", "症状", 280, 245),
    ("causes", "原因", 545, 245),
    ("checks", "检查", 810, 245),
    ("actions", "处理", 1075, 255),
]


def esc(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def tw(s: str, size: float) -> float:
    return sum(size if ord(c) > 127 else size * 0.55 for c in str(s))


def wrap(s: str, size: float, width: float) -> list[str]:
    out, cur = [], ""
    for ch in str(s):
        if tw(cur + ch, size) > width:
            if cur:
                out.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out or [""]


def _lines_for(item: dict) -> list[str]:
    label = str(item.get("label", ""))
    target = item.get("target") or (
        f'{item.get("entity", "")}:{item.get("port", "")}' if item.get("entity") else "")
    lines = wrap(label, 11.5, 210)
    if target:
        lines.append(f"[{target}]")
    if not item.get("explicit", True):
        lines.append("推断/inferred")
    return lines


def _items_for(spec: dict, key: str, fault_id: str) -> list[dict]:
    return [x for x in spec.get(key, []) if x.get("fault_id") == fault_id]


def render(spec: dict, title: str = "") -> str:
    faults = spec.get("faults", [])
    # prepare row height and cells
    rows = []
    y = 128
    for f in faults:
        cells = []
        maxlines = 1
        for key, _, _, _ in COLS:
            if key == "faults":
                items = [f]
            else:
                items = _items_for(spec, key, f.get("id", ""))
            lines_all = []
            for it in items:
                lines_all.extend(_lines_for(it))
            if not lines_all:
                lines_all = ["—"]
            maxlines = max(maxlines, len(lines_all))
            cells.append((key, items, lines_all))
        h = max(88, 36 + maxlines * 18)
        rows.append((f, y, h, cells))
        y += h + 18
    H = max(430, y + 80)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
           f'viewBox="0 0 {W} {H}" font-family="Noto Sans CJK SC, Source Han Sans SC, sans-serif">',
           '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
           'markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#374151"/></marker></defs>']
    out.append('<g id="layer-background" data-source="canvas">')
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF"/>')
    out.append("</g>")
    out.append('<g id="layer-headers" data-source="canvas">')
    for key, label, x, width in COLS:
        out.append(f'<rect x="{x}" y="86" width="{width}" height="30" rx="6" fill="#E8F0FA" '
                   f'stroke="{LINE}" stroke-width="1"/>')
        out.append(f'<text x="{x+10}" y="106" font-size="15" font-weight="700" fill="{INK}" '
                   f'data-role="column-header">{esc(label)}</text>')
    out.append("</g>")
    out.append('<g id="layer-faults" data-source="canvas">')
    for f, yy, hh, cells in rows:
        # row frame
        out.append(f'<rect x="50" y="{yy}" width="{W-100}" height="{hh}" rx="8" fill="#F8FAFC" '
                   f'stroke="#CBD5E1" stroke-width="1"/>')
        for ci, (key, items, lines_all) in enumerate(cells):
            _, label, x, width = COLS[ci]
            color = ORANGE if key == "faults" else BLUE if key == "checks" else GREEN
            out.append(f'<g data-category="{key}">')
            # item cards (each category may contain >1 item)
            line_y = yy + 24
            for it in items:
                ilines = _lines_for(it)
                span = it.get("source_span", {})
                src = f'L{span.get("line", "?")}'
                if it.get("explicit", True):
                    tag = "explicit"
                else:
                    tag = "inferred"
                out.append(f'<rect x="{x+4}" y="{line_y-15}" width="{width-8}" height="{max(20, len(ilines)*17+6)}" '
                           f'rx="4" fill="#FFFFFF" stroke="{color}" stroke-width="1.1" '
                           f'data-source="{src}" data-fault-id="{esc(f.get("id", ""))}" '
                           f'data-item-id="{esc(it.get("id", ""))}" data-entity="{esc(it.get("entity", ""))}" '
                           f'data-port="{esc(it.get("port", ""))}" data-explicit="{tag}"/>')
                for k, ln in enumerate(ilines):
                    out.append(f'<text x="{x+10}" y="{line_y+k*17}" font-size="11.5" fill="{INK}" '
                               f'data-source="{src}">{esc(ln)}</text>')
                line_y += len(ilines) * 17 + 10
            if not items:
                out.append(f'<text x="{x+10}" y="{yy+26}" font-size="11.5" fill="{SUB}">—</text>')
            out.append("</g>")
    out.append("</g>")
    # simple editable flow arrows between column centers, one per fault row
    out.append('<g id="layer-edges" data-source="canvas">')
    for f, yy, hh, cells in rows:
        ymid = yy + hh / 2
        for a, b in zip(COLS[1:], COLS[2:]):
            x1 = a[2] + a[3] - 2
            x2 = b[2] + 2
            out.append(f'<path d="M{x1},{ymid:.1f} L{x2},{ymid:.1f}" fill="none" stroke="{LINE}" '
                       f'stroke-width="1.4" marker-end="url(#arrow)" data-source="canvas" '
                       f'data-role="diagnosis-edge"/>')
    out.append("</g>")
    out.append('<g id="layer-labels" data-source="canvas">')
    out.append(f'<text x="{W/2}" y="48" font-size="23" text-anchor="middle" fill="{INK}">'
               f'{esc(title or spec.get("title", "故障诊断矩阵"))}</text>')
    counts = {k: len(spec.get(k, [])) for k in ("faults", "symptoms", "causes", "checks", "actions")}
    out.append(f'<text x="{W/2}" y="{H-24}" font-size="12" text-anchor="middle" fill="{SUB}">'
               f'故障 {counts["faults"]} / 症状 {counts["symptoms"]} / 原因 {counts["causes"]} / '
               f'检查 {counts["checks"]} / 处理 {counts["actions"]}；节点带实体:端口定位；方框内文字可编辑。</text>')
    out.append("</g></svg>")
    return "\n".join(out)


def save(spec: dict, path: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render(spec, spec.get("title", "")))
    return path
