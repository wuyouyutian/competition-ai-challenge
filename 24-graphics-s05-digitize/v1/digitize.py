#!/usr/bin/env python3
"""Recover curve data from a 2-D line/vertical-bar raster figure and redraw it as editable SVG.

Usage:
    digitize.py <image> <meta.json> <output_dir>

The script reads the image only as a source of visual evidence. It writes:
    data.csv      fixed header: series,x,y
    figure.svg    editable SVG (<text> labels, vector <path>/<polyline>/<rect> data)
    result.json   calibration, extraction, uncertainty and output checks
No raster image is embedded in the SVG.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import math
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageColor


CHALLENGE_ID = "challenge-c429b75d"
PALETTE = [
    "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
    "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
]


# ---------------------------------------------------------------------------
# Basic normalisation / numeric helpers
# ---------------------------------------------------------------------------

def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value if value is not None else "")).lower()
    text = text.replace("μ", "u").replace("µ", "u")
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text)


def _low(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value if value is not None else "")).lower()
    return text.replace("μ", "u").replace("µ", "u")


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        out = float(value)
        return out if math.isfinite(out) else None
    text = str(value).strip().replace(",", "").replace("−", "-")
    if not text or text.lower() in {"nan", "na", "n/a", "none", "null", "--", "-"}:
        return None
    match = re.search(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", text)
    if not match:
        return None
    try:
        out = float(match.group(0))
    except Exception:
        return None
    return out if math.isfinite(out) else None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _flatten(value: Any, prefix: str = "", out: dict[str, Any] | None = None) -> dict[str, Any]:
    if out is None:
        out = {}
    if isinstance(value, dict):
        for key, item in value.items():
            nk = _norm(key)
            full = prefix + nk
            out[full] = item
            if isinstance(item, (dict, list)):
                _flatten(item, full, out)
    return out


def _find(flat: dict[str, Any], aliases: list[str] | tuple[str, ...]) -> Any:
    for alias in aliases:
        key = _norm(alias)
        if key in flat and flat[key] is not None:
            return flat[key]
    return None


def _find_key(flat: dict[str, Any], aliases: list[str] | tuple[str, ...]) -> tuple[str | None, Any]:
    for alias in aliases:
        key = _norm(alias)
        if key in flat and flat[key] is not None:
            return key, flat[key]
    return None, None


# ---------------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------------

TAB_COLORS = {
    "tab:blue": "#1f77b4", "tab:orange": "#ff7f0e", "tab:green": "#2ca02c",
    "tab:red": "#d62728", "tab:purple": "#9467bd", "tab:brown": "#8c564b",
    "tab:pink": "#e377c2", "tab:gray": "#7f7f7f", "tab:olive": "#bcbd22",
    "tab:cyan": "#17becf", "c0": "#1f77b4", "c1": "#ff7f0e",
    "c2": "#2ca02c", "c3": "#d62728", "c4": "#9467bd",
}


def _parse_color(value: Any) -> tuple[int, int, int] | None:
    if value is None:
        return None
    if isinstance(value, dict):
        for key in ("color", "colour", "hex", "rgb", "stroke", "fill", "value"):
            if key in {_low(k) for k in value}:
                actual_key = next(k for k in value if _low(k) == key)
                return _parse_color(value[actual_key])
        return None
    if isinstance(value, (list, tuple)):
        numbers = [_number(x) for x in value]
        if len(numbers) >= 3 and all(n is not None for n in numbers[:3]):
            rgb = [int(round(max(0, min(255, n)))) for n in numbers[:3]]
            if len(numbers) >= 4 and numbers[3] is not None:
                alpha = max(0.0, min(1.0, numbers[3] / 255.0 if numbers[3] > 1 else numbers[3]))
                rgb = [int(round(c * alpha + 255 * (1 - alpha))) for c in rgb]
            return tuple(rgb)  # type: ignore[return-value]
        return None
    text = str(value).strip()
    if not text:
        return None
    low = text.lower().replace(" ", "")
    if low in TAB_COLORS:
        text = TAB_COLORS[low]
    try:
        rgb = ImageColor.getrgb(text)
        if len(rgb) == 4:
            alpha = rgb[3] / 255.0
            rgb = tuple(int(round(c * alpha + 255 * (1 - alpha))) for c in rgb[:3])
        return tuple(int(c) for c in rgb[:3])  # type: ignore[return-value]
    except Exception:
        pass
    match = re.search(r"#?([0-9a-f]{6}|[0-9a-f]{3})", low)
    if match:
        token = match.group(1)
        if len(token) == 3:
            token = "".join(c * 2 for c in token)
        try:
            return tuple(int(token[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
        except Exception:
            return None
    match = re.search(r"rgba?\(([^)]+)\)", low)
    if match:
        parts = [p.strip() for p in re.split(r"[,/]", match.group(1))]
        numbers = [_number(p) for p in parts]
        if len(numbers) >= 3 and all(n is not None for n in numbers[:3]):
            return tuple(int(round(max(0, min(255, n)))) for n in numbers[:3])  # type: ignore[return-value]
    return None


def _hex_color(rgb: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, c))) for c in rgb[:3])


# ---------------------------------------------------------------------------
# Meta parsing: plot area, legend, axes, series
# ---------------------------------------------------------------------------

PLOT_BOX_ALIASES = [
    "plot_box", "plot_bbox", "plot_area", "plot_region", "plot_roi",
    "axes_box", "axes_bbox", "axes_area", "axis_box", "axis_area",
    "chart_box", "chart_area", "chart_bbox", "data_area", "data_box",
    "panel_box", "panel_area", "roi", "frame_box", "frame", "bbox",
    "plot_left", "plot_top", "plot_right", "plot_bottom",
]


def _norm_box(raw: Any, width: int, height: int) -> tuple[int, int, int, int] | None:
    if raw is None:
        return None
    if isinstance(raw, dict):
        d = {_norm(k): v for k, v in raw.items()}
        left = None
        top = None
        right = None
        bottom = None
        for key in ("left", "l", "x0", "x_left", "xmin", "minx"):
            if key in d and _number(d[key]) is not None:
                left = _number(d[key])
                break
        for key in ("top", "t", "y0", "y_top", "ymin", "miny"):
            if key in d and _number(d[key]) is not None:
                top = _number(d[key])
                break
        for key in ("right", "r", "x1", "x_right", "xmax", "maxx"):
            if key in d and _number(d[key]) is not None:
                right = _number(d[key])
                break
        for key in ("bottom", "b", "y1", "y_bottom", "ymax", "maxy"):
            if key in d and _number(d[key]) is not None:
                bottom = _number(d[key])
                break
        for key in ("x", "xstart", "startx", "originx"):
            if left is None and key in d and _number(d[key]) is not None:
                left = _number(d[key])
                break
        for key in ("y", "ystart", "starty", "originy"):
            if top is None and key in d and _number(d[key]) is not None:
                top = _number(d[key])
                break
        w = None
        h = None
        for key in ("width", "w"):
            if key in d and _number(d[key]) is not None:
                w = _number(d[key])
                break
        for key in ("height", "h"):
            if key in d and _number(d[key]) is not None:
                h = _number(d[key])
                break
        if left is not None and top is not None and right is None and w is not None:
            right = left + w
        if top is not None and bottom is None and h is not None:
            bottom = top + h
        if right is not None and left is None and w is not None:
            left = right - w
        if bottom is not None and top is None and h is not None:
            top = bottom - h
        vals = (left, top, right, bottom)
    elif isinstance(raw, (list, tuple)) and len(raw) >= 4:
        vals = tuple(_number(v) for v in raw[:4])
    else:
        text = str(raw)
        nums = [float(x) for x in re.findall(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)", text)]
        if len(nums) < 4:
            return None
        vals = tuple(nums[:4])
    if any(v is None for v in vals):
        return None
    left, top, right, bottom = (float(v) for v in vals)  # type: ignore[arg-type]
    # Normalised plot boxes are occasionally encoded in [0, 1].
    if max(abs(left), abs(top), abs(right), abs(bottom)) <= 1.001:
        left, right = left * width, right * width
        top, bottom = top * height, bottom * height
    if right < left:
        left, right = right, left
    if bottom < top:
        top, bottom = bottom, top
    left_i = int(round(max(0, min(width - 1, left))))
    right_i = int(round(max(0, min(width - 1, right))))
    top_i = int(round(max(0, min(height - 1, top))))
    bottom_i = int(round(max(0, min(height - 1, bottom))))
    if right_i - left_i < 8 or bottom_i - top_i < 8:
        return None
    return left_i, top_i, right_i, bottom_i


def _parse_plot_box(meta: Any, flat: dict[str, Any], width: int, height: int) -> tuple[tuple[int, int, int, int] | None, str]:
    for alias in PLOT_BOX_ALIASES:
        key = _norm(alias)
        raw = flat.get(key)
        if raw is None:
            continue
        if isinstance(raw, dict):
            # A dict named "frame" could describe just width/height; still try.
            box = _norm_box(raw, width, height)
            if box:
                return box, f"meta:{alias}"
        elif isinstance(raw, (list, tuple)):
            box = _norm_box(raw, width, height)
            if box:
                return box, f"meta:{alias}"
    # Prefixed scalar box coordinates.
    left = _number(_find(flat, ["plot_left", "axes_left", "chart_left", "x0"]))
    right = _number(_find(flat, ["plot_right", "axes_right", "chart_right", "x1"]))
    top = _number(_find(flat, ["plot_top", "axes_top", "chart_top", "y0"]))
    bottom = _number(_find(flat, ["plot_bottom", "axes_bottom", "chart_bottom", "y1"]))
    if None not in (left, right, top, bottom):
        box = _norm_box([left, top, right, bottom], width, height)
        if box:
            return box, "meta:scalars"
    # Nested axes dict (already flattened under axes... keys). Try a short scan
    # only for keys that explicitly look like a plot box.
    for key, value in flat.items():
        if not isinstance(value, (dict, list, tuple)):
            continue
        if any(token in key for token in ("plotbox", "plotarea", "plotbbox", "axesbox", "axesarea", "axesbbox", "chartarea", "chartbbox")):
            box = _norm_box(value, width, height)
            if box:
                return box, f"meta:{key}"
    return None, "not_in_meta"


def _detect_plot_box_from_image(rgb: np.ndarray) -> tuple[tuple[int, int, int, int] | None, str]:
    """Find long horizontal/vertical axis lines as a fallback plot frame."""
    height, width = rgb.shape[:2]
    lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    dark = lum < 150
    # Ignore the outer 2% border, where scanner borders may live.
    margin_x = max(2, int(width * 0.02))
    margin_y = max(2, int(height * 0.02))
    row_counts = dark[:, margin_x:width - margin_x].sum(axis=1)
    col_counts = dark[margin_y:height - margin_y, :].sum(axis=0)
    if row_counts.max() < max(20, width * 0.18) or col_counts.max() < max(20, height * 0.18):
        return None, "image_detection_failed"
    row_threshold = max(0.28 * width, 0.55 * row_counts.max())
    col_threshold = max(0.28 * height, 0.55 * col_counts.max())
    row_candidates = np.flatnonzero(row_counts >= row_threshold)
    col_candidates = np.flatnonzero(col_counts >= col_threshold)
    if len(row_candidates) < 1 or len(col_candidates) < 1:
        return None, "image_detection_failed"
    # Group adjacent candidate pixels into line centres.
    def groups(indices: np.ndarray) -> list[float]:
        if len(indices) == 0:
            return []
        out = []
        start = int(indices[0])
        prev = int(indices[0])
        for idx in indices[1:]:
            idx = int(idx)
            if idx > prev + 2:
                out.append((start + prev) / 2.0)
                start = idx
            prev = idx
        out.append((start + prev) / 2.0)
        return out
    rows = groups(row_candidates)
    cols = groups(col_candidates)
    if not rows or not cols:
        return None, "image_detection_failed"
    # Prefer the bottom/left spines; include top/right if clear long lines exist.
    bottom = max(rows)
    left = min(cols)
    top_candidates = [r for r in rows if r < bottom - 0.25 * height]
    right_candidates = [c for c in cols if c > left + 0.25 * width]
    top = min(top_candidates) if top_candidates else max(margin_y, top - 0)
    if not top_candidates:
        # Fall back to the top edge of coloured data if there is no top spine.
        saturated = (rgb.max(axis=2).astype(int) - rgb.min(axis=2).astype(int)) > 35
        if saturated.any():
            ys = np.where(saturated[:, left:max(left + 1, int(width * 0.95))])[0]
            if len(ys):
                top = max(margin_y, int(ys.min()) - 12)
        else:
            top = margin_y
    right = max(right_candidates) if right_candidates else int(width * 0.96)
    box = _norm_box([left, top, right, bottom], width, height)
    return box, "image_frame"


def _parse_legend_box(flat: dict[str, Any], width: int, height: int) -> tuple[tuple[int, int, int, int] | None, str]:
    aliases = [
        "legend_box", "legend_bbox", "legend_area", "legend_rect", "legend_region",
        "legend", "legend_position_box",
    ]
    for alias in aliases:
        key = _norm(alias)
        raw = flat.get(key)
        if raw is None:
            continue
        if isinstance(raw, dict):
            box = _norm_box(raw, width, height)
            if box:
                return box, f"meta:{alias}"
            # legend: {"bbox": [...]} is already flattened under legendbbox,
            # but handle a direct nested bbox as well.
            for subkey in ("bbox", "box", "rect", "area", "region"):
                subraw = next((v for k, v in raw.items() if _norm(k) == subkey), None)
                box = _norm_box(subraw, width, height)
                if box:
                    return box, f"meta:{alias}.{subkey}"
        elif isinstance(raw, (list, tuple)):
            box = _norm_box(raw, width, height)
            if box:
                return box, f"meta:{alias}"
    return None, "not_in_meta"


AXIS_PREFIXES = {
    "x": ["x", "xaxis", "axisx", "axesx", "horizontalaxis", "horizontal"],
    "y": ["y", "yaxis", "axisy", "axesy", "verticalaxis", "vertical"],
}


def _axis_get(flat: dict[str, Any], axis: str, aliases: list[str] | tuple[str, ...]) -> Any:
    prefixes = AXIS_PREFIXES[axis]
    for prefix in prefixes:
        for alias in aliases:
            key = prefix + _norm(alias)
            if key in flat and flat[key] is not None:
                return flat[key]
    return None


def _axis_get_first(flat: dict[str, Any], axis: str, aliases: list[str] | tuple[str, ...]) -> tuple[str | None, Any]:
    prefixes = AXIS_PREFIXES[axis]
    for prefix in prefixes:
        for alias in aliases:
            key = prefix + _norm(alias)
            if key in flat and flat[key] is not None:
                return key, flat[key]
    return None, None


def _axis_scale(flat: dict[str, Any], axis: str) -> str:
    raw = _axis_get(flat, axis, [
        "scale", "scale_type", "axis_type", "type", "mode", "transform",
        "axis_scale", "scaling", "coordinate_type",
    ])
    text = _low(raw) if raw is not None else ""
    compact = _norm(text)
    if any(token in text for token in ("log", "对数")) or "log" in compact:
        return "log"
    if any(token in text for token in (
            "height_fraction", "height fraction", "height_ratio", "height ratio",
            "frame_fraction", "frame fraction", "proportional", "proportion",
            "relative_height", "relative height", "normalized_height",
            "normalized height", "fraction_of_height", "fraction of height",
            "height_percent", "height percent", "按高度", "高度比例", "相对高度")):
        return "height_fraction"
    if any(token in compact for token in ("height", "fraction", "proportion", "relative", "normalized", "percent")):
        return "height_fraction"
    return "linear"


def _parse_limits(flat: dict[str, Any], axis: str) -> tuple[float, float] | None:
    raw = _axis_get(flat, axis, [
        "limits", "lim", "range", "axis_range", "data_range", "scale_range",
        "domain", "bounds", "minmax",
    ])
    if isinstance(raw, dict):
        d = {_norm(k): v for k, v in raw.items()}
        lo = next((_number(d[k]) for k in ("min", "minimum", "low", "lower", "start", "vmin") if k in d), None)
        hi = next((_number(d[k]) for k in ("max", "maximum", "high", "upper", "end", "vmax") if k in d), None)
        if lo is not None and hi is not None:
            return (min(lo, hi), max(lo, hi))
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        lo, hi = _number(raw[0]), _number(raw[1])
        if lo is not None and hi is not None:
            return (min(lo, hi), max(lo, hi))
    lo = _number(_axis_get(flat, axis, ["min", "minimum", "vmin", "lower", "low", "start", "axis_min", "data_min"]))
    hi = _number(_axis_get(flat, axis, ["max", "maximum", "vmax", "upper", "high", "end", "axis_max", "data_max"]))
    if lo is not None and hi is not None:
        return (min(lo, hi), max(lo, hi))
    return None


def _parse_pixel_limits(flat: dict[str, Any], axis: str) -> tuple[float, float] | None:
    raw = _axis_get(flat, axis, [
        "pixel_limits", "pixel_range", "pixel_bounds", "pixel_minmax",
        "pixel_start_end",
    ])
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        a, b = _number(raw[0]), _number(raw[1])
        if a is not None and b is not None:
            return (a, b)
    if isinstance(raw, dict):
        d = {_norm(k): v for k, v in raw.items()}
        a = next((_number(d[k]) for k in ("min", "start", "pixel_min", "left", "bottom") if k in d), None)
        b = next((_number(d[k]) for k in ("max", "end", "pixel_max", "right", "top") if k in d), None)
        if a is not None and b is not None:
            return (a, b)
    a = _number(_axis_get(flat, axis, ["pixel_min", "pixel_left", "pixel_bottom", "pixel_start"]))
    b = _number(_axis_get(flat, axis, ["pixel_max", "pixel_right", "pixel_top", "pixel_end"]))
    if a is not None and b is not None:
        return (a, b)
    return None


def _pair_tick_lists(values: Any, pixels: Any, labels: Any, axis: str = "x") -> list[tuple[float, float | None, str | None]]:
    """Return (value, pixel_or_None, display_label)."""
    out: list[tuple[float, float | None, str | None]] = []
    pixel_keys = (
        ("pixel", "px", "pixel_position", "position", "pixel_x", "xpixel", "x_pixel",
         "coord", "screen_x", "pos", "x")
        if axis == "x" else
        ("pixel", "px", "pixel_position", "position", "pixel_y", "ypixel", "y_pixel",
         "coord", "screen_y", "py", "pos", "y")
    )

    def _label_for(index: int, fallback: Any = None) -> str | None:
        if isinstance(labels, (list, tuple)) and index < len(labels):
            return str(labels[index])
        if fallback is not None:
            return str(fallback)
        return None

    if isinstance(values, dict):
        sub = {_norm(k): v for k, v in values.items()}
        values = next((sub[k] for k in ("values", "ticks", "major_ticks", "tick_values", "labels", "tick_labels") if k in sub), None)
        if pixels is None:
            pixels = next((sub[k] for k in ("pixels", "positions", "pixel_positions", "tick_pixels", "pixel_ticks") if k in sub), None)
        if labels is None:
            labels = next((sub[k] for k in ("labels", "tick_labels", "display") if k in sub), None)

    if isinstance(values, (list, tuple)):
        for index, item in enumerate(values):
            if isinstance(item, dict):
                ld = {_norm(k): v for k, v in item.items()}
                val = None
                for key in ("value", "val", "tick", "number", "v", "axis_value", "label", "text"):
                    if key in ld and _number(ld[key]) is not None:
                        val = _number(ld[key])
                        break
                pix = None
                for key in pixel_keys:
                    if key in ld and _number(ld[key]) is not None:
                        pix = _number(ld[key])
                        break
                if pix is None and pixels is not None:
                    pix = _number(pixels[index]) if isinstance(pixels, (list, tuple)) and index < len(pixels) else None
                label = ld.get("label") if isinstance(ld.get("label"), str) else None
                if val is not None:
                    out.append((val, pix, label if label is not None else _label_for(index, item.get("label"))))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                a, b = _number(item[0]), _number(item[1])
                if a is not None and b is not None:
                    # Store as [value, pixel] only when explicitly paired later;
                    # default assumption is [value, pixel] and orientation is
                    # re-scored by the caller if needed.
                    out.append((a, b, _label_for(index)))
            else:
                val = _number(item)
                if val is None:
                    continue
                pix = None
                if isinstance(pixels, (list, tuple)) and index < len(pixels):
                    pix = _number(pixels[index])
                out.append((val, pix, _label_for(index)))
    elif isinstance(values, str):
        nums = re.findall(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)", values)
        for index, token in enumerate(nums):
            pix = _number(pixels[index]) if isinstance(pixels, (list, tuple)) and index < len(pixels) else None
            out.append((float(token), pix, _label_for(index)))
    return out


def _parse_ticks(flat: dict[str, Any], axis: str, scale: str,
                 plot_box: tuple[int, int, int, int], width: int, height: int) -> list[dict[str, Any]]:
    value_aliases = [
        "ticks", "major_ticks", "tick_values", "tick_labels", "tick_marks",
        "tick_list", "axis_ticks", "values",
    ]
    pixel_aliases = [
        "tick_pixels", "tick_positions", "pixel_ticks", "pixel_positions",
        "tick_px", "positions", "pixels", "tick_marks_px",
    ]
    raw_values = _axis_get(flat, axis, value_aliases)
    raw_pixels = _axis_get(flat, axis, pixel_aliases)
    raw_labels = _axis_get(flat, axis, ["tick_labels", "labels", "tick_text", "display_labels"])
    if raw_values is None:
        # Prefixed scalar tick values separated from positions.
        raw_values = _axis_get(flat, axis, ["ticks", "tickvalues"])
    pairs = _pair_tick_lists(raw_values, raw_pixels, raw_labels, axis)
    if not pairs and raw_pixels is not None and isinstance(raw_pixels, (list, tuple)):
        # Pixels only: values may be encoded as labels.
        pairs = _pair_tick_lists(raw_pixels, None, raw_labels, axis)
    # Normalise pairs: our list-pair assumption may be [value, pixel];
    # detect a likely reversed pair by monotonicity later.
    result: list[dict[str, Any]] = []
    for val, pix, label in pairs:
        if val is None:
            continue
        if scale == "log" and val <= 0:
            continue
        result.append({"value": float(val), "pixel": pix, "label": label})
    # If pixel positions are normalised [0, 1], convert against the plot box.
    if result and all(t["pixel"] is not None for t in result):
        pixels = [float(t["pixel"]) for t in result]  # type: ignore[arg-type]
        raw_key_name = " ".join(str(k) for k in (raw_pixels,)) if raw_pixels is not None else ""
        if max(abs(p) for p in pixels) <= 1.0001 and plot_box:
            left, top, right, bottom = plot_box
            looks_normalized = any(token in _low(raw_key_name) for token in ("norm", "fraction", "ratio", "relative")) or all(0 <= p <= 1 for p in pixels)
            if looks_normalized:
                for t in result:
                    p = float(t["pixel"])  # type: ignore[arg-type]
                    if axis == "x":
                        t["pixel"] = left + p * (right - left)
                    else:
                        t["pixel"] = bottom - p * (bottom - top)
    return result


def _score_tick_orientation(pairs: list[tuple[float, float]], axis: str, scale: str,
                            width: int, height: int, plot_box: tuple[int, int, int, int]) -> float:
    if len(pairs) < 2:
        return -1e9
    left, top, right, bottom = plot_box
    score = 0.0
    for pix, val in pairs:
        lim = width if axis == "x" else height
        if -0.2 * lim <= pix <= 1.2 * lim:
            score += 2.0
        if axis == "x":
            inside_exact = left <= pix <= right
            inside_expanded = left - 0.15 * (right - left) <= pix <= right + 0.15 * (right - left)
        else:
            inside_exact = top <= pix <= bottom
            inside_expanded = top - 0.15 * (bottom - top) <= pix <= bottom + 0.15 * (bottom - top)
        if inside_exact:
            score += 5.0
        elif inside_expanded:
            score += 1.0
    # Monotonic direction: x pixels increase with value; y pixels decrease.
    ordered = sorted(pairs, key=lambda p: p[1])
    concord = 0
    total = 0
    for i in range(len(ordered)):
        for j in range(i + 1, len(ordered)):
            if ordered[j][1] == ordered[i][1]:
                continue
            total += 1
            delta_pix = ordered[j][0] - ordered[i][0]
            if axis == "x" and delta_pix > 0:
                concord += 1
            elif axis == "y" and delta_pix < 0:
                concord += 1
    if total:
        score += 8.0 * concord / total
    if scale == "log":
        score += 2.0 if all(v > 0 for _, v in pairs) else -20.0
    return score


def _pairs_from_tick_dicts(ticks: list[dict[str, Any]]) -> list[tuple[float, float]]:
    return [(float(t["pixel"]), float(t["value"])) for t in ticks if t.get("pixel") is not None]


def _reorient_pair_ticks(ticks: list[dict[str, Any]], axis: str, scale: str,
                         width: int, height: int, plot_box: tuple[int, int, int, int]) -> list[dict[str, Any]]:
    if len(ticks) < 2:
        return ticks
    # If ticks arrived as list-pairs without explicit dict keys, _pair_tick_lists
    # stored the second number as pixel. Try both assignments and choose the
    # one that is monotonic and inside the image.
    current = [(float(t["pixel"]), float(t["value"])) for t in ticks if t.get("pixel") is not None]
    if len(current) < 2:
        return ticks
    swapped = [(p, v) for v, p in current]
    score_cur = _score_tick_orientation(current, axis, scale, width, height, plot_box)
    score_swap = _score_tick_orientation(swapped, axis, scale, width, height, plot_box)
    if score_swap > score_cur + 0.5:
        out = []
        for old, (new_pix, new_val) in zip(ticks, swapped):
            out.append({**old, "value": new_val, "pixel": new_pix})
        return out
    return ticks


def _axis_label(flat: dict[str, Any], axis: str) -> str:
    raw = _axis_get(flat, axis, [
        "label", "name", "title", "axis_label", "xlabel", "ylabel", "caption", "unit_label",
    ])
    if raw is None:
        raw = _find(flat, [
            "xlabel" if axis == "x" else "ylabel",
            f"{axis}_label", f"{axis}_axis_label", f"axis_label_{axis}",
            f"axis_labels_{axis}", f"axislabel{axis}", f"axislabels{axis}",
            f"{axis}_title", f"{axis}_name",
        ])
    if raw is None:
        return "x" if axis == "x" else "y"
    text = str(raw).strip()
    return text if text else ("x" if axis == "x" else "y")


def _axis_title_units(flat: dict[str, Any], axis: str) -> str:
    label = _axis_label(flat, axis)
    unit = _axis_get(flat, axis, ["unit", "units", "axis_unit"])
    if unit and str(unit).strip() and str(unit).strip() not in label:
        return f"{label} ({str(unit).strip()})"
    return label


# ---------------------------------------------------------------------------
# Calibration
# ---------------------------------------------------------------------------

class AxisCalibration:
    def __init__(self, axis: str, scale: str, slope: float | None = None, intercept: float | None = None,
                 method: str = "unknown", valid: bool = False,
                 tick_pairs: list[tuple[float, float]] | None = None,
                 residual: float | None = None,
                 display_ticks: list[dict[str, Any]] | None = None,
                 limits: tuple[float, float] | None = None,
                 plot_box: tuple[int, int, int, int] | None = None):
        self.axis = axis
        self.scale = scale
        self.slope = slope
        self.intercept = intercept
        self.method = method
        self.valid = valid
        self.tick_pairs = tick_pairs or []
        self.residual = residual
        self.display_ticks = display_ticks or []
        self.limits = limits
        self.plot_box = plot_box

    def px_to_value(self, pixel: float | np.ndarray) -> float | np.ndarray:
        if self.slope is None or self.intercept is None or self.slope == 0:
            return float("nan")
        y = self.slope * pixel + self.intercept
        if self.scale == "log":
            return 10.0 ** y
        return y

    def value_to_px(self, value: float) -> float | None:
        if self.slope is None or self.intercept is None or self.slope == 0:
            return None
        if self.scale == "log":
            if value <= 0:
                return None
            return (math.log10(value) - self.intercept) / self.slope
        return (value - self.intercept) / self.slope

    def summary(self) -> dict[str, Any]:
        return {
            "axis": self.axis,
            "scale": self.scale,
            "method": self.method,
            "valid": self.valid,
            "slope": self.slope,
            "intercept": self.intercept,
            "residual": self.residual,
            "limits": list(self.limits) if self.limits else None,
            "tick_pairs": [[p, v] for p, v in self.tick_pairs],
            "tick_count": len(self.display_ticks),
        }


def _fit_calibration(axis: str, scale: str, pairs: list[tuple[float, float]],
                     method: str, plot_box: tuple[int, int, int, int],
                     limits: tuple[float, float] | None = None) -> AxisCalibration:
    valid_pairs = []
    for pix, val in pairs:
        if pix is None or val is None or not math.isfinite(pix) or not math.isfinite(val):
            continue
        if scale == "log" and val <= 0:
            continue
        valid_pairs.append((float(pix), float(val)))
    if len(valid_pairs) >= 2:
        x = np.array([p[0] for p in valid_pairs], dtype=float)
        y = np.array([p[1] for p in valid_pairs], dtype=float)
        if scale == "log":
            y = np.log10(y)
        if np.ptp(x) > 1e-9:
            slope, intercept = np.polyfit(x, y, 1)
            if abs(slope) > 1e-12:
                pred = slope * x + intercept
                residual = float(np.sqrt(np.mean((pred - y) ** 2)))
                cal = AxisCalibration(axis, scale, float(slope), float(intercept), method, True,
                                      valid_pairs, residual, None, limits, plot_box)
                return cal
    return AxisCalibration(axis, scale, None, None, method, False,
                           valid_pairs, None, None, limits, plot_box)


def _build_calibration(flat: dict[str, Any], axis: str,
                       plot_box: tuple[int, int, int, int],
                       width: int, height: int) -> tuple[AxisCalibration, list[str], list[str]]:
    warnings: list[str] = []
    uncertainty: list[str] = []
    scale = _axis_scale(flat, axis)
    raw_ticks = _parse_ticks(flat, axis, scale, plot_box, width, height)
    raw_ticks = _reorient_pair_ticks(raw_ticks, axis, scale, width, height, plot_box)
    tick_pairs = _pairs_from_tick_dicts(raw_ticks)
    limits = _parse_limits(flat, axis)
    left, top, right, bottom = plot_box

    # 1) Explicit tick pixel/value pairs are the strongest calibration source.
    if len(tick_pairs) >= 2:
        cal = _fit_calibration(axis, scale, tick_pairs, "tick_pairs", plot_box, limits)
        if cal.valid:
            cal.display_ticks = raw_ticks
            return cal, warnings, uncertainty

    # 2) Explicit pixel limits plus numeric limits.
    pixel_limits = _parse_pixel_limits(flat, axis)
    if limits is not None and pixel_limits is not None:
        p0, p1 = pixel_limits
        # Usually pixel_limits are [pixel_for_min, pixel_for_max].
        pairs = [(p0, limits[0]), (p1, limits[1])]
        cal = _fit_calibration(axis, scale, pairs, "pixel_limits+limits", plot_box, limits)
        if cal.valid:
            cal.display_ticks = raw_ticks
            return cal, warnings, uncertainty

    # 3) Numeric axis limits mapped to the plot frame.
    if limits is not None:
        if axis == "x":
            pairs = [(left, limits[0]), (right, limits[1])]
        else:
            pairs = [(bottom, limits[0]), (top, limits[1])]
        cal = _fit_calibration(axis, scale, pairs, "plot_box+limits", plot_box, limits)
        if cal.valid:
            cal.display_ticks = raw_ticks
            return cal, warnings, uncertainty

    # 4) Height-fraction axes have a natural 0..1 frame-height convention.
    if axis == "y" and scale == "height_fraction":
        lo, hi = limits if limits is not None else (0.0, 1.0)
        pairs = [(bottom, lo), (top, hi)]
        cal = _fit_calibration(axis, scale, pairs, "height_fraction", plot_box, (lo, hi))
        if cal.valid:
            cal.display_ticks = raw_ticks
            if limits is None:
                uncertainty.append("y-axis uses frame-height fraction; values are fractions 0..1 of plot-box height")
            return cal, warnings, uncertainty

    # 5) Tick values without pixel positions: assume the visible tick span maps
    # linearly to the plot frame; this is an approximation and is flagged.
    tick_values = [t["value"] for t in raw_ticks if t.get("value") is not None]
    if len(tick_values) >= 2:
        lo, hi = min(tick_values), max(tick_values)
        if axis == "x":
            pairs = [(left, lo), (right, hi)]
        else:
            pairs = [(bottom, lo), (top, hi)]
        cal = _fit_calibration(axis, scale, pairs, "ticks_span_plot_box_assumed", plot_box, (lo, hi))
        if cal.valid:
            cal.display_ticks = raw_ticks
            warnings.append(f"{axis}-axis ticks have no pixel positions; mapped tick span to the plot box (approximate)")
            uncertainty.append(f"{axis}-axis calibration assumes the first/last tick values coincide with plot-box edges")
            return cal, warnings, uncertainty

    # 6) Last-resort frame fraction.
    lo, hi = ((0.0, 1.0) if axis == "x" else (0.0, 1.0))
    pairs = [(left, lo), (right, hi)] if axis == "x" else [(bottom, lo), (top, hi)]
    cal = _fit_calibration(axis, scale, pairs, "frame_fraction_fallback", plot_box, (lo, hi))
    warnings.append(f"{axis}-axis lacks usable ticks and limits; coordinate output is frame-fraction only")
    uncertainty.append(f"{axis}-axis calibration is a frame-fraction fallback, not a numeric calibration")
    cal.display_ticks = raw_ticks
    return cal, warnings, uncertainty


def _auto_ticks(cal: AxisCalibration, scale: str, axis: str) -> list[dict[str, Any]]:
    if cal.display_ticks:
        return cal.display_ticks
    vals: list[float] = []
    if cal.limits is not None:
        lo, hi = cal.limits
        if scale == "log" and lo > 0 and hi > 0:
            start = math.floor(math.log10(lo))
            end = math.ceil(math.log10(hi))
            vals = [10.0 ** e for e in range(start, end + 1) if lo * 0.999 <= 10.0 ** e <= hi * 1.001]
        else:
            count = 5
            for i in range(count):
                vals.append(lo + (hi - lo) * i / (count - 1))
    elif cal.valid:
        # Derive values from the plot-box edges.
        left, top, right, bottom = cal.plot_box or (0, 0, 1, 1)
        p0, p1 = (left, right) if axis == "x" else (bottom, top)
        vals = [float(cal.px_to_value(p0)), float(cal.px_to_value(p1))]
    if scale == "height_fraction" and not vals:
        vals = [0.0, 0.25, 0.5, 0.75, 1.0]
    return [{"value": float(v), "pixel": cal.value_to_px(float(v)), "label": None} for v in vals]


# ---------------------------------------------------------------------------
# Series metadata
# ---------------------------------------------------------------------------

def _series_chart_type(entry: dict[str, Any]) -> str:
    raw = None
    for key, value in entry.items():
        if _norm(key) in ("charttype", "type", "kind", "plottype", "style", "mode", "geom", "series_type", "chart", "plot"):
            raw = value
            break
    text = _low(raw) if raw is not None else ""
    if any(token in text for token in ("bar", "column", "柱", "hist")):
        return "bar"
    if any(token in text for token in ("line", "curve", "折线", "线")):
        return "line"
    return ""


def _parse_series(meta: Any, flat: dict[str, Any], rgb: np.ndarray,
                  plot_box: tuple[int, int, int, int]) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    warnings: list[str] = []
    uncertainty: list[str] = []
    raw_series = None
    for alias in ("series", "data_series", "datasets", "curves", "items", "lines", "bars", "series_list"):
        raw_series = _find(flat, [alias, f"data{alias}", f"figure{alias}"])
        if raw_series is not None:
            break
    entries: list[dict[str, Any]] = []
    if isinstance(raw_series, dict):
        # A mapping from name to style info is also possible.
        for name, info in raw_series.items():
            if isinstance(info, dict):
                entries.append({"name": name, **info})
            else:
                entries.append({"name": name, "color": info})
    elif isinstance(raw_series, list):
        for index, item in enumerate(raw_series):
            if isinstance(item, dict):
                entries.append(dict(item))
            elif isinstance(item, str):
                entries.append({"name": item})
            elif isinstance(item, (list, tuple)) and item:
                entries.append({"name": str(item[0])})
    if not entries:
        # Fallback: detect dominant saturated colours in the plot interior.
        left, top, right, bottom = plot_box
        patch = rgb[top + 2:bottom - 2, left + 2:right - 2].reshape(-1, 3)
        if len(patch):
            quant = (patch // 32) * 32
            colors, counts = np.unique(quant, axis=0, return_counts=True)
            order = np.argsort(counts)[::-1]
            picked = []
            for idx in order:
                c = tuple(int(v) for v in colors[idx])
                sat = max(c) - min(c)
                if sat < 35:
                    continue
                if any(np.linalg.norm(np.array(c) - np.array(p)) < 50 for p in picked):
                    continue
                picked.append(c)
                if len(picked) >= 8:
                    break
            for i, c in enumerate(picked):
                entries.append({"name": f"series_{i + 1}", "color": _hex_color(c)})
            if picked:
                warnings.append("series metadata missing; series names/colors inferred from image colours")
                uncertainty.append("series names are inferred (series_1, ...) because meta.json did not list series")
    parsed: list[dict[str, Any]] = []
    used_names: dict[str, int] = {}
    for index, entry in enumerate(entries):
        name_raw = None
        for key, value in entry.items():
            if _norm(key) in ("name", "label", "series", "id", "title", "curve", "seriesname"):
                if value is not None:
                    name_raw = value
                    break
        name = str(name_raw).strip() if name_raw is not None and str(name_raw).strip() else f"series_{index + 1}"
        if name in used_names:
            used_names[name] += 1
            name = f"{name}_{used_names[name]}"
        else:
            used_names[name] = 1
        color_raw = None
        for key, value in entry.items():
            if _norm(key) in ("color", "colour", "hex", "stroke", "linecolor", "fill", "barcolor", "rgb", "seriescolor", "colorhex", "hexcolor", "colorname"):
                if value is not None:
                    color_raw = value
                    break
        rgb_color = _parse_color(color_raw)
        if rgb_color is None:
            rgb_color = _parse_color(PALETTE[index % len(PALETTE)])
            warnings.append(f"series {name!r} has no parsed color; assigned fallback {PALETTE[index % len(PALETTE)]}")
            uncertainty.append(f"series {name!r} colour was not supplied or could not be parsed")
        chart_type = _series_chart_type(entry)
        if not chart_type:
            chart_type = "line"
            uncertainty.append(f"series {name!r} chart type missing; assumed line")
        width_raw = None
        for key, value in entry.items():
            if _norm(key) in ("linewidth", "line_width", "width", "strokewidth", "stroke_width"):
                width_raw = value
                break
        line_width = _number(width_raw)
        if line_width is None:
            line_width = 2.5
        legend_label = entry.get("label") if isinstance(entry.get("label"), str) else None
        parsed.append({
            "name": name,
            "color": _hex_color(rgb_color),
            "rgb": rgb_color,
            "chart_type": chart_type,
            "line_width": max(0.8, min(10.0, float(line_width))),
            "legend_label": legend_label,
            "raw": entry,
        })
    # Warn if two requested colours are nearly indistinguishable.
    for i in range(len(parsed)):
        for j in range(i + 1, len(parsed)):
            dist = float(np.linalg.norm(np.array(parsed[i]["rgb"]) - np.array(parsed[j]["rgb"])))
            if dist < 25:
                warnings.append(f"series {parsed[i]['name']!r} and {parsed[j]['name']!r} have very close colours")
                uncertainty.append(f"colour separation between {parsed[i]['name']!r} and {parsed[j]['name']!r} is weak")
    return parsed, warnings, uncertainty


# ---------------------------------------------------------------------------
# Colour masks, legend handling, connected components
# ---------------------------------------------------------------------------

def _build_color_masks(rgb: np.ndarray, series: list[dict[str, Any]],
                       plot_box: tuple[int, int, int, int],
                       legend_box: tuple[int, int, int, int] | None) -> tuple[list[np.ndarray], np.ndarray, list[str]]:
    warnings: list[str] = []
    height, width = rgb.shape[:2]
    pix = rgb.astype(np.float32)
    # Estimate background from the most common dark-free area; median of all
    # pixels is robust for plots with a dominant uniform background.
    bg = np.median(pix.reshape(-1, 3), axis=0)
    left, top, right, bottom = plot_box
    inset = 2
    inside = np.zeros((height, width), dtype=bool)
    inside[top + inset:bottom - inset + 1, left + inset:right - inset + 1] = True
    if legend_box is not None:
        lx0, ly0, lx1, ly1 = legend_box
        inside[max(0, ly0 - 2):min(height, ly1 + 3), max(0, lx0 - 2):min(width, lx1 + 3)] = False
    if not series:
        return [], inside, warnings
    best_score = np.full((height, width), 1e9, dtype=np.float32)
    labels = np.full((height, width), -1, dtype=np.int16)
    for index, item in enumerate(series):
        color = np.array(item["rgb"], dtype=np.float32)
        vec = color - bg
        denom = float(np.dot(vec, vec))
        if denom < 25.0:
            # Near-background colour: use plain distance.
            dist = np.linalg.norm(pix - color, axis=2)
            residual = dist
            alpha = np.ones((height, width), dtype=np.float32)
        else:
            proj = np.tensordot(pix - bg, vec, axes=([2], [0])) / denom
            alpha = np.clip(proj, 0.0, 1.0)
            predicted = bg[None, None, :] + alpha[:, :, None] * vec[None, None, :]
            residual = np.linalg.norm(pix - predicted, axis=2)
        dist_color = np.linalg.norm(pix - color, axis=2)
        valid = inside & (
            (dist_color <= 78.0)
            | ((alpha >= 0.20) & (residual <= 58.0))
        )
        score = np.where(valid, residual + (1.0 - alpha) * 12.0, 1e9)
        better = valid & (score < best_score)
        labels[better] = index
        best_score[better] = score[better]
    masks = [(labels == i) for i in range(len(series))]
    # Remove tiny isolated specks with a simple 3x3 majority filter. Keep
    # components that have at least one neighbour; a one-pixel line pixel can
    # still be meaningful, so only isolated points with no 8-neighbour vanish.
    for i, mask in enumerate(masks):
        if not mask.any():
            continue
        # Count neighbours using shifted arrays; this is only a denoising aid.
        neighbour = np.zeros_like(mask, dtype=np.int16)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                shifted = np.roll(np.roll(mask, dy, axis=0), dx, axis=1)
                neighbour += shifted
        masks[i] = mask & ((neighbour > 0) | (mask.sum() <= 2))
    return masks, inside, warnings


def _components(mask: np.ndarray) -> list[dict[str, Any]]:
    """Connected components (8-connected) with bbox, area and pixel count."""
    height, width = mask.shape
    try:
        from scipy import ndimage  # type: ignore
        structure = np.ones((3, 3), dtype=int)
        labels, count = ndimage.label(mask, structure=structure)
        if count == 0:
            return []
        out = []
        slices = ndimage.find_objects(labels)
        counts = np.bincount(labels.ravel())
        for label_id, sl in enumerate(slices, start=1):
            if sl is None:
                continue
            ys, xs = sl
            area = int(counts[label_id]) if label_id < len(counts) else int(mask[sl].sum())
            if area <= 0:
                continue
            out.append({
                "area": area,
                "bbox": (int(xs.start), int(ys.start), int(xs.stop - 1), int(ys.stop - 1)),
                "ys": ys,
                "xs": xs,
            })
        return out
    except Exception:
        visited = np.zeros_like(mask, dtype=bool)
        out = []
        coords = np.argwhere(mask)
        for y0, x0 in coords:
            y0, x0 = int(y0), int(x0)
            if visited[y0, x0]:
                continue
            stack = [(y0, x0)]
            visited[y0, x0] = True
            pixels = []
            minx = maxx = x0
            miny = maxy = y0
            while stack:
                y, x = stack.pop()
                pixels.append((y, x))
                minx, maxx = min(minx, x), max(maxx, x)
                miny, maxy = min(miny, y), max(maxy, y)
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if dy == 0 and dx == 0:
                            continue
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < height and 0 <= nx < width and mask[ny, nx] and not visited[ny, nx]:
                            visited[ny, nx] = True
                            stack.append((ny, nx))
            out.append({"area": len(pixels), "bbox": (minx, miny, maxx, maxy),
                        "ys": slice(miny, maxy + 1), "xs": slice(minx, maxx + 1)})
        return out


def _auto_legend_region(masks: list[np.ndarray], plot_box: tuple[int, int, int, int]) -> tuple[int, int, int, int] | None:
    """Conservatively find a compact cluster of short colour swatches."""
    left, top, right, bottom = plot_box
    pw, ph = right - left, bottom - top
    boxes: list[tuple[int, int, int, int, int]] = []
    for index, mask in enumerate(masks):
        for comp in _components(mask):
            x0, y0, x1, y1 = comp["bbox"]
            w, h = x1 - x0 + 1, y1 - y0 + 1
            area = comp["area"]
            if area < 4:
                continue
            if w <= max(10, pw * 0.22) and h <= max(10, ph * 0.10) and w >= 2 and h >= 2:
                # Swatches are normally solid-ish or thin line segments, in a
                # compact region with other colours; collect candidates.
                boxes.append((x0, y0, x1, y1, index))
    if len({b[4] for b in boxes}) < 2:
        return None
    # Find a compact cluster containing at least two colours.
    for i, a in enumerate(boxes):
        for j, b in enumerate(boxes):
            if j <= i or a[4] == b[4]:
                continue
            ux0, uy0 = min(a[0], b[0]), min(a[1], b[1])
            ux1, uy1 = max(a[2], b[2]), max(a[3], b[3])
            if ux1 - ux0 > pw * 0.45 or uy1 - uy0 > ph * 0.30:
                continue
            if ux0 > left + pw * 0.65 and uy0 < top + ph * 0.45:
                return (ux0 - 3, uy0 - 3, ux1 + 3, uy1 + 3)
            if ux0 < left + pw * 0.35 and uy0 < top + ph * 0.45:
                return (ux0 - 3, uy0 - 3, ux1 + 3, uy1 + 3)
            if ux0 > left + pw * 0.55 and uy1 > bottom - ph * 0.25:
                return (ux0 - 3, uy0 - 3, ux1 + 3, uy1 + 3)
    return None


# ---------------------------------------------------------------------------
# Extraction: lines and bars
# ---------------------------------------------------------------------------

def _cluster_ys(ys: np.ndarray, gap: int = 2) -> list[np.ndarray]:
    if len(ys) == 0:
        return []
    out = []
    start = 0
    for i in range(1, len(ys)):
        if ys[i] - ys[i - 1] > gap:
            out.append(ys[start:i])
            start = i
    out.append(ys[start:])
    return out


def _extract_line(mask: np.ndarray, plot_box: tuple[int, int, int, int],
                  calib_x: AxisCalibration, calib_y: AxisCalibration) -> dict[str, Any]:
    left, top, right, bottom = plot_box
    points: list[dict[str, Any]] = []
    segments: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    prev_y: float | None = None
    # Scan interior columns; skip plot border pixels already excluded by mask.
    for px in range(left + 2, right - 1):
        ys = np.flatnonzero(mask[top + 2:bottom - 1, px]) + (top + 2)
        if len(ys) == 0:
            if len(current) >= 2:
                segments.append(current)
            current = []
            prev_y = None
            continue
        clusters = _cluster_ys(ys, gap=2)
        if not clusters:
            continue
        centers = [float(np.mean(c)) for c in clusters]
        if prev_y is None:
            # Choose the largest cluster if several objects share a column.
            chosen = centers[int(np.argmax([len(c) for c in clusters]))]
        else:
            chosen = min(centers, key=lambda c: abs(c - prev_y))
        # Reject implausible one-column spikes far from both neighbours later;
        # keep the point here except for huge single-column jumps.
        if prev_y is not None and len(clusters) > 1:
            chosen = min(centers, key=lambda c: abs(c - prev_y))
        if prev_y is not None and abs(chosen - prev_y) > (bottom - top) * 0.42:
            # A marker/annotation jump; do not connect across it.
            if len(current) >= 2:
                segments.append(current)
            current = []
            prev_y = None
        x_val = float(calib_x.px_to_value(px))
        y_val = float(calib_y.px_to_value(chosen))
        if not (math.isfinite(x_val) and math.isfinite(y_val)):
            continue
        point = {"x": x_val, "y": y_val, "px": px, "py": chosen}
        current.append(point)
        points.append(point)
        prev_y = chosen
    if len(current) >= 2:
        segments.append(current)
    # Keep isolated one-point line segments only if there are no larger ones.
    if not segments and points:
        segments = [[p] for p in points]
    return {"points": points, "segments": segments}


def _split_bar_component(mask: np.ndarray, comp: dict[str, Any],
                         plot_box: tuple[int, int, int, int]) -> list[dict[str, Any]]:
    """Split a component if several same-colour bars touch horizontally with different tops."""
    left, top, right, bottom = plot_box
    x0, y0, x1, y1 = comp["bbox"]
    # Work on the component's bbox slice; the mask may include other bars
    # outside the bbox, so restrict using connected labels when available is
    # not necessary for simple bar charts, but require same bar rectangle
    # shape. Here use column-top runs inside bbox.
    tops = []
    cols = []
    for x in range(x0, x1 + 1):
        ys = np.flatnonzero(mask[top:bottom + 1, x])
        if len(ys) == 0:
            continue
        tops.append(int(ys.min()) + top)
        cols.append(x)
    if not cols:
        return []
    # Split contiguous column runs and top-level changes.
    pieces = []
    start = 0
    for i in range(1, len(cols)):
        if cols[i] != cols[i - 1] + 1 or abs(tops[i] - tops[i - 1]) > 2:
            pieces.append((start, i - 1))
            start = i
    pieces.append((start, len(cols) - 1))
    out = []
    for a, b in pieces:
        if b < a:
            continue
        px0, px1 = cols[a], cols[b]
        # Recompute top/bottom on columns in this piece.
        sub = []
        for x in range(px0, px1 + 1):
            ys = np.flatnonzero(mask[top:bottom + 1, x])
            if len(ys):
                sub.append(ys + top)
        if not sub:
            continue
        ys_all = np.concatenate(sub)
        out.append({
            "area": int(len(ys_all)),
            "bbox": (px0, int(ys_all.min()), px1, int(ys_all.max())),
        })
    return out


def _extract_bars(mask: np.ndarray, plot_box: tuple[int, int, int, int],
                  calib_x: AxisCalibration, calib_y: AxisCalibration) -> dict[str, Any]:
    left, top, right, bottom = plot_box
    bars: list[dict[str, Any]] = []
    components = _components(mask)
    for comp in components:
        if comp["area"] < 6:
            continue
        pieces = _split_bar_component(mask, comp, plot_box)
        for piece in pieces:
            x0, y0, x1, y1 = piece["bbox"]
            w, h = x1 - x0 + 1, y1 - y0 + 1
            if w < 2 or h < 3:
                continue
            area = piece["area"]
            if area / float(max(1, w * h)) < 0.28:
                continue
            center = (x0 + x1) / 2.0
            x_val = float(calib_x.px_to_value(center))
            y_val = float(calib_y.px_to_value(y0))
            if not (math.isfinite(x_val) and math.isfinite(y_val)):
                continue
            bars.append({
                "x": x_val, "y": y_val,
                "x0_px": int(x0), "x1_px": int(x1),
                "top_px": int(y0), "bottom_px": int(y1),
                "width_px": int(w), "height_px": int(h),
            })
    bars.sort(key=lambda b: b["x0_px"])
    return {"bars": bars}


# ---------------------------------------------------------------------------
# SVG writer
# ---------------------------------------------------------------------------

def _fmt_num(value: float) -> str:
    if not math.isfinite(value):
        return "0"
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.6g}"


def _fmt_tick_label(value: float, label: str | None = None, scale: str = "linear") -> str:
    if label is not None and str(label).strip():
        return str(label)
    if not math.isfinite(value):
        return ""
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.6g}"


def _svg_text(x: float, y: float, text: str, size: float,
              anchor: str = "start", weight: str = "normal",
              rotate: float | None = None, fill: str = "#111111",
              cls: str = "") -> str:
    transform = f' transform="rotate({rotate},{x:.2f},{y:.2f})"' if rotate is not None else ""
    class_attr = f' class="{html.escape(cls)}"' if cls else ""
    return (
        f'<text x="{x:.2f}" y="{y:.2f}" font-family="DejaVu Sans, Arial, Helvetica, sans-serif" '
        f'font-size="{size:.1f}" font-weight="{weight}" text-anchor="{anchor}" '
        f'fill="{fill}"{class_attr}{transform}>{html.escape(str(text))}</text>'
    )


def _write_svg(path: Path, width: int, height: int,
               plot_box: tuple[int, int, int, int],
               calib_x: AxisCalibration, calib_y: AxisCalibration,
               series: list[dict[str, Any]], series_results: list[dict[str, Any]],
               meta: dict[str, Any], flat: dict[str, Any],
               legend_box: tuple[int, int, int, int] | None) -> dict[str, Any]:
    left, top, right, bottom = plot_box
    pw, ph = right - left, bottom - top
    base_font = max(10.0, min(16.0, min(width, height) * 0.021))
    title_raw = _find(flat, ["figure_title", "chart_title", "title", "name", "figure_name"])
    title = str(title_raw).strip() if isinstance(title_raw, str) and title_raw.strip() else None
    x_label = _axis_title_units(flat, "x")
    y_label = _axis_title_units(flat, "y")
    parts: list[str] = []
    parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
                 f'viewBox="0 0 {width} {height}">')
    parts.append('<rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>' % (width, height))
    if title:
        parts.append(_svg_text(width / 2.0, max(22.0, top * 0.55), title, base_font + 3, anchor="middle", weight="bold", cls="title"))

    # Plot frame and optional grid.
    parts.append('<g id="axes" class="axes">')
    parts.append(f'<rect x="{left}" y="{top}" width="{pw}" height="{ph}" fill="none" stroke="#222222" stroke-width="1.2"/>')
    parts.append(f'<line x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}" stroke="#222222" stroke-width="1.4"/>')
    parts.append(f'<line x1="{left}" y1="{top}" x2="{left}" y2="{bottom}" stroke="#222222" stroke-width="1.4"/>')

    x_ticks = _auto_ticks(calib_x, calib_x.scale, "x")
    y_ticks = _auto_ticks(calib_y, calib_y.scale, "y")
    # Grid lines (light) at ticks, clipped by the plot box.
    for tick in x_ticks:
        px = calib_x.value_to_px(float(tick["value"]))
        if px is None or not (left - 0.5 <= px <= right + 0.5):
            continue
        parts.append(f'<line x1="{px:.2f}" y1="{top}" x2="{px:.2f}" y2="{bottom}" stroke="#e6e6e6" stroke-width="0.6"/>')
    for tick in y_ticks:
        py = calib_y.value_to_px(float(tick["value"]))
        if py is None or not (top - 0.5 <= py <= bottom + 0.5):
            continue
        parts.append(f'<line x1="{left}" y1="{py:.2f}" x2="{right}" y2="{py:.2f}" stroke="#e6e6e6" stroke-width="0.6"/>')
    # Redraw frame above grid.
    parts.append(f'<rect x="{left}" y="{top}" width="{pw}" height="{ph}" fill="none" stroke="#222222" stroke-width="1.2"/>')

    # Ticks and labels.
    tick_len = max(4.0, min(8.0, min(width, height) * 0.012))
    for tick in x_ticks:
        val = float(tick["value"])
        px = calib_x.value_to_px(val)
        if px is None:
            continue
        px = max(left, min(right, px))
        parts.append(f'<line x1="{px:.2f}" y1="{bottom}" x2="{px:.2f}" y2="{bottom + tick_len:.2f}" stroke="#222222" stroke-width="1.0"/>')
        label = _fmt_tick_label(val, tick.get("label"), calib_x.scale)
        parts.append(_svg_text(px, bottom + tick_len + base_font + 2, label, base_font - 1, anchor="middle", cls="tick-label x-tick"))
    for tick in y_ticks:
        val = float(tick["value"])
        py = calib_y.value_to_px(val)
        if py is None:
            continue
        py = max(top, min(bottom, py))
        parts.append(f'<line x1="{left - tick_len:.2f}" y1="{py:.2f}" x2="{left}" y2="{py:.2f}" stroke="#222222" stroke-width="1.0"/>')
        label = _fmt_tick_label(val, tick.get("label"), calib_y.scale)
        parts.append(_svg_text(left - tick_len - 5, py + base_font * 0.32, label, base_font - 1, anchor="end", cls="tick-label y-tick"))
    parts.append(_svg_text((left + right) / 2.0, height - max(8.0, base_font * 0.55), x_label, base_font + 1, anchor="middle", cls="axis-label x-label"))
    parts.append(_svg_text(max(8.0, base_font * 0.9), (top + bottom) / 2.0, y_label, base_font + 1, anchor="middle", rotate=-90, cls="axis-label y-label"))
    parts.append('</g>')

    # Data series.
    parts.append('<g id="data-series" class="data-series">')
    for item, extracted in zip(series, series_results):
        name = item["name"]
        color = item["color"]
        chart_type = item["chart_type"]
        parts.append(f'<g class="series series-{chart_type}" data-series="{html.escape(name)}" data-chart-type="{chart_type}">')
        if chart_type == "bar":
            for bar in extracted.get("bars", []):
                x0 = float(bar["x0_px"])
                x1 = float(bar["x1_px"])
                y0 = float(bar["top_px"])
                y1 = float(bar["bottom_px"])
                parts.append(
                    f'<rect x="{x0:.2f}" y="{y0:.2f}" width="{max(1.0, x1 - x0 + 1):.2f}" '
                    f'height="{max(1.0, y1 - y0 + 1):.2f}" fill="{color}" '
                    f'fill-opacity="0.92" stroke="{color}" stroke-width="0.8" data-role="data-bar"/>'
                )
        else:
            stroke_width = float(item.get("line_width", 2.5))
            dash = ""
            style_raw = _low(item["raw"].get("linestyle", item["raw"].get("line_style", "")))
            if "dash" in style_raw or "--" in str(style_raw):
                dash = ' stroke-dasharray="6 4"'
            elif "dot" in style_raw:
                dash = ' stroke-dasharray="2 4"'
            for segment in extracted.get("segments", []):
                pts = []
                for point in segment:
                    px = calib_x.value_to_px(point["x"])
                    py = calib_y.value_to_px(point["y"])
                    if px is None or py is None or not (math.isfinite(px) and math.isfinite(py)):
                        continue
                    pts.append((px, py))
                if len(pts) >= 2:
                    d = "M " + " L ".join(f"{px:.2f} {py:.2f}" for px, py in pts)
                    parts.append(
                        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{stroke_width:.2f}" '
                        f'stroke-linecap="round" stroke-linejoin="round" data-role="data-line"{dash}/>'
                    )
                elif len(pts) == 1:
                    px, py = pts[0]
                    parts.append(f'<path d="M {px:.2f} {py:.2f} L {px + 0.01:.2f} {py:.2f}" '
                                 f'fill="none" stroke="{color}" stroke-width="{stroke_width:.2f}"/>')
        parts.append('</g>')
    parts.append('</g>')

    # Legend. Use a meta-provided box when available; otherwise place a clean
    # legend inside the upper-right corner of the plot area.
    legend_items = [(item["name"], item["color"], item["chart_type"]) for item in series]
    if legend_items:
        if legend_box is not None:
            lx, ly, lr, lb = legend_box
            lx, ly = max(0, lx), max(0, ly)
            width_box = max(80.0, lr - lx)
            height_box = max(24.0, lb - ly)
        else:
            width_box = min(max(100.0, max(len(n) for n, _, _ in legend_items) * base_font * 0.62 + 48.0), pw * 0.45)
            height_box = max(24.0, len(legend_items) * (base_font + 5.0) + 10.0)
            lx = right - width_box - 10.0
            ly = top + 10.0
        parts.append('<g id="legend" class="legend">')
        parts.append(f'<rect x="{lx:.2f}" y="{ly:.2f}" width="{width_box:.2f}" height="{height_box:.2f}" '
                     f'rx="3" ry="3" fill="#ffffff" fill-opacity="0.88" stroke="#bbbbbb" stroke-width="0.8"/>')
        row_h = height_box / max(1, len(legend_items))
        for idx, (name, color, chart_type) in enumerate(legend_items):
            cy = ly + row_h * idx + row_h / 2.0
            sx = lx + 8.0
            if chart_type == "bar":
                parts.append(f'<rect x="{sx:.2f}" y="{cy - 5:.2f}" width="20" height="10" fill="{color}" stroke="{color}" stroke-width="0.5"/>')
            else:
                parts.append(f'<line x1="{sx:.2f}" y1="{cy:.2f}" x2="{sx + 22:.2f}" y2="{cy:.2f}" stroke="{color}" stroke-width="2.2"/>')
            parts.append(_svg_text(sx + 28.0, cy + base_font * 0.34, name, base_font - 0.5, anchor="start", cls="legend-label"))
        parts.append('</g>')

    parts.append('</svg>')
    svg_text = "\n".join(parts) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(svg_text, encoding="utf-8")
    return {
        "text_elements": len(re.findall(r"<text\b", svg_text)),
        "path_elements": len(re.findall(r"<path\b", svg_text)),
        "polyline_elements": len(re.findall(r"<polyline\b", svg_text)),
        "rect_elements": len(re.findall(r"<rect\b", svg_text)),
    }


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def _write_csv(path: Path, series_results: list[dict[str, Any]]) -> tuple[int, list[str]]:
    rows = 0
    errors: list[str] = []
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["series", "x", "y"])
        for result in series_results:
            name = result["name"]
            for point in result.get("points", []):
                x, y = point.get("x"), point.get("y")
                if x is None or y is None or not (math.isfinite(float(x)) and math.isfinite(float(y))):
                    continue
                writer.writerow([name, f"{float(x):.8g}", f"{float(y):.8g}"])
                rows += 1
    return rows, errors


def run(image_path: Path, meta_path: Path, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "data.csv"
    svg_path = out_dir / "figure.svg"
    result_path = out_dir / "result.json"

    uncertainty: list[str] = []
    missing: list[str] = []
    warnings: list[str] = []
    case_id = image_path.stem
    status = "failed"
    result: dict[str, Any] = {}

    def _write_failure(message: str, extra: dict[str, Any] | None = None) -> int:
        nonlocal result
        result = {
            "schema": "curve-digitize/v1",
            "case_id": case_id,
            "challenge_id": CHALLENGE_ID,
            "status": "failed",
            "error": message,
            "sources": [],
            "artifacts": {},
            "checks": {},
            "uncertainty": uncertainty,
            "missing": missing + [message],
            "warnings": warnings,
        }
        if extra:
            result.update(extra)
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return 1

    try:
        raw_meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        return _write_failure(f"meta JSON could not be read: {exc}")
    if not isinstance(raw_meta, dict):
        return _write_failure("meta JSON root must be an object")
    flat = _flatten(raw_meta)
    _, case_raw = _find_key(flat, ["case_id", "caseid", "task_id", "taskid", "id", "name", "sample_name", "samplename"])
    if isinstance(case_raw, (str, int)):
        case_id = str(case_raw)

    try:
        im = Image.open(image_path)
        im.load()
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            background = Image.new("RGBA", im.size, (255, 255, 255, 255))
            background.alpha_composite(im)
            im = background.convert("RGB")
        else:
            im = im.convert("RGB")
        rgb = np.asarray(im, dtype=np.uint8)
    except Exception as exc:
        return _write_failure(f"image could not be read: {exc}")
    height, width = rgb.shape[:2]

    plot_box, plot_source = _parse_plot_box(raw_meta, flat, width, height)
    if plot_box is None:
        plot_box, plot_source = _detect_plot_box_from_image(rgb)
        if plot_box is None:
            return _write_failure("plot area could not be determined from meta.json or image axes")
        warnings.append("plot area was not supplied in meta.json; detected from image axes")
        uncertainty.append("plot-box detection relies on visible axis lines")
    legend_box, legend_source = _parse_legend_box(flat, width, height)
    if legend_box is not None:
        # Ensure a legend box does not cover the entire image; otherwise ignore.
        lx0, ly0, lx1, ly1 = legend_box
        if (lx1 - lx0) > width * 0.8 or (ly1 - ly0) > height * 0.8:
            warnings.append("legend box appears implausibly large and was ignored")
            legend_box = None

    calib_x, warn_x, unc_x = _build_calibration(flat, "x", plot_box, width, height)
    calib_y, warn_y, unc_y = _build_calibration(flat, "y", plot_box, width, height)
    warnings.extend(warn_x + warn_y)
    uncertainty.extend(unc_x + unc_y)
    if not calib_x.valid:
        missing.append("x-axis calibration is not numerically valid")
    if not calib_y.valid:
        missing.append("y-axis calibration is not numerically valid")

    series, series_warnings, series_uncertainty = _parse_series(raw_meta, flat, rgb, plot_box)
    warnings.extend(series_warnings)
    uncertainty.extend(series_uncertainty)
    if not series:
        return _write_failure("no series metadata could be determined")

    masks, inside, mask_warnings = _build_color_masks(rgb, series, plot_box, legend_box)
    warnings.extend(mask_warnings)
    if legend_box is None and len(series) >= 2:
        auto_legend = _auto_legend_region(masks, plot_box)
        if auto_legend is not None:
            lx0, ly0, lx1, ly1 = auto_legend
            # Mask the detected swatch cluster, then rebuild labels cleanly by
            # zeroing the same region in each mask.
            for i, mask in enumerate(masks):
                mask[max(0, ly0 - 2):min(height, ly1 + 3), max(0, lx0 - 2):min(width, lx1 + 3)] = False
            warnings.append("legend swatches detected automatically and excluded from data extraction")
            uncertainty.append("legend region was inferred automatically; verify no data were covered there")

    series_results: list[dict[str, Any]] = []
    for item, mask in zip(series, masks):
        if not mask.any():
            missing.append(f"series {item['name']!r} has no matching coloured pixels")
            series_results.append({
                "name": item["name"], "color": item["color"],
                "chart_type": item["chart_type"],
                "points": [], "segments": [], "bars": [],
                "method": "missing",
            })
            continue
        if item["chart_type"] == "bar":
            extracted = _extract_bars(mask, plot_box, calib_x, calib_y)
            bars = extracted.get("bars", [])
            points = [{"x": b["x"], "y": b["y"]} for b in bars]
            method = "bar_color_mask"
            if not bars:
                missing.append(f"series {item['name']!r} has pixels but no vertical bars were recognized")
            series_results.append({
                "name": item["name"], "color": item["color"],
                "chart_type": "bar", "points": points, "segments": [],
                "bars": bars, "method": method,
            })
        else:
            extracted = _extract_line(mask, plot_box, calib_x, calib_y)
            points = extracted.get("points", [])
            segments = extracted.get("segments", [])
            if not points:
                missing.append(f"series {item['name']!r} has pixels but no line points were recognized")
            series_results.append({
                "name": item["name"], "color": item["color"],
                "chart_type": "line", "points": points, "segments": segments,
                "bars": [], "method": "line_color_mask",
            })

    if not any(result["points"] for result in series_results):
        return _write_failure("no data points could be recovered from any series")

    # Write data.csv.
    rows, csv_errors = _write_csv(csv_path, series_results)
    warnings.extend(csv_errors)

    # Write SVG.
    svg_counts = _write_svg(svg_path, width, height, plot_box, calib_x, calib_y,
                            series, series_results, raw_meta, flat, legend_box)

    # Validate outputs.
    svg_text = svg_path.read_text(encoding="utf-8")
    svg_root = ET.fromstring(svg_text)
    tag_names = [el.tag.split("}")[-1].lower() for el in svg_root.iter()]
    svg_images = sum(1 for tag in tag_names if tag == "image")
    svg_texts = sum(1 for tag in tag_names if tag == "text")
    svg_paths = sum(1 for tag in tag_names if tag == "path")
    svg_polylines = sum(1 for tag in tag_names if tag == "polyline")
    svg_rects = sum(1 for tag in tag_names if tag == "rect")
    base64_hits = len(re.findall(r"data:image|base64", svg_text, flags=re.I))
    data_rects = sum(len(result.get("bars", [])) for result in series_results)
    vector_data_objects = svg_paths + svg_polylines + data_rects
    csv_header = csv_path.read_text(encoding="utf-8").splitlines()[0] if csv_path.exists() else ""
    checks = {
        "csv_header_ok": csv_header == "series,x,y",
        "csv_rows": rows,
        "svg_xml_valid": True,
        "svg_text_elements": svg_texts,
        "svg_path_elements": svg_paths,
        "svg_polyline_elements": svg_polylines,
        "svg_rect_elements": svg_rects,
        "svg_image_elements": svg_images,
        "svg_base64_hits": base64_hits,
        "svg_text_editable": svg_texts >= 2 and svg_images == 0 and base64_hits == 0,
        "svg_vector_data_objects": vector_data_objects,
        "svg_no_raster_embedding": svg_images == 0 and base64_hits == 0,
        "svg_size": [width, height],
    }
    if svg_images or base64_hits:
        missing.append("SVG contains raster/image or base64 embedding")
    if rows == 0:
        missing.append("data.csv has no recovered rows")
    if not calib_x.valid or not calib_y.valid:
        status = "partial"
    elif missing or any(not result["points"] for result in series_results):
        status = "partial"
    else:
        status = "ok"

    series_summary = []
    for result in series_results:
        pts = result["points"]
        xs = [float(p["x"]) for p in pts if p.get("x") is not None]
        ys = [float(p["y"]) for p in pts if p.get("y") is not None]
        series_summary.append({
            "name": result["name"],
            "color": result["color"],
            "chart_type": result["chart_type"],
            "method": result["method"],
            "points": len(pts),
            "segments": len(result.get("segments", [])),
            "bars": len(result.get("bars", [])),
            "x_min": min(xs) if xs else None,
            "x_max": max(xs) if xs else None,
            "y_min": min(ys) if ys else None,
            "y_max": max(ys) if ys else None,
        })

    result = {
        "schema": "curve-digitize/v1",
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "status": status,
        "sources": [
            {"type": "image", "path": str(image_path), "sha256": _sha256(image_path), "size": [width, height]},
            {"type": "meta", "path": str(meta_path), "sha256": _sha256(meta_path)},
        ],
        "plot_box": {"pixels": list(plot_box), "source": plot_source},
        "legend_box": {"pixels": list(legend_box), "source": legend_source} if legend_box else {"pixels": None, "source": legend_source},
        "calibration": {
            "x": {**calib_x.summary(), "label": _axis_title_units(flat, "x")},
            "y": {**calib_y.summary(), "label": _axis_title_units(flat, "y")},
        },
        "series": series_summary,
        "summary": {
            "series_count": len(series),
            "recovered_series": sum(1 for r in series_results if r["points"]),
            "rows": rows,
            "recovered_x_range": [min((p["x"] for r in series_results for p in r["points"]), default=None),
                                   max((p["x"] for r in series_results for p in r["points"]), default=None)],
            "recovered_y_range": [min((p["y"] for r in series_results for p in r["points"]), default=None),
                                   max((p["y"] for r in series_results for p in r["points"]), default=None)],
        },
        "figure": {
            "width": width,
            "height": height,
            "vector_data_objects": vector_data_objects,
            "text_elements": svg_texts,
        },
        "artifacts": {
            "data_csv": "data.csv",
            "figure_svg": "figure.svg",
            "result": "result.json",
        },
        "checks": checks,
        "uncertainty": uncertainty,
        "missing": missing,
        "warnings": warnings,
        "output_contract": raw_meta.get("output_contract") if isinstance(raw_meta, dict) else None,
    }
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if status in ("ok", "partial") else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image_path", type=Path)
    parser.add_argument("meta_path", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args(argv)
    return run(args.image_path, args.meta_path, args.output_dir)


if __name__ == "__main__":
    raise SystemExit(main())
