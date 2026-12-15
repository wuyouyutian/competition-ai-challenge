#!/usr/bin/env python3
"""Read a starting figure SVG back into a spec, or rebuild a foreign one.

Own-format SVGs (data-role="entity") round-trip: entity ids, types,
compartments, box geometry, edge endpoints (data-from/data-to, falling back
to geometric endpoint matching for older SVGs), legend-derived encodings and
the embedded spec metadata (metrics and their sources).

A foreign SVG without data-* attributes only contributes its <text> labels;
those entities are marked provenance="inherited" and never dressed up as a
line+quote source.  A raster starting figure is refused upstream.
"""
from __future__ import annotations

import html
import json
import re

from parse_case import build_encodings, caption, layout, species_of
from render_svg import EDGE_COLOR, EVIDENCE_WIDTH, SIZE_MIN, SIZE_MAX, build_legend, lerp

VALID_ZONES = {"extracellular", "membrane", "intracellular", "nucleus"}
ZONE_ORDER = ["extracellular", "membrane", "intracellular", "nucleus"]
TYPES = {"gene", "protein", "complex", "family", "process", "undetermined"}
EDGE_TYPES = set(EDGE_COLOR)
DEFAULT_FILL = lerp("#DCE9F7", "#1F4E79", 0.5)
DEFAULT_SCALE = round(SIZE_MIN + (SIZE_MAX - SIZE_MIN) * 0.5, 3)  # 0.89


def _attrs(tag: str) -> dict[str, str]:
    return {k: html.unescape(v) for k, v in re.findall(r'([:\w-]+)="([^"]*)"', tag)}


def _src_from_attr(val: str) -> dict:
    if not val:
        return {"provenance": "starting_svg"}
    if val.startswith("L") and val[1:].isdigit():
        return {"line": int(val[1:]), "quote": "", "provenance": "starting_svg"}
    return {"provenance": val}


def _read_meta(svg_text: str) -> dict:
    m = re.search(r'<metadata id="bio-spec-meta">(.*?)</metadata>', svg_text, re.S)
    if not m:
        return {}
    try:
        data = json.loads(html.unescape(m.group(1)))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _read_title(svg_text: str) -> str:
    m = re.search(r'<g id="layer-labels"[^>]*>(.*?)</g>', svg_text, re.S)
    body = m.group(1) if m else ""
    t = re.search(r"<text\b[^>]*>(.*?)</text>", body, re.S)
    if not t:
        return ""
    return html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip()


def _legend_layer(svg_text: str) -> str:
    m = re.search(r'<g id="layer-legend"[^>]*>(.*?)</g>', svg_text, re.S)
    return m.group(1) if m else ""


def _invert_fill(fill: str):
    """Return the 0..1 map value whose lerp reproduces this fill, else None."""
    fill = (fill or "").upper()
    for k in range(0, 1001):
        if lerp("#DCE9F7", "#1F4E79", k / 1000.0).upper() == fill:
            return k / 1000.0
    return None


def _invert_scale(scale: float):
    v = (scale - SIZE_MIN) / (SIZE_MAX - SIZE_MIN)
    if v < -0.01 or v > 1.01:
        return None
    return round(max(0.0, min(1.0, v)), 3)


def _nearest_anchor(pt, anchors):
    best, bd = None, 3.0
    for eid, pts in anchors.items():
        for ax, ay in pts:
            d = ((ax - pt[0]) ** 2 + (ay - pt[1]) ** 2) ** 0.5
            if d < bd:
                bd, best = d, eid
    return best


