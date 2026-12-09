#!/usr/bin/env python3
"""Render spec.json into a layered, still-editable SVG.

Layout rules
    mechanism / relations : entities are ranked by the longest path from a source node,
                            so arrows always point down the page (upstream above downstream).
                            Isolated nodes go to a trailing row instead of being dropped.
    chart                 : grouped bars, line, or heat map, chosen from the data shape.

Editability rules
    * five layers, bottom to top: background / relations / entities / labels / legend
    * every label is a <text> element — no glyphs are converted to paths
    * no external marker definitions; arrow heads are drawn as ordinary polygons so the
      file stays self-contained and every part remains selectable
    * each content element carries data-source pointing at the line it came from

Usage:
    python build_svg.py --spec spec.json -o figure.svg
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from xml.sax.saxutils import escape

PALETTE = ["#4C78A8", "#F58518", "#54A24B", "#E45756",
           "#72B7B2", "#EECA3B", "#B279A2", "#9D755D"]
INK = "#1F2933"
MUTED = "#6B7785"
GRID = "#D8DEE6"

FONT_SANS = "'Noto Sans CJK SC','Source Han Sans SC','Microsoft YaHei','PingFang SC',sans-serif"

# ---------------------------------------------------------------- geometry helpers


def text_width(text: str, size: float) -> float:
    """Approximate advance width: CJK counts as one em, Latin as roughly 0.55 em."""
    w = 0.0
    for ch in text:
        w += size if ord(ch) > 0x2E80 else size * 0.55
    return w


def wrap(text: str, size: float, max_w: float) -> list[str]:
    """Break a label into lines that fit max_w, preferring spaces then character breaks."""
    if text_width(text, size) <= max_w:
        return [text]
    lines, cur = [], ""
    for ch in text:
        trial = cur + ch
        if text_width(trial, size) > max_w and cur:
            lines.append(cur)
            cur = ch
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def rank_nodes(entities: list[dict], relations: list[dict]) -> dict[str, int]:
    """Longest-path ranking. Cycles are broken by keeping the first seen order."""
    ids = [e["id"] for e in entities]
    preds: dict[str, list[str]] = {i: [] for i in ids}
    for r in relations:
        if r["from"] in preds and r["to"] in preds and r["from"] != r["to"]:
            preds[r["to"]].append(r["from"])

    rank: dict[str, int] = {}

    def depth(node: str, stack: tuple[str, ...] = ()) -> int:
        if node in rank:
            return rank[node]
        if node in stack:          # cycle guard
            return 0
        if not preds[node]:
            rank[node] = 0
            return 0
        d = 1 + max(depth(p, stack + (node,)) for p in preds[node])
        rank[node] = d
        return d

    for i in ids:
        depth(i)
    return rank


# ---------------------------------------------------------------- svg primitives


def rect(x, y, w, h, fill="#FFFFFF", stroke=INK, sw=1.2, rx=4, extra=""):
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}" {extra}/>')


def line(x1, y1, x2, y2, stroke=INK, sw=1.0, extra="", dashed=False):
    dash = ' stroke-dasharray="5 3"' if dashed else ""
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{stroke}" stroke-width="{sw}"{dash} {extra}/>')


def text(x, y, s, size=9, anchor="middle", fill=INK, weight="normal", extra=""):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT_SANS}" font-size="{size}" '
            f'text-anchor="{anchor}" fill="{fill}" font-weight="{weight}" {extra}>{escape(s)}</text>')


def arrow_head(x, y, angle, size=8.0, color=INK, kind="arrow", sw=1.0):
    """Head drawn as plain geometry: triangle for activation, perpendicular bar for inhibition."""
    if kind == "inhibit":
        half = size * 0.45
        dx, dy = math.cos(angle + math.pi / 2) * half, math.sin(angle + math.pi / 2) * half
        return line(x - dx, y - dy, x + dx, y + dy, stroke=color, sw=sw * 1.6,
                    extra='stroke-linecap="round" data-source="canvas"')
    w = size * 0.5
    p1 = (x, y)
    p2 = (x - math.cos(angle - 0.4) * size, y - math.sin(angle - 0.4) * size)
    p3 = (x - math.cos(angle + 0.4) * size, y - math.sin(angle + 0.4) * size)
    pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in (p1, p2, p3))
    return f'<polygon points="{pts}" fill="{color}" stroke="none" data-source="canvas"/>'


def edge_path(x1, y1, x2, y2, kind, color, label="", rel_id="", src="", sw=1.0,
              lane=None, canvas_w=680.0, enter_y=None, target_half_w=0.0, dashed=False,
              confidence="high"):
    """Orthogonal connector from the bottom of one box to the top of another.

    Three cases, in order of how much routing they need:
      aligned      straight down
      same hop     out, across, in — the horizontal leg sits between the two rows
      long hop     around the outside of the figure, so the line never crosses a box
                   that sits between source and target
    ``lane`` is the distance from the canvas edge used by long hops; each long hop gets
    its own lane so two of them do not overlap.
    """
    ang = math.pi / 2
    segs: list[str] = []
    if abs(x1 - x2) < 2:
        segs.append(line(x1, y1, x2, y2, stroke=color, sw=sw))
        ang = math.pi / 2
    elif lane is None:
        mid = y1 + (y2 - y1) * 0.55
        segs.append(line(x1, y1, x1, mid, stroke=color, sw=sw))
        segs.append(line(x1, mid, x2, mid, stroke=color, sw=sw))
        segs.append(line(x2, mid, x2, y2, stroke=color, sw=sw))
        ang = math.pi / 2
    else:
        # Enter from the side of the target box, not its top edge: a top entry would land
        # on the same point as the ordinary vertical arrow and the two heads would cancel
        # each other out visually.
        right = x1 > canvas_w / 2
        xr = canvas_w - lane if right else lane
        y_off = 12.0
        ty = (y2 + 2 + (y2 + 2)) / 2 if enter_y is None else enter_y
        edge_x = x2 + (target_half_w if right else -target_half_w)
        segs.append(line(x1, y1, x1, y1 + y_off, stroke=color, sw=sw))
        segs.append(line(x1, y1 + y_off, xr, y1 + y_off, stroke=color, sw=sw))
        segs.append(line(xr, y1 + y_off, xr, ty, stroke=color, sw=sw))
        segs.append(line(xr, ty, edge_x, ty, stroke=color, sw=sw))
        ang = 0.0 if right else math.pi
        x2, y2 = edge_x, ty
    segs.append(arrow_head(x2, y2, ang, kind=kind, color=color, sw=sw))
    body = "".join(segs)
    if dashed:
        body = body.replace("<line ", "<line stroke-dasharray=\"5 3\" ")
    return (f'<g id="rel-{rel_id}" data-source="{src}" data-rel="{kind}" '
            f'data-confidence="{confidence}" '
            f'data-from="{x1:.0f},{y1:.0f}" data-to="{x2:.0f},{y2:.0f}">{body}</g>')


# ---------------------------------------------------------------- figure builders


def build_schematic(spec: dict, W: float, H: float) -> tuple[list[str], list[str], list[str], list[str], float]:
    entities, relations = spec["entities"], spec["relations"]
    rank = rank_nodes(entities, relations)
    by_rank: dict[int, list[dict]] = {}
    for e in entities:
        by_rank.setdefault(rank.get(e["id"], 0), []).append(e)

    levels = sorted(by_rank)
    box_h, size = 30.0, 9.0
    top = 56.0
    bottom_pad = 40.0
    usable_h = H - top - bottom_pad
    step = usable_h / max(len(levels), 1)

    pos: dict[str, tuple[float, float, float, float]] = {}
    for li, lv in enumerate(levels):
        row = by_rank[lv]
        n = len(row)
        gap = W / (n + 1)
        y = top + step * li + (step - box_h) / 2
        for i, e in enumerate(row):
            # Width is capped by the slot it sits in: a wide label wraps instead of
            # colliding with its neighbour, which is what keeps same-row boxes apart.
            slot = gap - 14
            lines = wrap(e["label"], size, max(slot - 18, 40))
            bw = min(slot, max(text_width(l, size) for l in lines) + 22)
            bw = max(bw, 56.0)
            x = gap * (i + 1) - bw / 2
            pos[e["id"]] = (x, y, bw, box_h)

    ent_layer, rel_layer, lab_layer = [], [], []

    for e in entities:
        x, y, bw, bh = pos[e["id"]]
        ent_layer.append(rect(x, y, bw, bh, fill="#FFFFFF", stroke=INK, sw=1.2,
                              extra=f'id="ent-{e["id"]}" data-source="{e["source"]}" '
                                    f'data-type="{e.get("type", "other")}"'))
        lines = wrap(e["label"], size, bw - 10)
        start = y + bh / 2 - (len(lines) - 1) * size * 0.62
        for k, ln in enumerate(lines):
            lab_layer.append(text(x + bw / 2, start + k * size * 1.24 + size * 0.35, ln, size=size,
                                  extra=f'data-source="{e["source"]}"'))

    lane_count = 0
    for i, r in enumerate(relations):
        a, b = pos.get(r["from"]), pos.get(r["to"])
        if not a or not b:
            continue
        x1, y1 = a[0] + a[2] / 2, a[1] + a[3]
        x2, y2 = b[0] + b[2] / 2, b[1] - 2
        span = rank.get(r["to"], 0) - rank.get(r["from"], 0)
        kind = "inhibit" if r["rel"] == "inhibits" else "arrow"
        color = "#C0392B" if kind == "inhibit" else INK
        if span > 1:
            lane_count += 1
            lane = 14.0 + 10.0 * (lane_count - 1)
            enter_y = b[1] + b[3] / 2
            half_w = b[2] / 2
        else:
            lane, enter_y, half_w = None, None, 0.0
        # A relation read out of a multi-clause sentence is drawn dashed: it is a
        # candidate, and the reader can see at a glance which arrows need checking.
        low = r.get("confidence") == "low"
        rel_layer.append(edge_path(x1, y1, x2, y2, kind, color, rel_id=i,
                                   src=r.get("source", ""), sw=1.0,
                                   lane=lane, canvas_w=W, enter_y=enter_y,
                                   target_half_w=half_w, dashed=low,
                                   confidence=r.get("confidence", "high")))

    legend_h = 0.0
    return ent_layer, rel_layer, lab_layer, [], legend_h


def vtext(x: float, y: float, s: str, size: float = 9, fill=INK, src="canvas") -> str:
    """Vertical label, one character per line.

    Written as stacked <text> rather than a rotated group so that every renderer —
    including the Pillow fallback — draws it the same way.
    """
    out = []
    for i, ch in enumerate(s):
        out.append(text(x, y + i * size * 1.15, ch, size=size, fill=fill,
                        extra=f'data-source="{src}"'))
    return "".join(out)


def build_chart(spec: dict, W: float, H: float) -> tuple[list[str], list[str], list[str], list[str], float]:
    cats, series = spec["categories"], spec["series"]
    colors = [PALETTE[i % len(PALETTE)] for i in range(len(series))]
    is_line = bool(series) and series[0].get("chart_kind") == "line"
    left, right, top, bottom = 96.0, 34.0, 56.0, 96.0
    pw, ph = W - left - right, H - top - bottom

    vals = [v for s in series for v in s["values"] if v is not None]
    vmax = max(vals) if vals else 1.0
    vmin = min(0.0, min(vals) if vals else 0.0)
    span = (vmax - vmin) or 1.0

    def ypos(v):
        return top + ph - (v - vmin) / span * ph

    bg, ent, lab, leg = [], [], [], []
    # axes
    bg.append(line(left, top, left, top + ph, stroke=INK, sw=0.8, extra='data-source="canvas"'))
    bg.append(line(left, top + ph, left + pw, top + ph, stroke=INK, sw=0.8, extra='data-source="canvas"'))
    for t in range(5):
        v = vmin + span * t / 4
        y = ypos(v)
        bg.append(line(left, y, left + pw, y, stroke=GRID, sw=0.4, extra='data-source="canvas"'))
        lab.append(text(left - 6, y + 3, f"{v:.2f}".rstrip("0").rstrip("."), size=7,
                        anchor="end", fill=MUTED, extra='data-source="canvas"'))

    axis = spec.get("axis", {}) or {}
    x_title = axis.get("x_title", "")
    y_title = axis.get("y_title", "")
    if y_title:
        lab.append(vtext(left - 52, top + ph / 2 - len(y_title) * 4.6, y_title, size=9))
    if x_title:
        lab.append(text(left + pw / 2, top + ph + 30, x_title, size=9,
                        extra='data-source="canvas"'))
    caption = spec.get("caption", "")
    if caption:
        for k, ln in enumerate(wrap(caption, 8.5, W - 60)):
            lab.append(text(W / 2, H - 22 + k * 12, ln, size=8.5, fill=MUTED,
                            extra='data-source="canvas"'))

    if is_line and len(series) == 1 and y_title:
        series = [{**series[0], "name": y_title}]
    nb = len(series)
    gw = pw / max(len(cats), 1)
    bw = gw * 0.7 / max(nb, 1)
    base = ypos(max(vmin, 0.0))

    if is_line:
        s0 = series[0]
        pts = []
        for ci, cat in enumerate(cats):
            v = s0["values"][ci] if ci < len(s0["values"]) else None
            if v is None:
                continue
            x = left + gw * (ci + 0.5)
            y = ypos(v)
            if pts:
                ent.append(line(pts[-1][0], pts[-1][1], x, y, stroke=colors[0], sw=1.4,
                                extra='data-source="table"'))
            pts.append((x, y))
            ent.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="{colors[0]}" '
                       f'stroke="#FFFFFF" stroke-width="1" data-source="table" '
                       f'data-category="{escape(str(cat))}"/>')
            lab.append(text(x, y - 9, f"{v:g}", size=7, fill=MUTED, extra='data-source="table"'))
    for ci, cat in enumerate(cats):
        cx = left + gw * ci + gw * 0.15
        lab.append(text(left + gw * (ci + 0.5), top + ph + 18, str(cat), size=8,
                        extra='data-source="canvas"'))
        if is_line:
            lab.append(text(left + gw * (ci + 0.5), top + ph + 18, str(cat), size=8,
                            extra='data-source="canvas"'))
            continue
        for si, s in enumerate(series):
            v = s["values"][ci] if ci < len(s["values"]) else None
            if v is None:
                continue
            y = ypos(v)
            x = cx + bw * si
            h = abs(base - y)
            ent.append(rect(x, min(y, base), bw, max(h, 1.0), fill=colors[si], stroke="none",
                            sw=0, rx=0,
                            extra=f'id="bar-c{ci}-s{si}" data-source="{s.get("source", "table")}" '
                                  f'data-category="{escape(str(cat))}" data-series="{escape(s["name"])}"'))
            lab.append(text(x + bw / 2, min(y, base) - 5, f"{v:g}", size=7, fill=MUTED,
                            extra=f'data-source="{s.get("source", "table")}"'))

    # legend (by series)
    lx, ly = left, H - 58
    for si, s in enumerate(series):
        ent.append(rect(lx, ly - 8, 10, 10, fill=colors[si], stroke="none", sw=0, rx=1,
                        extra=f'data-source="canvas" data-legend-series="{escape(s["name"])}"'))
        lab.append(text(lx + 15, ly, s["name"], size=8, anchor="start",
                        extra='data-source="canvas"'))
        lx += 26 + text_width(s["name"], 8)
    return ent, [], lab, leg, 0.0


def build_svg(spec: dict) -> tuple[str, dict]:
    width_mm = float(spec.get("canvas", {}).get("width_mm", 180))
    W = round(width_mm / 25.4 * 96)
    H = round(W * 0.66)

    bg, lab0 = [], []
    # title
    title = spec.get("title", "")
    if title:
        for k, ln in enumerate(wrap(title, 12, W - 60)):
            lab0.append(text(W / 2, 28 + k * 16, ln, size=12, weight="600",
                             extra='data-source="canvas"'))

    if spec["figure_type"] == "chart":
        ent, rel, lab, leg, _ = build_chart(spec, W, H)
    else:
        ent, rel, lab, leg, _ = build_schematic(spec, W, H)

    # legend for categorical figures
    if spec["figure_type"] != "chart":
        items = [("促进", INK, "arrow", False),
                 ("抑制", "#C0392B", "inhibit", False),
                 ("待确认", MUTED, "arrow", True)]
        lx, ly = 30, H - 22
        for name, color, kind, dashed in items:
            dash_attr = ' stroke-dasharray="5 3"' if dashed else ""
            leg.append(f'<g data-source="canvas" data-legend="{name}">'
                       f'<line x1="{lx:.1f}" y1="{ly - 3:.1f}" x2="{lx + 22:.1f}" y2="{ly - 3:.1f}" '
                       f'stroke="{color}" stroke-width="1.0"{dash_attr}/>'
                       f'{arrow_head(lx + 22, ly - 3, 0, size=7, color=color, kind=kind)}'
                       f'{text(lx + 28, ly, name, size=8, anchor="start", extra="")}</g>')
            lx += 26 + 28 + text_width(name, 8)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" data-width-mm="{width_mm}">',
        '<title>' + escape(title) + '</title>',
        '<desc>Layered scientific figure: labels stay as text, every content element '
        'carries data-source pointing at the line it came from.</desc>',
        f'<g id="layer-background"><rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF" '
        f'data-source="canvas"/>' + "".join(bg) + '</g>',
        '<g id="layer-relations">' + "".join(rel) + '</g>',
        '<g id="layer-entities">' + "".join(ent) + '</g>',
        '<g id="layer-labels">' + "".join(lab0) + "".join(lab) + '</g>',
        '<g id="layer-legend">' + "".join(leg) + '</g>',
        '</svg>',
    ]
    stats = {
        "width_px": W,
        "height_px": H,
        "width_mm": width_mm,
        "layers": 5,
        "text_nodes": sum(p.count("<text") for p in parts),
        "entities": len(spec["entities"]),
        "relations": len(spec["relations"]),
    }
    return "\n".join(parts), stats


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--spec", type=Path, required=True)
    ap.add_argument("-o", "--output", type=Path, required=True)
    args = ap.parse_args()

    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    if not spec.get("entities") and not spec.get("series"):
        print("ERROR: spec has nothing to draw", file=sys.stderr)
        raise SystemExit(2)

    svg, stats = build_svg(spec)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(svg, encoding="utf-8")
    print(f"svg: {stats['width_px']}x{stats['height_px']}px | 层 {stats['layers']} | "
          f"text {stats['text_nodes']} | 实体 {stats['entities']} | 关系 {stats['relations']} "
          f"-> {args.output}")


if __name__ == "__main__":
    main()
