#!/usr/bin/env python3
"""Export a matplotlib `make_figure()` artwork and inspect the real output file.

Runtime CLI (required by the challenge):
    export_artwork.py <requirements.json> <figure_script.py> <outdir>

The program never invents measurements: every `measured` value in
`preflight.json` comes from the generated file (PIL / pdfinfo / pdffonts /
pdftoppm / Ghostscript / PostScript source inspection), or is explicitly
marked as not applicable / not measured.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

import matplotlib

matplotlib.use("Agg", force=True)

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.collections import Collection  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.text import Text  # noqa: E402
from PIL import Image  # noqa: E402

FORMAT_ALIASES = {
    "tif": "tiff", "tiff": "tiff", "pdf": "pdf",
    "eps": "eps", "ps": "eps", "postscript": "eps",
}
FORMAT_EXT = {"tiff": ".tiff", "pdf": ".pdf", "eps": ".eps"}
COLOR_ALIASES = {
    "rgb": "RGB", "rgb24": "RGB", "rgba": "RGBA", "rgb(a)": "RGBA",
    "cmyk": "CMYK", "cmyka": "CMYK", "cmyk(a)": "CMYK",
    "gray": "L", "grey": "L", "grayscale": "L", "greyscale": "L",
    "l": "L", "devicegray": "L", "devicegray ": "L",
    "device RGB".replace(" ", ""): "RGB", "devicecmyk": "CMYK",
}
COMPRESSION_ALIASES = {
    "none": "none", "raw": "none", "uncompressed": "none",
    "no_compression": "none", "nocompression": "none", "uncompress": "none",
    "lzw": "lzw", "tiff_lzw": "lzw", "tif_lzw": "lzw", "lzw_compression": "lzw",
    "deflate": "deflate", "zlib": "deflate", "adobe_deflate": "deflate",
    "tiff_adobe_deflate": "deflate", "tiff_deflate": "deflate",
    "flate": "deflate", "flate_decode": "deflate", "zip": "deflate",
    "lossless": "deflate", "deflate_compression": "deflate",
    "packbits": "packbits", "pack_bits": "packbits",
    "jpeg": "jpeg", "jpg": "jpeg", "dct": "jpeg", "jpeg_compression": "jpeg",
}
PIL_COMPRESSION = {
    "none": "raw", "lzw": "tiff_lzw", "deflate": "tiff_adobe_deflate",
    "packbits": "packbits", "jpeg": "tiff_jpeg",
}


# ---------------------------------------------------------------------------
# Small config helpers
# ---------------------------------------------------------------------------

def _first(mapping: dict, keys: tuple[str, ...], default=None):
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return default


def _as_float(value, default: float | None = None) -> float | None:
    if value is None:
        return default
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return float(value)
    match = re.search(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", str(value))
    if match:
        try:
            return float(match.group(0))
        except ValueError:
            pass
    return default


def _as_bool(value, default: bool | None = None) -> bool | None:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "yes", "y", "1", "on", "enabled", "enable"):
        return True
    if text in ("false", "no", "n", "0", "off", "disabled", "disable"):
        return False
    return default


def _norm_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).lower())


def _norm_color(value: Any) -> str | None:
    if value is None:
        return None
    text = re.sub(r"[\s_\-]+", "", str(value)).lower()
    mapping = {
        "rgb": "RGB", "rgb24": "RGB", "rgba": "RGBA", "rgba8": "RGBA",
        "cmyk": "CMYK", "cmyka": "CMYK", "gray": "L", "grey": "L",
        "grayscale": "L", "greyscale": "L", "l": "L", "devicegray": "L",
        "devicergb": "RGB", "devicecmyk": "CMYK", "grayscale8": "L",
    }
    return mapping.get(text)


def _norm_compression(value: Any) -> str | None:
    if value is None:
        return None
    text = re.sub(r"[\s\-]+", "_", str(value).lower())
    return COMPRESSION_ALIASES.get(text) or COMPRESSION_ALIASES.get(text.replace("_", ""))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _run(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _render_ok(path: Path, fmt: str) -> tuple[bool, str]:
    """Actually open/render the produced file with a different consumer where possible."""
    if fmt == "tiff":
        try:
            with Image.open(path) as im:
                im.load()
            return True, "PIL load"
        except Exception as exc:
            return False, f"PIL failed: {exc}"
    if fmt == "pdf":
        if shutil.which("pdftoppm"):
            with tempfile.TemporaryDirectory(prefix="artwork-render-") as td:
                prefix = Path(td) / "page"
                proc = _run(["pdftoppm", "-f", "1", "-l", "1", "-singlefile",
                             "-r", "36", "-png", str(path), str(prefix)])
                out = prefix.with_suffix(".png")
                if proc.returncode == 0 and out.exists() and out.stat().st_size > 0:
                    return True, "pdftoppm render"
                return False, (proc.stderr or proc.stdout or "pdftoppm failed").strip()[:240]
        proc = _run(["pdfinfo", str(path)])
        return proc.returncode == 0, "pdfinfo" if proc.returncode == 0 else proc.stderr[:240]
    if fmt == "eps":
        if shutil.which("gs"):
            with tempfile.TemporaryDirectory(prefix="artwork-render-") as td:
                out = Path(td) / "page.png"
                proc = _run(["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE",
                             "-sDEVICE=png16m", "-r36", f"-sOutputFile={out}", str(path)])
                if proc.returncode == 0 and out.exists() and out.stat().st_size > 0:
                    return True, "Ghostscript render"
                return False, (proc.stderr or proc.stdout or "Ghostscript failed").strip()[:240]
        text = path.read_text(encoding="latin-1", errors="replace")
        return text.startswith("%!PS"), "PostScript header only (gs unavailable)"
    return False, "unknown format"


# ---------------------------------------------------------------------------
# Requirement parsing
# ---------------------------------------------------------------------------

def _normalize_config(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("requirements JSON root must be an object")
    if isinstance(raw.get("requirements"), dict):
        merged = dict(raw["requirements"])
        for k, v in raw.items():
            if k != "requirements" and k not in merged:
                merged[k] = v
        return merged
    if isinstance(raw.get("specification"), dict):
        merged = dict(raw["specification"])
        for k, v in raw.items():
            if k != "specification" and k not in merged:
                merged[k] = v
        return merged
    return raw


def _infer_format(cfg: dict, file_name: str | None) -> str:
    raw = _first(cfg, ("format", "file_format", "target_format", "output_format", "ext", "extension"))
    if isinstance(raw, dict):
        raw = raw.get("name") or raw.get("format") or raw.get("type")
    if raw is None and file_name:
        raw = Path(str(file_name)).suffix.lstrip(".")
    if raw is None:
        raise ValueError("requirements must specify format or a file_name with .tiff/.pdf/.eps")
    key = str(raw).strip().lower().lstrip(".")
    if key not in FORMAT_ALIASES:
        raise ValueError(f"unsupported output format: {raw}")
    return FORMAT_ALIASES[key]


def _target_name(cfg: dict, fmt: str) -> str:
    raw = _first(cfg, ("file_name", "filename", "output_file", "output_name", "name"))
    if not raw:
        raw = "artwork" + FORMAT_EXT[fmt]
    name = str(raw).strip()
    suffix = Path(name).suffix.lower().lstrip(".")
    if not suffix:
        name += FORMAT_EXT[fmt]
    return name


def _unit_scale(unit: Any) -> float:
    text = str(unit or "in").strip().lower().rstrip(".")
    if text in ("in", "inch", "inches", "inch."):
        return 1.0
    if text in ("cm", "centimeter", "centimeters", "centimetre", "centimetres"):
        return 1.0 / 2.54
    if text in ("mm", "millimeter", "millimeters", "millimetre", "millimetres"):
        return 1.0 / 25.4
    if text in ("pt", "point", "points"):
        return 1.0 / 72.0
    if text in ("px", "pixel", "pixels"):
        raise ValueError("px dimensions require a DPI context")
    raise ValueError(f"unsupported length unit: {unit}")


def _parse_length_value(value: Any, default_unit: str = "in") -> float | None:
    if isinstance(value, dict):
        value = value.get("value")
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) * _unit_scale(default_unit)
    text = str(value).strip()
    m = re.match(r"^\s*([-+]?\d+(?:\.\d+)?)\s*([a-zA-Z]+)?\s*$", text)
    if not m:
        return _as_float(text)
    return float(m.group(1)) * _unit_scale(m.group(2) or default_unit)


def _extract_size_from_mapping(mapping: dict, inherited_unit: str = "in") -> dict | None:
    if not isinstance(mapping, dict):
        return None
    unit = mapping.get("unit") or mapping.get("units") or mapping.get("size_unit") or inherited_unit
    for key, factor_unit in (("width_in", "in"), ("width_inch", "in"), ("width_inches", "in"),
                             ("width_cm", "cm"), ("width_mm", "mm"), ("width_pt", "pt")):
        if key in mapping and "height_" + key.split("_", 1)[1] in mapping:
            hkey = "height_" + key.split("_", 1)[1]
            w = _parse_length_value(mapping[key], factor_unit)
            h = _parse_length_value(mapping[hkey], factor_unit)
            if w and h:
                return {"width_in": w, "height_in": h, "unit": "in"}
    w = _parse_length_value(mapping.get("width"), unit)
    h = _parse_length_value(mapping.get("height"), unit)
    if w and h:
        return {"width_in": w, "height_in": h, "unit": "in"}
    w = _parse_length_value(mapping.get("w"), unit)
    h = _parse_length_value(mapping.get("h"), unit)
    if w and h:
        return {"width_in": w, "height_in": h, "unit": "in"}
    return None


def _parse_size_string(value: str, default_unit: str = "in") -> dict | None:
    m = re.search(r"([-+]?\d+(?:\.\d+)?)\s*(?:x|×|by|,)\s*([-+]?\d+(?:\.\d+)?)\s*([a-zA-Z]+)?", value, re.I)
    if not m:
        return None
    unit = m.group(3) or default_unit
    return {"width_in": float(m.group(1)) * _unit_scale(unit),
            "height_in": float(m.group(2)) * _unit_scale(unit), "unit": "in"}


def _parse_physical(cfg: dict) -> dict | None:
    unit = _first(cfg, ("unit", "units", "size_unit", "physical_unit", "dimension_unit"), "in")
    for key in ("physical_size", "size", "figure_size", "figsize", "canvas_size",
                "dimensions", "output_size", "page_size"):
        if key not in cfg or cfg[key] is None:
            continue
        value = cfg[key]
        if isinstance(value, dict):
            got = _extract_size_from_mapping(value, unit)
            if got:
                return got
        elif isinstance(value, (list, tuple)) and len(value) == 2:
            w = _parse_length_value(value[0], unit)
            h = _parse_length_value(value[1], unit)
            if w and h:
                return {"width_in": w, "height_in": h, "unit": "in"}
        elif isinstance(value, str):
            got = _parse_size_string(value, unit)
            if got:
                return got
    got = _extract_size_from_mapping(cfg, unit)
    if got:
        return got
    dpi = _parse_dpi(cfg)
    wpx = _as_float(_first(cfg, ("width_px", "width_pixels", "pixels_x")))
    hpx = _as_float(_first(cfg, ("height_px", "height_pixels", "pixels_y")))
    if dpi and wpx and hpx:
        return {"width_in": wpx / dpi, "height_in": hpx / dpi, "unit": "in"}
    return None


def _parse_dpi(cfg: dict) -> float | None:
    for key in ("dpi", "resolution_dpi", "resolution", "ppi", "output_dpi", "raster_dpi"):
        if key not in cfg or cfg[key] is None:
            continue
        value = cfg[key]
        if isinstance(value, dict):
            value = value.get("dpi") or value.get("value") or value.get("ppi") or value.get("resolution")
        number = _as_float(value)
        if number and number > 0:
            return number
    return None


def _parse_color_mode(cfg: dict) -> str | None:
    for key in ("color_mode", "colour_mode", "color_space", "colour_space", "colorspace",
                "color_mode_name", "mode", "color"):
        if key not in cfg or cfg[key] is None:
            continue
        value = cfg[key]
        if isinstance(value, dict):
            value = value.get("mode") or value.get("name") or value.get("value") or value.get("color_mode")
        got = _norm_color(value)
        if got:
            return got
    return None


def _parse_transparent(cfg: dict) -> bool | None:
    if "transparent" in cfg:
        return _as_bool(cfg["transparent"])
    for key in ("transparency", "transparent_background", "alpha_background"):
        if key in cfg and cfg[key] is not None:
            value = cfg[key]
            if isinstance(value, dict):
                if "enabled" in value:
                    return _as_bool(value.get("enabled"))
                if "transparent" in value:
                    return _as_bool(value.get("transparent"))
                if "mode" in value and str(value.get("mode")).lower() in ("transparent", "alpha"):
                    return True
            if isinstance(value, str):
                low = value.strip().lower()
                if low in ("transparent", "alpha", "transparent_background"):
                    return True
                if low in ("opaque", "none", "solid"):
                    return False
            return _as_bool(value)
    if "background" in cfg:
        bg = cfg["background"]
        if isinstance(bg, dict):
            if "transparent" in bg:
                return _as_bool(bg.get("transparent"))
            if "alpha" in bg:
                return _as_bool(bg.get("alpha"))
        elif str(bg).strip().lower() in ("transparent", "none", "alpha"):
            return True
    if str(cfg.get("background_color", "")).strip().lower() in ("transparent", "none", "alpha"):
        return True
    return None


def _parse_compression(cfg: dict) -> str | None:
    for key in ("compression", "compress", "tiff_compression", "compression_type",
                "compression_mode", "compression_method", "tiff_compression_type"):
        if key not in cfg or cfg[key] is None:
            continue
        value = cfg[key]
        if isinstance(value, dict):
            value = value.get("name") or value.get("type") or value.get("value") or value.get("mode")
        got = _norm_compression(value)
        if got:
            return got
    return None


def _parse_font(cfg: dict) -> dict:
    raw = _first(cfg, ("font", "fonts", "font_family", "font_name", "fontname", "typeface", "family"))
    family = None
    embed = None
    font_type = None
    if isinstance(raw, dict):
        family = (raw.get("family") or raw.get("name") or raw.get("font")
                  or raw.get("typeface") or raw.get("fonts"))
        embed = _as_bool(raw.get("embed", raw.get("embedded", raw.get("embed_fonts",
                              raw.get("embedding")))))
        font_type = raw.get("type") or raw.get("font_type") or raw.get("fonttype")
    elif isinstance(raw, (list, tuple)):
        family = next((str(x).strip() for x in raw if str(x).strip()), None)
    elif raw is not None:
        family = str(raw)
    for key in ("font_family", "font_name", "typeface"):
        if family is None and cfg.get(key) is not None:
            family = str(cfg[key])
    explicit_embed = cfg.get("embed_fonts")
    if explicit_embed is None:
        explicit_embed = cfg.get(
            "font_embed", cfg.get("embed_font", cfg.get("font_embedded",
            cfg.get("font_embedding", cfg.get("embed_font_family")))))
    if embed is None and explicit_embed is not None:
        embed = _as_bool(explicit_embed)
    if font_type is None:
        font_type = _first(cfg, ("font_type", "pdf_fonttype", "ps_fonttype", "fonttype"))
    if isinstance(family, (list, tuple)):
        family = next((str(x).strip() for x in family if str(x).strip()), None)
    if isinstance(family, str):
        family = family.strip() or None
    return {"family": family, "embed": embed, "font_type": font_type}


def _parse_linewidth(cfg: dict) -> dict | None:
    raw = None
    raw_key = None
    for key in ("linewidth", "line_width", "line_width_pt", "linewidth_pt",
                "stroke_width", "minimum_linewidth", "min_linewidth", "min_linewidth_pt",
                "minimum_linewidth_pt", "min_line_width", "min_line_width_pt",
                "line_width_min"):
        if key in cfg and cfg[key] is not None:
            raw = cfg[key]
            raw_key = key
            break
    if raw is None:
        return None
    mode = "min" if "min" in (raw_key or "") else "exact"
    unit = "pt"
    if isinstance(raw, dict):
        mode = str(raw.get("mode") or raw.get("kind") or mode).lower()
        unit = raw.get("unit") or unit
        raw = raw.get("value", raw.get("pt", raw.get("points")))
    elif isinstance(raw, str):
        match = re.search(r"([a-zA-Z]+)\s*$", raw)
        if match:
            unit = match.group(1)
    number = _as_float(raw)
    if number is None:
        return None
    if str(unit).lower() in ("in", "inch", "inches"):
        number *= 72.0
    elif str(unit).lower() in ("cm", "centimeter", "centimeters"):
        number *= 72.0 / 2.54
    elif str(unit).lower() in ("mm", "millimeter", "millimeters"):
        number *= 72.0 / 25.4
    return {"value_pt": number, "mode": "min" if mode.startswith("min") else "exact",
            "unit": "pt", "raw_key": raw_key}


def _parse_size_limit(cfg: dict) -> int | None:
    for key in ("max_file_size_bytes", "max_file_size", "max_file_bytes",
                "file_size_limit_bytes", "file_size_limit", "max_size_bytes",
                "max_size", "file_size_max", "max_file_size_kb", "max_size_kb",
                "max_file_size_mb", "max_size_mb", "max_file_size_mib"):
        if key not in cfg or cfg[key] is None:
            continue
        value = cfg[key]
        unit = None
        if isinstance(value, dict):
            unit = value.get("unit")
            value = value.get("bytes", value.get("value", value.get("max", value.get("limit"))))
        if isinstance(value, str):
            m = re.search(r"([\d.]+)\s*([a-zA-Z]*)", value)
            if not m:
                continue
            number = float(m.group(1))
            unit = m.group(2) or unit
        else:
            try:
                number = float(value)
            except Exception:
                continue
        key_low = key.lower()
        if unit:
            unit_low = unit.strip().lower()
            multipliers = {"b": 1, "byte": 1, "bytes": 1, "kb": 1000, "kib": 1024,
                           "mb": 1000 ** 2, "mib": 1024 ** 2, "gb": 1000 ** 3,
                           "gib": 1024 ** 3}
            if unit_low in multipliers:
                return int(number * multipliers[unit_low])
            if unit_low in ("k", "m", "g"):
                return int(number * {"k": 1000, "m": 1000**2, "g": 1000**3}[unit_low])
        if "mb" in key_low:
            return int(number * 1000 ** 2)
        if "mib" in key_low:
            return int(number * 1024 ** 2)
        if "kb" in key_low:
            return int(number * 1000)
        return int(number)
    return None


# ---------------------------------------------------------------------------
# Export preparation
# ---------------------------------------------------------------------------

def _font_available(family: str) -> tuple[bool, dict]:
    """Resolve a requested family without exposing a silent fallback as success."""
    names = [x.strip() for x in re.split(r"[,;]", str(family)) if x.strip()]
    for name in names:
        try:
            prop = font_manager.FontProperties(family=[name])
            path = font_manager.findfont(prop, fallback_to_default=False)
            return True, {"requested": names, "matched": name, "path": path}
        except Exception:
            continue
    return False, {"requested": names, "matched": None, "path": None}


FONT_FALLBACKS = ["Droid Sans Fallback", "DejaVu Sans", "STIXGeneral", "Noto Sans CJK JP"]


def _set_font_rc(font: dict, available: bool, matched: str | None) -> None:
    family = matched if available and matched else None
    if family:
        matplotlib.rcParams["font.family"] = "sans-serif"
        matplotlib.rcParams["font.sans-serif"] = [family, *[f for f in FONT_FALLBACKS if f != family]]
    embed = font.get("embed")
    ftype = font.get("font_type")
    if ftype is None:
        ftype = 42 if embed is not False else 3
    try:
        ftype = int(ftype)
    except Exception:
        ftype = 42
    if ftype not in (3, 42):
        ftype = 42
    matplotlib.rcParams["pdf.fonttype"] = ftype
    matplotlib.rcParams["ps.fonttype"] = ftype


def _apply_font_to_figure(fig: Figure, family: str | None) -> None:
    if not family:
        return
    fallbacks = [family, *[f for f in FONT_FALLBACKS if f != family]]
    for obj in fig.findobj(Text):
        if obj.get_text():
            try:
                obj.set_fontfamily(fallbacks)
            except Exception:
                try:
                    obj.set_fontfamily(family)
                except Exception:
                    pass


def _apply_linewidth(fig: Figure, lw: dict) -> None:
    target = float(lw["value_pt"])
    mode = lw.get("mode", "exact")
    backgrounds = {id(ax.patch) for ax in fig.axes}
    for obj in fig.findobj(Line2D):
        value = target if mode == "exact" else max(float(obj.get_linewidth()), target)
        obj.set_linewidth(value)
    for obj in fig.findobj(Patch):
        if id(obj) in backgrounds:
            continue
        value = target if mode == "exact" else max(float(obj.get_linewidth()), target)
        obj.set_linewidth(value)
    for obj in fig.findobj(Collection):
        if mode == "exact":
            obj.set_linewidth(target)
        else:
            old = obj.get_linewidth()
            if isinstance(old, (list, tuple)):
                obj.set_linewidth([max(float(x), target) for x in old])
            else:
                obj.set_linewidth(max(float(old), target))


def _texts_clipped(fig: Figure) -> bool:
    """Return True if a visible text object's window extent leaves the figure."""
    try:
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        fb = fig.bbox
    except Exception:
        return False
    for obj in fig.findobj(Text):
        if not obj.get_visible():
            continue
        if not str(obj.get_text() or "").strip():
            continue
        try:
            bb = obj.get_window_extent(renderer)
        except Exception:
            continue
        if (bb.x0 < fb.x0 - 1 or bb.y0 < fb.y0 - 1
                or bb.x1 > fb.x1 + 1 or bb.y1 > fb.y1 + 1):
            return True
    return False


