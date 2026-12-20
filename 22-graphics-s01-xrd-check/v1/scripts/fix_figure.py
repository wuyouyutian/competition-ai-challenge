#!/usr/bin/env python3
"""Check and repair an agreed two-panel XRD figure package.

Runtime contract:
    fix_figure.py <figure_package_dir> <output_dir>

Input package (provided by the platform):
    figure.svg, figure.png, data.json, tools/svg2png.py

Outputs:
    figure.svg   repaired vector figure
    figure.png   rerendered bitmap from the repaired SVG
    issues.json  itemized element/problem/fix records
    result.json  platform-style result record

The repair is deliberately conservative: every edit is tied to a value in
data.json and to a semantic SVG element (id/class/data-* attribute, legend
swatch, or explicit sample/peak/card context).  Experimental path geometry is
never rewritten.  A malformed or ambiguous element is left unchanged and
reported as uncertainty instead of being guessed at.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

sys.dont_write_bytecode = True

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
try:
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)
except Exception:
    pass

try:
    from PIL import Image, ImageColor
except Exception:  # Pillow is used only for validation/bitmap checks
    Image = None
    ImageColor = None


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _local(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _attr(el: ET.Element, name: str, default: str | None = None) -> str | None:
    if name in el.attrib:
        return el.attrib.get(name)
    for key, value in el.attrib.items():
        if _local(key) == name:
            return value
    return default


def _text(el: ET.Element) -> str:
    return "".join(el.itertext()).strip()


def _set_text(el: ET.Element, value: str) -> None:
    """Set text while retaining the first tspan's style where present."""
    if not len(el):
        el.text = value
        return
    holders: list[ET.Element] = []

    def collect(node: ET.Element) -> None:
        if _local(node.tag) in ("tspan", "textPath", "title", "desc"):
            if _text(node):
                holders.append(node)
            return
        for child in list(node):
            collect(child)

    collect(el)
    if holders:
        first = holders[0]
        if not len(first):
            first.text = value
        else:
            first.text = value
        for other in holders[1:]:
            other.text = ""
        if el.text and not el.text.strip():
            el.text = el.text
    else:
        el.text = value


def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).lower()
    return re.sub(r"[^0-9a-z\u0370-\u03ff\u4e00-\u9fff]+", "", text)


def _norm_loose(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).lower()
    return re.sub(r"\s+", " ", text).strip()


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            number = float(value)
            return number if math.isfinite(number) else None
        except Exception:
            return None
    match = re.search(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", str(value))
    if not match:
        return None
    try:
        number = float(match.group(0))
        return number if math.isfinite(number) else None
    except Exception:
        return None


def _fmt_num(value: float, like: str | None = None) -> str:
    decimals = 0
    if like:
        match = re.search(r"\d+\.(\d+)", like)
        if match:
            decimals = min(len(match.group(1)), 6)
    if decimals:
        return f"{value:.{decimals}f}"
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.4f}".rstrip("0").rstrip(".")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _run(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _unique(seq: Iterable[str]) -> list[str]:
    seen = set()
    out = []
    for item in seq:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


# ---------------------------------------------------------------------------
# Colors
# ---------------------------------------------------------------------------

