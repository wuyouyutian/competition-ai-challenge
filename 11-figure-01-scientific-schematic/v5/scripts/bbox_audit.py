#!/usr/bin/env python3
"""对渲染后的 SVG 做独立 bbox 审计：标题/图例/标签/图元是否真的落在画布内。

这是 C 层门 1 的量化依据；D 层会把它并入 IndependentVerifier。
"""
from __future__ import annotations

import re
from typing import Any

from lxml import etree

from text_metrics import font, text_bbox

NUM = re.compile(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?")


def _viewbox(svg_text: str) -> tuple[float, float]:
    m = re.search(r'viewBox="\s*([-\d.]+)[,\s]+([-\d.]+)[,\s]+([-\d.]+)[,\s]+([-\d.]+)', svg_text)
    if m:
        return float(m.group(3)), float(m.group(4))
    m = re.search(r'width="([\d.]+)"', svg_text)
    n = re.search(r'height="([\d.]+)"', svg_text)
    return (float(m.group(1)) if m else 1200.0, float(n.group(1)) if n else 800.0)


def _rotate_bbox(box: tuple[float, float, float, float], angle: float,
                 cx: float, cy: float) -> tuple[float, float, float, float]:
    """只处理 90° 轴标题；一般角度的 bbox 用外接框。"""
    if abs(abs(angle) - 90) < 1:
        w, h = box[2] - box[0], box[3] - box[1]
        return (cx - h / 2, cy - w / 2, cx + h / 2, cy + w / 2)
    return box


def _text_bbox(el) -> tuple[float, float, float, float]:
    text = "".join(el.itertext())
    x = float(el.get("x") or 0)
    y = float(el.get("y") or 0)
    size = float(el.get("font-size") or 16)
    anchor = el.get("text-anchor") or "start"
    box = text_bbox(x, y, text, int(round(size)), anchor,
                    (el.get("font-weight") or "").lower() == "bold")
    mt = re.search(r"rotate\(\s*(-?[\d.]+)\s+([-\d.]+)\s+([-\d.]+)", el.get("transform") or "")
    if mt:
        box = _rotate_bbox(box, float(mt.group(1)), float(mt.group(2)), float(mt.group(3)))
    return box


def _path_bbox(d: str) -> tuple[float, float, float, float] | None:
    toks = re.findall(r"[MLCZHV]|-?\d*\.?\d+(?:[eE][-+]?\d+)?", d)
    pts: list[tuple[float, float]] = []
    cur = (0.0, 0.0)
    i = 0
    cmd = ""
    while i < len(toks):
        t = toks[i]
        if len(t) == 1 and t in "MLCZHV":
            cmd = t
            i += 1
            continue
        if cmd in ("M", "L"):
            x, y = float(toks[i]), float(toks[i + 1])
            i += 2
            cur = (x, y)
            pts.append(cur)
        elif cmd == "H":
            cur = (float(toks[i]), cur[1])
            i += 1
            pts.append(cur)
        elif cmd == "V":
            cur = (cur[0], float(toks[i]))
            i += 1
            pts.append(cur)
        elif cmd == "C":
            for j in range(3):
                pts.append((float(toks[i + 2 * j]), float(toks[i + 2 * j + 1])))
            cur = pts[-1]
            i += 6
        elif cmd == "Z":
            i += 1
        else:
            i += 1
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _points_bbox(points: str) -> tuple[float, float, float, float] | None:
    nums = [float(x) for x in NUM.findall(points)]
    if len(nums) < 2:
        return None
    xs, ys = nums[0::2], nums[1::2]
    return (min(xs), min(ys), max(xs), max(ys))


def audit_svg(svg_text: str) -> dict[str, Any]:
    root = etree.fromstring(svg_text.encode("utf-8"))
    W, H = _viewbox(svg_text)
    items: list[dict] = []
    for el in root.iter():
        if any(etree.QName(p).localname == "defs" for p in el.iterancestors()):
            continue
        tag = etree.QName(el).localname
        if tag in ("svg", "defs", "marker", "style", "g"):
            continue
        box = None
        if tag == "text":
            box = _text_bbox(el)
        elif tag == "rect":
            x, y = float(el.get("x") or 0), float(el.get("y") or 0)
            w, h = float(el.get("width") or 0), float(el.get("height") or 0)
            box = (x, y, x + w, y + h)
        elif tag == "line":
            x1, y1 = float(el.get("x1") or 0), float(el.get("y1") or 0)
            x2, y2 = float(el.get("x2") or 0), float(el.get("y2") or 0)
            box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
        elif tag in ("polygon", "polyline"):
            box = _points_bbox(el.get("points") or "")
        elif tag == "circle":
            cx, cy, r = float(el.get("cx") or 0), float(el.get("cy") or 0), float(el.get("r") or 0)
            box = (cx - r, cy - r, cx + r, cy + r)
        elif tag == "path":
            box = _path_bbox(el.get("d") or "")
        if box is None:
            continue
        item = {
            "tag": tag,
            "role": el.get("data-role") or "",
            "id": el.get("id") or el.get("data-entity") or el.get("data-rel") or "",
            "bbox": [round(v, 2) for v in box],
        }
        item["inside"] = box[0] >= -0.5 and box[1] >= -0.5 and box[2] <= W + 0.5 and box[3] <= H + 0.5
        items.append(item)
    return {"viewBox": [W, H], "items": items,
            "outside": [i for i in items if not i["inside"]],
            "ok": all(i["inside"] for i in items)}
