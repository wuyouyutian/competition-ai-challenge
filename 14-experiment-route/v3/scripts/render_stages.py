#!/usr/bin/env python3
"""Render technical-route stages as a vertical milestone card sequence."""
from __future__ import annotations

import os

W = 1200
INK, SUB, LINE = "#1F2937", "#6B7280", "#374151"
BLUE, GREEN = "#1F4E79", "#166534"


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


def _field(label: str, value: str, y: float) -> list[str]:
    if not value:
        return []
    out = [f'<text x="380" y="{y}" font-size="12" fill="{SUB}" data-role="stage-field-label">{esc(label)}</text>']
    lines = wrap(value, 12, 690)
    for k, ln in enumerate(lines):
        out.append(f'<text x="440" y="{y + k * 17}" font-size="13" fill="{INK}" '
                   f'data-role="stage-field">{esc(ln)}</text>')
    return out


def render(spec: dict, title: str = "") -> str:
    stages = spec.get("stages", [])
    y = 120
    blocks = []
    for s in stages:
        fields = [("目标", s.get("goal", "")), ("方法", s.get("methods", "")),
                  ("输入", s.get("inputs", "")), ("输出", s.get("outputs", "")),
                  ("依赖", s.get("depends_on", "")), ("里程碑", s.get("milestone", ""))]
        nlines = sum(max(1, len(wrap(v, 12, 690))) for _, v in fields if v)
        h = max(110, 52 + nlines * 18)
        blocks.append((s, y, h, fields))
        y += h + 30
    H = max(360, y + 40)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
           f'viewBox="0 0 {W} {H}" font-family="Noto Sans CJK SC, Source Han Sans SC, sans-serif">',
           '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
           f'markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{LINE}"/></marker></defs>']
    out.append('<g id="layer-background" data-source="canvas">')
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF"/>')
    out.append("</g>")
    out.append('<g id="layer-stages" data-source="canvas">')
    for s, yy, h, fields in blocks:
        span = s.get("evidence", {})
        src = f'L{span.get("line", "?")}'
        out.append(f'<rect x="90" y="{yy}" width="1000" height="{h}" rx="12" fill="#F8FAFC" '
                   f'stroke="{LINE}" stroke-width="1.5" data-source="{src}" data-stage="{esc(s["id"])}"/>')
        out.append(f'<circle cx="145" cy="{yy+36}" r="20" fill="{BLUE}"/>')
        out.append(f'<text x="145" y="{yy+41}" font-size="14" text-anchor="middle" fill="#FFFFFF">'
                   f'{esc(s["id"])}</text>')
        out.append(f'<text x="180" y="{yy+32}" font-size="17" font-weight="600" fill="{INK}" '
                   f'data-role="stage-label">{esc(s.get("label", ""))}</text>')
        fy = yy + 62
        for label, value in fields:
            if not value:
                continue
            out.extend(_field(label, value, fy))
            fy += max(1, len(wrap(value, 12, 690))) * 17 + 4
    out.append("</g>")
    # dependency arrows between consecutive stages
    out.append('<g id="layer-dependencies" data-source="canvas">')
    for i in range(len(blocks) - 1):
        _, y1, h1, _ = blocks[i]
        _, y2, _, _ = blocks[i + 1]
        out.append(f'<path d="M145,{y1+h1:.1f} L145,{y2:.1f}" fill="none" stroke="{GREEN}" '
                   f'stroke-width="2" marker-end="url(#arrow)" data-role="stage-dependency"/>')
    out.append("</g>")
    out.append('<g id="layer-labels" data-source="canvas">')
    out.append(f'<text x="{W/2}" y="60" font-size="24" text-anchor="middle" fill="{INK}">'
               f'{esc(title or spec.get("title", "技术路线"))}</text>')
    out.append(f'<text x="{W/2}" y="{H-22}" font-size="12" text-anchor="middle" fill="{SUB}">'
               f'阶段 {len(stages)}；每个字段来自阶段标题下的显式标签，未写出的字段不补。</text>')
    out.append("</g></svg>")
    return "\n".join(out)


def save(spec: dict, path: str, title: str = "") -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render(spec, title))
    return path