def _color_hex(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in ("none", "transparent", "inherit", "currentcolor"):
        return None
    if text.startswith("url("):
        return None
    if text.startswith("#"):
        hexpart = text[1:]
        if len(hexpart) == 3 and re.fullmatch(r"[0-9a-fA-F]{3}", hexpart):
            return "#" + "".join(c * 2 for c in hexpart).lower()
        if len(hexpart) == 6 and re.fullmatch(r"[0-9a-fA-F]{6}", hexpart):
            return "#" + hexpart.lower()
        if len(hexpart) == 8 and re.fullmatch(r"[0-9a-fA-F]{8}", hexpart):
            return "#" + hexpart[:6].lower()
        return None
    m = re.match(r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)", text, re.I)
    if m:
        vals = [max(0, min(255, int(round(float(x))))) for x in m.groups()[:3]]
        return "#" + "".join(f"{v:02x}" for v in vals)
    if ImageColor is not None:
        try:
            rgb = ImageColor.getrgb(text)
            if isinstance(rgb, tuple) and len(rgb) >= 3:
                return "#" + "".join(f"{int(v):02x}" for v in rgb[:3])
        except Exception:
            pass
    named = {
        "black": "#000000", "white": "#ffffff", "red": "#ff0000",
        "green": "#008000", "blue": "#0000ff", "gray": "#808080",
        "grey": "#808080", "orange": "#ffa500", "purple": "#800080",
        "brown": "#a52a2a", "pink": "#ffc0cb", "cyan": "#00ffff",
        "magenta": "#ff00ff", "yellow": "#ffff00",
        "tab:blue": "#1f77b4", "tab:orange": "#ff7f0e", "tab:green": "#2ca02c",
        "tab:red": "#d62728", "tab:purple": "#9467bd", "tab:brown": "#8c564b",
        "tab:pink": "#e377c2", "tab:gray": "#7f7f7f", "tab:grey": "#7f7f7f",
        "tab:olive": "#bcbd22", "tab:cyan": "#17becf",
    }
    return named.get(text.lower())


def _style_dict(el: ET.Element) -> dict[str, str]:
    style = _attr(el, "style") or ""
    out = {}
    for part in style.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _paint(el: ET.Element, prop: str) -> str | None:
    """Resolve a fill/stroke property from style first, then presentation attr."""
    prop = prop.lower()
    style = _style_dict(el)
    value = style.get(prop, _attr(el, prop))
    return _color_hex(value)


def _set_paint(el: ET.Element, prop: str, color: str) -> bool:
    prop = prop.lower()
    old = _paint(el, prop)
    if old == color:
        return False
    style = _attr(el, "style")
    if style is not None and re.search(rf"(?:^|;)\s*{prop}\s*:", style, re.I):
        new_parts = []
        for part in style.split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                if k.strip().lower() == prop:
                    part = f"{prop}:{color}"
            new_parts.append(part)
        el.set("style", ";".join(new_parts))
    elif style is not None and ("stroke" in style.lower() or "fill" in style.lower()):
        # Keep unrelated style entries and append the changed property.
        el.set("style", style.rstrip(";") + f";{prop}:{color}")
    else:
        el.set(prop, color)
    return True


def _stroke(el: ET.Element) -> str | None:
    return _paint(el, "stroke")


def _fill(el: ET.Element) -> str | None:
    return _paint(el, "fill")


# ---------------------------------------------------------------------------
# Data model normalization
# ---------------------------------------------------------------------------

def _walk_dicts(obj: Any, path: tuple[str, ...] = ()):
    if isinstance(obj, dict):
        yield obj, path
        for key, value in obj.items():
            yield from _walk_dicts(value, path + (str(key),))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            yield from _walk_dicts(value, path + (str(index),))


def _first_value(d: dict, keys: tuple[str, ...], default=None):
    for key in keys:
        if key in d and d[key] is not None:
            return d[key]
    return default


def _sample_name_value(d: dict) -> str | None:
    for key in ("name", "sample_name", "sampleName", "display_name", "label", "sample_label", "legend_label", "label_text", "title", "sample", "id", "sample_id", "sampleId", "code"):
        value = d.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _sample_id_value(d: dict, path: tuple[str, ...] = ()) -> str | None:
    for key in ("id", "sample_id", "sampleId", "sample_key", "sample", "code", "key"):
        value = d.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    # A mapping container key (samples: {"A": {...}}) is a stronger id than
    # the display label "Alpha phase".
    for part in reversed(path):
        if part and not part.isdigit() and part not in ("samples", "patterns", "curves", "series",
                                                       "xrd_patterns", "specimens"):
            return part
    for key in ("name", "sample_name", "sampleName", "label", "sample_label", "legend_label", "title"):
        value = d.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _extract_color(d: dict) -> str | None:
    for key in ("color", "colour", "color_hex", "colour_hex", "line_color", "lineColor", "curve_color", "curveColor", "stroke", "linecolor", "legend_color", "legendColor"):
        got = _color_hex(d.get(key))
        if got:
            return got
    style = d.get("style")
    if isinstance(style, dict):
        for key in ("color", "stroke", "line_color"):
            got = _color_hex(style.get(key))
            if got:
                return got
    elif isinstance(style, str):
        m = re.search(r"(?:stroke|color)\s*:\s*([^;]+)", style, re.I)
        if m:
            got = _color_hex(m.group(1))
            if got:
                return got
    return None


def _peak_from_item(item: Any, index: int) -> dict | None:
    if isinstance(item, (int, float)):
        pos = _as_float(item)
        return {"position": pos, "label": None, "hkl": None, "index": index, "raw": item} if pos is not None else None
    if isinstance(item, str):
        pos = _as_float(item)
        if pos is None:
            return None
        m_hkl_str = re.search(r"\([^)]{1,10}\)", item)
        return {"position": pos, "label": item, "hkl": m_hkl_str.group(0) if m_hkl_str else None,
                "index": index, "raw": item}
    if not isinstance(item, dict):
        return None
    pos = None
    for key in ("position", "pos", "position_deg", "two_theta", "twoTheta", "two_theta_deg", "two_theta_degrees", "2theta", "2theta_deg", "2θ", "2θ_deg", "theta", "angle", "x", "x_deg", "deg", "peak", "value"):
        if key in item:
            pos = _as_float(item.get(key))
            if pos is not None:
                break
    if pos is None:
        return None
    label = None
    for key in ("label", "text", "annotation", "name", "display", "peak_label", "title"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            label = value.strip()
            break
    hkl = None
    for key in ("hkl", "hkl_index", "hklIndex", "miller", "miller_index", "millerIndex", "indices", "plane"):
        value = item.get(key)
        if isinstance(value, (list, tuple)):
            hkl = "(" + "".join(str(x) for x in value) + ")"
        elif isinstance(value, str) and value.strip():
            hkl = value.strip()
        if hkl:
            break
    if not hkl and isinstance(label, str):
        m_hkl_label = re.search(r"\([^)]{1,10}\)", label)
        if m_hkl_label:
            hkl = m_hkl_label.group(0)
    idx = item.get("index", item.get("i", index))
    try:
        idx = int(idx)
    except Exception:
        idx = index
    return {"position": pos, "label": label, "hkl": hkl, "index": idx, "raw": item}


def _extract_peaks(d: dict) -> list[dict]:
    candidates = []
    for key in ("peaks", "peak_positions", "peakPositions", "peak_list", "peakList", "positions", "diffraction_peaks",
                "annotated_peaks", "annotations", "peak_labels", "peakLabels", "labels", "peaks_deg", "peaks_degs", "peak_positions_deg"):
        if key in d and d[key] is not None:
            candidates.append(d[key])
    peaks: list[dict] = []
    for raw in candidates:
        if isinstance(raw, list):
            for i, item in enumerate(raw):
                peak = _peak_from_item(item, i)
                if peak:
                    peaks.append(peak)
        elif isinstance(raw, dict):
            # mapping label/index -> position or peak object
            for key, item in raw.items():
                key_pos = _as_float(key)
                if isinstance(item, dict):
                    peak = _peak_from_item(item, len(peaks))
                    if peak is None and key_pos is not None:
                        hkl_val = None
                        for hk in ("hkl", "miller", "miller_index", "plane"):
                            if isinstance(item.get(hk), str) and item.get(hk).strip():
                                hkl_val = item[hk].strip()
                                break
                        peak = {"position": key_pos, "label": None, "hkl": hkl_val,
                                "index": len(peaks), "raw": item}
                    if peak and peak.get("position") is None and key_pos is not None:
                        peak["position"] = key_pos
                    if peak:
                        if not peak.get("label") and isinstance(key, str) and key_pos is None:
                            peak["label"] = key
                        peaks.append(peak)
                else:
                    pos = _as_float(item)
                    if isinstance(item, str) and re.fullmatch(r"\s*\([^)]{1,10}\)\s*", item):
                        pos = None
                    if pos is not None:
                        peaks.append({"position": pos, "label": str(key) if isinstance(key, str) else None,
                                      "hkl": None, "index": len(peaks), "raw": item})
                    elif key_pos is not None:
                        label = str(item).strip() if isinstance(item, str) else None
                        hkl = label if label and re.fullmatch(r"\([^)]{1,10}\)", label) else None
                        peaks.append({"position": key_pos, "label": label, "hkl": hkl,
                                      "index": len(peaks), "raw": item})
        if peaks:
            break
    # De-duplicate while preserving order, in case both peaks and peak_labels were present.
    out = []
    seen = set()
    for peak in peaks:
        key = (round(peak["position"], 6) if peak.get("position") is not None else None,
               _norm(peak.get("label")), _norm(peak.get("hkl")))
        if key not in seen:
            seen.add(key)
            out.append(peak)
    return out


def _pattern_info(d: dict) -> Any:
    for key in ("pattern", "curve", "data", "xy", "points", "profile", "raw_data"):
        if key in d and d[key] is not None:
            return d[key]
    return None


def _looks_like_sample(d: dict, path: tuple[str, ...]) -> bool:
    if not isinstance(d, dict):
        return False
    if any(p.lower() in ("peaks", "peak_positions", "positions", "standards", "pdf_cards", "cards",
                         "references", "standard", "pdf_card", "reference", "standard_card",
                         "pdf_cards") for p in path):
        return False
    has_name = any(isinstance(d.get(k), str) and d.get(k).strip()
                   for k in ("name", "sample_name", "display_name", "label", "title", "sample"))
    has_id = any(isinstance(d.get(k), str) and d.get(k).strip()
                 for k in ("id", "sample_id", "code", "key"))
    has_content = any(k in d for k in ("peaks", "peak_positions", "peakPositions", "peak_list", "peakList",
                                       "positions", "diffraction_peaks", "peaks_deg", "peaks_degs", "peak_positions_deg",
                                       "annotations", "peak_labels", "pattern", "curve", "data", "xy",
                                       "points", "color", "colour", "lineColor", "curveColor",
                                       "line_color", "stroke", "pdf_card", "card"))
    if has_content and (has_name or has_id):
        return True
    # Mapping-style sample objects may only have id + peaks/color; reject peak-like dicts.
    if has_id and any(k in d for k in ("peaks", "peaks_deg", "peaks_degs", "pattern", "curve", "color", "pdf_card")):
        return True
    return False


def _find_sample_dicts(raw: Any) -> list[tuple[dict, tuple[str, ...]]]:
    if isinstance(raw, list):
        direct = [(d, (str(i),)) for i, d in enumerate(raw) if isinstance(d, dict) and _looks_like_sample(d, (str(i),))]
        if direct:
            return direct
    if isinstance(raw, dict):
        # Prefer explicit sample containers anywhere near the top.
        for key in ("samples", "patterns", "curves", "series", "xrd_patterns", "specimens"):
            value = raw.get(key)
            if isinstance(value, list):
                found = [(d, (key, str(i))) for i, d in enumerate(value)
                         if isinstance(d, dict) and _looks_like_sample(d, (key, str(i)))]
                if found:
                    return found
            elif isinstance(value, dict):
                found = [(d, (key, str(k))) for k, d in value.items()
                         if isinstance(d, dict) and _looks_like_sample(d, (key, str(k)))]
                if found:
                    return found
    found: list[tuple[dict, tuple[str, ...]]] = []
    for d, path in _walk_dicts(raw):
        if _looks_like_sample(d, path):
            found.append((d, path))
    # Keep the shallowest / largest sample-like objects, deduplicate by id/name/path.
    seen = set()
    out = []
    for d, path in found:
        key = (path[:1], _sample_id_value(d, path))
        if key in seen:
            continue
        seen.add(key)
        out.append((d, path))
    return out


def _card_value(d: dict) -> str | None:
    value = _first_value(d, ("card", "pdf_card", "pdf_number", "card_number", "pdf_no", "pdf",
                              "pdf_card_number", "pdf_reference", "reference", "standard"))
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, dict):
        nested = _card_value(value)
        if nested:
            return nested
    return None


def _looks_like_standard(d: dict, path: tuple[str, ...]) -> bool:
    if not isinstance(d, dict):
        return False
    has_card = any(k in d for k in ("card", "pdf_card", "pdfCard", "pdf_number", "pdfNumber", "card_number", "cardNumber",
                                    "pdf_no", "pdfNo", "pdf", "pdf_card_number", "pdf_reference", "pdfReference",
                                    "pdf_card_no", "card_id", "pdf_id", "pdf_code"))
    if not has_card:
        return False
    return bool(any(k in d for k in ("peaks", "peak_positions", "positions", "diffraction_peaks", "name", "id", "sample", "sample_id")))


def _extract_standards(raw: Any, samples: list[dict]) -> list[dict]:
    raw_items: list[tuple[dict, tuple[str, ...]]] = []
    if isinstance(raw, dict):
        for key in ("standards", "pdf_cards", "cards", "references", "standard_cards", "pdf_reference"):
            value = raw.get(key)
            if isinstance(value, list):
                raw_items.extend((d, (key, str(i))) for i, d in enumerate(value) if isinstance(d, dict))
            elif isinstance(value, dict):
                raw_items.extend((d, (key, str(k))) for k, d in value.items() if isinstance(d, dict))
        if not raw_items:
            for d, path in _walk_dicts(raw):
                if _looks_like_standard(d, path):
                    raw_items.append((d, path))
    standards: list[dict] = []
    seen = set()
    for d, path in raw_items:
        card = _card_value(d)
        if not card:
            continue
        sid = _sample_id_value(d, path) or card
        key = (sid, _norm(card))
        if key in seen:
            continue
        seen.add(key)
        name = _sample_name_value(d)
        standards.append({
            "id": str(sid), "name": name, "card": card.strip(),
            "card_core": _card_core(card), "peaks": _extract_peaks(d),
            "color": _extract_color(d), "sample_ids": [],
            "raw": d, "path": path,
        })
    # Attach standards embedded in samples and link by sample reference.
    for sample in samples:
        raw = sample.get("raw") or {}
        embedded = None
        for key in ("standard", "pdf_card", "pdfCard", "card", "pdf", "reference", "pdf_reference", "pdfReference", "standard_card"):
            if key in raw and raw[key] is not None:
                embedded = raw[key]
                break
        if isinstance(embedded, dict):
            card = _card_value(embedded)
            if card:
                std = next((s for s in standards if _norm(s["card_core"]) == _norm(_card_core(card))), None)
                if std is None:
                    std = {"id": f"std-{sample['id']}", "name": _sample_name_value(embedded),
                           "card": card.strip(), "card_core": _card_core(card),
                           "peaks": _extract_peaks(embedded), "color": _extract_color(embedded),
                           "sample_ids": [], "raw": embedded, "path": ()}
                    standards.append(std)
                if sample["id"] not in std["sample_ids"]:
                    std["sample_ids"].append(sample["id"])
        elif isinstance(embedded, str) and embedded.strip():
            sample["card_ref"] = embedded.strip()
    for std in standards:
        raw = std.get("raw") or {}
        refs = []
        for key in ("sample", "sample_id", "sampleId", "sample_name", "sampleName", "sample_ref", "owner", "for", "belongs_to"):
            val = raw.get(key)
            if isinstance(val, str) and val.strip():
                refs.append(val.strip())
        for ref in refs:
            for sample in samples:
                if _norm(ref) in {_norm(sample["id"]), _norm(sample["name"]), _norm(sample.get("raw", {}).get("id"))}:
                    if sample["id"] not in std["sample_ids"]:
                        std["sample_ids"].append(sample["id"])
        # If no explicit link, a standard whose id/name matches a sample may belong to it.
        if not std["sample_ids"]:
            for sample in samples:
                if _norm(std["id"]) in {_norm(sample["id"]), _norm(sample["name"])}:
                    std["sample_ids"].append(sample["id"])
    return standards


def _card_core(card: str) -> str:
    text = unicodedata.normalize("NFKC", str(card or "")).strip()
    text = re.sub(r"(?i)^(?:PDF|JCPDS|ICDD)\s*(?:#|No\.?|:|-)?\s*", "", text).strip()
    return text


def _card_norm(card: str) -> str:
    return re.sub(r"[^0-9A-Za-z]+", "", _card_core(card)).lower()


def _normalize_model(raw: Any, package_dir: Path) -> dict:
    raw_samples = _find_sample_dicts(raw)
    samples: list[dict] = []
    seen_ids = set()
    for d, path in raw_samples:
        sid = _sample_id_value(d, path)
        name = _sample_name_value(d) or sid
        if not sid or not name:
            continue
        key = (sid, _norm(name))
        if key in seen_ids:
            continue
        seen_ids.add(key)
        sample = {
            "id": str(sid), "name": str(name), "color": _extract_color(d),
            "peaks": _extract_peaks(d), "pattern": _pattern_info(d),
            "card_ref": None, "raw": d, "path": path,
        }
        samples.append(sample)
    standards = _extract_standards(raw, samples)
    # Attach card strings referenced directly on samples.
    for sample in samples:
        ref = sample.get("card_ref")
        if not ref:
            continue
        std = next((s for s in standards if _norm(s["card_core"]) == _norm(_card_core(ref))), None)
        if std is None:
            std = {"id": f"std-{sample['id']}", "name": sample["name"], "card": ref,
                   "card_core": _card_core(ref), "peaks": [], "color": sample["color"],
                   "sample_ids": [sample["id"]], "raw": {}, "path": ()}
            standards.append(std)
        elif sample["id"] not in std["sample_ids"]:
            std["sample_ids"].append(sample["id"])
    case_id = None
    if isinstance(raw, dict):
        for key in ("case_id", "caseId", "task_id", "id", "name"):
            value = raw.get(key)
            if isinstance(value, (str, int)) and str(value).strip():
                case_id = str(value).strip()
                break
    if not case_id:
        case_id = package_dir.name
    layout = None
    if isinstance(raw, dict):
        value = _first_value(raw, ("layout", "figure_layout", "panel_layout", "column_layout", "columns"))
        if isinstance(value, dict):
            value = _first_value(value, ("type", "name", "mode", "value", "columns"))
        if value is not None:
            layout = str(value)
    return {"case_id": case_id, "samples": samples, "standards": standards,
            "layout": layout, "raw": raw}


# ---------------------------------------------------------------------------
# SVG semantic inspection
# ---------------------------------------------------------------------------

def _get_attr_any(el: ET.Element, names: tuple[str, ...]) -> str | None:
    for name in names:
        value = _attr(el, name)
        if value is not None and str(value).strip():
            return value
    return None


def _element_hint(el: ET.Element) -> str:
    parts: list[str] = []
    for key in ("id", "class", "role", "aria-label", "data-role", "data-element",
                "data-type", "data-name", "data-sample", "data-sample-id",
                "data-curve", "data-series", "data-peak", "data-peak-index",
                "data-card", "data-pdf", "data-standard", "data-axis"):
        value = _attr(el, key)
        if value:
            parts.append(str(value))
    for child in list(el):
        if _local(child.tag) in ("title", "desc"):
            parts.append(_text(child))
    return " ".join(parts).lower()


def _ancestor_hints(el: ET.Element, parent_map: dict[ET.Element, ET.Element], levels: int = 4) -> str:
    parts = [_element_hint(el)]
    cur = el
    for _ in range(levels):
        cur = parent_map.get(cur)
        if cur is None:
            break
        parts.append(_element_hint(cur))
    return " ".join(parts).lower()


def _path_point_count(el: ET.Element) -> int:
    d = _attr(el, "d")
    if d:
        nums = re.findall(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", d)
        return len(nums) // 2
    points = _attr(el, "points")
    if points:
        nums = re.findall(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", points)
        return len(nums) // 2
    return 0


def _is_curve_element(el: ET.Element, parent_map: dict[ET.Element, ET.Element]) -> bool:
    if _local(el.tag) not in ("path", "polyline"):
        return False
    hint = _ancestor_hints(el, parent_map, 2)
    if any(word in hint for word in ("legend", "swatch", "tick", "grid", "axis", "frame",
                                     "border", "background", "marker", "glyph", "arrow")):
        # An explicit curve/pattern role wins over a broad ancestor word.
        if not any(word in _element_hint(el) for word in ("curve", "pattern", "trace", "diffraction", "xrd")):
            return False
    points = _path_point_count(el)
    if points < 5:
        return False
    if _attr(el, "fill") is not None and _fill(el) is not None and _attr(el, "fill", "").lower() not in ("none", "transparent"):
        return False
    if _stroke(el) is None:
        return False
    return True


def _token_match(hint: str, key: str) -> bool:
    nk = _norm(key)
    nh = _norm(hint)
    if not nk or not nh:
        return False
    if len(nk) <= 2:
        # Short ids such as s1 must match a hyphen/underscore-delimited token.
        return bool(re.search(rf"(?:^|[^a-z0-9]){re.escape(str(key).lower())}(?:$|[^a-z0-9])", hint.lower()))
    return nk in nh


def _sample_keys(sample: dict) -> list[str]:
    keys = [sample.get("id"), sample.get("name")]
    raw = sample.get("raw") or {}
    for k in ("id", "sample_id", "sampleId", "sample", "code", "key", "name", "sample_name", "display_name", "label", "sample_label", "title"):
        if isinstance(raw.get(k), str):
            keys.append(raw.get(k))
    return _unique([str(k).strip() for k in keys if isinstance(k, str) and str(k).strip()])


def _clean_hint(hint: str) -> str:
    # Panel identifiers such as "panel-b" or "axes_a" can collide with a
    # one-letter sample id; they are layout labels, not sample references.
    return re.sub(r"(?i)\b(?:panel|subplot|axes)[-_][a-z0-9]+\b", " ", hint or "")


def _match_sample_from_hint(hint: str, samples: list[dict], parent_map=None, el=None) -> dict | None:
    hint = _clean_hint(hint)
    matches = []
    for sample in samples:
        for key in _sample_keys(sample):
            if _token_match(hint, key):
                matches.append((len(_norm(key)), sample))
                break
    if not matches:
        return None
    matches.sort(key=lambda pair: pair[0], reverse=True)
    if len(matches) > 1 and matches[0][0] == matches[1][0] and matches[0][1] is not matches[1][1]:
        return None
    return matches[0][1]


def _color_matches(color: str | None, samples: list[dict]) -> list[dict]:
    if not color:
        return []
    out = []
    for sample in samples:
        if sample.get("color") and color.lower() == sample["color"].lower():
            out.append(sample)
    return out


def _shape_y(el: ET.Element) -> float | None:
    for key in ("y", "cy", "y1", "y2"):
        value = _as_float(_attr(el, key))
        if value is not None:
            return value
    return None


def _shape_color(el: ET.Element) -> str | None:
    stroke = _stroke(el)
    fill = _fill(el)
    color = fill if (fill and fill.lower() not in ("#ffffff", "#000000")) else (stroke or fill)
    return color


def _find_swatch(el: ET.Element, parent_map: dict[ET.Element, ET.Element]) -> tuple[ET.Element | None, str | None]:
    """Find the painted non-text shape belonging to a legend entry."""
    text_y = _shape_y(el)
    branch: ET.Element | None = el
    cur: ET.Element | None = el
    shape_tags = ("rect", "line", "path", "circle", "ellipse", "polygon", "polyline", "use")
    for _ in range(4):
        cur = parent_map.get(cur) if cur is not None else None
        if cur is None:
            break
        texts = [x for x in cur.iter() if _local(x.tag) == "text" and _text(x).strip()]
        if len(texts) == 1:
            shapes = []
            for x in cur.iter():
                if _local(x.tag) not in shape_tags:
                    continue
                if x is el or el in list(x.iter()):
                    continue
                color = _shape_color(x)
                if not color:
                    continue
                priority = 1 if color.lower() in ("#ffffff", "#000000") else 0
                shapes.append((priority, x, color))
            if shapes:
                shapes.sort(key=lambda item: item[0])
                return shapes[0][1], shapes[0][2]
        # Multiple entries may be separate sibling groups under one legend.
        # Use the nearest preceding painted shape whose y is near this text.
        siblings = list(cur)
        idx = siblings.index(branch) if branch in siblings else -1
        candidates: list[tuple[float, ET.Element, str]] = []
        for sib in reversed(siblings[:idx] if idx >= 0 else siblings):
            for x in [sib, *list(sib.iter())]:
                if _local(x.tag) not in shape_tags:
                    continue
                color = _shape_color(x)
                if not color:
                    continue
                sy = _shape_y(x)
                if text_y is not None and sy is not None:
                    delta = abs(sy - text_y)
                    if delta > 25:
                        continue
                else:
                    delta = 999.0
                candidates.append((delta, x, color))
            if candidates:
                break
        if candidates:
            candidates.sort(key=lambda item: item[0])
            return candidates[0][1], candidates[0][2]
        branch = cur
    return None, None

def _find_legend_entries(root: ET.Element, samples: list[dict],
                         parent_map: dict[ET.Element, ET.Element]) -> list[dict]:
    entries: list[dict] = []
    sample_names = {id(s): s for s in samples}
    texts = [el for el in root.iter() if _local(el.tag) == "text" and _text(el).strip()]
    for el in texts:
        text = _text(el)
        nt = _norm(text)
        if not nt:
            continue
        hint = _ancestor_hints(el, parent_map, 3)
        current_match = None
        for sample in samples:
            if any(nt == _norm(k) for k in _sample_keys(sample)):
                current_match = sample
                break
        looks_legend = ("legend" in hint or "legend" in (parent_map.get(el) is not None and _element_hint(parent_map.get(el)) or ""))
        # A text next to a painted shape and matching/containing a sample name is
        # treated as a legend entry only when a legend context or a short label exists.
        swatch, swatch_color = _find_swatch(el, parent_map) if looks_legend else (None, None)
        if not looks_legend and current_match is not None:
            # Some templates put legend items in a sibling group without "legend" in its id.
            # Require a nearby short shape and a short text (not an axis title).
            nearby = []
            parent = parent_map.get(el)
            if parent is not None:
                for x in parent.iter():
                    if _local(x.tag) in ("rect", "line", "path", "circle", "ellipse", "polygon", "polyline") and x is not el:
                        if _stroke(x) or _fill(x):
                            nearby.append(x)
            if nearby and len(text) <= 80:
                swatch, swatch_color = _find_swatch(el, parent_map)
                looks_legend = True
        if not looks_legend:
            continue
        entry_hint = _ancestor_hints(el, parent_map, 3)
        intended = None
        explicit = _match_sample_from_hint(entry_hint, samples)
        if explicit is not None:
            intended = explicit
        if intended is None and swatch_color:
            by_color = _color_matches(swatch_color, samples)
            if len(by_color) == 1:
                intended = by_color[0]
        if intended is None and current_match is not None:
            intended = current_match
        if intended is None:
            # Fall back to the legacy text matching if it identifies a unique sample.
            for sample in samples:
                if any(_norm(k) and _norm(k) in nt for k in _sample_keys(sample)):
                    intended = sample
                    break
        entries.append({"text_el": el, "swatch": swatch, "swatch_color": swatch_color,
                        "intended": intended, "current_sample": current_match,
                        "text": text, "hint": entry_hint})
    # Deduplicate by text element
    out = []
    seen = set()
    for entry in entries:
        if id(entry["text_el"]) in seen:
            continue
        seen.add(id(entry["text_el"]))
        out.append(entry)
    return out


def _angle_match(text: str) -> re.Match | None:
    patterns = [
        r"(?i)(?:2\s*[θϑ]|2\s*theta|two\s*theta)\s*[=:]?\s*([-+]?\d+(?:\.\d+)?)\s*(?:°|º|deg\b)",
        r"([-+]?\d+(?:\.\d+)?)\s*(?:°|º|deg\b)",
        r"(?i)(?:2\s*[θϑ]|2\s*theta)\s*[=:]?\s*([-+]?\d+(?:\.\d+)?)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match
    return None


def _find_peak_labels(root: ET.Element, samples: list[dict],
                      parent_map: dict[ET.Element, ET.Element]) -> list[dict]:
    labels = []
    for el in root.iter():
        if _local(el.tag) != "text":
            continue
        text = _text(el)
        if not text:
            continue
        hint = _ancestor_hints(el, parent_map, 3)
        if any(word in hint for word in ("tick", "axis-title", "axis_label", "title")) and not any(
                word in _element_hint(el) for word in ("peak", "annotation", "angle", "2theta")):
            # Keep explicit peak ids even if a panel title is in an ancestor.
            if not any(word in _element_hint(el) for word in ("peak", "annotation", "angle", "2theta")):
                continue
        match = _angle_match(text)
        if not match:
            if any(word in hint for word in ("peak", "annotation", "angle", "2theta", "two_theta", "theta")):
                match = re.search(r"[-+]?\d+(?:\.\d+)?", text)
        if not match:
            continue
        sample = _match_sample_from_hint(hint, samples)
        if sample is None:
            # A prefix in the text itself can identify the sample in some templates.
            for candidate in samples:
                for key in _sample_keys(candidate):
                    if key and _norm(key) in _norm(text):
                        sample = candidate
                        break
                if sample:
                    break
        labels.append({"el": el, "text": text, "match": match,
                       "angle": _as_float(match.group(1)), "sample": sample,
                       "hint": hint})
    return labels


def _card_regex() -> re.Pattern:
    return re.compile(r"(?i)((?:PDF|JCPDS|ICDD)\s*(?:#|No\.?|:|-)?\s*)([0-9A-Za-z]+(?:[-–][0-9A-Za-z]+)*)")


def _find_card_labels(root: ET.Element, samples: list[dict], standards: list[dict],
                      parent_map: dict[ET.Element, ET.Element]) -> list[dict]:
    labels = []
    rx = _card_regex()
    bare_rx = re.compile(r"\b(\d{2,4}[-–]\d{3}[-–]\d{3,4})\b")
    for el in root.iter():
        if _local(el.tag) != "text":
            continue
        text = _text(el)
        if not text:
            continue
        match = rx.search(text)
        hint = _ancestor_hints(el, parent_map, 3)
        bare = None
        if match and not re.search(r"\d", match.group(2)):
            # A panel title such as "(b) PDF cards" is not a card number.
            match = None
        if not match and any(word in hint for word in ("card", "pdf", "standard")):
            bare = bare_rx.search(text)
        if not match and not bare:
            continue
        labels.append({"el": el, "text": text, "match": match, "bare": bare, "hint": hint})
    return labels


def _axis_tick_candidates(root: ET.Element, parent_map: dict[ET.Element, ET.Element]) -> dict[str, list[dict]]:
    groups = {"x": [], "y": [], "unknown": []}
    for el in root.iter():
        if _local(el.tag) != "text":
            continue
        text = _text(el).strip()
        if not text:
            continue
        hint = _ancestor_hints(el, parent_map, 3)
        if not any(word in hint for word in ("tick", "xtick", "ytick", "xaxis", "yaxis", "axis")):
            continue
        if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?\s*(?:°|º)?", text):
            continue
        axis = "unknown"
        if any(word in hint for word in ("xtick", "x-tick", "x_tick", "xaxis", "x-axis", "x_axis", "horizontal")):
            axis = "x"
        elif any(word in hint for word in ("ytick", "y-tick", "y_tick", "yaxis", "y-axis", "y_axis", "vertical")):
            axis = "y"
        groups[axis].append({"el": el, "text": text, "hint": hint,
                             "value": _as_float(text)})
    return groups


# ---------------------------------------------------------------------------
# Repair engine
# ---------------------------------------------------------------------------

class Repairer:
    def __init__(self, model: dict, raw_data: Any, svg_path: Path):
        self.model = model
        self.data = raw_data
        self.svg_path = svg_path
        self.tree = ET.parse(str(svg_path))
        self.root = self.tree.getroot()
        self.parent_map = {child: parent for parent in self.root.iter() for child in parent}
        self.issues: list[dict] = []
        self.uncertainty: list[str] = []
        self.checks: list[dict] = []
        self.changed_elements: set[str] = set()

    def _nearest_id(self, el: ET.Element | None) -> str | None:
        cur = el
        while cur is not None:
            value = _attr(cur, "id")
            if value:
                return value
            cur = self.parent_map.get(cur)
        return None

    def _element_desc(self, el: ET.Element | None) -> dict:
        if el is None:
            return {"id": None, "tag": None, "class": None}
        own_id = _attr(el, "id")
        nearest_id = self._nearest_id(el)
        return {"id": own_id, "nearest_id": nearest_id, "tag": _local(el.tag),
                "class": _attr(el, "class"), "xpath": self._xpath(el)}

    def _xpath(self, el: ET.Element) -> str:
        parts = []
        cur = el
        while cur is not None:
            parent = self.parent_map.get(cur)
            tag = _local(cur.tag) or "node"
            if parent is None:
                parts.append(tag)
                break
            siblings = [c for c in parent if _local(c.tag) == tag]
            index = siblings.index(cur) + 1 if cur in siblings else 1
            parts.append(f"{tag}[{index}]")
            cur = parent
        return "/" + "/".join(reversed(parts))

    def _record(self, el: ET.Element | None, issue_type: str, problem: str,
                expected: Any, actual: Any, fix: str, evidence: dict | None = None) -> None:
        desc = self._element_desc(el)
        item = {
            "id": f"issue-{len(self.issues) + 1:03d}",
            "type": issue_type,
            "element": desc.get("id") or desc.get("nearest_id") or desc.get("xpath") or desc.get("tag"),
            "element_id": desc.get("id"),
            "ancestor_id": desc.get("nearest_id"),
            "tag": desc.get("tag"),
            "class": desc.get("class"),
            "xpath": desc.get("xpath"),
            "problem": problem,
            "issue": problem,
            "expected": expected,
            "actual": actual,
            "fix": fix,
            "status": "fixed",
        }
        if evidence:
            item["evidence"] = evidence
        self.issues.append(item)
        if desc.get("id") or desc.get("nearest_id"):
            self.changed_elements.add(str(desc.get("id") or desc.get("nearest_id")))

    def _validate_text_edit(self, el: ET.Element, new_text: str, issue_type: str,
                            problem: str, expected: Any, fix: str, evidence: dict | None = None) -> bool:
        old = _text(el)
        if _norm(old) == _norm(new_text) or old == new_text:
            return False
        _set_text(el, new_text)
        self._record(el, issue_type, problem, expected, old, fix, evidence)
        return True

    def repair_curves_and_legends(self) -> None:
        samples = self.model["samples"]
        if not samples:
            return
        curves = [el for el in self.root.iter() if _is_curve_element(el, self.parent_map)]
        mapped_curves = []
        for el in curves:
            hint = _ancestor_hints(el, self.parent_map, 2)
            sample = _match_sample_from_hint(hint, samples)
            color = _stroke(el)
            if sample is None and color:
                by_color = _color_matches(color, samples)
                if len(by_color) == 1:
                    sample = by_color[0]
            mapped_curves.append((el, sample, color))
        if not any(sample for _, sample, _ in mapped_curves) and len(curves) == len(samples):
            # Conservative fallback: only when the counts agree and every curve
            # is a real long path, use document order.
            mapped_curves = [(el, samples[i], _stroke(el)) for i, el in enumerate(curves)]
        # Do not recolor a curve unless its sample mapping is explicit in the
        # markup (color-only matching already proves it matches the expected color).
        for el, sample, color in mapped_curves:
            if sample is None:
                continue
            hint = _ancestor_hints(el, self.parent_map, 2)
            explicit = _match_sample_from_hint(hint, samples) is not None
            expected = sample.get("color")
            explicit_attr = any(_attr(el, key) for key in ("data-sample", "data-series", "data-curve"))
            current_is_other_sample_color = bool(color and _color_matches(color, samples))
            if (explicit and expected and color and color.lower() != expected.lower()
                    and (explicit_attr or current_is_other_sample_color)):
                if _set_paint(el, "stroke", expected):
                    self._record(el, "curve_color",
                                 "curve stroke color does not match data.json sample color",
                                 expected, color, f"set stroke={expected}",
                                 {"sample_id": sample.get("id"), "sample_name": sample.get("name")})

        legend_entries = _find_legend_entries(self.root, samples, self.parent_map)
        # If entries are a complete permutation of samples and no semantic
        # anchor survived, their visual order is the only remaining signal.
        if (len(legend_entries) == len(samples) and samples
                and all(e.get("current_sample") is not None for e in legend_entries)):
            current_ids = [e["current_sample"].get("id") for e in legend_entries]
            sample_ids = [s.get("id") for s in samples]
            if len(set(current_ids)) == len(current_ids) and set(current_ids) == set(sample_ids):
                for index, entry in enumerate(legend_entries):
                    if entry.get("intended") is None:
                        entry["intended"] = samples[index]
                        self.uncertainty.append(
                            f"legend entry {entry.get('text')!r} mapped by legend order because no id/data attribute was present")
        for entry in legend_entries:
            intended = entry.get("intended")
            if intended is None:
                if entry.get("current_sample") is not None:
                    # No semantic anchor for an intended swap; leave it unchanged.
                    self.uncertainty.append(
                        f"legend text {entry['text']!r} could not be mapped to a unique sample; left unchanged")
                continue
            # Fix legend text to the intended sample name.
            expected_name = intended.get("name") or intended.get("id")
            el = entry["text_el"]
            if expected_name:
                old_text = entry["text"]
                new_text = expected_name
                already_contains_expected = bool(_norm(expected_name) and _norm(expected_name) in _norm(old_text))
                other_name_present = any(
                    other is not intended and (other.get("name") or other.get("id"))
                    and _norm(other.get("name") or other.get("id")) in _norm(old_text)
                    for other in samples)
                if _norm(old_text) != _norm(expected_name) and (not already_contains_expected or other_name_present):
                    # Preserve a prefix/suffix around an old sample name if present.
                    replaced = False
                    for other in samples:
                        other_name = other.get("name") or other.get("id")
                        if other_name and other_name != expected_name and other_name in old_text:
                            new_text = old_text.replace(other_name, expected_name)
                            replaced = True
                            break
                    if not replaced and old_text.strip() == old_text:
                        new_text = expected_name
                    self._validate_text_edit(
                        el, new_text, "sample_name",
                        "legend sample name does not match the curve's sample in data.json",
                        expected_name, f"set legend text to {expected_name!r}",
                        {"sample_id": intended.get("id"),
                         "swatch_color": entry.get("swatch_color")})
            # Fix legend swatch color.
            swatch = entry.get("swatch")
            expected_color = intended.get("color")
            if swatch is not None and expected_color:
                current = entry.get("swatch_color")
                if current != expected_color:
                    fill = _fill(swatch)
                    if fill and fill.lower() not in ("#ffffff", "#000000"):
                        prop = "fill"
                    elif _stroke(swatch) is not None:
                        prop = "stroke"
                    else:
                        prop = "fill"
                    if _set_paint(swatch, prop, expected_color):
                        self._record(swatch, "legend_color",
                                     "legend swatch color does not match the sample color in data.json",
                                     expected_color, current, f"set {prop}={expected_color}",
                                     {"sample_id": intended.get("id"),
                                      "sample_name": intended.get("name"),
                                      "legend_text": _text(el)})

        # Sample name labels outside the legend: only edit when a semantic
        # id/data-* attribute explicitly identifies another sample.
        legend_text_ids = {id(entry["text_el"]) for entry in legend_entries}
        for el in self.root.iter():
            if _local(el.tag) != "text" or id(el) in legend_text_ids:
                continue
            text = _text(el)
            if not text:
                continue
            hint = _ancestor_hints(el, self.parent_map, 2)
            if not any(word in hint for word in ("sample", "name", "curve", "pattern", "label", "title")):
                continue
            intended = _match_sample_from_hint(hint, self.model["samples"])
            if intended is None:
                continue
            # Only act if the current text is another known sample name.
            current_name = None
            for other in self.model["samples"]:
                if any(_norm(k) == _norm(text) for k in _sample_keys(other)):
                    current_name = other
                    break
            if current_name is not None and current_name is not intended:
                expected = intended.get("name") or intended.get("id")
                new_text = text
                old_name = current_name.get("name") or current_name.get("id")
                if old_name and old_name in new_text:
                    new_text = new_text.replace(old_name, expected)
                else:
                    new_text = expected
                self._validate_text_edit(
                    el, new_text, "sample_name",
                    "sample name label does not match the semantic element id/data attribute",
                    expected, f"set sample name to {expected!r}",
                    {"sample_id": intended.get("id")})

    def repair_peak_labels(self) -> None:
        samples = self.model["samples"]
        labels = _find_peak_labels(self.root, samples, self.parent_map)
        # Group labels by sample.
        by_sample: dict[str, list[dict]] = {}
        unmatched: list[dict] = []
        for label in labels:
            sample = label.get("sample")
            if sample is None:
                unmatched.append(label)
            else:
                by_sample.setdefault(sample["id"], []).append(label)
        total_peaks = sum(len(s.get("peaks") or []) for s in samples)
        if not by_sample and len(labels) == total_peaks and total_peaks:
            # Some plain templates omit all sample anchors.  Only under an
            # exact total-count match, use document order (sample order, then
            # the peak order declared in data.json).
            cursor = 0
            for sample in samples:
                for peak in sample.get("peaks") or []:
                    label = labels[cursor]
                    cursor += 1
                    label["sample"] = sample
                    label["_fallback_peak"] = peak
                    by_sample.setdefault(sample["id"], []).append(label)
            unmatched = []
            self.uncertainty.append("peak labels mapped by document order because no sample id/data attribute was present")
        for label in unmatched:
            self.uncertainty.append(
                f"peak label {label['text']!r} could not be mapped to a sample; left unchanged")
        for sample in samples:
            sample_labels = by_sample.get(sample["id"], [])
            peaks = list(sample.get("peaks") or [])
            if not sample_labels:
                continue
            if not peaks:
                self.uncertainty.append(f"sample {sample.get('name')!r} has peak labels but no data.json peaks")
                continue
            # Match by explicit peak index first, then by correct angle, then by order.
            # Detect a 1-based index convention when the explicit indices form
            # exactly 1..N for this sample; otherwise default to 0-based.
            raw_indices = []
            for label in sample_labels:
                idx_raw = _get_attr_any(label["el"], ("data-peak-index", "data-peak", "data-index", "peak-index"))
                if idx_raw is not None:
                    m_idx = re.search(r"\d+", str(idx_raw))
                    if m_idx:
                        raw_indices.append(int(m_idx.group(0)))
            base_index = 1 if raw_indices and sorted(raw_indices) == list(range(1, len(peaks) + 1)) else 0
            used_indices: set[int] = set()
            assigned: list[tuple[dict, dict]] = []
            remaining_labels = []
            for label in sample_labels:
                idx_raw = _get_attr_any(label["el"], ("data-peak-index", "data-peak", "data-index", "peak-index"))
                if idx_raw is not None:
                    try:
                        idx = int(re.search(r"\d+", str(idx_raw)).group(0)) - base_index
                    except Exception:
                        idx = None
                    if idx is not None and 0 <= idx < len(peaks) and idx not in used_indices:
                        assigned.append((label, peaks[idx]))
                        used_indices.add(idx)
                        continue
                match_idx = None
                for i, peak in enumerate(peaks):
                    if i in used_indices:
                        continue
                    if label.get("angle") is not None and peak.get("position") is not None:
                        if abs(float(label["angle"]) - float(peak["position"])) <= 0.05:
                            match_idx = i
                            break
                if match_idx is not None:
                    assigned.append((label, peaks[match_idx]))
                    used_indices.add(match_idx)
                else:
                    remaining_labels.append(label)
            remaining_peaks = [p for i, p in enumerate(peaks) if i not in used_indices]
            if len(remaining_labels) == len(remaining_peaks):
                # DOM order is the only remaining structural signal; use it only
                # when every remaining label has a unique slot.
                for label, peak in zip(remaining_labels, remaining_peaks):
                    assigned.append((label, peak))
            else:
                # Assign nearest remaining peak only if there is a single label.
                for label in remaining_labels:
                    if label.get("angle") is None:
                        self.uncertainty.append(f"peak label {label['text']!r} has no numeric angle; left unchanged")
                        continue
                    if len(remaining_peaks) == 1:
                        assigned.append((label, remaining_peaks[0]))
                    else:
                        self.uncertainty.append(
                            f"peak label {label['text']!r} could not be uniquely assigned to a peak; left unchanged")
            for label, peak in assigned:
                expected_pos = peak.get("position")
                if expected_pos is None:
                    continue
                expected_pos = float(expected_pos)
                match = label["match"]
                actual = label.get("angle")
                old_text = label["text"]
                new_text = old_text
                if actual is not None and abs(float(actual) - expected_pos) > 0.05:
                    loc = match.span(1)
                    num = old_text[loc[0]:loc[1]]
                    new_num = _fmt_num(expected_pos, num)
                    new_text = old_text[:loc[0]] + new_num + old_text[loc[1]:]
                # Optional HKL text correction when the data supplies one and
                # the figure label carries a parenthesized index.
                hkl = peak.get("hkl") or (peak.get("label") if isinstance(peak.get("label"), str) and re.fullmatch(r"\([^)]{1,8}\)", peak.get("label").strip()) else None)
                if hkl:
                    hkl_norm = hkl.strip()
                    if not hkl_norm.startswith("("):
                        hkl_norm = f"({hkl_norm})"
                    m_hkl = re.search(r"\([^)]{1,10}\)", new_text)
                    if m_hkl and _norm(m_hkl.group(0)) != _norm(hkl_norm):
                        new_text = new_text[:m_hkl.start()] + hkl_norm + new_text[m_hkl.end():]
                if new_text != old_text:
                    self._validate_text_edit(
                        label["el"], new_text, "peak_label",
                        "peak label does not match data.json peak position/annotation",
                        {"position": expected_pos, "label": peak.get("label"), "hkl": peak.get("hkl")},
                        f"set peak label to {new_text!r}",
                        {"sample_id": sample.get("id"), "peak_index": peak.get("index"),
                         "observed_angle": actual})

    def repair_card_labels(self) -> None:
        standards = self.model["standards"]
        samples = self.model["samples"]
        if not standards:
            return
        labels = _find_card_labels(self.root, samples, standards, self.parent_map)
        sample_by_id = {s["id"]: s for s in samples}
        used_std: set[str] = set()
        assignments: list[tuple[dict, dict]] = []
        remaining = []
        explicit_any = False
        for label in labels:
            hint = _clean_hint(label["hint"])
            std = None
            explicit_this = False
            # explicit data-card/data-standard/id reference
            for candidate in standards:
                if _token_match(hint, candidate.get("id") or ""):
                    std = candidate
                    explicit_this = True
                    break
                for sid in candidate.get("sample_ids") or []:
                    sample = sample_by_id.get(sid)
                    if sample and _match_sample_from_hint(hint, [sample]):
                        std = candidate
                        explicit_this = True
                        break
                if std:
                    break
            explicit_any = explicit_any or explicit_this
            current_core = None
            if label.get("match"):
                current_core = label["match"].group(2)
            elif label.get("bare"):
                current_core = label["bare"].group(1)
            if std is None and current_core:
                matches = [s for s in standards if _card_norm(s["card_core"]) == _card_norm(current_core)]
                if len(matches) == 1:
                    std = matches[0]
            if std is not None and std["id"] not in used_std:
                assignments.append((label, std))
                used_std.add(std["id"])
            else:
                remaining.append(label)
        if not explicit_any and len(labels) == len(standards) and standards:
            # No semantic anchor survived: match card labels to standards by
            # document order only when the counts agree exactly.
            assignments = list(zip(labels, standards))
            used_std = {std["id"] for _, std in assignments}
            remaining = []
        remaining_std = [s for s in standards if s["id"] not in used_std]
        if len(remaining) == len(remaining_std):
            for label, std in zip(remaining, remaining_std):
                assignments.append((label, std))
        elif remaining:
            for label in remaining:
                self.uncertainty.append(
                    f"card label {label['text']!r} could not be uniquely assigned to a standard; left unchanged")
        for label, std in assignments:
            old_text = label["text"]
            match = label.get("match")
            bare = label.get("bare")
            expected_card = std.get("card") or std.get("card_core")
            if not expected_card:
                continue
            if match is not None:
                current_core = match.group(2)
                prefix = match.group(1)
                span_start, span_end = match.start(), match.end()
            elif bare is not None:
                current_core = bare.group(1)
                prefix = ""
                span_start, span_end = bare.start(), bare.end()
            else:
                continue
            if _card_norm(current_core) == _card_norm(expected_card):
                continue
            # Preserve an existing PDF#/JCPDS prefix; a bare numeric label stays bare.
            expected_core = std.get("card_core") or _card_core(expected_card)
            new_token = prefix + expected_core
            new_text = old_text[:span_start] + new_token + old_text[span_end:]
            self._validate_text_edit(
                label["el"], new_text, "pdf_card",
                "PDF standard card number does not match data.json standard card",
                expected_card, f"set card token to {new_token!r}",
                {"standard_id": std.get("id"), "sample_ids": std.get("sample_ids"),
                 "observed_card": current_core})

    def repair_axis_ticks(self) -> None:
        raw = self.data if isinstance(self.data, dict) else {}
        specs: dict[str, list[float]] = {}
        containers = [raw]
        for key in ("requirements", "spec", "expected", "axis", "axes"):
            if isinstance(raw.get(key), dict):
                containers.append(raw[key])
        for container in list(containers):
            for key in ("axis", "axes", "x_axis", "y_axis"):
                if isinstance(container.get(key), dict):
                    containers.append(container[key])
        for container in containers:
            for axis, keys in (("x", ("x_ticks", "xticks", "xTicks", "x_tick_labels", "xTickLabels", "x_ticks_deg", "x")),
                               ("y", ("y_ticks", "yticks", "yTicks", "y_tick_labels", "yTickLabels", "y"))):
                if axis in specs:
                    continue
                for key in keys:
                    val = container.get(key) if isinstance(container, dict) else None
                    if isinstance(val, dict) and axis in ("x", "y"):
                        val = val.get("ticks", val.get("tick_labels", val.get("values")))
                    if isinstance(val, list) and val and all(_as_float(x) is not None for x in val):
                        specs[axis] = [float(_as_float(x)) for x in val]
                        break
        if not specs:
            return
        groups = _axis_tick_candidates(self.root, self.parent_map)
        for axis, expected_ticks in specs.items():
            candidates = groups.get(axis) or []
            if len(candidates) != len(expected_ticks):
                self.uncertainty.append(
                    f"{axis}-axis ticks in SVG ({len(candidates)}) do not match data.json ({len(expected_ticks)}); left unchanged")
                continue
            for cand, expected in zip(candidates, expected_ticks):
                actual = cand.get("value")
                if actual is not None and abs(actual - expected) <= 1e-6:
                    continue
                old_text = cand["text"]
                new_num = _fmt_num(expected, old_text)
                new_text = re.sub(r"[-+]?\d+(?:\.\d+)?", new_num, old_text, count=1)
                self._validate_text_edit(
                    cand["el"], new_text, "axis_tick",
                    f"{axis}-axis tick label does not match data.json tick values",
                    expected, f"set tick label to {new_text!r}",
                    {"axis": axis, "observed": actual})

    def run(self) -> tuple[list[dict], list[str], dict]:
        self.repair_curves_and_legends()
        self.repair_peak_labels()
        self.repair_card_labels()
        self.repair_axis_ticks()
        summary = {
            "total": len(self.issues),
            "fixed": sum(1 for i in self.issues if i.get("status") == "fixed"),
            "by_type": {},
        }
        for issue in self.issues:
            summary["by_type"][issue["type"]] = summary["by_type"].get(issue["type"], 0) + 1
        return self.issues, self.uncertainty, summary


# ---------------------------------------------------------------------------
# Rendering and validation
# ---------------------------------------------------------------------------

def _call_tool(tool: Path, svg: Path, png: Path) -> tuple[bool, str]:
    """Try the provided svg2png helper with common CLI conventions."""
    if not tool.exists():
        return False, "tools/svg2png.py is missing"
    commands = [
        [sys.executable, str(tool), str(svg), str(png)],
        [sys.executable, str(tool), "--input", str(svg), "--output", str(png)],
        [sys.executable, str(tool), str(svg), "--output", str(png)],
        [sys.executable, str(tool), str(svg), "--out", str(png)],
        [sys.executable, str(tool), str(svg), "-o", str(png)],
        [sys.executable, str(tool), "--svg", str(svg), "--png", str(png)],
        [sys.executable, str(tool), "-i", str(svg), "-o", str(png)],
    ]
    errors = []
    for cmd in commands:
        try:
            if png.exists():
                png.unlink()
            proc = _run(cmd, timeout=120)
            if proc.returncode == 0 and png.exists() and png.stat().st_size > 0:
                return True, " ".join(cmd)
            errors.append((proc.stderr or proc.stdout or f"rc={proc.returncode}").strip()[:160])
        except Exception as exc:
            errors.append(str(exc)[:160])
    return False, "; ".join(errors)[:400]


def _fallback_render(svg: Path, png: Path) -> tuple[bool, str]:
    """Render with ImageMagick only if the provided helper could not run."""
    for cmd in (["convert", "-background", "white", "-density", "144", str(svg), str(png)],
                ["magick", "-background", "white", "-density", "144", str(svg), str(png)]):
        if not shutil.which(cmd[0]):
            continue
        try:
            proc = _run(cmd, timeout=120)
            if proc.returncode == 0 and png.exists() and png.stat().st_size > 0:
                return True, " ".join(cmd)
        except Exception:
            continue
    return False, "no working SVG to PNG renderer found (provided tool and ImageMagick failed)"


def _png_info(path: Path) -> dict:
    result = {"exists": path.exists(), "bytes": path.stat().st_size if path.exists() else 0,
              "width": None, "height": None, "nonblank": None}
    if path.exists() and Image is not None:
        try:
            with Image.open(path) as im:
                im.load()
                result["width"], result["height"] = im.size
                gray = im.convert("L")
                lo, hi = gray.getextrema()
                result["nonblank"] = hi - lo > 2
        except Exception as exc:
            result["error"] = str(exc)[:160]
    return result


def _svg_checks(path: Path) -> dict:
    out = {"exists": path.exists(), "bytes": path.stat().st_size if path.exists() else 0,
           "xml_valid": False, "width": None, "height": None, "viewBox": None}
    try:
        tree = ET.parse(str(path))
        root = tree.getroot()
        out["xml_valid"] = True
        out["width"] = _attr(root, "width")
        out["height"] = _attr(root, "height")
        out["viewBox"] = _attr(root, "viewBox")
        out["text_count"] = sum(1 for el in root.iter() if _local(el.tag) == "text")
        out["path_count"] = sum(1 for el in root.iter() if _local(el.tag) == "path")
    except Exception as exc:
        out["error"] = str(exc)[:200]
    return out


# ---------------------------------------------------------------------------
# Main workflow
# ---------------------------------------------------------------------------

def fix_package(package_dir: str, out_dir: str) -> dict:
    pkg = Path(package_dir).resolve()
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    svg_in = pkg / "figure.svg"
    data_path = pkg / "data.json"
    tool = pkg / "tools" / "svg2png.py"
    tool_used = "provided"
    uncertainty: list[str] = []
    missing: list[str] = []
    issues: list[dict] = []
    checks: dict[str, Any] = {}
    status = "ok"
    case_id = pkg.name
    try:
        if not svg_in.exists():
            raise FileNotFoundError(f"missing input figure.svg: {svg_in}")
        if not data_path.exists():
            raise FileNotFoundError(f"missing input data.json: {data_path}")
        raw_text = data_path.read_text(encoding="utf-8")
        try:
            raw_data = json.loads(raw_text)
        except Exception as exc:
            raise ValueError(f"data.json is not valid JSON: {exc}") from exc
        model = _normalize_model(raw_data, pkg)
        case_id = str(model.get("case_id") or pkg.name)
        repairer = Repairer(model, raw_data, svg_in)
        issues, repair_uncertainty, summary = repairer.run()
        uncertainty.extend(repair_uncertainty)
        svg_out = out / "figure.svg"
        repairer.tree.write(str(svg_out), encoding="utf-8", xml_declaration=True)
        # Render the repaired SVG, preferring the package-provided helper.
        png_out = out / "figure.png"
        if png_out.exists():
            png_out.unlink()
        ok_render, render_method = _call_tool(tool, svg_out, png_out)
        if not ok_render:
            uncertainty.append(f"provided tools/svg2png.py failed: {render_method}")
            ok_render, render_method = _fallback_render(svg_out, png_out)
            tool_used = "ImageMagick fallback" if ok_render else "none"
        if not ok_render:
            missing.append("figure.png")
            status = "partial"
            uncertainty.append(render_method)
        checks["svg"] = _svg_checks(svg_out)
        checks["png"] = _png_info(png_out)
        checks["render_method"] = render_method
        checks["svg_png_present"] = bool(checks["svg"]["exists"] and checks["png"]["exists"])
        checks["svg_xml_valid"] = bool(checks["svg"].get("xml_valid"))
        if not checks["svg"].get("xml_valid"):
            status = "partial"
            uncertainty.append("repaired figure.svg is not valid XML")
        if not checks["png"]["exists"] or not checks["png"]["bytes"]:
            status = "partial"
        # Re-parse the written SVG to make sure serialization and edits are sound.
        try:
            ET.parse(str(svg_out))
        except Exception:
            checks["svg_xml_valid"] = False
            status = "partial"
        issue_doc = {
            "schema": "xrd-issues/v1",
            "case_id": case_id,
            "issues": issues,
            "items": issues,
            "count": len(issues),
            "all_fixed": all(i.get("status") == "fixed" for i in issues),
            "summary": summary,
            "unchanged_preservation": {
                "experimental_curve_geometry_edited": False,
                "data_json_edited": False,
                "method": "only text nodes, legend swatches and semantically mapped paint attributes were edited",
            },
        }
        _write_json(out / "issues.json", issue_doc)
        checks["issue_count"] = len(issues)
        checks["fixed_count"] = sum(1 for i in issues if i.get("status") == "fixed")
        result = {
            "case_id": case_id,
            "status": status,
            "challenge_id": "xrd-60bd1981",
            "sources": ([
                {"type": "figure_svg", "path": str(svg_in), "sha256": _sha256(svg_in)},
                {"type": "data_json", "path": str(data_path), "sha256": _sha256(data_path)},
            ] + ([{"type": "figure_png", "path": str(pkg / "figure.png"),
                   "sha256": _sha256(pkg / "figure.png")}] if (pkg / "figure.png").exists() else [])
               + ([{"type": "svg2png_tool", "path": str(tool), "sha256": _sha256(tool)}] if tool.exists() else [])),
            "uncertainty": uncertainty,
            "missing": missing,
            "output_contract": _first_value(raw_data, ("output_contract", "contract", "outputContract"), {})
                if isinstance(raw_data, dict) else {},
            "artifacts": {
                "figure_svg": "figure.svg",
                "figure_png": "figure.png",
                "issues": "issues.json",
                "result": "result.json",
            },
            "issues_summary": summary,
            "checks": checks,
            "render": {"method": render_method, "tool_used": tool_used},
        }
        out_contract = result.get("output_contract")
        if not isinstance(out_contract, dict):
            result["output_contract"] = {"value": out_contract}
        else:
            for key, value in out_contract.items():
                if isinstance(key, str) and key not in result:
                    result[key] = value
        _write_json(out / "result.json", result)
        print(json.dumps({"status": status, "case_id": case_id, "issues": len(issues),
                          "fixed": checks["fixed_count"], "render": render_method},
                         ensure_ascii=False))
        return result
    except Exception as exc:
        uncertainty.append(f"{type(exc).__name__}: {str(exc)[:500]}")
        missing.append("runtime")
        status = "failed"
        # Write honest partial diagnostics where possible.
        issue_doc = {"schema": "xrd-issues/v1", "case_id": case_id, "issues": issues,
                     "items": issues, "summary": {"total": len(issues), "fixed": 0, "by_type": {}},
                     "error": str(exc)[:300]}
        _write_json(out / "issues.json", issue_doc)
        result = {
            "case_id": case_id, "status": "failed", "challenge_id": "xrd-60bd1981",
            "sources": [], "uncertainty": uncertainty, "missing": missing,
            "output_contract": {}, "artifacts": {"issues": "issues.json", "result": "result.json"},
            "checks": checks,
        }
        _write_json(out / "result.json", result)
        print(json.dumps({"status": "failed", "case_id": case_id, "error": str(exc)[:300]},
                         ensure_ascii=False))
        return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Repair an XRD figure package and report issues.")
    ap.add_argument("package_dir", help="input figure package directory")
    ap.add_argument("out_dir", help="output directory")
    args = ap.parse_args()
    result = fix_package(args.package_dir, args.out_dir)
    return 0 if result.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
