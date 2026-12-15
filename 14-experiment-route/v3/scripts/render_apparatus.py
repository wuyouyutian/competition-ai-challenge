#!/usr/bin/env python3
"""Minimal apparatus view: component column + port-to-port connections.

This is intentionally a *linear* apparatus expression, not a spatial assembly
drawing.  It is the A+ spike: it tests whether entity/connection semantics and
source-bound rendering are useful before investing in geometry.
"""
from __future__ import annotations

import os
import re

W = 1200
INK, SUB, LINE = "#1F2937", "#6B7280", "#374151"
BLUE, ORANGE = "#1F4E79", "#B45309"


def esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def tw(s: str, size: float) -> float:
    return sum(size if ord(c) > 127 else size * 0.55 for c in s)


def wrap(s: str, size: float, width: float) -> list[str]:
    out, cur = [], ""
    for ch in s:
        if tw(cur + ch, size) > width:
            if cur:
                out.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out or [""]


def _lane_x(i: int) -> int:
    return 610 + (i % 4) * 42


def render(spec: dict, title: str = "") -> str:
    entities = spec.get("entities", [])
    conns = spec.get("connections", [])
    rows = []
    y = 128
    for e in entities:
        lines = wrap(e["label"], 13, 290) + [f'{e["kind"]} · {e["id"]}']
        h = max(76, 34 + 18 * len(lines))
        rows.append({"e": e, "y": y, "h": h, "lines": lines})
        y += h + 28
    H = max(420, y + 70)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
           f'viewBox="0 0 {W} {H}" font-family="Noto Sans CJK SC, Source Han Sans SC, sans-serif">',
           '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
           'markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" '
           f'fill="{LINE}"/></marker></defs>']
    out.append('<g id="layer-background" data-source="canvas">')
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF"/>')
    out.append("</g>")
    out.append('<g id="layer-entities" data-source="canvas">')
    for r in rows:
        e, x, yy, h = r["e"], 90, r["y"], r["h"]
        span = e.get("source_span", {})
        src = f'L{span.get("line", "?")}'
        out.append(f'<rect x="{x}" y="{yy}" width="360" height="{h}" rx="10" fill="#F3F7FC" '
                   f'stroke="{LINE}" stroke-width="1.8" data-source="{src}" data-entity="{esc(e["id"])}"/>')
        out.append(f'<text x="{x+16}" y="{yy+27}" font-size="13" font-weight="600" fill="{INK}" '
                   f'data-source="{src}" data-role="entity-label">{esc(e["label"])}</text>')
        for k, line in enumerate(r["lines"][1:]):
            out.append(f'<text x="{x+16}" y="{yy+49+k*17}" font-size="12" fill="{SUB}" '
                       f'data-source="{src}">{esc(line)}</text>')
        # ports
        out.append(f'<circle cx="{x+360}" cy="{yy+h/2}" r="7" fill="#FFFFFF" stroke="{BLUE}" '
                   f'stroke-width="2" data-port="out" data-entity="{esc(e["id"])}"/>')
        out.append(f'<circle cx="{x}" cy="{yy+h/2}" r="7" fill="#FFFFFF" stroke="{BLUE}" '
                   f'stroke-width="2" data-port="in" data-entity="{esc(e["id"])}"/>')
    out.append("</g>")

    out.append('<g id="layer-connections" data-source="canvas">')
    by = {e["id"]: r for r in rows for e in [r["e"]]}
    for i, c in enumerate(conns):
        a, b = by.get(c.get("from")), by.get(c.get("to"))
        if not a or not b:
            continue
        ay, by_y = a["y"] + a["h"] / 2, b["y"] + b["h"] / 2
        lane = _lane_x(i)
        dash = ' stroke-dasharray="6 4"' if not c.get("explicit", True) else ""
        color = ORANGE if c.get("direction") == "reverse" else LINE
        # forward: source right -> lane -> target right, arrow into target
        # reverse: target right -> lane -> source right, arrow into source
        start, end = (a, b) if c.get("direction") != "reverse" else (b, a)
        sy, ty = start["y"] + start["h"] / 2, end["y"] + end["h"] / 2
        # Use only M/L so the internal SVG renderer remains a viable fallback.
        d = f'M450,{sy:.1f} L{lane},{sy:.1f} L{lane},{ty:.1f} L450,{ty:.1f}'
        out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2"{dash} '
                   f'marker-end="url(#arrow)" data-source="L{c.get("source_span", {}).get("line", "?")}" '
                   f'data-role="connection" data-connection="{esc(c["id"])}" '
                   f'data-direction="{esc(c.get("direction", "forward"))}" '
                   f'data-explicit="{str(bool(c.get("explicit", True))).lower()}"/>')
        label = f'{c.get("from_label", c.get("from"))} → {c.get("to_label", c.get("to"))}'
        detail = "；".join(x for x in [c.get("medium", ""), c.get("direction", "")] if x)
        out.append(f'<text x="{lane+8}" y="{(sy+ty)/2-5:.1f}" font-size="11" fill="{color}" '
                   f'data-role="connection-label">{esc(label)}</text>')
        if detail:
            out.append(f'<text x="{lane+8}" y="{(sy+ty)/2+11:.1f}" font-size="10.5" fill="{SUB}" '
                       f'data-role="connection-detail">{esc(detail)}</text>')
    out.append("</g>")
    out.append('<g id="layer-labels" data-source="canvas">')
    out.append(f'<text x="{W/2}" y="58" font-size="24" text-anchor="middle" fill="{INK}">'
               f'{esc(title or spec.get("title", "简化装置关系图"))}</text>')
    out.append(f'<text x="{W/2}" y="{H-32}" font-size="12" text-anchor="middle" fill="{SUB}">'
               f'实体 {len(entities)}，连接 {len(conns)}；左列为部件，右列为端口连接；'
               f'虚线=推断，箭头=原文方向。此图不做空间装配/端口对齐。</text>')
    out.append("</g></svg>")
    return "\n".join(out)


def save(spec: dict, path: str, title: str = "") -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render(spec, title))
    return path