def _own_spec(svg_text: str) -> tuple[dict, dict]:
    meta = _read_meta(svg_text)
    labels: dict[str, tuple[str, bool]] = {}
    for m in re.finditer(r"<text\b([^>]*)>(.*?)</text>", svg_text, re.S):
        a = _attrs(m.group(1))
        if a.get("data-role") != "entity-label":
            continue
        txt = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        labels[a.get("data-entity", "")] = (txt, 'font-style="italic"' in m.group(1))

    entities: list[dict] = []
    boxes: dict[str, dict] = {}
    for tag in re.findall(r"<rect\b[^>]*>", svg_text):
        a = _attrs(tag)
        if a.get("data-role") != "entity":
            continue
        eid = a.get("data-entity", "")
        txt, italic = labels.get(eid, (eid, False))
        sp, core = species_of(txt)
        etype = a.get("data-type") or "undetermined"
        if etype not in TYPES:
            etype = "undetermined"
        zone = a.get("data-compartment") or "intracellular"
        if zone not in VALID_ZONES:
            zone = "intracellular"
        try:
            scale = float(a.get("data-node-scale", "1.0"))
        except ValueError:
            scale = 1.0
        e = {
            "id": eid, "label": txt, "core": core or txt, "species": sp,
            "type": etype, "italic": bool(italic) or etype == "gene",
            "type_basis": (meta.get("type_basis") or {}).get(eid, "starting_svg"),
            "compartment": zone, "compartment_candidates": [zone],
            "compartment_history": [],
            "compartment_source": {"provenance": "starting_svg"},
            "source": _src_from_attr(a.get("data-source", "")),
            "node_scale": scale,
        }
        entities.append(e)
        x, y = float(a.get("x", 0)), float(a.get("y", 0))
        w, h = float(a.get("width", 0)), float(a.get("height", 0))
        cx, cy = x + w / 2.0, y + h / 2.0
        bb = a.get("data-bbox")
        if bb:
            try:
                x, y, w, h = [float(v) for v in bb.split(",")]
            except ValueError:
                pass
        cc = a.get("data-center")
        if cc:
            try:
                cx, cy = [float(v) for v in cc.split(",")]
            except ValueError:
                pass
        boxes[eid] = {"x": x, "y": y, "w": w, "h": h, "cx": cx,
                      "cy": cy, "scale": scale,
                      "data_source": a.get("data-source", "")}

    anchors = {}
    for eid, b in boxes.items():
        anchors[eid] = [(b["cx"], b["y"] + b["h"]), (b["cx"], b["y"]),
                        (b["x"] + b["w"], b["cy"]), (b["x"], b["cy"])]

    edges: list[dict] = []
    for tag in re.findall(r"<path\b[^>]*>", svg_text):
        a = _attrs(tag)
        if a.get("data-role") != "relation":
            continue
        eid = a.get("data-rel", "")
        frm = a.get("data-from", "")
        to = a.get("data-to", "")
        if (not frm or not to) and a.get("d"):
            nums = re.findall(r"-?\d+(?:\.\d+)?", a["d"])
            if len(nums) >= 4:
                if not frm:
                    frm = _nearest_anchor((float(nums[0]), float(nums[1])), anchors) or ""
                if not to:
                    to = _nearest_anchor((float(nums[-2]), float(nums[-1])), anchors) or ""
        etype = a.get("data-rel-type") or "activation"
        if etype not in EDGE_TYPES:
            etype = "activation"
        lab = a.get("data-label")
        if lab is None:
            lab = {"phosphorylation": "P", "ubiquitination": "Ub",
                   "binding": "结合", "recruitment": "募集",
                   "transport": "转运"}.get(etype, etype)
        edges.append({
            "id": eid or f"edge-{len(edges) + 1}", "from": frm, "to": to,
            "type": etype, "verb": a.get("data-verb") or None,
            "evidence": a.get("data-evidence") or "direct",
            "label": lab, "source": _src_from_attr(a.get("data-source", "")),
        })

    spec = {
        "title": meta.get("title") or _read_title(svg_text),
        "entities": entities, "edges": edges, "compartments": [],
        "encodings": {}, "missing": list(meta.get("missing") or []),
        "aliases": dict(meta.get("aliases") or {}),
        "alias_sources": dict(meta.get("alias_sources") or {}),
        "lines": [], "metric_sources": dict(meta.get("metric_sources") or {}),
        "encoding_source": dict(meta.get("encoding_source") or {}),
        "compartment_conflicts": list(meta.get("compartment_conflicts") or []),
        "metrics": dict(meta.get("metrics") or {}),
    }
    seen = {e["compartment"] for e in entities}
    spec["compartments"] = [z for z in ZONE_ORDER if z in seen] or ["intracellular"]

    legend = _legend_layer(svg_text)
    has_meta = bool(meta.get("metrics"))
    if not has_meta:
        _recover_metrics_from_svg(spec, boxes, svg_text, legend)

    spec["encodings"] = build_encodings(spec)
    for k in spec["encodings"]:
        spec["encoding_source"].setdefault(k, {"provenance": "starting_svg"})
    spec["layout"] = layout(spec)
    spec["caption"] = caption(spec)
    spec["legend_items"] = build_legend(spec)

    starting = {"format": "own", "boxes": boxes, "meta_present": has_meta,
                "svg_width": _svg_dim(svg_text, "width"),
                "svg_height": _svg_dim(svg_text, "height")}
    return spec, starting


