#!/usr/bin/env python3
"""process_spec -> layered SVG flow chart.

Unlike v1, node height grows with the wrapped text; labels are never silently
truncated.  A page-overflow guard is reported by the caller, not hidden here.
"""
from __future__ import annotations

import os

W = 1200
INK, SUB, LINE = "#1F2937", "#6B7280", "#374151"
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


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


def plan(spec: dict) -> dict:
    steps = spec["steps"]
    rows, i = [], 0
    while i < len(steps):
        if steps[i]["kind"] == "parallel":
            j = i
            while j < len(steps) and steps[j]["kind"] == "parallel":
                j += 1
            rows.append({"ids": [s["id"] for s in steps[i:j]], "parallel": True})
            i = j
        else:
            rows.append({"ids": [steps[i]["id"]], "parallel": False})
            i += 1
    by = {s["id"]: s for s in steps}
    y0, gap = 110, 32
    pos = {}
    y = y0
    for row in rows:
        k = len(row["ids"])
        heights = [max(76, 38 + 18 * len(wrap(by[sid]["text"], 11.5, 148)))
                   for sid in row["ids"]]
        h = max(heights)
        for n, sid in enumerate(row["ids"]):
            x = W / 2 if k == 1 else (W / 2 - (k - 1) * 240 / 2 + n * 240)
            pos[sid] = {"x": x, "y": y + h / 2, "h": heights[n]}
        y += h + gap
    return {"rows": rows, "pos": pos, "height": max(380, y + 110)}


def render(spec: dict) -> str:
    lay = plan(spec)
    H = lay["height"]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'font-family="Noto Sans CJK SC, Source Han Sans SC, sans-serif">', "<defs>",
           '<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
           'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#374151"/></marker>', "</defs>"]
    out.append('<g id="layer-background" data-source="canvas">')
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF" data-source="canvas"/>')
    out.append("</g>")
    out.append('<g id="layer-nodes" data-source="canvas">')
    for s in spec["steps"]:
        p = lay["pos"][s["id"]]
        w, h = 196, p["h"]
        x, y = p["x"] - w / 2, p["y"] - h / 2
        stroke = "#B45309" if s["kind"] == "loop" else "#1F4E79" if s["kind"] == "terminal" else LINE
        sw = 3.0 if s["kind"] == "terminal" else 1.8
        src = f'L{s["evidence"]["line"]}'
        out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w}" height="{h}" rx="10" fill="#F3F7FC" '
                   f'stroke="{stroke}" stroke-width="{sw}" data-source="{src}" '
                   f'data-role="step" data-step="{s["id"]}" data-kind="{s["kind"]}"/>')
        out.append(f'<circle cx="{x+18:.1f}" cy="{y+20:.1f}" r="11" fill="#1F4E79" data-source="{src}"/>')
        label = s["number"]
        out.append(f'<text x="{x+18:.1f}" y="{y+25:.1f}" font-size="13" text-anchor="middle" fill="#FFFFFF" '
                   f'data-source="{src}">{esc(label)}</text>')
        for k, ln in enumerate(wrap(s["text"], 11.5, w - 48)):
            out.append(f'<text x="{x+34:.1f}" y="{y+24+k*17:.1f}" font-size="11.5" fill="{INK}" '
                       f'data-source="{src}" data-role="step-label">{esc(ln)}</text>')
    out.append("</g>")
    out.append('<g id="layer-edges" data-source="canvas">')
    for e in spec["edges"]:
        a, b = lay["pos"][e["from"]], lay["pos"][e["to"]]
        src = f'L{(e.get("source_span") or e.get("evidence") or {}).get("line", "?")}'
        if e["kind"] == "loop_back":
            d = (f'M{a["x"]+84:.1f},{a["y"]:.1f} C{W-70},{a["y"]:.1f} {W-70},{b["y"]:.1f} '
                 f'{b["x"]+84:.1f},{b["y"]:.1f}')
            out.append(f'<path d="{d}" fill="none" stroke="#B45309" stroke-width="2" stroke-dasharray="6 4" '
                       f'marker-end="url(#arrow)" data-source="{src}" data-role="edge" '
                       f'data-edge-id="{e["from"]}→{e["to"]}" data-edge-kind="loop_back" '
                       f'data-explicit="{str(bool(e.get("explicit"))).lower()}"/>')
            continue
        if e["kind"] in ("next", "parallel", "terminate") and abs(a["y"] - b["y"]) < 1:
            continue
        color = "#6B7280" if e["kind"] == "parallel" else LINE
        dash = ' stroke-dasharray="5 4"' if (e["kind"] == "parallel" or not e.get("explicit", True)) else ""
        d = f'M{a["x"]:.1f},{a["y"]+a["h"]/2:.1f} L{b["x"]:.1f},{b["y"]-b["h"]/2:.1f}'
        out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2"{dash} marker-end="url(#arrow)" '
                   f'data-source="{src}" data-role="edge" data-edge-id="{e["from"]}→{e["to"]}" '
                   f'data-edge-kind="{e["kind"]}" '
                   f'data-explicit="{str(bool(e.get("explicit"))).lower()}"/>')
    out.append("</g>")
    out.append('<g id="layer-labels" data-source="canvas">')
    out.append(f'<text x="{W/2}" y="52" font-size="24" text-anchor="middle" fill="{INK}">'
               f'{esc(spec.get("title","步骤流程"))}</text>')
    out.append(f'<text x="{W/2}" y="{H-30}" font-size="13" text-anchor="middle" fill="{SUB}">'
               f'共 {len(spec["steps"])} 步，{len(spec["edges"])} 条边；编号与正文逐条对照；'
               f'文字按节点高度完整换行</text>')
    out.append("</g>")
    out.append("</svg>")
    return "\n".join(out)


def save(spec: dict, path: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render(spec))
    return path
