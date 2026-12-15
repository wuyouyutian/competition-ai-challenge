#!/usr/bin/env python3
"""Choose template layouts by placeholder inventory and master declaration order."""
from __future__ import annotations
from parse_template import parse

TITLE = ("title", "ctrTitle")
BODY = ("body", "subTitle", "obj")


def types(layout: dict) -> set[str]:
    return {p["type"] for p in layout.get("placeholders", [])}


def _score(layout: dict, required: tuple[str, ...] = ()) -> int:
    ts = types(layout)
    name = layout.get("name", "").lower()
    if not (ts & set(TITLE)) or not (ts & set(BODY)):
        return -10_000
    if any(r not in ts for r in required):
        return -10_000
    s = 0
    if "title and content" in name or "title & content" in name:
        s += 120
    elif "content" in name:
        s += 100
    elif "body" in name or "text" in name:
        s += 60
    if "title only" in name or "section" in name:
        s -= 200
    if "title slide" in name:
        s -= 150
    # master declaration order: earlier wins when names/placeholders tie
    s -= int(layout.get("master", 1)) * 5
    # prefer a layout whose body is a real body placeholder over subtitle
    if "body" in ts or "obj" in ts:
        s += 15
    return s


def fallback(template: bytes) -> tuple[dict, list[str]]:
    """Return the best available layout even when no layout has both title and body.
    This preserves the template part and geometry; missing title/body are filled
    as explicit free placeholders by build_v2 instead of failing the whole run."""
    spec = parse(template, "layout-select")
    if not spec["layouts"]:
        raise RuntimeError("template_conflict: template has no slide layout")
    def partial(layout):
        ts = types(layout)
        name = layout.get("name", "").lower()
        s = 0
        if "title and content" in name or "title & content" in name:
            s += 120
        elif "content" in name:
            s += 100
        elif "body" in name or "text" in name:
            s += 60
        if "title slide" in name:
            s -= 20
        if "title" not in name and not (ts & set(TITLE)):
            s -= 200
        if not (ts & set(BODY)):
            s -= 30
        if "pic" in ts:
            s += 15
        if "tbl" in ts or "chart" in ts:
            s += 10
        s -= int(layout.get("master", 1)) * 5
        return s

    cands = sorted(spec["layouts"],
                   key=lambda l: (partial(l), -int(l.get("master", 1))), reverse=True)
    best = cands[0]
    reasons = []
    if not (types(best) & set(TITLE)):
        reasons.append("missing_title_placeholder")
    if not (types(best) & set(BODY)):
        reasons.append("missing_body_placeholder")
    return best, reasons


def choose(template: bytes, required: tuple[str, ...] = ()) -> tuple[dict, list[dict]]:
    spec = parse(template, "layout-select")
    cands = sorted(spec["layouts"], key=lambda l: (_score(l, required), -int(l.get("master", 1))), reverse=True)
    good = [c for c in cands if _score(c, required) > -9000]
    if not good:
        raise RuntimeError("template_conflict: no layout with title + body placeholder")
    return good[0], cands


def content(template: bytes, required: tuple[str, ...] = ()) -> tuple[dict, list[dict]]:
    return choose(template, required)


def title(template: bytes) -> dict:
    spec = parse(template, "layout-select")
    def score(l):
        ts = types(l)
        name = l.get("name", "").lower()
        if not (ts & set(TITLE)):
            return -10_000
        if not (ts & (set(BODY) | {"subTitle"})):
            return -9_000
        s = 0
        if "title slide" in name:
            s += 150
        elif "title" in name:
            s += 40
        if "section" in name:
            s -= 100
        s -= int(l.get("master", 1)) * 5
        return s
    good = [l for l in spec["layouts"] if score(l) > -8_000]
    if not good:
        return fallback(template)[0]
    return max(good, key=lambda l: (score(l), -int(l.get("master", 1))))