def _svg_dim(svg_text: str, name: str) -> float:
    m = re.search(rf'<svg\b[^>]*\b{name}="([\d.]+)"', svg_text)
    return float(m.group(1)) if m else 0.0


def _recover_metrics_from_svg(spec: dict, boxes: dict, svg_text: str, legend: str) -> None:
    """Best-effort recovery for v3-format SVGs that carry no metadata block."""
    metrics = spec["metrics"]
    has_color = 'data-role="legend-swatch"' in legend
    has_size = 'data-role="size-sample"' in legend
    has_sig = 'data-legend-key="significance"' in legend
    has_time = 'data-legend-key="time"' in legend
    rects = [a for a in (_attrs(t) for t in re.findall(r"<rect\b[^>]*>", svg_text))
             if a.get("data-role") == "entity"]
    by_id = {a.get("data-entity", ""): a for a in rects}

    vals = {}
    for e in spec["entities"]:
        a = by_id.get(e["id"], {})
        key = e.get("core") or e["label"]
        v = None
        if has_color:
            fill = a.get("fill", "")
            if fill and fill.upper() != DEFAULT_FILL.upper():
                v = _invert_fill(fill)
        if v is None and has_size:
            try:
                sc = float(a.get("data-node-scale", ""))
            except ValueError:
                sc = None
            if sc is not None and abs(sc - DEFAULT_SCALE) > 0.0015:
                v = _invert_scale(sc)
        if v is not None:
            vals[key] = v
    if vals:
        # Scale the normalized values back to the [min, max] printed in the legend.
        lo, hi = 0.0, 1.0
        m = re.search(r"表达量范围\s*([0-9.]+)\s*[–\-—]\s*([0-9.]+)", legend)
        if m:
            try:
                lo, hi = float(m.group(1)), float(m.group(2))
            except ValueError:
                pass
        for k, v in vals.items():
            metrics.setdefault(k, {})["表达量"] = round(lo + (hi - lo) * v, 4)

    if has_sig:
        p_by_sw = {1.8: 0.2, 3.2: 0.02, 4.6: 0.005, 6.0: 0.0005}
        for e in spec["entities"]:
            a = by_id.get(e["id"], {})
            try:
                sw = float(a.get("stroke-width", ""))
            except ValueError:
                continue
            if sw in p_by_sw:
                metrics.setdefault(e["label"], {})["显著性"] = p_by_sw[sw]

    if has_time:
        id_to_label = {e["id"]: e["label"] for e in spec["entities"]}
        groups = _read_time_groups(svg_text, boxes, id_to_label)
        for label, tval in groups.items():
            metrics.setdefault(label, {})["时间点"] = tval


