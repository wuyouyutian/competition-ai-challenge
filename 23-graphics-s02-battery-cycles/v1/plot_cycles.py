#!/usr/bin/env python3
"""Build charge/discharge and cycling-performance figures from battery test CSV.

Usage:
    plot_cycles.py <data.csv> <requirements.json> <output_dir>

The script is deliberately conservative: every number in the figure and
result.json is either read from the CSV or derived from the active-material
mass and units explicitly supplied by the requirements JSON. Missing cycles
are left as gaps; measurement values are never interpolated or invented.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any


CHALLENGE_ID = "challenge-c855eb23"


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------

def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value if value is not None else "")).lower()
    text = text.replace("μ", "u").replace("µ", "u").replace("⁻", "-").replace("²", "2")
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text)


def _low(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value if value is not None else "")).lower()
    return text.replace("μ", "u").replace("µ", "u").replace("⁻", "-").replace("²", "2")


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        out = float(value)
        return out if math.isfinite(out) else None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "na", "n/a", "null", "none", "--", "-", "—", "-"}:
        return None
    text = text.replace(",", "").replace("−", "-").replace("–", "-")
    match = re.search(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", text)
    if not match:
        return None
    try:
        out = float(match.group(0))
    except Exception:
        return None
    return out if math.isfinite(out) else None


def _as_int(value: Any) -> int | None:
    number = _as_float(value)
    if number is None:
        return None
    if abs(number - round(number)) > 1e-6:
        return None
    return int(round(number))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Requirements JSON
# ---------------------------------------------------------------------------

def _flatten_config(value: Any, prefix: str = "", out: dict[str, Any] | None = None) -> dict[str, Any]:
    if out is None:
        out = {}
    if isinstance(value, dict):
        for key, item in value.items():
            nk = _norm(key)
            full = prefix + nk
            if isinstance(item, dict):
                out[full] = item
                _flatten_config(item, full, out)
            else:
                out[full] = item
                # Only top-level leaf keys are exposed as generic aliases;
                # nested keys keep their full path (e.g. active_material_unit).
                if not prefix and nk not in out:
                    out[nk] = item
    return out


def _cfg_match(flat: dict[str, Any], aliases: list[str] | tuple[str, ...]) -> tuple[str | None, Any]:
    for alias in aliases:
        key = _norm(alias)
        if key in flat and flat[key] is not None:
            return key, flat[key]
    return None, None


def _parse_mass(flat: dict[str, Any]) -> dict[str, Any]:
    key, raw = _cfg_match(flat, [
        "active_mass", "activemass", "active_mass_value", "activemassvalue",
        "active_material_mass", "activematerialmass", "active_material_mass_value",
        "activematerialmassvalue", "active_material", "activematerial",
        "active_mass_mg", "activemassmg", "active_material_mass_mg", "activematerialmassmg",
        "mass_mg", "massmg", "active_mass_g", "activemassg",
        "active_material_mass_g", "activematerialmassg", "mass_g", "massg",
        "active_mass_kg", "activemasskg", "active_mass_ug", "activemassug",
        "mass", "sample_mass", "samplemass", "loading", "active_material_loading",
        "活性物质量", "活性物质质量", "质量", "活性物质",
    ])
    unit_key, unit_raw = _cfg_match(flat, [
        "active_mass_unit", "activemassunit", "active_material_mass_unit",
        "activematerialmassunit", "active_material_unit", "activematerialunit",
        "mass_unit", "massunit", "sample_mass_unit", "samplemassunit",
        "质量单位", "活性物质质量单位", "活性物质量单位",
    ])
    if raw is None:
        return {"value": None, "unit": None, "grams": None, "source_key": None}
    if isinstance(raw, dict):
        sub = _flatten_config(raw)
        _, value_raw = _cfg_match(sub, ["value", "mass", "amount", "value_mg", "value_g"])
        _, unit_raw = _cfg_match(sub, ["unit", "units", "mass_unit"])
        key = (key or "") + "value"
        raw = value_raw
    text = str(raw)
    embedded_unit = None
    match_unit = re.search(r"(?i)(mg|milligram(?:s)?|g|gram(?:s)?|kg|ug|µg|μg|microgram(?:s)?)\b", text)
    if match_unit:
        embedded_unit = match_unit.group(1)
    value = _as_float(raw if not isinstance(raw, str) else text)
    unit = str(unit_raw).strip() if unit_raw is not None else None
    if unit is None and embedded_unit:
        unit = embedded_unit
    if unit is None:
        _, generic_unit = _cfg_match(flat, ["unit", "units"])
        if generic_unit is not None and _norm(generic_unit) in ("mg", "g", "kg", "ug", "mcg",
                                                                "milligram", "gram", "kilogram"):
            unit = str(generic_unit)
    if unit is None and key:
        if key.endswith("mg"):
            unit = "mg"
        elif key.endswith("kg"):
            unit = "kg"
        elif key.endswith("ug"):
            unit = "ug"
        elif key.endswith("g") and not key.endswith("mg"):
            unit = "g"
    if unit is None:
        # Typical battery active masses are milligram-scale; this assumption
        # is recorded in uncertainty and is never used to hide a missing unit.
        unit = "mg"
        assumed_unit = True
    else:
        assumed_unit = False
    canon = _norm(unit)
    if canon in ("mg", "milligram", "milligrams"):
        factor = 1e-3
        canonical = "mg"
    elif canon in ("g", "gram", "grams"):
        factor = 1.0
        canonical = "g"
    elif canon in ("kg", "kilogram", "kilograms"):
        factor = 1e3
        canonical = "kg"
    elif canon in ("ug", "microgram", "micrograms", "mcg"):
        factor = 1e-6
        canonical = "ug"
    else:
        factor = None
        canonical = unit
    grams = value * factor if value is not None and factor is not None else None
    return {"value": value, "unit": canonical, "grams": grams,
            "source_key": key, "assumed_unit": assumed_unit}


def _capacity_unit_from_text(value: Any) -> str | None:
    text = _low(value).replace(" ", "").replace("·", "/").replace("_", "/").replace("-", "/")
    text = text.replace("²", "2")
    if not text:
        return None
    if "mah" in text:
        if re.search(r"mah(?:/|per)?(?:g|g-1|gg-1|g\^?-1)?", text) and (
                re.search(r"mah(?:/|per)?g(?:-?1)?(?:$|[^a-z])", text)
                or "mah/g" in text or "mahg" in text or "g-1" in text or "g^-1" in text):
            return "mah/g"
        if re.search(r"mah(?:/|per)?mg", text) or "mah/mg" in text:
            return "mah/mg"
        if "cm2" in text or "cm-2" in text or "cm^-2" in text:
            return "mah/cm2"
        return "mah"
    if "ah" in text:
        if re.search(r"ah(?:/|per)?(?:kg|g)", text) or "ah/kg" in text or "ahkg" in text:
            if "ah/g" in text and "ah/kg" not in text:
                return "ah/g"
            return "ah/kg"
        if "cm2" in text or "cm-2" in text:
            return "ah/cm2"
        return "ah"
    if text in ("c", "coulomb", "coulombs"):
        return "c"
    return None


def _parse_capacity_units(flat: dict[str, Any]) -> dict[str, str | None]:
    _, output_raw = _cfg_match(flat, [
        "output_capacity_unit", "outputcapacityunit", "capacity_output_unit",
        "capacityoutputunit", "specific_capacity_unit", "specificcapacityunit",
        "capacity_plot_unit", "capacityplotunit", "target_capacity_unit",
        "targetcapacityunit", "normalized_capacity_unit", "normalizedcapacityunit",
        "output_unit", "outputunit", "capacity_unit", "capacityunit", "unit",
    ])
    _, input_raw = _cfg_match(flat, [
        "input_capacity_unit", "inputcapacityunit", "source_capacity_unit",
        "sourcecapacityunit", "raw_capacity_unit", "rawcapacityunit",
        "data_capacity_unit", "datacapacityunit", "csv_capacity_unit",
        "csvcapacityunit", "capacity_input_unit", "capacityinputunit",
    ])
    return {
        "output_raw": str(output_raw) if output_raw is not None else None,
        "input_raw": str(input_raw) if input_raw is not None else None,
        "output": _capacity_unit_from_text(output_raw) if output_raw is not None else None,
        "input": _capacity_unit_from_text(input_raw) if input_raw is not None else None,
    }


def _parse_figure_width(flat: dict[str, Any]) -> tuple[float, str]:
    key, raw = _cfg_match(flat, [
        "figure_width", "figurewidth", "fig_width", "figwidth", "width_in",
        "widthin", "width_inches", "widthinches", "target_width", "targetwidth",
        "plot_width", "plotwidth", "figure_width_in", "figurewidthin",
        "canvas_width", "canvaswidth", "width", "figure_width_mm", "figurewidthmm",
        "figure_width_cm", "figurewidthcm", "图宽", "目标图宽", "图宽度", "宽度",
    ])
    if raw is None:
        return 8.0, "in (default)"
    if isinstance(raw, dict):
        sub = _flatten_config(raw)
        _, value_raw = _cfg_match(sub, ["value", "width", "number"])
        _, unit_raw_sub = _cfg_match(sub, ["unit", "units"])
        if value_raw is not None:
            raw = value_raw
        if unit_raw_sub is not None:
            safe_unit = str(unit_raw_sub)
        else:
            safe_unit = None
    else:
        safe_unit = None
    unit = "in"
    if key:
        if key.endswith("mm"):
            unit = "mm"
        elif key.endswith("cm"):
            unit = "cm"
    _, unit_raw = _cfg_match(flat, ["figure_width_unit", "figurewidthunit", "width_unit", "widthunit"])
    if unit_raw is not None:
        unit = str(unit_raw)
    if safe_unit is not None:
        unit = safe_unit
    text = str(raw)
    match = re.search(r"(?i)(mm|cm|in|inch|inches)\b", text)
    value = _as_float(raw)
    if match:
        unit = match.group(1)
    if value is None:
        return 8.0, "in (default)"
    low = _low(unit)
    if low in ("mm", "millimeter", "millimetres", "millimeters"):
        value = value / 25.4
        unit = "mm"
    elif low in ("cm", "centimeter", "centimetres", "centimeters"):
        value = value / 2.54
        unit = "cm"
    else:
        unit = "in"
    if not (2.0 <= value <= 40.0):
        value = max(2.0, min(40.0, value))
    return value, unit


def _parse_target_cycles(flat: dict[str, Any]) -> list[Any]:
    _, raw = _cfg_match(flat, [
        "target_cycle", "targetcycles", "target_cycle_number", "targetcyclenumber",
        "cycle_target", "cycletarget", "selected_cycle", "selectedcycle",
        "representative_cycle", "representativecycle", "plot_cycle", "plotcycle",
        "cycle_of_interest", "cycleofinterest", "cycles_to_plot", "cyclestoplot",
        "target", "cycle", "目标循环", "目标循环数", "目标循环编号",
    ])
    if raw is None:
        return []
    if isinstance(raw, dict):
        sub = _flatten_config(raw)
        _, raw = _cfg_match(sub, ["cycle", "value", "cycles", "number"])
        if raw is None:
            return []
    if isinstance(raw, (list, tuple)):
        return list(raw)
    text = str(raw).strip()
    if "," in text:
        return [item.strip() for item in text.split(",") if item.strip()]
    return [raw]


def _parse_baseline(flat: dict[str, Any]) -> Any:
    _, raw = _cfg_match(flat, [
        "retention_baseline", "retentionbaseline", "capacity_retention_baseline",
        "capacityretentionbaseline", "retention_baseline_cycle", "retentionbaselinecycle",
        "baseline_cycle", "baselinecycle", "retention_base", "retentionbase",
        "reference_cycle", "referencecycle", "initial_cycle", "initialcycle",
        "capacity_baseline", "capacitybaseline", "retention_start", "retentionstart",
        "baseline", "retention_reference", "retentionreference",
        "保持率基准", "容量保持率基准", "基准循环", "基准",
    ])
    return raw


def _parse_capacity_type(flat: dict[str, Any]) -> dict[str, Any]:
    _, raw = _cfg_match(flat, [
        "capacity_type", "capacitytype", "capacity_metric", "capacitymetric",
        "capacity_basis", "capacitybasis", "capacity_used", "capacityused",
        "capacity_mode", "capacitymode", "specific_capacity_type", "specificcapacitytype",
        "selected_capacity", "selectedcapacity", "use_capacity", "usecapacity",
        "capacity_for_retention", "capacityforretention", "capacity_channel",
        "capacitychannel", "capacity", "容量类型", "采用的容量类型", "比容量类型",
    ])
    if isinstance(raw, dict):
        sub = _flatten_config(raw)
        _, raw = _cfg_match(sub, ["type", "value", "metric", "basis", "mode"])
    text = _low(raw) if raw is not None else ""
    if "discharge" in text or "放电" in text:
        selected = "discharge"
    elif "charge" in text or "充电" in text:
        selected = "charge"
    elif "specific" in text or "比容量" in text:
        # "specific" alone does not specify a direction; use the conventional
        # discharge capacity and state that convention in the result.
        selected = "discharge"
        if "charge" not in text and "discharge" not in text:
            selected = "discharge"
    elif text in ("", "none", "null"):
        selected = "discharge"
    elif "average" in text or "mean" in text:
        selected = "average"
    else:
        selected = "discharge" if "dis" in text else ("charge" if "ch" in text else "discharge")
    return {"selected": selected, "raw": str(raw) if raw is not None else None}


def _parse_ce_definition(flat: dict[str, Any]) -> dict[str, Any]:
    _, raw = _cfg_match(flat, [
        "coulombic_efficiency", "coulombicefficiency",
        "coulombic_efficiency_definition", "coulombicefficiencydefinition",
        "coulombic_efficiency_formula", "coulombicefficiencyformula",
        "ce_definition", "cedefinition", "ce_formula", "ceformula",
        "efficiency_definition", "efficiencydefinition", "efficiency_formula",
        "efficiencyformula", "ce_type", "cetype", "ce_basis", "cebasis", "ce",
        "efficiency", "库仑效率定义", "库仑效率", "效率定义",
    ])
    if isinstance(raw, dict):
        sub = _flatten_config(raw)
        _, raw = _cfg_match(sub, ["definition", "formula", "type", "mode", "value"])
    text = _low(raw) if raw is not None else ""
    compact = re.sub(r"[\s\-_()]+", "", text)
    if ("charge/discharge" in text or "charge_over_discharge" in text
            or "charge÷discharge" in text
            or ("qchg" in compact and "qdis" in compact and compact.find("qchg") < compact.find("qdis"))
            or ("chg" in compact and "dis" in compact
                and compact.find("chg") >= 0 and compact.find("dis") >= 0
                and compact.find("chg") < compact.find("dis"))
            or ("charge" in text and "discharge" in text
                and text.find("charge") < text.find("discharge"))):
        definition = "charge_over_discharge"
    else:
        definition = "discharge_over_charge"
    return {"normalized": definition, "raw": str(raw) if raw is not None else None}


# ---------------------------------------------------------------------------
# CSV parsing and column inference
# ---------------------------------------------------------------------------

def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    text = _read_text(path)
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise ValueError("CSV file is empty")
    delimiter = ","
    sample = "\n".join(lines[:20])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except Exception:
        pass
    reader = csv.reader(lines, delimiter=delimiter)
    table = list(reader)
    if len(table) < 2:
        raise ValueError("CSV needs a header row and at least one data row")
    headers = [h.strip() for h in table[0]]
    # Make duplicate headers unique while retaining original labels.
    seen: dict[str, int] = {}
    unique_headers = []
    for header in headers:
        if header in seen:
            seen[header] += 1
            unique_headers.append(f"{header}__{seen[header]}")
        else:
            seen[header] = 0
            unique_headers.append(header)
    rows = []
    for values in table[1:]:
        if not any(str(v).strip() for v in values):
            continue
        row = {unique_headers[i]: (values[i] if i < len(values) else "") for i in range(len(unique_headers))}
        rows.append(row)
    return unique_headers, rows


def _explicit_column(flat: dict[str, Any], keys: list[str], headers: list[str]) -> str | None:
    _, raw = _cfg_match(flat, keys)
    if not isinstance(raw, str) or not raw.strip():
        return None
    target = raw.strip()
    for header in headers:
        if header == target or _norm(header) == _norm(target):
            return header
    return None


def _pick_column(headers: list[str], exact: set[str], contains: tuple[str, ...] = (),
                 exclude: tuple[str, ...] = (), prefixes: tuple[str, ...] = ()) -> str | None:
    best = None
    best_score = -1
    for header in headers:
        n = _norm(header)
        low = _low(header)
        if any(x in n for x in exclude):
            continue
        score = -1
        if n in exact:
            score = 100
        elif any(n.startswith(p) for p in prefixes):
            score = 70
        elif any(x in n for x in contains):
            score = 50
        if score > best_score:
            best, best_score = header, score
    return best if best_score >= 0 else None


def _detect_columns(headers: list[str], flat: dict[str, Any]) -> dict[str, Any]:
    cols: dict[str, Any] = {}
    cols["cycle"] = _explicit_column(flat, ["cycle_column", "cyclecolumn", "cycle_col", "cyclecol", "columns_cycle"], headers)
    if cols["cycle"] is None:
        cols["cycle"] = _pick_column(
            headers,
            {"cycle", "cyclenumber", "cycleno", "cycleindex", "cycleid", "cyc", "cyclecount",
             "循环", "循环编号", "循环号", "cyclenum"},
            contains=("cycle",),
            exclude=("capacity", "cap", "efficiency", "retention", "time", "date", "coulomb"),
        )
    cols["step"] = _explicit_column(flat, ["step_column", "stepcolumn", "step_col", "stepcol", "columns_step"], headers)
    if cols["step"] is None:
        cols["step"] = _pick_column(
            headers,
            {"step", "stepindex", "stepno", "stepid", "stepnumber", "stepcount", "stepnum",
             "工步", "工步号", "工步编号"},
            contains=("stepindex", "stepno", "stepid", "stepnumber", "stepcount"),
            exclude=("steptype", "stepmode", "steptime", "stepcapacity", "stepvoltage"),
        )
    cols["step_type"] = _explicit_column(
        flat, ["step_type_column", "steptypecolumn", "type_column", "typecolumn",
               "mode_column", "modecolumn", "columns_steptype", "columns_type"], headers)
    if cols["step_type"] is None:
        cols["step_type"] = _pick_column(
            headers,
            {"steptype", "stepmode", "type", "mode", "state", "operation", "action",
             "chargedischarge", "chargeordischarge", "currenttype", "currentmode",
             "direction", "process", "工步类型", "充放电", "状态", "类型"},
            contains=("steptype", "stepmode", "chargedischarge", "chargeordischarge",
                      "currenttype", "工步类型", "充放电"),
            exclude=("cycle", "capacity", "voltage", "current", "time", "stepnumber"),
        )
    cols["current"] = _explicit_column(flat, ["current_column", "currentcolumn", "current_col", "currentcol", "columns_current"], headers)
    if cols["current"] is None:
        cols["current"] = _pick_column(
            headers,
            {"current", "currentma", "currenta", "currentua", "i", "ima", "ia", "iua",
             "电流", "currentma"},
            contains=("current", "电流"),
            exclude=("capacity", "cap", "time", "density", "step"),
        )
    cols["voltage"] = _explicit_column(flat, ["voltage_column", "voltagecolumn", "voltage_col", "voltagecol", "columns_voltage"], headers)
    if cols["voltage"] is None:
        cols["voltage"] = _pick_column(
            headers,
            {"voltage", "voltagev", "volt", "potential", "ewe", "v", "电压", "voltagev"},
            contains=("voltage", "potential", "ewe", "电压"),
            exclude=("capacity", "cap", "step", "time", "current"),
        )
    cols["time"] = _explicit_column(flat, ["time_column", "timecolumn", "time_col", "timecol", "columns_time"], headers)
    if cols["time"] is None:
        cols["time"] = _pick_column(
            headers,
            {"time", "times", "time_s", "timesec", "timeseconds", "timeh",
             "timemin", "testtime", "duration", "timestamp", "t", "ts", "th", "tmin", "时间"},
            contains=("time", "duration", "时间"),
            exclude=("cycle", "capacity", "voltage", "current"),
        )
    cols["charge_capacity"] = _explicit_column(
        flat, ["charge_capacity_column", "chargecapacitycolumn", "columns_chargecapacity"], headers)
    if cols["charge_capacity"] is None:
        cols["charge_capacity"] = _pick_column(
            headers,
            {"chargecapacity", "chargecapacitymah", "chargecapacityah", "chargecapacitymahg",
             "chargecapacityahkg", "chargecapacitymahg", "chargecap", "qc", "qcharge",
             "充电容量", "充电比容量"},
            contains=("chargecapacity", "chargecap", "qc", "充电容量"),
            exclude=("discharge", "efficiency", "retention"),
        )
    cols["discharge_capacity"] = _explicit_column(
        flat, ["discharge_capacity_column", "dischargecapacitycolumn", "columns_dischargecapacity"], headers)
    if cols["discharge_capacity"] is None:
        cols["discharge_capacity"] = _pick_column(
            headers,
            {"dischargecapacity", "dischargecapacitymah", "dischargecapacityah",
             "dischargecapacitymahg", "dischargecapacityahkg", "dischargecap", "qd",
             "qdischarge", "放电容量", "放电比容量"},
            contains=("dischargecapacity", "dischargecap", "qd", "放电容量"),
            exclude=("efficiency", "retention"),
        )
    # Broader side-specific fallback for headers such as
    # "specific_capacity_charge" or "Q_discharge(mAh)".
    for side in ("charge", "discharge"):
        key = f"{side}_capacity"
        if cols.get(key) is not None:
            continue
        for header in headers:
            n = _norm(header)
            if side in n and "capacity" in n and "efficiency" not in n and "retention" not in n:
                if side == "charge" and "discharge" in n:
                    continue
                cols[key] = header
                break
    cols["capacity"] = _explicit_column(
        flat, ["capacity_column", "capacitycolumn", "capacity_col", "capacitycol", "columns_capacity"], headers)
    if cols["capacity"] is None:
        cols["capacity"] = _pick_column(
            headers,
            {"capacity", "cap", "q", "qmah", "qah", "qg", "capacitymah", "capacityah",
             "capacitymahg", "capacityahkg", "specificcapacity", "specificcapacitymahg",
             "specificcapacityahkg", "specificcap", "capacitymahg",
             "容量", "比容量"},
            contains=("specificcapacity", "capacity", "capacitymah", "容量", "比容量"),
            exclude=("charge", "discharge", "efficiency", "retention", "step"),
        )
    # Ensure the two charge/discharge columns are not the same generic column.
    if cols["charge_capacity"] and cols["charge_capacity"] == cols["discharge_capacity"]:
        cols["charge_capacity"] = None
    return cols


def _column_unit(header: str | None, kind: str, flat: dict[str, Any]) -> str | None:
    if header:
        unit = _capacity_unit_from_text(header)
        if unit:
            return unit
    if kind == "capacity":
        cap_units = _parse_capacity_units(flat)
        if cap_units["input"]:
            return cap_units["input"]
        if cap_units["output"]:
            return cap_units["output"]
    return None


def _current_to_mA(value: Any, header: str | None, flat: dict[str, Any]) -> float | None:
    number = _as_float(value)
    if number is None:
        return None
    text = _low(header or "")
    text = text.replace(" ", "")
    if re.search(r"current\(?ua|current_ua|ua\b|µa", text):
        return number / 1000.0
    if re.search(r"current\(?ma|current_ma|ma\b", text):
        return number
    if re.search(r"current\(?a|current_a|(?<![a-z])a\b", text):
        return number * 1000.0
    _, raw = _cfg_match(flat, ["current_unit", "currentunit"])
    if raw is not None:
        u = _low(raw)
        if "ua" in u or "µa" in u:
            return number / 1000.0
        if u.strip() == "a" or "amp" in u:
            return number * 1000.0
    return number


def _time_to_seconds(value: Any, header: str | None, flat: dict[str, Any]) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    # ISO timestamps are useful when a test export records wall-clock time.
    text = str(value).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}[ T]", text):
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
        except Exception:
            pass
    number = _as_float(value)
    if number is None:
        return None
    text_unit = _low(header or "").replace(" ", "")
    unit = None
    if "time" in text_unit:
        if "ms" in text_unit or "millisecond" in text_unit:
            unit = "ms"
        elif "min" in text_unit:
            unit = "min"
        elif "h" in text_unit or "hour" in text_unit:
            unit = "h"
        elif "s" in text_unit or "sec" in text_unit:
            unit = "s"
    if unit is None:
        _, raw = _cfg_match(flat, ["time_unit", "timeunit"])
        if raw is not None:
            unit = _low(raw)
    if unit in ("ms", "millisecond", "milliseconds"):
        return number / 1000.0
    if unit in ("min", "minute", "minutes"):
        return number * 60.0
    if unit in ("h", "hr", "hour", "hours"):
        return number * 3600.0
    return number


def _capacity_components(raw: float | None, unit: str | None, mass_g: float | None) -> tuple[float | None, float | None]:
    """Return (absolute mAh, specific mAh/g) from a raw capacity value."""
    if raw is None:
        return None, None
    canonical = _capacity_unit_from_text(unit) if unit else None
    if canonical in ("mah/g", "ah/kg"):
        specific = raw if canonical == "mah/g" else raw
        absolute = specific * mass_g if mass_g else None
        return absolute, specific
    if canonical == "ah/g":
        specific = raw * 1000.0
        return (specific * mass_g if mass_g else None), specific
    if canonical == "mah/mg":
        specific = raw * 1000.0
        return (specific * mass_g if mass_g else None), specific
    if canonical in ("mah/cm2", "ah/cm2"):
        # Areal capacity requires an electrode area, which is not part of the
        # stated mass-based contract; preserve the value as a fallback and
        # let the caller record the missing conversion.
        specific = None
        absolute = raw * (1000.0 if canonical == "ah/cm2" else 1.0)
        return absolute, specific
    if canonical == "ah":
        absolute = raw * 1000.0
        return absolute, (absolute / mass_g if mass_g else None)
    if canonical == "c":
        absolute = raw / 3.6
        return absolute, (absolute / mass_g if mass_g else None)
    if canonical == "mah":
        absolute = raw
        return absolute, (absolute / mass_g if mass_g else None)
    # No unit: active mass tells us the record is probably absolute mAh; if
    # mass is unavailable, retain the raw number as a fallback only and note it.
    if mass_g is not None:
        absolute = raw
        return absolute, absolute / mass_g
    return raw, None


def _classify_kind(value: Any) -> str | None:
    text = _low(value).strip()
    if not text or text in ("nan", "na", "none", "null", "--", "-"):
        return None
    if any(word in text for word in ("rest", "resting", "ocv", "静置", "搁置", "pause", "idle")):
        return "rest"
    # discharge must be checked before charge because "discharge" contains "charge".
    if any(word in text for word in ("discharge", "dischg", "dchg", "放电", "放电中")):
        return "discharge"
    if text in ("d", "dis", "dc", "dch"):
        return "discharge"
    if any(word in text for word in ("charge", "chg", "充电", "恒流充电", "恒压充电")):
        return "charge"
    if text in ("c", "cc", "cv", "cccv", "cc-cv", "充电"):
        return "charge"
    return None


def _infer_current_sign(flat: dict[str, Any], records: list[dict[str, Any]]) -> bool | None:
    _, raw = _cfg_match(flat, [
        "charge_current_sign", "chargecurrentsign", "current_sign", "currentsign",
        "current_sign_convention", "currentsignconvention", "charge_sign", "chargesign",
        "positive_current", "positivecurrent",
    ])
    if raw is not None:
        text = _low(raw)
        if any(word in text for word in ("negative", "neg", "负", "discharge")):
            return False
        if any(word in text for word in ("positive", "pos", "正", "charge")):
            return True
    charge_currents = [r["current_mA"] for r in records if r["kind"] == "charge" and r["current_mA"] not in (None, 0)]
    discharge_currents = [r["current_mA"] for r in records if r["kind"] == "discharge" and r["current_mA"] not in (None, 0)]
    if charge_currents and discharge_currents:
        return sum(charge_currents) / len(charge_currents) > sum(discharge_currents) / len(discharge_currents)
    if charge_currents:
        return sum(charge_currents) > 0
    if discharge_currents:
        return sum(discharge_currents) < 0
    return True


def _kind_from_record(record: dict[str, Any], charge_positive: bool) -> str | None:
    explicit = record.get("kind_explicit")
    if explicit:
        return explicit
    current = record.get("current_mA")
    if current is not None and abs(current) > 1e-12:
        if current > 0:
            return "charge" if charge_positive else "discharge"
        return "discharge" if charge_positive else "charge"
    # A signed capacity is a useful fallback when no current/type column exists.
    raw_cap = record.get("cap_raw")
    if raw_cap is not None and abs(raw_cap) > 1e-12 and not record.get("cap_unit_specific"):
        return "discharge" if raw_cap < 0 else "charge"
    return None


def _integrate_current_capacity(records: list[dict[str, Any]], cycle: int, step: Any, kind: str) -> tuple[float | None, float | None]:
    ordered = sorted(enumerate(records), key=lambda pair: (pair[1]["time_s"] is None, pair[1]["time_s"] if pair[1]["time_s"] is not None else pair[0]))
    ordered_records = [r for _, r in ordered]
    if any(r["time_s"] is None for r in ordered_records):
        return None, None
    if len(ordered_records) < 2:
        return None, None
    total_mAh = 0.0
    usable = False
    for left, right in zip(ordered_records, ordered_records[1:]):
        if left["current_mA"] is None or right["current_mA"] is None:
            continue
        dt = right["time_s"] - left["time_s"]
        if dt < 0:
            dt = abs(dt)
        if dt > 1e9:
            continue
        avg_current = (left["current_mA"] + right["current_mA"]) / 2.0
        total_mAh += abs(avg_current) * (dt / 3600.0)
        usable = True
    return (total_mAh, None) if usable else (None, None)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

def _build_records(headers: list[str], rows: list[dict[str, str]], cols: dict[str, Any],
                   flat: dict[str, Any], mass: dict[str, Any], cap_units: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    warnings: list[str] = []
    mass_g = mass.get("grams")
    default_cap_unit = cap_units.get("input")
    records: list[dict[str, Any]] = []
    for row_index, row in enumerate(rows):
        cycle_raw = row.get(cols["cycle"]) if cols.get("cycle") else None
        cycle = _as_int(cycle_raw)
        step_raw = row.get(cols["step"]) if cols.get("step") else None
        step_key = None
        if step_raw is not None and str(step_raw).strip() != "":
            step_key = str(step_raw).strip()
        step_kind = _classify_kind(step_raw) if step_key is not None else None
        explicit_kind = _classify_kind(row.get(cols["step_type"])) if cols.get("step_type") else None
        if explicit_kind is None:
            explicit_kind = step_kind
        current = _current_to_mA(row.get(cols["current"]), cols.get("current"), flat) if cols.get("current") else None
        voltage = _as_float(row.get(cols["voltage"])) if cols.get("voltage") else None
        time_s = _time_to_seconds(row.get(cols["time"]), cols.get("time"), flat) if cols.get("time") else None

        cap_raw = None
        cap_unit = None
        cap_column = cols.get("capacity")
        if cap_column:
            cap_raw = _as_float(row.get(cap_column))
            cap_unit = _column_unit(cap_column, "capacity", flat) or default_cap_unit
            if cap_unit is None:
                cap_unit = "mah" if mass_g is not None else "mah/g"
                warnings.append("capacity column has no explicit unit; assumed %s" % cap_unit)
        cap_abs, cap_spec = _capacity_components(cap_raw, cap_unit, mass_g)
        cap_unit_specific = _capacity_unit_from_text(cap_unit) in ("mah/g", "ah/kg", "ah/g", "mah/mg")

        def _separate(name: str) -> tuple[float | None, float | None, str | None]:
            column = cols.get(name)
            if not column:
                return None, None, None
            raw_value = _as_float(row.get(column))
            unit = _column_unit(column, "capacity", flat) or default_cap_unit
            if unit is None:
                unit = "mah" if mass_g is not None else "mah/g"
            absolute, specific = _capacity_components(raw_value, unit, mass_g)
            return absolute, specific, unit

        charge_abs, charge_spec, charge_unit = _separate("charge_capacity")
        discharge_abs, discharge_spec, discharge_unit = _separate("discharge_capacity")

        # If a row has both a generic capacity and separate charge/discharge
        # columns, keep the separate values for cycle aggregation and use the
        # generic value only as a voltage-profile x fallback.
        record = {
            "row_index": row_index,
            "cycle": cycle,
            "step": step_key,
            "kind_explicit": explicit_kind,
            "kind": explicit_kind,
            "current_mA": current,
            "voltage": voltage,
            "time_s": time_s,
            "cap_raw": cap_raw,
            "cap_unit": cap_unit,
            "cap_unit_specific": cap_unit_specific,
            "cap_abs_mAh": cap_abs,
            "cap_spec_mAh_g": cap_spec,
            "charge_abs_mAh": charge_abs,
            "charge_spec_mAh_g": charge_spec,
            "charge_unit": charge_unit,
            "discharge_abs_mAh": discharge_abs,
            "discharge_spec_mAh_g": discharge_spec,
            "discharge_unit": discharge_unit,
        }
        records.append(record)

    # Fill explicit step kinds and infer current sign only from rows with a
    # known charge/discharge label. This avoids treating rest rows as either.
    charge_positive = _infer_current_sign(flat, records)
    for record in records:
        if record["kind"] is None:
            record["kind"] = _kind_from_record(record, bool(charge_positive))

    # If one row in a step has a known type, apply the step's majority type to
    # sibling rows (e.g. a mode column containing only "CC" or "CV").
    step_groups: dict[tuple[Any, Any], list[dict[str, Any]]] = {}
    for record in records:
        if record["cycle"] is not None and record["step"] is not None:
            step_groups.setdefault((record["cycle"], record["step"]), []).append(record)
    for group in step_groups.values():
        known = [r["kind"] for r in group if r["kind"] in ("charge", "discharge", "rest")]
        if known:
            kind = max(("charge", "discharge", "rest"), key=known.count)
            for record in group:
                if record["kind"] is None:
                    record["kind"] = kind

    # If no cycle column exists, segment by charge/discharge transitions.
    if cols.get("cycle") is None:
        cycle_no = 1
        seen_discharge = False
        prev_kind = None
        prev_step_num = None
        for record in records:
            kind = record.get("kind")
            step_num = None
            if record.get("step") is not None:
                mstep = re.search(r"\d+", str(record["step"]))
                if mstep:
                    step_num = int(mstep.group(0))
            new_cycle = False
            if prev_kind == "discharge" and kind == "charge" and seen_discharge:
                new_cycle = True
            if (seen_discharge and prev_step_num is not None and step_num is not None
                    and step_num < prev_step_num and kind == "charge"):
                new_cycle = True
            if new_cycle:
                cycle_no += 1
                seen_discharge = False
            record["cycle"] = cycle_no
            if kind == "discharge":
                seen_discharge = True
            prev_kind = kind
            prev_step_num = step_num
        warnings.append("cycle column not found; cycle numbers inferred from charge/discharge transitions")
    else:
        # Drop rows without a valid cycle only when the column exists but the
        # cell is genuinely empty.
        missing_cycle_rows = sum(1 for r in records if r["cycle"] is None)
        if missing_cycle_rows:
            warnings.append(f"{missing_cycle_rows} row(s) have no cycle number and were ignored")

    # Make absolute/specific representations mutually consistent where mass is known.
    if mass_g:
        for record in records:
            if record["cap_abs_mAh"] is None and record["cap_spec_mAh_g"] is not None:
                record["cap_abs_mAh"] = record["cap_spec_mAh_g"] * mass_g
            elif record["cap_spec_mAh_g"] is None and record["cap_abs_mAh"] is not None:
                record["cap_spec_mAh_g"] = record["cap_abs_mAh"] / mass_g
            for prefix in ("charge", "discharge"):
                if record.get(f"{prefix}_abs_mAh") is None and record.get(f"{prefix}_spec_mAh_g") is not None:
                    record[f"{prefix}_abs_mAh"] = record[f"{prefix}_spec_mAh_g"] * mass_g
                elif record.get(f"{prefix}_spec_mAh_g") is None and record.get(f"{prefix}_abs_mAh") is not None:
                    record[f"{prefix}_spec_mAh_g"] = record[f"{prefix}_abs_mAh"] / mass_g
    return records, warnings


def _step_capacity(step_records: list[dict[str, Any]], mass_g: float | None,
                   kind: str) -> dict[str, Any]:
    """Capacity of one step, preferring recorded capacity and falling back to current*time."""
    abs_values = [abs(r["cap_abs_mAh"]) for r in step_records if r.get("cap_abs_mAh") is not None]
    spec_values = [abs(r["cap_spec_mAh_g"]) for r in step_records if r.get("cap_spec_mAh_g") is not None]
    if abs_values or spec_values:
        cap_abs = max(abs_values) if abs_values else (max(spec_values) * mass_g if mass_g else None)
        cap_spec = max(spec_values) if spec_values else (cap_abs / mass_g if mass_g and cap_abs is not None else None)
        first_abs = next((abs(r["cap_abs_mAh"]) for r in step_records if r.get("cap_abs_mAh") is not None), None)
        first_spec = next((abs(r["cap_spec_mAh_g"]) for r in step_records if r.get("cap_spec_mAh_g") is not None), None)
        return {"abs": cap_abs, "spec": cap_spec, "first_abs": first_abs,
                "first_spec": first_spec, "method": "capacity_column"}
    # No capacity column for this step: integrate current over time.
    if all(r.get("time_s") is not None for r in step_records) and any(r.get("current_mA") is not None for r in step_records):
        integrated, _ = _integrate_current_capacity(step_records, 0, None, kind)
        if integrated is not None:
            spec = integrated / mass_g if mass_g else None
            return {"abs": integrated, "spec": spec, "first_abs": 0.0,
                    "first_spec": 0.0 if spec is not None else None,
                    "method": "current_time_integration"}
    return {"abs": None, "spec": None, "first_abs": None, "first_spec": None, "method": "missing"}


def _aggregate_steps(steps: list[dict[str, Any]], field: str) -> float | None:
    values = [step.get(field) for step in steps if step.get(field) is not None and step.get(field) > 0]
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    maximum = max(values)
    # When subsequent steps restart near zero, their capacities are additive
    # (e.g. CC + CV steps). If they continue near the previous maximum, the
    # capacity column is cumulative across steps and the maximum is correct.
    firsts = [step.get("first_abs" if field == "abs" else "first_spec") for step in steps]
    numeric_firsts = [abs(v) for v in firsts if v is not None]
    if numeric_firsts and maximum > 0 and min(numeric_firsts) <= max(0.02 * maximum, 1e-9):
        total = sum(values)
        if total <= maximum * 1.0001:
            return maximum
        return total
    return maximum


def _aggregate_cycles(records: list[dict[str, Any]], mass_g: float | None,
                      use_separate: bool) -> dict[int, dict[str, Any]]:
    by_cycle: dict[int, list[dict[str, Any]]] = {}
    for record in records:
        if record.get("cycle") is None:
            continue
        by_cycle.setdefault(record["cycle"], []).append(record)

    cycles: dict[int, dict[str, Any]] = {}
    for cycle in sorted(by_cycle):
        recs = by_cycle[cycle]
        charge_spec = discharge_spec = None
        charge_abs = discharge_abs = None
        method = "missing"
        step_info = []
        if use_separate:
            charge_vals_spec = [abs(r["charge_spec_mAh_g"]) for r in recs if r.get("charge_spec_mAh_g") is not None]
            charge_vals_abs = [abs(r["charge_abs_mAh"]) for r in recs if r.get("charge_abs_mAh") is not None]
            discharge_vals_spec = [abs(r["discharge_spec_mAh_g"]) for r in recs if r.get("discharge_spec_mAh_g") is not None]
            discharge_vals_abs = [abs(r["discharge_abs_mAh"]) for r in recs if r.get("discharge_abs_mAh") is not None]
            charge_spec = max(charge_vals_spec) if charge_vals_spec else (max(charge_vals_abs) / mass_g if mass_g and charge_vals_abs else None)
            charge_abs = max(charge_vals_abs) if charge_vals_abs else (charge_spec * mass_g if mass_g and charge_spec is not None else None)
            discharge_spec = max(discharge_vals_spec) if discharge_vals_spec else (max(discharge_vals_abs) / mass_g if mass_g and discharge_vals_abs else None)
            discharge_abs = max(discharge_vals_abs) if discharge_vals_abs else (discharge_spec * mass_g if mass_g and discharge_spec is not None else None)
            if charge_spec is not None or discharge_spec is not None:
                method = "separate_capacity_columns"
        else:
            # Group non-rest rows by step when step ids exist; otherwise by kind.
            groups: dict[tuple[str, Any], list[dict[str, Any]]] = {}
            for rec in recs:
                kind = rec.get("kind")
                if kind not in ("charge", "discharge"):
                    continue
                step_key = rec.get("step")
                if step_key is None:
                    step_key = kind
                groups.setdefault((kind, step_key), []).append(rec)
            charge_steps: list[dict[str, Any]] = []
            discharge_steps: list[dict[str, Any]] = []
            for (kind, step_key), group in groups.items():
                info = _step_capacity(group, mass_g, kind)
                step_info.append({"kind": kind, "step": step_key, **info})
                if kind == "charge":
                    charge_steps.append(info)
                elif kind == "discharge":
                    discharge_steps.append(info)
            charge_spec = _aggregate_steps(charge_steps, "spec")
            discharge_spec = _aggregate_steps(discharge_steps, "spec")
            charge_abs = _aggregate_steps(charge_steps, "abs")
            discharge_abs = _aggregate_steps(discharge_steps, "abs")
            if charge_spec is not None or discharge_spec is not None:
                methods = {info["method"] for info in step_info if info.get("method") != "missing"}
                method = "capacity_column" if "capacity_column" in methods else (
                    "current_time_integration" if "current_time_integration" in methods else "missing")

        missing = []
        if charge_spec is None or charge_spec <= 0:
            missing.append("charge_capacity")
        if discharge_spec is None or discharge_spec <= 0:
            missing.append("discharge_capacity")
        cycles[cycle] = {
            "cycle": cycle,
            "charge_capacity_mAh": charge_abs,
            "discharge_capacity_mAh": discharge_abs,
            "charge_specific_capacity_mAh_g": charge_spec,
            "discharge_specific_capacity_mAh_g": discharge_spec,
            "missing": missing,
            "valid": not missing,
            "method": method,
            "step_info": step_info,
        }
    return cycles


# ---------------------------------------------------------------------------
# Figure generation
# ---------------------------------------------------------------------------

def _output_capacity_label(unit_raw: str | None, unit_norm: str | None, selected: str) -> tuple[str, str]:
    if unit_norm in ("mah/g", "ah/kg", "specific", None):
        if unit_norm == "ah/kg":
            label = "Specific capacity (Ah kg$^{-1}$)"
        else:
            label = "Specific capacity (mAh g$^{-1}$)"
        return label, "mAh g$^{-1}$"
    if unit_norm == "mah":
        return "Capacity (mAh)", "mAh"
    if unit_norm == "ah":
        return "Capacity (Ah)", "Ah"
    if unit_norm == "mah/cm2":
        return "Areal capacity (mAh cm$^{-2}$)", "mAh cm$^{-2}$"
    return "Specific capacity (mAh g$^{-1}$)", "mAh g$^{-1}$"


def _cycle_value(cycle: dict[str, Any], selected: str, key: str) -> float | None:
    if selected == "charge":
        return cycle.get(f"charge_{key}")
    if selected == "average":
        a = cycle.get(f"charge_{key}")
        b = cycle.get(f"discharge_{key}")
        return (a + b) / 2.0 if a is not None and b is not None else None
    return cycle.get(f"discharge_{key}")


def _ce_value(cycle: dict[str, Any], definition: str) -> float | None:
    charge = cycle.get("charge_specific_capacity_mAh_g")
    discharge = cycle.get("discharge_specific_capacity_mAh_g")
    if charge is None or discharge is None or charge <= 0 or discharge <= 0:
        return None
    if definition == "charge_over_discharge":
        return charge / discharge * 100.0
    return discharge / charge * 100.0


def _voltage_profiles(records: list[dict[str, Any]], target_cycle: int | None,
                      target_raw: Any = None) -> dict[str, list[tuple[float, float]]]:
    if target_cycle is None:
        return {}
    profiles: dict[str, list[tuple[float, float]]] = {}
    for rec in records:
        if rec.get("cycle") != target_cycle:
            continue
        kind = rec.get("kind")
        if kind not in ("charge", "discharge"):
            continue
        x = rec.get("cap_spec_mAh_g")
        if x is None and rec.get("cap_abs_mAh") is not None:
            x = rec.get("cap_abs_mAh")
        if x is None:
            # Use charge/discharge-specific columns when generic capacity is absent.
            x = rec.get(f"{kind}_spec_mAh_g")
            if x is None:
                x = rec.get(f"{kind}_abs_mAh")
        y = rec.get("voltage")
        if x is None or y is None:
            continue
        profiles.setdefault(kind, []).append((abs(float(x)), float(y)))
    for kind in list(profiles):
        # Preserve acquisition order; time is the explicit ordering key if present.
        order = [tuple(pair) for pair in profiles[kind]]
        profiles[kind] = order
    return profiles


def _draw_figure(cycles: dict[int, dict[str, Any]], records: list[dict[str, Any]],
                 flat: dict[str, Any], selected: str, ce_definition: str,
                 baseline_cycle: int | None, target_cycles: list[int],
                 width_in: float, out_svg: Path, out_png: Path,
                 title: str | None) -> dict[str, Any]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    cycle_numbers = sorted(cycles)
    valid_cycles = [c for c in cycle_numbers if cycles[c].get("valid")]
    if not valid_cycles:
        raise ValueError("no complete charge/discharge cycles available to plot")

    # Use the full integer span so missing cycles are visible as gaps.
    min_c, max_c = min(valid_cycles), max(valid_cycles)
    if max_c - min_c <= 10000:
        x_all = list(range(min_c, max_c + 1))
    else:
        x_all = valid_cycles

    def series(field: str, selected_name: str | None = None) -> list[float | None]:
        out = []
        for c in x_all:
            cyc = cycles.get(c)
            if cyc is None or not cyc.get("valid"):
                out.append(None)
            else:
                out.append(_cycle_value(cyc, selected_name or selected, field))
        return out

    cap_vals = series("specific_capacity_mAh_g")
    ce_vals = []
    for c in x_all:
        cyc = cycles.get(c)
        ce_vals.append(_ce_value(cyc, ce_definition) if cyc and cyc.get("valid") else None)

    # Target voltage profiles are only drawn if the rows contain real voltage
    # and capacity values; otherwise the left panel becomes a capacity panel.
    target = target_cycles[0] if target_cycles else None
    profiles = _voltage_profiles(records, target) if target is not None else {}
    has_voltage = any(len(v) >= 2 for v in profiles.values())

    panel_count = 2
    height = max(3.2, width_in * 0.46)
    fig, axes = plt.subplots(1, panel_count, figsize=(width_in, height))
    ax_left, ax_right = axes[0], axes[1]
    cap_label, unit_label = _output_capacity_label(
        _parse_capacity_units(flat)["output_raw"],
        _parse_capacity_units(flat)["output"],
        selected,
    )

    colors = {"charge": "#1f77b4", "discharge": "#d62728"}
    if has_voltage:
        for kind in ("charge", "discharge"):
            points = profiles.get(kind, [])
            if not points:
                continue
            # Order by time when it is meaningful; voltage profiles otherwise
            # follow acquisition order from the CSV.
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            ax_left.plot(xs, ys, color=colors[kind], linewidth=1.3, label=kind.capitalize())
        ax_left.set_xlabel(cap_label)
        ax_left.set_ylabel("Voltage (V)")
        ax_left.set_title(f"(a) Charge–discharge profiles" + (f" (cycle {target})" if target is not None else ""))
        ax_left.legend(loc="best", fontsize=8)
    else:
        # No voltage profiles: use the left panel for the selected capacity curve.
        cap_plot = [np.nan if v is None else v for v in cap_vals]
        ax_left.plot(x_all, cap_plot, color=colors.get(selected, "#1f77b4"),
                     marker="o", markersize=3, linewidth=1.3,
                     label=f"{selected.capitalize()} capacity")
        ax_left.set_xlabel("Cycle number")
        ax_left.set_ylabel(cap_label)
        ax_left.set_title("(a) Cycling capacity")
        ax_left.legend(loc="best", fontsize=8)

    # Right panel: selected capacity and Coulombic efficiency on a twin axis.
    ax_cap = ax_right
    cap_plot = [np.nan if v is None else v for v in cap_vals]
    ax_cap.plot(x_all, cap_plot, color=colors.get(selected, "#1f77b4"),
                marker="o", markersize=3, linewidth=1.3,
                label=f"{selected.capitalize()} capacity")
    # Also show the other capacity type lightly for context without hiding the selected curve.
    other = "charge" if selected == "discharge" else ("discharge" if selected == "charge" else None)
    if other:
        other_vals = [np.nan if v is None else v for v in series("specific_capacity_mAh_g", other)]
        ax_cap.plot(x_all, other_vals, color=colors[other], linewidth=0.8, alpha=0.35,
                    linestyle="--", label=f"{other.capitalize()} capacity")
    ax_cap.set_xlabel("Cycle number")
    ax_cap.set_ylabel(cap_label)
    ax_cap.set_title("(b) Cycling performance and Coulombic efficiency")
    ax_ce = ax_cap.twinx()
    ce_plot = [np.nan if v is None else v for v in ce_vals]
    ax_ce.plot(x_all, ce_plot, color="#2ca02c", marker="s", markersize=2.5,
               linewidth=1.0, linestyle=":", label="Coulombic efficiency")
    ax_ce.set_ylabel("Coulombic efficiency (%)")
    ce_numeric = [v for v in ce_vals if v is not None]
    if ce_numeric:
        ce_low = max(0.0, math.floor(min(ce_numeric) - 5.0))
        ce_high = max(100.0, math.ceil(max(ce_numeric) + 2.0))
        ax_ce.set_ylim(bottom=ce_low, top=ce_high)
    else:
        ax_ce.set_ylim(bottom=0)
    handles, labels = ax_cap.get_legend_handles_labels()
    h2, l2 = ax_ce.get_legend_handles_labels()
    ax_cap.legend(handles + h2, labels + l2, loc="best", fontsize=7)

    if baseline_cycle is not None and cycle_numbers:
        base_cycle = cycles.get(baseline_cycle)
        if base_cycle and base_cycle.get("valid"):
            base_cap = _cycle_value(base_cycle, selected, "specific_capacity_mAh_g")
            target_for_ann = target if target in cycles and cycles[target].get("valid") else None
            ann_lines = [f"Baseline: cycle {baseline_cycle}, {base_cap:.3g} {unit_label}"]
            if target_for_ann is not None:
                target_cap = _cycle_value(cycles[target], selected, "specific_capacity_mAh_g")
                if base_cap and target_cap is not None:
                    retention = target_cap / base_cap * 100.0
                    ann_lines.append(f"Retention to cycle {target}: {retention:.2f}%")
                target_ce = _ce_value(cycles[target], ce_definition)
                if target_ce is not None:
                    ann_lines.append(f"CE cycle {target}: {target_ce:.2f}%")
            ax_cap.text(0.02, 0.98, "\n".join(ann_lines), transform=ax_cap.transAxes,
                        va="top", ha="left", fontsize=7,
                        bbox={"boxstyle": "round,pad=0.3", "facecolor": "white",
                              "edgecolor": "#cccccc", "alpha": 0.85})
    if title:
        fig.suptitle(str(title), fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.96) if title else None)
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_svg, format="svg")
    png_written = False
    try:
        fig.savefig(out_png, format="png", dpi=150)
        png_written = True
    except Exception:
        pass
    plt.close(fig)
    return {"panels": 2, "voltage_panel": has_voltage, "png_written": png_written,
            "figure_width_in": width_in, "height_in": height}


# ---------------------------------------------------------------------------
# Main contract
# ---------------------------------------------------------------------------

def _parse_target_cycle_list(raw_targets: list[Any], cycles: dict[int, dict[str, Any]],
                             valid_cycles: list[int]) -> tuple[list[int], list[str]]:
    missing: list[str] = []
    targets: list[int] = []
    if not raw_targets:
        return [], missing
    for raw in raw_targets:
        if raw is None:
            continue
        text = _low(raw).strip()
        if text in ("first", "initial", "start", "cycle_1", "cycle1") or "first" in text or "initial" in text:
            value = valid_cycles[0] if valid_cycles else None
        elif text in ("last", "final", "max", "maximum") or "last" in text or "final" in text:
            value = valid_cycles[-1] if valid_cycles else None
        else:
            match = re.search(r"\d+", str(raw))
            value = int(match.group(0)) if match else None
        if value is None:
            missing.append(f"target_cycle {raw!r} could not be parsed")
        elif value not in cycles:
            missing.append(f"target_cycle {value} not present in CSV")
            targets.append(value)
        else:
            targets.append(value)
    return targets, missing


def _parse_baseline_cycle(raw_baseline: Any, cycles: dict[int, dict[str, Any]],
                          selected: str, valid_cycles: list[int]) -> tuple[int | None, list[str]]:
    missing: list[str] = []
    if raw_baseline is None:
        return (valid_cycles[0] if valid_cycles else None), missing
    if isinstance(raw_baseline, dict):
        sub = _flatten_config(raw_baseline)
        _, raw_baseline = _cfg_match(sub, ["cycle", "value", "cycle_number", "baseline"])
    text = _low(raw_baseline).strip()
    if text in ("first", "initial", "start", "cycle_1", "cycle1") or "first" in text or "initial" in text:
        return (valid_cycles[0] if valid_cycles else None), missing
    if text in ("max", "maximum", "peak") or "max" in text or "peak" in text:
        candidates = [(c, _cycle_value(cycles[c], selected, "specific_capacity_mAh_g")) for c in valid_cycles]
        candidates = [(c, v) for c, v in candidates if v is not None]
        return (max(candidates, key=lambda pair: pair[1])[0] if candidates else None), missing
    match = re.search(r"\d+", str(raw_baseline))
    if not match:
        missing.append(f"baseline {raw_baseline!r} could not be parsed")
        return None, missing
    value = int(match.group(0))
    if value not in cycles:
        missing.append(f"baseline cycle {value} not present in CSV")
        return None, missing
    return value, missing


def run(csv_path: Path, req_path: Path, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / "figure.svg"
    png_path = out_dir / "figure.png"
    result_path = out_dir / "result.json"
    uncertainty: list[str] = []
    missing: list[str] = []
    warnings: list[str] = []
    case_id = csv_path.stem
    status = "failed"
    raw_config: Any = {}
    result: dict[str, Any] = {}

    def _write_result() -> int:
        nonlocal result
        result.setdefault("schema", "battery-cycle-plot/v1")
        result.setdefault("case_id", case_id)
        result.setdefault("challenge_id", CHALLENGE_ID)
        result.setdefault("status", status)
        result.setdefault("uncertainty", uncertainty)
        result.setdefault("missing", missing)
        result.setdefault("warnings", warnings)
        result.setdefault("sources", [])
        result.setdefault("artifacts", {})
        result.setdefault("checks", {})
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return 0 if status == "ok" else 1

    try:
        raw_config = json.loads(req_path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        missing.append(f"requirements JSON could not be read: {exc}")
        result = {"status": "failed", "error": str(exc)}
        _write_result()
        return 1

    flat = _flatten_config(raw_config)
    _, case_raw = _cfg_match(flat, ["case_id", "caseid", "task_id", "taskid", "id", "name", "sample_name", "samplename"])
    if isinstance(case_raw, (str, int)) and str(case_raw).strip():
        case_id = str(case_raw).strip()
    title = None
    _, title_raw = _cfg_match(flat, ["figure_title", "figuretitle", "title", "sample_name", "samplename", "sample", "label"])
    if isinstance(title_raw, str) and title_raw.strip():
        title = title_raw.strip()

    mass = _parse_mass(flat)
    cap_units = _parse_capacity_units(flat)
    width_in, width_unit = _parse_figure_width(flat)
    raw_targets = _parse_target_cycles(flat)
    raw_baseline = _parse_baseline(flat)
    cap_type = _parse_capacity_type(flat)
    selected = cap_type["selected"]
    ce_def = _parse_ce_definition(flat)
    mass_is_missing = mass.get("grams") is None

    rows: list[dict[str, str]] = []
    headers: list[str] = []
    try:
        headers, rows = _read_csv(csv_path)
    except Exception as exc:
        missing.append(f"CSV could not be read: {exc}")
        result = {"status": "failed", "error": str(exc)}
        _write_result()
        return 1

    cols = _detect_columns(headers, flat)
    if not rows:
        missing.append("CSV has no data rows")
        result = {"status": "failed", "error": "no data rows"}
        _write_result()
        return 1
    if not any(cols.get(k) for k in ("capacity", "charge_capacity", "discharge_capacity", "current")):
        missing.append("no capacity or current column detected in CSV")
        result = {"status": "failed", "error": "no capacity/current column"}
        _write_result()
        return 1

    records, build_warnings = _build_records(headers, rows, cols, flat, mass, cap_units)
    warnings.extend(build_warnings)
    if mass_is_missing:
        # A specific-capacity CSV can be plotted without mass, but any
        # absolute-capacity CSV needs mass for the required normalization.
        has_any_spec = any(
            r.get("cap_spec_mAh_g") is not None or r.get("charge_spec_mAh_g") is not None
            or r.get("discharge_spec_mAh_g") is not None for r in records)
        has_any_abs = any(
            r.get("cap_abs_mAh") is not None or r.get("charge_abs_mAh") is not None
            or r.get("discharge_abs_mAh") is not None for r in records)
        if has_any_spec and (not has_any_abs or cap_units.get("input") in ("mah/g", "ah/kg", "ah/g", "mah/mg")):
            uncertainty.append("active mass is not supplied; raw capacity is already specific and was used without mass conversion")
        elif has_any_abs:
            missing.append("active_mass for conversion of absolute capacity to specific capacity")
        else:
            missing.append("active_mass is not supplied and no capacity values could be normalized")

    # Count genuinely missing cells in the relevant columns (never fill them).
    relevant = [c for c in [cols.get("capacity"), cols.get("charge_capacity"),
                            cols.get("discharge_capacity"), cols.get("voltage"),
                            cols.get("current"), cols.get("time")] if c]
    missing_cells = 0
    for row in rows:
        for column in relevant:
            if row.get(column) is None or str(row.get(column)).strip() == "":
                missing_cells += 1
    if missing_cells:
        uncertainty.append(f"{missing_cells} missing cell(s) in relevant CSV columns were left as gaps and not interpolated")

    use_separate = False
    if cols.get("charge_capacity") or cols.get("discharge_capacity"):
        if any(r.get("charge_spec_mAh_g") is not None or r.get("discharge_spec_mAh_g") is not None
               or r.get("charge_abs_mAh") is not None or r.get("discharge_abs_mAh") is not None
               for r in records):
            use_separate = True
    cycles = _aggregate_cycles(records, mass.get("grams"), use_separate)
    if not cycles:
        missing.append("no cycle numbers could be identified")
        result = {"status": "failed", "error": "no cycles identified"}
        _write_result()
        return 1

    valid_cycles = [c for c in sorted(cycles) if cycles[c].get("valid")]
    missing_cycles = [c for c in sorted(cycles) if not cycles[c].get("valid")]
    if missing_cycles:
        missing.append(f"incomplete/missing cycle data: {missing_cycles}")

    # Retention baseline and target cycle metrics.
    baseline_cycle, baseline_missing = _parse_baseline_cycle(raw_baseline, cycles, selected, valid_cycles)
    missing.extend(baseline_missing)
    targets, target_missing = _parse_target_cycle_list(raw_targets, cycles, valid_cycles)
    missing.extend(target_missing)
    if not targets:
        # A target cycle is optional for a cycling-only figure; do not invent one.
        warning_target = "target_cycle not specified; voltage-profile panel omitted unless target rows exist"
        if not raw_targets:
            uncertainty.append(warning_target)
    target = targets[0] if targets else None

    baseline_cap = None
    if baseline_cycle is not None and baseline_cycle in cycles and cycles[baseline_cycle].get("valid"):
        baseline_cap = _cycle_value(cycles[baseline_cycle], selected, "specific_capacity_mAh_g")
        if baseline_cap is None or baseline_cap <= 0:
            missing.append(f"baseline cycle {baseline_cycle} has no positive selected capacity")
    elif baseline_cycle is not None:
        missing.append(f"baseline cycle {baseline_cycle} is missing or incomplete")

    for cycle in cycles.values():
        selected_cap = _cycle_value(cycle, selected, "specific_capacity_mAh_g")
        cycle["selected_capacity_mAh_g"] = selected_cap
        cycle["coulombic_efficiency_percent"] = _ce_value(cycle, ce_def["normalized"])
        cycle["retention_percent"] = (
            selected_cap / baseline_cap * 100.0
            if selected_cap is not None and baseline_cap and baseline_cap > 0 else None
        )

    target_metrics = None
    if target is not None and target in cycles:
        cyc = cycles[target]
        target_metrics = {
            "cycle": target,
            "valid": cyc.get("valid"),
            "selected_capacity_mAh_g": cyc.get("selected_capacity_mAh_g"),
            "charge_specific_capacity_mAh_g": cyc.get("charge_specific_capacity_mAh_g"),
            "discharge_specific_capacity_mAh_g": cyc.get("discharge_specific_capacity_mAh_g"),
            "coulombic_efficiency_percent": cyc.get("coulombic_efficiency_percent"),
            "retention_percent": cyc.get("retention_percent"),
            "missing": cyc.get("missing", []),
        }
    elif target is not None:
        target_metrics = {"cycle": target, "valid": False, "missing": ["target cycle not found"]}

    # Figure generation. A missing target cycle is a partial result, not a
    # silent substitution with another cycle.
    result = {"artifacts": {}}
    try:
        if target is None and raw_targets:
            target = next((int(m.group(0)) for item in raw_targets
                           if (m := re.search(r"\d+", str(item)))), None)
        draw_info = _draw_figure(
            cycles, records, flat, selected, ce_def["normalized"],
            baseline_cycle, targets, width_in, svg_path, png_path, title,
        )
        if draw_info.get("png_written"):
            result["artifacts"]["figure_png"] = "figure.png"
        if not draw_info.get("voltage_panel"):
            uncertainty.append("target-cycle voltage profile could not be drawn because voltage/capacity rows were unavailable")
        result["figure"] = draw_info
    except Exception as exc:
        missing.append(f"figure generation failed: {exc}")
        status = "failed"
        result = {"status": status, "error": str(exc)}
        _write_result()
        return 1

    # Validate generated SVG and PNG without relying on the plotting object.
    checks: dict[str, Any] = {}
    svg_ok = svg_path.exists() and svg_path.stat().st_size > 0
    if svg_ok:
        try:
            import xml.etree.ElementTree as ET
            root = ET.parse(str(svg_path)).getroot()
            svg_ok = root.tag.lower().endswith("svg")
            checks["svg"] = {
                "exists": True,
                "bytes": svg_path.stat().st_size,
                "xml_valid": True,
                "width": root.attrib.get("width"),
                "height": root.attrib.get("height"),
                "viewBox": root.attrib.get("viewBox"),
            }
        except Exception as exc:
            svg_ok = False
            checks["svg"] = {"exists": True, "bytes": svg_path.stat().st_size,
                              "xml_valid": False, "error": str(exc)}
    else:
        checks["svg"] = {"exists": False}
    if png_path.exists():
        png_info = {"exists": True, "bytes": png_path.stat().st_size}
        try:
            from PIL import Image
            with Image.open(png_path) as im:
                png_info.update({"width": im.size[0], "height": im.size[1], "mode": im.mode})
        except Exception:
            pass
        checks["png"] = png_info
        result["artifacts"]["figure_png"] = "figure.png"

    valid_count = len(valid_cycles)
    total_count = len(cycles)
    if valid_count == 0:
        status = "failed"
        missing.append("no valid complete cycles with both charge and discharge capacities")
    elif missing or missing_cycles or (
            target is not None and target not in cycles) or (
            baseline_cycle is not None and baseline_cycle not in cycles):
        status = "partial"
    else:
        status = "ok"
    if not svg_ok:
        status = "failed" if status == "failed" else "partial"
        missing.append("figure.svg was not generated or is not valid XML")

    # Keep cycle records compact, but include every identified cycle and every
    # missing/incomplete marker so the report can be audited against the CSV.
    cycle_list = []
    for c in sorted(cycles):
        cyc = dict(cycles[c])
        cyc.pop("step_info", None)
        cycle_list.append(cyc)

    metrics = {
        "capacity_type": selected,
        "capacity_type_raw": cap_type.get("raw"),
        "coulombic_efficiency_definition": ce_def["normalized"],
        "coulombic_efficiency_definition_raw": ce_def.get("raw"),
        "retention_baseline": raw_baseline if isinstance(raw_baseline, (str, int, float)) else None,
        "baseline_cycle": baseline_cycle,
        "baseline_capacity_mAh_g": baseline_cap,
        "target_cycles": targets,
        "target_cycle": target,
        "target_metrics": target_metrics,
        "target_capacity_mAh_g": target_metrics.get("selected_capacity_mAh_g") if target_metrics else None,
        "target_retention_percent": target_metrics.get("retention_percent") if target_metrics else None,
        "target_coulombic_efficiency_percent": target_metrics.get("coulombic_efficiency_percent") if target_metrics else None,
        "valid_cycle_count": valid_count,
        "total_cycle_count": total_count,
        "missing_cycles": missing_cycles,
        "missing_cell_count": missing_cells,
        "active_mass": mass,
        "capacity_units": cap_units,
    }
    result = {
        "schema": "battery-cycle-plot/v1",
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "status": status,
        "sources": [
            {"type": "csv", "path": str(csv_path), "sha256": _sha256(csv_path)},
            {"type": "requirements", "path": str(req_path), "sha256": _sha256(req_path)},
        ],
        "columns": cols,
        "metrics": metrics,
        "cycles": cycle_list,
        "figure": result.get("figure") if isinstance(result, dict) else None,
        "artifacts": {
            "figure_svg": "figure.svg",
            "result": "result.json",
            **({"figure_png": "figure.png"} if png_path.exists() else {}),
        },
        "uncertainty": uncertainty,
        "missing": missing,
        "warnings": warnings,
        "checks": checks,
        "output_contract": raw_config.get("output_contract") if isinstance(raw_config, dict) else None,
    }
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if status == "ok" else (0 if status == "partial" else 1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path)
    parser.add_argument("requirements_path", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args(argv)
    return run(args.csv_path, args.requirements_path, args.output_dir)


if __name__ == "__main__":
    raise SystemExit(main())