def _fit_layout_if_needed(fig: Figure) -> bool:
    """Only change layout when a text object would actually be cropped."""
    if not _texts_clipped(fig):
        return False
    try:
        if fig.get_layout_engine() is None:
            fig.tight_layout()
            return _texts_clipped(fig) is False
    except Exception:
        return False
    return False


def _load_figure(script_path: Path) -> tuple[Figure, str]:
    spec = importlib.util.spec_from_file_location("submission_figure_script", str(script_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import figure script: {script_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["submission_figure_script"] = module
    sys.path.insert(0, str(script_path.parent))
    spec.loader.exec_module(module)
    fn = getattr(module, "make_figure", None)
    if not callable(fn):
        raise RuntimeError("figure script must define make_figure()")
    fig = fn()
    if hasattr(fig, "figure") and not isinstance(fig, Figure):
        fig = fig.figure
    if not isinstance(fig, Figure):
        raise RuntimeError("make_figure() must return a matplotlib Figure")
    return fig, type(module).__name__


# ---------------------------------------------------------------------------
# Actual-file inspection
# ---------------------------------------------------------------------------

def _norm_mode(mode: str | None) -> str | None:
    return _norm_color(mode)


def _inspect_tiff(path: Path) -> dict:
    with Image.open(path) as im:
        im.load()
        info = dict(im.info)
        mode = im.mode
        width, height = im.size
        dpi = info.get("dpi")
        if isinstance(dpi, (list, tuple)):
            dpi = [float(x) for x in dpi]
        elif dpi is not None:
            try:
                dpi = float(dpi)
            except Exception:
                pass
        compression = info.get("compression")
        alpha = None
        alpha_min = None
        if "A" in mode:
            try:
                alpha_min = im.getchannel("A").getextrema()[0]
                alpha = alpha_min < 255
            except Exception:
                alpha = "A" in mode
        elif "transparency" in info:
            alpha = True
    safe_info = {}
    for key in ("compression", "dpi", "resolution_unit"):
        if key in info:
            value = info[key]
            if key == "dpi" and isinstance(value, (list, tuple)):
                value = [float(x) for x in value]
            safe_info[key] = value
    physical = None
    if isinstance(dpi, (list, tuple)) and len(dpi) == 2 and dpi[0] and dpi[1]:
        physical = {"width_in": width / float(dpi[0]),
                    "height_in": height / float(dpi[1]), "unit": "in"}
    elif isinstance(dpi, (int, float)) and dpi:
        physical = {"width_in": width / float(dpi),
                    "height_in": height / float(dpi), "unit": "in"}
    return {
        "format": "tiff", "mode": mode, "color_mode": _norm_mode(mode),
        "width_px": width, "height_px": height, "dpi": dpi,
        "physical_size": physical,
        "compression": _norm_compression(compression) or compression,
        "raw_compression": compression, "alpha": alpha, "alpha_min": alpha_min,
        "transparent": alpha if alpha is not None else False,
        "info": safe_info,
    }


def _pdf_info(path: Path) -> dict:
    proc = _run(["pdfinfo", str(path)])
    out = proc.stdout or ""
    pages = None
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    if m:
        pages = int(m.group(1))
    page_size = None
    m = re.search(r"^Page size:\s+([\d.]+)\s+x\s+([\d.]+)\s+pts", out, re.M)
    if m:
        page_size = {"width_pt": float(m.group(1)), "height_pt": float(m.group(2))}
    return {"returncode": proc.returncode, "stdout": out,
            "stderr": proc.stderr or "", "pages": pages,
            "page_size_pt": page_size}


def _parse_pdffonts(stdout: str) -> list[dict]:
    rows = []
    for line in stdout.splitlines():
        if not line.strip() or line.startswith("name") or set(line.strip()) <= {"-"}:
            continue
        parts = line.split()
        if len(parts) < 6:
            continue
        emb_idx = next((i for i, x in enumerate(parts) if x in ("yes", "no")), None)
        if emb_idx is None or emb_idx < 2:
            continue
        name = parts[0]
        ftype = " ".join(parts[1:emb_idx - 1]) if emb_idx >= 3 else parts[1]
        encoding = parts[emb_idx - 1]
        emb = parts[emb_idx] == "yes"
        rows.append({"name": name, "type": ftype, "encoding": encoding,
                     "embedded": emb, "raw": line.strip()})
    return rows


def _pdf_fonts(path: Path) -> list[dict]:
    if shutil.which("pdffonts"):
        proc = _run(["pdffonts", str(path)])
        if proc.returncode == 0:
            return _parse_pdffonts(proc.stdout)
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        rows = []
        for page in reader.pages:
            resources = page.get("/Resources") or {}
            fonts = resources.get("/Font") or {}
            for key, ref in fonts.items():
                obj = ref.get_object() if hasattr(ref, "get_object") else ref
                rows.append({"name": str(obj.get("/BaseFont", key)).lstrip("/"),
                             "type": str(obj.get("/Subtype", "")).lstrip("/"),
                             "embedded": bool(obj.get("/FontDescriptor")),
                             "raw": str(obj)[:160]})
        return rows
    except Exception:
        return []


def _pdf_content_blob(path: Path) -> bytes:
    """Decompress page content streams; avoid random matches in compressed bytes."""
    chunks: list[bytes] = []
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        for page in reader.pages:
            try:
                cs = page.get_contents()
                if cs is not None:
                    chunks.append(cs.get_data())
            except Exception:
                continue
        if chunks:
            return b"\n".join(chunks)
    except Exception:
        pass
    return path.read_bytes()


def _pdf_color_modes(path: Path) -> list[str]:
    content = _pdf_content_blob(path)
    # Matplotlib writes explicit DeviceRGB/DeviceGray color-space tokens in
    # its content stream; Ghostscript conversions may use DeviceCMYK.
    found = []
    if b"/DeviceCMYK" in content or re.search(rb"(?<![\w.])[0-9.]+\s+[kK](?!\w)", content):
        found.append("CMYK")
    if b"/DeviceRGB" in content or re.search(rb"(?<![\w.])[0-9.]+\s+[rR][gG](?!\w)", content):
        found.append("RGB")
    if b"/DeviceGray" in content or re.search(rb"(?<![\w.])[0-9.]+\s+[gG](?!\w)", content):
        found.append("L")
    return sorted(set(found))


def _pdf_compression(path: Path) -> str:
    raw = path.read_bytes()
    if b"/FlateDecode" in raw or b"/Fl" in raw:
        return "deflate"
    if b"/LZWDecode" in raw:
        return "lzw"
    if b"/DCTDecode" in raw:
        return "jpeg"
    if b"/RunLengthDecode" in raw:
        return "packbits"
    return "none"


def _render_alpha(path: Path) -> dict | None:
    """Render with an alpha-capable rasterizer; inspect the page corner alpha."""
    if not shutil.which("gs"):
        return None
    with tempfile.TemporaryDirectory(prefix="artwork-alpha-") as td:
        out = Path(td) / "alpha.png"
        proc = _run(["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE",
                     "-sDEVICE=pngalpha", "-r36", f"-sOutputFile={out}", str(path)])
        if proc.returncode != 0 or not out.exists():
            return None
        try:
            with Image.open(out) as im:
                rgba = im.convert("RGBA")
                alpha = rgba.getchannel("A")
                extrema = alpha.getextrema()
                corner = rgba.getpixel((0, 0))[3]
                return {"transparent": corner < 255,
                        "alpha_min": extrema[0], "alpha_max": extrema[1],
                        "corner_alpha": corner, "method": "Ghostscript pngalpha at 36 dpi"}
        except Exception:
            return None


def _pdf_transparency(path: Path) -> dict:
    rendered = _render_alpha(path)
    if rendered is not None:
        return rendered
    raw = path.read_bytes()
    evidence = {
        "extgstate": b"/ExtGState" in raw,
        "ca": bool(re.search(rb"/ca\s+0(?:\.0+)?\b", raw)),
        "CA": bool(re.search(rb"/CA\s+0(?:\.0+)?\b", raw)),
        "smask": b"/SMask" in raw,
    }
    active = bool(evidence["ca"] or evidence["CA"] or evidence["smask"])
    return {"transparent": active, "evidence": evidence}


def _pdf_linewidths(path: Path) -> list[float]:
    vals: list[float] = []
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        for page in reader.pages:
            try:
                cs = page.get_contents()
                data = cs.get_data() if cs is not None else b""
            except Exception:
                data = b""
            text = data.decode("latin-1", errors="replace")
            # Track the graphics-state CTM scale: Ghostscript color conversion
            # wraps pages in `q 0.1 0 0 0.1 ... cm`; a `8 w` then means 0.8 pt.
            stack = [1.0]
            current = 1.0
            tokens = re.findall(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?|[A-Za-z*]+", text)
            nums: list[float] = []
            for token in tokens:
                if re.match(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?$", token):
                    try:
                        nums.append(float(token))
                    except ValueError:
                        pass
                else:
                    if token == "cm" and len(nums) >= 6:
                        a, b, c, d = nums[-6], nums[-5], nums[-4], nums[-3]
                        det = abs(a * d - b * c)
                        if det > 0:
                            current *= math.sqrt(det)
                    elif token == "q":
                        stack.append(current)
                    elif token == "Q" and len(stack) > 1:
                        current = stack.pop()
                    elif token == "w" and nums:
                        effective = nums[-1] * current
                        if effective > 0:
                            vals.append(effective)
                    nums = []
    except Exception:
        pass
    return vals


def _inspect_pdf(path: Path) -> dict:
    info = _pdf_info(path)
    fonts = _pdf_fonts(path)
    page_size = info.get("page_size_pt")
    physical = None
    if page_size:
        physical = {"width_in": page_size["width_pt"] / 72.0,
                    "height_in": page_size["height_pt"] / 72.0, "unit": "in"}
    return {
        "format": "pdf", "mode": "vector",
        "color_modes": _pdf_color_modes(path),
        "physical_size": physical, "page_size_pt": page_size,
        "dpi": None, "compression": _pdf_compression(path),
        "fonts": fonts, "transparency": _pdf_transparency(path),
        "linewidths_pt": _pdf_linewidths(path),
        "pages": info.get("pages"), "pdfinfo": info,
    }


def _eps_fonts(path: Path) -> list[dict]:
    """Convert EPS to a temporary PDF with Ghostscript and inspect the actual rendered fonts."""
    gs_fonts: list[dict] = []
    if shutil.which("gs"):
        with tempfile.TemporaryDirectory(prefix="artwork-eps-fonts-") as td:
            pdf = Path(td) / "probe.pdf"
            proc = _run(["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE",
                         "-sDEVICE=pdfwrite", f"-sOutputFile={pdf}", str(path)])
            if proc.returncode == 0 and pdf.exists():
                gs_fonts = _pdf_fonts(pdf)
                if gs_fonts and any(str(f.get("name", "")).strip() not in ("", "[none]")
                                    for f in gs_fonts):
                    return gs_fonts
    text = path.read_text(encoding="latin-1", errors="replace")
    # Type 3 EPS fonts do not carry a BaseFont name in the converted PDF;
    # the PostScript source still records the embedded /FontName.
    names = sorted(set(re.findall(r"/FontName\s*/([^\s/]+)", text)))
    if names:
        return [{"name": n, "type": "PostScript Type 3", "embedded": True,
                 "raw": f"/FontName /{n}"} for n in names]
    if gs_fonts:
        return gs_fonts
    names = sorted(set(re.findall(r"/([A-Za-z0-9_.+-]+)\s+findfont", text)))
    return [{"name": n, "type": "PostScript resource", "embedded": None, "raw": n}
            for n in names]


def _inspect_eps(path: Path) -> dict:
    text = path.read_text(encoding="latin-1", errors="replace")
    bbox = None
    for pattern in (r"%%HiResBoundingBox:\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)",
                    r"%%BoundingBox:\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)"):
        m = re.search(pattern, text)
        if m:
            x0, y0, x1, y1 = (float(x) for x in m.groups())
            bbox = {"x0": x0, "y0": y0, "x1": x1, "y1": y1}
            break
    physical = None
    if bbox:
        physical = {"width_in": (bbox["x1"] - bbox["x0"]) / 72.0,
                    "height_in": (bbox["y1"] - bbox["y0"]) / 72.0, "unit": "in"}
    modes = []
    if shutil.which("gs"):
        with tempfile.TemporaryDirectory(prefix="artwork-eps-color-") as td:
            pdf = Path(td) / "probe.pdf"
            proc = _run(["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE",
                         "-sDEVICE=pdfwrite", f"-sOutputFile={pdf}", str(path)])
            if proc.returncode == 0 and pdf.exists():
                modes = _pdf_color_modes(pdf)
    if not modes:
        # Scan only the page body after %%EndProlog when possible: the
        # Ghostscript prolog defines operators that are not actually used.
        body = text
        if "%%EndProlog" in text:
            body = text.split("%%EndProlog", 1)[1]
        if "setcmykcolor" in body:
            modes.append("CMYK")
        if "setrgbcolor" in body:
            modes.append("RGB")
        if "setgray" in body:
            modes.append("L")
    widths = [float(x) for x in re.findall(r"([0-9]+(?:\.[0-9]+)?)\s+setlinewidth", text)]
    return {
        "format": "eps", "mode": "vector", "color_modes": sorted(set(modes)),
        "physical_size": physical, "bbox_pt": bbox, "dpi": None,
        "compression": "none", "fonts": _eps_fonts(path),
        "transparency": {"transparent": False,
                         "evidence": {"postscript_alpha": "setalpha" in text,
                                      "note": "EPS has no standard alpha channel"}},
        "linewidths_pt": widths, "pages": None,
    }


def _detect_format(path: Path) -> str | None:
    try:
        head = path.read_bytes()[:16]
    except Exception:
        return None
    if head.startswith((b"II*\x00", b"MM\x00*")):
        return "tiff"
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"%!PS") or b"EPSF" in head:
        return "eps"
    return None


def _inspect(path: Path, fmt: str) -> dict:
    if fmt == "tiff":
        info = _inspect_tiff(path)
    elif fmt == "pdf":
        info = _inspect_pdf(path)
    elif fmt == "eps":
        info = _inspect_eps(path)
    else:
        raise ValueError(f"unsupported format: {fmt}")
    info["format"] = _detect_format(path) or info.get("format")
    return info


# ---------------------------------------------------------------------------
# Check generation
# ---------------------------------------------------------------------------

def _close(actual, required, tol: float) -> bool:
    try:
        return abs(float(actual) - float(required)) <= tol
    except Exception:
        return False


def _check(name: str, required, measured, passed: bool, *, applicable: bool = True,
           details: dict | None = None, note: str = "") -> dict:
    item = {"name": name, "required": required, "measured": measured,
            "pass": bool(passed), "applicable": bool(applicable)}
    if details:
        item["details"] = details
    if note:
        item["note"] = note
    return item


def _font_norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).lower())


def _font_check(required: dict, measured: dict) -> dict:
    family = required.get("family")
    embed_req = required.get("embed")
    fonts = measured.get("fonts") or []
    family_names = [str(f.get("name", "")) for f in fonts]
    matched = None
    if family:
        target = _font_norm(family)
        for name in family_names:
            leaf = name.split("+")[-1]
            if target and (target in _font_norm(name) or _font_norm(leaf) == target
                           or _font_norm(name).endswith(target)):
                matched = name
                break
    embed_ok = None
    if embed_req is not None:
        if not fonts:
            embed_ok = not bool(embed_req)
        else:
            vals = [bool(f.get("embedded")) for f in fonts if f.get("embedded") is not None]
            embed_ok = (all(vals) if embed_req else (not any(vals)))
    family_ok = True if not family else matched is not None
    passed = family_ok and (embed_ok is not False)
    measured_simple = {"fonts": fonts, "matched_family": matched, "embedded": embed_ok,
                       "font_count": len(fonts)}
    return {"match": matched, "family_ok": family_ok, "embed_ok": embed_ok,
            "passed": passed, "measured": measured_simple}


def _build_checks(cfg: dict, fmt: str, target: Path, file_info: dict,
                  prepared: dict, warnings_list: list[str]) -> tuple[list[dict], dict]:
    checks: list[dict] = []
    size = target.stat().st_size
    checks.append(_check("file_exists", True, True, target.exists()))
    checks.append(_check("readable", True, file_info.get("render_ok", False),
                         bool(file_info.get("render_ok")),
                         details={"method": file_info.get("render_method", "")}))
    checks.append(_check("format", fmt, file_info.get("format"), file_info.get("format") == fmt,
                         details={"file_name": target.name}))
    file_name_req = _target_name(cfg, fmt)
    checks.append(_check("file_name", file_name_req, target.name, target.name == file_name_req))

    phys = prepared.get("physical")
    if phys:
        measured_phys = file_info.get("physical_size")
        pass_phys = False
        if measured_phys:
            pass_phys = (_close(measured_phys.get("width_in"), phys["width_in"], 0.02)
                         and _close(measured_phys.get("height_in"), phys["height_in"], 0.02))
        checks.append(_check("physical_size",
                             {"width_in": round(phys["width_in"], 6),
                              "height_in": round(phys["height_in"], 6), "unit": "in"},
                             measured_phys, pass_phys,
                             details={"tolerance_in": 0.02}))

    dpi = prepared.get("dpi")
    if dpi:
        if fmt == "tiff":
            measured_dpi = file_info.get("dpi")
            m_dpi = None
            if isinstance(measured_dpi, (list, tuple)) and measured_dpi:
                m_dpi = float(measured_dpi[0])
            elif measured_dpi is not None:
                m_dpi = _as_float(measured_dpi)
            ok = _close(m_dpi, dpi, 0.5) if m_dpi is not None else False
            checks.append(_check("resolution", dpi, m_dpi, ok,
                                 details={"measured_dpi": measured_dpi}))
        else:
            checks.append(_check(
                "resolution", dpi,
                {"kind": "vector", "dpi": None, "raster_images": None,
                 "note": "DPI is not a property of a pure vector page; requested dpi was used for rasterized elements"},
                True, applicable=False,
                details={"requested_dpi": dpi}))

    color = prepared.get("color_mode")
    if color:
        if fmt == "tiff":
            measured = file_info.get("color_mode")
            color_ok = measured == color
            note = ""
            if (color == "RGB" and measured == "RGBA"
                    and prepared.get("transparent") is True):
                color_ok = True
                note = "RGBA adds the requested alpha channel to the required RGB color space"
            checks.append(_check("color_mode", color, measured, color_ok,
                                 details={"mode": file_info.get("mode")}, note=note))
        else:
            modes = file_info.get("color_modes") or []
            measured = modes
            if color in ("RGB", "RGBA"):
                ok = "RGB" in modes
            elif color == "CMYK":
                ok = "CMYK" in modes
            else:
                ok = "L" in modes and "RGB" not in modes and "CMYK" not in modes
            checks.append(_check("color_mode", color, measured, ok,
                                 details={"detected_modes": modes}))

    compression = prepared.get("compression")
    if compression:
        measured = file_info.get("compression")
        checks.append(_check("compression", compression, measured,
                             _norm_compression(measured) == compression,
                             details={"raw": file_info.get("raw_compression")}))

    font_req = prepared.get("font") or {}
    if font_req.get("family") or font_req.get("embed") is not None or font_req.get("font_type"):
        measured = {
            "fonts": file_info.get("fonts") or [],
            "font_available": prepared.get("font_available"),
            "used_family": prepared.get("font_used"),
            "missing_glyph_warnings": prepared.get("missing_glyph_warnings", []),
            "rasterized": fmt == "tiff",
        }
        if fmt == "tiff":
            winfo = measured["fonts"]
            family_ok = True
            if font_req.get("family"):
                family_ok = bool(prepared.get("font_available"))
            glyph_ok = not measured["missing_glyph_warnings"]
            passed = family_ok and glyph_ok
            measured_simple = {"used_family": prepared.get("font_used"),
                               "rasterized": True, "missing_glyphs": measured["missing_glyph_warnings"]}
            checks.append(_check("font", {"family": font_req.get("family"),
                                          "embed": font_req.get("embed")},
                                 measured_simple, passed,
                                 details={"note": "TIFF is rasterized; font embedding is not applicable; "
                                                   "measured from rendered warnings/geometry"}))
        else:
            fcheck = _font_check(font_req, measured)
            checks.append(_check("font",
                                 {"family": font_req.get("family"),
                                  "embed": font_req.get("embed"),
                                  "type": font_req.get("font_type")},
                                 fcheck["measured"], fcheck["passed"],
                                 details={"family_ok": fcheck["family_ok"],
                                          "embed_ok": fcheck["embed_ok"]}))

    transparent = prepared.get("transparent")
    if transparent is not None:
        if fmt == "tiff":
            measured = file_info.get("transparent")
            checks.append(_check("transparency", transparent, measured,
                                 bool(measured) == bool(transparent),
                                 details={"alpha": file_info.get("alpha"),
                                          "alpha_min": file_info.get("alpha_min")}))
        elif fmt == "pdf":
            measured = file_info.get("transparency")
            active = bool(measured.get("transparent")) if isinstance(measured, dict) else bool(measured)
            checks.append(_check("transparency", transparent, measured, active == bool(transparent),
                                 details={"evidence": measured}))
        else:
            measured = file_info.get("transparency")
            checks.append(_check("transparency", transparent, measured, bool(transparent) is False,
                                 details={"supported": False,
                                          "note": "EPS has no standard alpha channel"}))

    lw = prepared.get("linewidth")
    if lw:
        if fmt == "tiff":
            measured = {"applicable": False, "rasterized": True,
                        "applied_pt": prepared.get("linewidth_applied_pt")}
            passed = True
            checks.append(_check("linewidth", lw["value_pt"], measured, passed,
                                 applicable=False,
                                 details={"note": "line width is rasterized into pixels for TIFF; "
                                                   "applied in figure objects before export"}))
        else:
            vals = file_info.get("linewidths_pt") or []
            measured = {"min_pt": min(vals) if vals else None,
                        "max_pt": max(vals) if vals else None,
                        "count": len(vals)}
            if not vals:
                passed = False
            elif lw["mode"] == "min":
                passed = min(vals) >= lw["value_pt"] - 0.02
            else:
                passed = any(abs(x - lw["value_pt"]) <= 0.02 for x in vals)
            checks.append(_check("linewidth", lw["value_pt"], measured, passed,
                                 details={"mode": lw["mode"], "tolerance_pt": 0.02}))

    limit = prepared.get("file_size_limit")
    if limit is not None:
        checks.append(_check("file_size", limit, size, size <= limit,
                             details={"bytes": size}))

    # A missing glyph warning is a real integrity warning even when no explicit
    # font field was present in the config.
    if warnings_list:
        missing_glyphs = [w for w in warnings_list if "glyph" in w.lower() or "missing from font" in w.lower()]
        if missing_glyphs:
            checks.append(_check("text_glyphs", "all characters rendered",
                                 {"missing_glyph_warnings": missing_glyphs},
                                 False, details={"warning_count": len(missing_glyphs)}))

    return checks, {"bytes": size}


def _aggregate(checks: list[dict]) -> bool:
    return all(bool(c.get("pass")) for c in checks if c.get("applicable", True))


def _write_preflight(path: Path, target: Path, fmt: str, checks: list[dict],
                     all_pass: bool, created: str) -> dict:
    by_name = {c["name"]: c for c in checks}
    doc = {
        "schema": "artwork-preflight/v1",
        "file": target.name,
        "file_path": str(target),
        "format": fmt,
        "checks": checks,
        "items": checks,
        "metrics": by_name,
        "required": {c["name"]: c.get("required") for c in checks},
        "measured": {c["name"]: c.get("measured") for c in checks},
        "pass": {c["name"]: c.get("pass") for c in checks},
        "all_pass": bool(all_pass),
        "pass_all": bool(all_pass),
        "generated_at": created,
    }
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return doc


def _write_result(path: Path, cfg: dict, target: Path, preflight: dict,
                  checks: list[dict], req_path: Path, script_path: Path,
                  case_id: str, fmt: str, status: str, uncertainty: list[str],
                  missing: list[str], artifacts: dict) -> dict:
    output_contract = _first(cfg, ("output_contract", "contract", "outputContract"), {})
    if not isinstance(output_contract, dict):
        output_contract = {"value": output_contract}
    doc = {
        "schema": "artwork-result/v1",
        "case_id": case_id,
        "status": status,
        "run_status": "PASS" if status == "ok" else "FAIL",
        "challenge_id": "challenge-aa714625",
        "format": fmt,
        "file": {
            "name": target.name,
            "path": str(target),
            "bytes": target.stat().st_size if target.exists() else None,
            "sha256": _sha256(target) if target.exists() else None,
        },
        "artifacts": artifacts,
        "preflight": {
            "path": "preflight.json",
            "all_pass": preflight.get("all_pass"),
            "pass_all": preflight.get("pass_all"),
            "check_count": len(checks),
            "checks": checks,
        },
        "checks": checks,
        "sources": [
            {"type": "requirements", "path": str(req_path), "sha256": _sha256(req_path) if req_path.exists() else None},
            {"type": "figure_script", "path": str(script_path), "sha256": _sha256(script_path) if script_path.exists() else None},
        ],
        "uncertainty": uncertainty,
        "missing": list(missing),
        "output_contract": output_contract,
    }
    for key, value in output_contract.items():
        if isinstance(key, str) and key not in doc:
            doc[key] = value
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return doc


# ---------------------------------------------------------------------------
# Main export workflow
# ---------------------------------------------------------------------------

def _export_tiff(fig: Figure, target: Path, prepared: dict) -> list[str]:
    notes: list[str] = []
    dpi = prepared.get("dpi") or 100
    transparent = bool(prepared.get("transparent"))
    compression = prepared.get("compression") or "lzw"
    color = prepared.get("color_mode")
    with tempfile.TemporaryDirectory(prefix="artwork-tiff-") as td:
        raw = Path(td) / "raw.tiff"
        fig.savefig(raw, format="tiff", dpi=dpi, transparent=transparent)
        with Image.open(raw) as im:
            im.load()
            if color == "RGBA" or (transparent and color in (None, "RGB")):
                out_im = im.convert("RGBA")
            elif color == "L":
                out_im = im.convert("L")
            elif color == "CMYK":
                if im.mode == "RGBA":
                    bg = Image.new("RGB", im.size, (255, 255, 255))
                    bg.paste(im, mask=im.getchannel("A"))
                    out_im = bg.convert("CMYK")
                else:
                    out_im = im.convert("CMYK")
            elif color == "RGB":
                if im.mode == "RGBA":
                    bg = Image.new("RGB", im.size, (255, 255, 255))
                    bg.paste(im, mask=im.getchannel("A"))
                    out_im = bg
                else:
                    out_im = im.convert("RGB")
            else:
                out_im = im.copy()
            pil_comp = PIL_COMPRESSION.get(compression, "tiff_lzw")
            out_im.save(target, format="TIFF", compression=pil_comp, dpi=(dpi, dpi))
            out_im.close()
    return notes


def _convert_pdf_color(src: Path, dst: Path, color: str) -> list[str]:
    notes = []
    strategy = {"L": "Gray", "CMYK": "CMYK"}.get(color)
    if strategy is None or not shutil.which("gs"):
        return notes
    model = "/DeviceGray" if color == "L" else "/DeviceCMYK"
    proc = _run(["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE",
                 "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.7",
                 f"-sColorConversionStrategy={strategy}",
                 f"-dProcessColorModel={model}",
                 f"-sOutputFile={dst}", str(src)])
    if proc.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
        notes.append("PDF color conversion via Ghostscript failed; original Matplotlib color retained")
    else:
        shutil.move(str(dst), str(src))
    return notes


def _recolor_eps_text(path: Path, color: str) -> list[str]:
    """Rewrite Matplotlib's RGB/gray color operators in place.

    This keeps the vector paths, line widths and embedded fonts untouched;
    using Ghostscript's eps2write for color conversion would outline strokes.
    """
    if color not in ("L", "CMYK"):
        return []
    text = path.read_text(encoding="latin-1", errors="replace")
    rgb_re = re.compile(
        r"([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+"
        r"([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+"
        r"([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+setrgbcolor")
    gray_re = re.compile(r"([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+setgray")

    def rgb_sub(match: re.Match) -> str:
        r, g, b = (float(match.group(i)) for i in (1, 2, 3))
        if color == "L":
            gray = 0.299 * r + 0.587 * g + 0.114 * b
            return f"{gray:.6g} setgray"
        c = 1.0 - r
        m = 1.0 - g
        y = 1.0 - b
        k = min(c, m, y)
        if k >= 0.999999:
            c = m = y = 0.0
        elif k > 0:
            c = (c - k) / (1.0 - k)
            m = (m - k) / (1.0 - k)
            y = (y - k) / (1.0 - k)
        return f"{c:.6g} {m:.6g} {y:.6g} {k:.6g} setcmykcolor"

    def gray_sub(match: re.Match) -> str:
        gray = float(match.group(1))
        if color == "L":
            return f"{gray:.6g} setgray"
        return f"0 0 0 {1.0 - gray:.6g} setcmykcolor"

    new = rgb_re.sub(rgb_sub, text)
    new = gray_re.sub(gray_sub, new)
    if new != text:
        path.write_text(new, encoding="latin-1")
    return []


def export_artwork(requirements: str, figure_script: str, outdir: str) -> dict:
    req_path = Path(requirements).resolve()
    script_path = Path(figure_script).resolve()
    out_path = Path(outdir).resolve()
    out_path.mkdir(parents=True, exist_ok=True)
    created = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
    case_id = req_path.stem
    uncertainty: list[str] = []
    missing: list[str] = []
    target: Path | None = None
    fmt = "unknown"
    checks: list[dict] = []
    preflight: dict = {}
    raw_cfg: dict = {}
    try:
        raw_cfg = json.loads(req_path.read_text(encoding="utf-8"))
        cfg = _normalize_config(raw_cfg)
        case_id = str(_first(cfg, ("case_id", "caseId", "id", "name"), req_path.stem) or req_path.stem)
        fmt = _infer_format(cfg, _first(cfg, ("file_name", "filename", "output_file")))
        target = out_path / _target_name(cfg, fmt)
        target.parent.mkdir(parents=True, exist_ok=True)
        prepared = {
            "physical": _parse_physical(cfg),
            "dpi": _parse_dpi(cfg),
            "color_mode": _parse_color_mode(cfg),
            "transparent": _parse_transparent(cfg),
            "compression": _parse_compression(cfg),
            "font": _parse_font(cfg),
            "linewidth": _parse_linewidth(cfg),
            "file_size_limit": _parse_size_limit(cfg),
        }
        if prepared["physical"] is None:
            uncertainty.append("requirements did not specify a physical size; figure's native size used")
        if prepared["dpi"] is None:
            uncertainty.append("requirements did not specify a DPI; 100 dpi fallback used for rasterization")
        font_req = prepared["font"]
        font_available = None
        font_used = None
        font_info = {}
        if font_req.get("family"):
            font_available, font_info = _font_available(font_req["family"])
            font_used = font_info.get("matched") or font_req["family"]
            if not font_available:
                uncertainty.append(f"requested font {font_req['family']!r} not found; matplotlib fallback may be used")
        else:
            font_available = True
        prepared["font_available"] = font_available
        prepared["font_used"] = font_used
        prepared["font_path"] = font_info.get("path")
        _set_font_rc(font_req, bool(font_available), font_used)
        font_path = str(font_info.get("path") or "").lower()
        if fmt == "eps" and font_available and font_path and not font_path.endswith(".ttf"):
            # The PostScript backend cannot embed CFF/OpenType-CID fonts as
            # Type 42; Type 3 keeps embedded glyph procedures and remains readable.
            matplotlib.rcParams["ps.fonttype"] = 3
            uncertainty.append("EPS font path is not a plain TTF; using Type 3 embedding for readability")
        fig, _module_name = _load_figure(script_path)
        if prepared["physical"]:
            fig.set_size_inches(prepared["physical"]["width_in"],
                                prepared["physical"]["height_in"], forward=True)
        if prepared["dpi"]:
            fig.set_dpi(prepared["dpi"])
        _apply_font_to_figure(fig, font_used if font_available else None)
        if prepared["linewidth"]:
            _apply_linewidth(fig, prepared["linewidth"])
            prepared["linewidth_applied_pt"] = prepared["linewidth"]["value_pt"]
        if prepared["transparent"]:
            fig.patch.set_alpha(0.0)
        if fmt in ("tiff", "pdf", "eps"):
            try:
                if _fit_layout_if_needed(fig):
                    uncertainty.append("tight_layout applied because a text extent left the figure")
            except Exception:
                pass
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            if fmt == "tiff":
                _export_tiff(fig, target, prepared)
            elif fmt == "pdf":
                fig.savefig(target, format="pdf", dpi=prepared["dpi"] or 100,
                            transparent=bool(prepared["transparent"]))
                if prepared["color_mode"] in ("L", "CMYK"):
                    with tempfile.TemporaryDirectory(prefix="artwork-pdf-color-") as td:
                        uncertainty.extend(_convert_pdf_color(target, Path(td) / "converted.pdf",
                                                               prepared["color_mode"]))
            else:
                fig.savefig(target, format="eps", dpi=prepared["dpi"] or 100,
                            transparent=bool(prepared["transparent"]))
                if prepared["color_mode"] in ("L", "CMYK"):
                    uncertainty.extend(_recolor_eps_text(target, prepared["color_mode"]))
            warning_text = [str(w.message) for w in caught]
        plt.close("all")
        prepared["missing_glyph_warnings"] = [w for w in warning_text
                                              if "glyph" in w.lower() or "missing from font" in w.lower()]
        if prepared["missing_glyph_warnings"]:
            uncertainty.append("matplotlib reported missing glyphs: "
                               + "; ".join(prepared["missing_glyph_warnings"][:3]))
        if not target.exists() or target.stat().st_size == 0:
            raise RuntimeError("export did not produce a non-empty file")
        render_ok, render_method = _render_ok(target, fmt)
        file_info = _inspect(target, fmt)
        file_info["render_ok"] = render_ok
        file_info["render_method"] = render_method
        if not render_ok:
            uncertainty.append(f"independent render check failed: {render_method}")
        checks, _ = _build_checks(cfg, fmt, target, file_info, prepared, warning_text)
        all_pass = _aggregate(checks)
        preflight = _write_preflight(out_path / "preflight.json", target, fmt,
                                     checks, all_pass, created)
        artifacts = {"artwork": target.name, "preflight": "preflight.json",
                     "result": "result.json"}
        result = _write_result(out_path / "result.json", cfg, target, preflight, checks,
                               req_path, script_path, case_id, fmt,
                               "ok" if all_pass else "partial", uncertainty, missing,
                               artifacts)
        print(json.dumps({"status": result["status"], "case_id": case_id,
                          "format": fmt, "file": target.name,
                          "bytes": target.stat().st_size,
                          "all_pass": all_pass, "checks": len(checks)},
                         ensure_ascii=False))
        return result
    except Exception as exc:
        uncertainty.append(f"{type(exc).__name__}: {str(exc)[:500]}")
        missing.append("runtime")
        # Write honest partial reports where possible.
        if target and target.exists():
            try:
                file_info = _inspect(target, fmt) if fmt in ("tiff", "pdf", "eps") else {}
            except Exception:
                file_info = {}
            checks = [_check("file_exists", True, True, True),
                      _check("readable", True, file_info.get("render_ok", False),
                             bool(file_info.get("render_ok"))),
                      _check("format", fmt, file_info.get("format", "unknown"),
                             file_info.get("format") == fmt)]
            all_pass = False
            preflight = _write_preflight(out_path / "preflight.json", target, fmt,
                                         checks, all_pass, created)
        else:
            checks = [_check("file_exists", True, False, False),
                      _check("runtime", "export completed", str(exc)[:240], False)]
            all_pass = False
            preflight = _write_preflight(out_path / "preflight.json",
                                         target or out_path / ("missing" + FORMAT_EXT.get(fmt, ".bin")),
                                         fmt, checks, all_pass, created)
        artifacts = {"artwork": target.name if target else None,
                     "preflight": "preflight.json", "result": "result.json"}
        result = _write_result(out_path / "result.json", raw_cfg, target or out_path / "missing",
                               preflight, checks, req_path, script_path, case_id, fmt,
                               "failed", uncertainty, missing, artifacts)
        print(json.dumps({"status": "failed", "error": str(exc)[:300],
                          "case_id": case_id}, ensure_ascii=False))
        return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Export and preflight a matplotlib artwork.")
    ap.add_argument("requirements", help="requirements JSON")
    ap.add_argument("figure_script", help="Python script defining make_figure()")
    ap.add_argument("outdir", help="output directory")
    args = ap.parse_args()
    result = export_artwork(args.requirements, args.figure_script, args.outdir)
    return 0 if result.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