def _read_time_groups(svg_text: str, boxes: dict, id_to_label: dict) -> dict:
    """Time groups are dashed rects with a following 't=6h' text; members by centre."""
    out = {}
    m = re.search(r'<g id="layer-compartments"[^>]*>(.*?)</g>', svg_text, re.S)
    body = m.group(1) if m else ""
    tokens = list(re.finditer(r'<(rect|text)\b([^>]*)>(?:(.*?)</text>)?', body, re.S))
    pending = None
    for tk in tokens:
        a = _attrs(tk.group(2))
        if tk.group(1) == "rect" and a.get("data-role") == "time-group":
            pending = (float(a.get("x", 0)), float(a.get("y", 0)),
                       float(a.get("width", 0)), float(a.get("height", 0)))
        elif tk.group(1) == "text" and pending is not None:
            txt = html.unescape(re.sub(r"<[^>]+>", "", tk.group(3) or "")).strip()
            mt = re.match(r"t\s*=\s*(\S+)", txt)
            if mt:
                x, y, w, h = pending
                for eid, b in boxes.items():
                    cx, cy = b["cx"], b["cy"]
                    if x <= cx <= x + w and y <= cy <= y + h:
                        label = id_to_label.get(eid, eid)
                        out[label] = mt.group(1)
                pending = None
    return out


def _external_spec(svg_text: str) -> tuple[dict, dict]:
    texts = []
    for m in re.finditer(r"<text\b[^>]*>(.*?)</text>", svg_text, re.S):
        t = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
        if t:
            texts.append(t)
    uniq, seen = [], set()
    for t in texts:
        if t.startswith(("图 ", "图", "Figure", "Fig.", "图例")):
            continue
        k = t.lower()
        if k in seen:
            continue
        seen.add(k)
        uniq.append(t)
    entities = []
    for i, t in enumerate(uniq[:60]):
        sp, core = species_of(t)
        entities.append({
            "id": f"inherited-{i + 1}", "label": t, "core": core or t, "species": sp,
            "type": "undetermined", "italic": False,
            "type_basis": "外部 SVG 文本，未判定",
            "compartment": "intracellular", "compartment_candidates": [],
            "compartment_history": [],
            "compartment_source": {"provenance": "inherited"},
            "source": {"provenance": "inherited"},
        })
    spec = {
        "title": _read_title(svg_text) or "",
        "entities": entities, "edges": [], "compartments": ["intracellular"],
        "encodings": {}, "missing": [{
            "field": "starting_figure_external",
            "reason": "外部 SVG 无 data-*，仅按 <text> 重建；provenance=inherited，不冒充 line+quote",
            "certainty": "undetermined"}],
        "aliases": {}, "alias_sources": {}, "lines": [],
        "metric_sources": {}, "encoding_source": {}, "compartment_conflicts": [],
        "metrics": {}, "layout": layout({"entities": entities, "edges": []}),
        "caption": "", "legend_items": [],
    }
    if not spec["title"]:
        spec["title"] = spec.get("title") or ""
    spec["legend_items"] = build_legend(spec)
    spec["caption"] = caption(spec)
    return spec, {"format": "external", "boxes": {}, "meta_present": False}


def parse_svg(svg_text: str) -> dict:
    """Return {'spec': ..., 'starting': {...}} for an own or foreign SVG."""
    if "data-role=\"entity\"" in svg_text or "data-entity=" in svg_text:
        spec, starting = _own_spec(svg_text)
    else:
        spec, starting = _external_spec(svg_text)
    return {"spec": spec, "starting": starting}


if __name__ == "__main__":
    import sys
    with open(sys.argv[1], encoding="utf-8") as fh:
        out = parse_svg(fh.read())
    s = out["spec"]
    print(json.dumps({"entities": len(s["entities"]), "edges": len(s["edges"]),
                      "encodings": list(s["encodings"]), "title": s["title"],
                      "format": out["starting"]["format"],
                      "boxes": len(out["starting"]["boxes"])}, ensure_ascii=False))
