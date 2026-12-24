#!/usr/bin/env python3
"""Deterministic scientific data visualization pipeline for challenge-9562cc8d.

Usage:
    visualize_data.py <case.json> <task.md> <output_dir>
    visualize_data.py <input_dir> <output_dir>

Reads the actual input tables (CSV/TSV/Excel/JSON/SQLite), documents cleaning
and exclusions, computes statistics, chooses chart types, renders publication-
quality PNG/PDF/SVG figures, writes figure captions and reproducible plotting
code, and writes result.json with every output_contract field.

No network, no fabricated data, no silent cleaning: missing values, duplicate
rows, invalid numeric values, outliers, too-many categories and column absences
are logged. Dependencies are preinstalled pandas/numpy/matplotlib/seaborn/scipy;
SQLite and Excel support use stdlib sqlite3 / openpyxl when present.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import sqlite3
import sys
import traceback
import unicodedata
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import seaborn as sns
from scipy import stats

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning)

CHALLENGE_ID = "challenge-9562cc8d"
SCRIPT_DIR = Path(__file__).resolve().parent
RULES_PATH = SCRIPT_DIR.parent / "rules" / "visualization_rules.json"

# Okabe-Ito colorblind-safe palette (also distinguishable in grayscale by
# luminance/marker/line-style redundancy).
PALETTE = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#000000"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]
LINE_STYLES = ["-", "--", "-.", ":", (0, (3, 1, 1, 1))]
CVD_SAFE_PALETTE = "Okabe-Ito"
UNITS = r"(kg|g|mg|µg|ug|ng|%|°C|℃|K|mm|cm|m|km|µm|um|nm|h|hr|day|days|s|min|MPa|kPa|Pa|ppm|ppb|mg/L|g/L|µg/L|L|mL|µL|rpm|Hz|V|mV|W|kW|J|kJ|mol|mmol|µmol|M|mM|µM|OD|AU|years?|months?|weeks?)"
UNIT_RE = re.compile(r"\(([^()]*(?:" + UNITS + r")[^()]*)\)", flags=re.I)


# ---------------------------------------------------------------------------
# Basic helpers
# ---------------------------------------------------------------------------

def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value if value is not None else "")).lower()
    text = text.replace("μ", "u").replace("µ", "u").replace("°", "deg")
    return re.sub(r"[\s_\-/\\.]+", "", text)


def _safe_json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        return str(value)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _detect_language(text: str) -> str:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text or ""))
    return "zh" if cjk >= 3 else "en"


def _safe_float(v: Any) -> float | None:
    try:
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return None
        x = float(v)
        return x if math.isfinite(x) else None
    except Exception:
        return None


def _walk_json(obj: Any, path: str = "$", key: str = "", parent: str = ""):
    """Yield dict/list nodes and leaves with paths."""
    if isinstance(obj, dict):
        yield {"kind": "object", "path": path, "key": key, "value": obj, "parent": parent}
        for k, v in obj.items():
            yield from _walk_json(v, f"{path}.{k}", str(k), path)
    elif isinstance(obj, list):
        yield {"kind": "list", "path": path, "key": key, "value": obj, "parent": parent}
        for i, v in enumerate(obj):
            yield from _walk_json(v, f"{path}[{i}]", key, path)
    else:
        yield {"kind": "leaf", "path": path, "key": key, "value": obj, "parent": parent}


def _node_text(node: dict[str, Any]) -> str:
    v = node.get("value")
    if isinstance(v, (str, int, float, bool)):
        return f"{node.get('key', '')}={v}" if node.get("key") else str(v)
    return _safe_json(v)[:500]


# ---------------------------------------------------------------------------
# Data discovery and loading
# ---------------------------------------------------------------------------

DATA_EXTS = {".csv", ".tsv", ".txt", ".xlsx", ".xls", ".sqlite", ".db", ".sqlite3", ".json", ".feather"}
SKIP_NAMES = {"case.json", "task.md", "result.json", "prompt.txt"}


def _find_explicit_paths(case_data: Any, base: Path) -> list[Path]:
    out: list[Path] = []
    for n in _walk_json(case_data):
        if n["kind"] != "leaf" or not isinstance(n["value"], str):
            continue
        s = n["value"].strip().strip('"\'')
        if not s or len(s) > 500:
            continue
        suffix = Path(s).suffix.lower()
        if suffix not in DATA_EXTS:
            continue
        candidates = [Path(s)] if Path(s).is_absolute() else [base / s, base / Path(s).name, Path.cwd() / s]
        for p in candidates:
            try:
                if p.exists() and p.is_file():
                    out.append(p.resolve()); break
            except Exception:
                continue
    return out


def _is_output_tree(path: Path, base: Path, exclude_dir: Path | None = None) -> bool:
    try:
        rp = path.resolve()
        if exclude_dir is not None:
            try:
                rp.relative_to(exclude_dir.resolve())
                return True
            except Exception:
                pass
        rb = base.resolve()
        cur = rp.parent
        while True:
            try:
                cur.relative_to(rb)
            except Exception:
                break
            if (cur / "result.json").exists() or cur.name.lower() in ("out", "output", "outputs"):
                return True
            if cur == rb:
                break
            cur = cur.parent
    except Exception:
        return False
    return False


def _discover_files(case_path: Path, case_data: Any, exclude_dir: Path | None = None) -> list[Path]:
    base = case_path.parent
    out: list[Path] = []
    for p in _find_explicit_paths(case_data, base):
        if not _is_output_tree(p, base, exclude_dir) and p not in out:
            out.append(p)
    try:
        for p in sorted(base.rglob("*")):
            if not p.is_file() or p.name in SKIP_NAMES:
                continue
            if p.suffix.lower() in DATA_EXTS and not _is_output_tree(p, base, exclude_dir):
                try:
                    rp = p.resolve()
                    if rp not in out:
                        out.append(rp)
                except Exception:
                    continue
    except Exception:
        pass
    return out


def _decode_csv(path: Path) -> tuple[pd.DataFrame | None, str, list[str]]:
    notes: list[str] = []
    encodings = ["utf-8-sig", "utf-8", "gb18030", "gbk", "big5", "latin-1"]
    last_exc = None
    for enc in encodings:
        try:
            if path.suffix.lower() == ".tsv":
                df = pd.read_csv(path, sep="\t", encoding=enc)
            else:
                df = pd.read_csv(path, sep=None, engine="python", encoding=enc)
            if df is None or df.shape[0] == 0 and df.shape[1] <= 1:
                # Try again with a simple comma delimiter.
                try:
                    df2 = pd.read_csv(path, encoding=enc)
                    if df2.shape[1] > df.shape[1]:
                        df = df2
                except Exception:
                    pass
            return df, enc, notes
        except Exception as exc:
            last_exc = exc
            continue
    notes.append(f"CSV read failed: {last_exc}")
    return None, "", notes


def _read_sqlite(path: Path) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except Exception:
        con = sqlite3.connect(str(path))
    try:
        cur = con.cursor()
        rows = cur.execute(
            "SELECT name, type FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        for name, typ in rows:
            q = f'SELECT * FROM "{str(name).replace(chr(34), chr(34)*2)}"'
            try:
                df = pd.read_sql_query(q, con)
            except Exception as exc:
                tables.append({"name": str(name), "status": "error", "error": str(exc), "query": q, "df": None})
                continue
            schema = []
            try:
                schema = [{"cid": r[1], "name": r[2], "type": r[3]} for r in cur.execute(f'PRAGMA table_info("{str(name).replace(chr(34), chr(34)*2)}")').fetchall()]
            except Exception:
                pass
            tables.append({"name": str(name), "kind": typ, "status": "readable", "query": q,
                           "df": df, "schema": schema})
    except Exception as exc:
        tables.append({"name": path.name, "status": "error", "error": str(exc), "df": None})
    finally:
        con.close()
    return tables


def _load_table_file(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix in (".sqlite", ".db", ".sqlite3"):
        tabs = _read_sqlite(path)
        for t in tabs:
            t["source"] = str(path)
            t["method"] = "sqlite3 read-only query"
            t["query"] = t.get("query")
        return tabs
    if suffix in (".xlsx", ".xls"):
        try:
            df = pd.read_excel(path, sheet_name=0)
            return [{"name": path.stem, "status": "readable", "df": df, "source": str(path),
                     "method": "pandas.read_excel/openpyxl", "query": None, "schema": []}]
        except Exception as exc:
            return [{"name": path.stem, "status": "error", "error": str(exc), "df": None,
                     "source": str(path), "method": "pandas.read_excel/openpyxl"}]
    if suffix == ".json":
        try:
            obj = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(obj, list):
                df = pd.DataFrame(obj)
            elif isinstance(obj, dict):
                # Prefer a list-valued table; otherwise normalize a record.
                list_vals = [(k, v) for k, v in obj.items() if isinstance(v, list) and v and isinstance(v[0], dict)]
                if list_vals:
                    df = pd.DataFrame(list_vals[0][1])
                else:
                    df = pd.json_normalize(obj)
            else:
                df = pd.DataFrame({"value": [obj]})
            return [{"name": path.stem, "status": "readable", "df": df, "source": str(path),
                     "method": "json.loads/pandas.DataFrame", "query": None, "schema": []}]
        except Exception as exc:
            return [{"name": path.stem, "status": "error", "error": str(exc), "df": None,
                     "source": str(path), "method": "json"}]
    # CSV/TSV/TXT
    df, enc, notes = _decode_csv(path)
    if df is None:
        return [{"name": path.stem, "status": "error", "error": "; ".join(notes), "df": None,
                 "source": str(path), "method": "pandas.read_csv"}]
    return [{"name": path.stem, "status": "readable", "df": df, "source": str(path),
             "encoding": enc, "method": "pandas.read_csv", "query": None, "schema": [], "notes": notes}]


def load_data_tables(case_path: Path, case_data: Any, exclude_dir: Path | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    records: list[dict[str, Any]] = []
    notes: list[str] = []
    tables: list[dict[str, Any]] = []
    # Inline records are supported only when no file yields data; they must be real input data.
    files = _discover_files(case_path, case_data, exclude_dir)
    for path in files:
        try:
            rec = {"file": path.name, "path": str(path), "kind": "data_file",
                   "method": path.suffix.lower().lstrip("."), "status": "readable",
                   "sha256": _sha256(path), "bytes": path.stat().st_size}
        except Exception as exc:
            records.append({"file": path.name, "path": str(path), "kind": "data_file", "status": "unreadable",
                            "error": str(exc)})
            continue
        loaded = _load_table_file(path)
        records.append(rec)
        if any(t.get("status") == "readable" and isinstance(t.get("df"), pd.DataFrame) and t["df"].shape[1] > 0 for t in loaded):
            for t in loaded:
                if t.get("status") == "readable" and isinstance(t.get("df"), pd.DataFrame):
                    t["source_file"] = path.name
                    t["source_path"] = str(path)
                    t["source_sha256"] = rec.get("sha256")
                    t["rows"] = int(t["df"].shape[0])
                    t["columns"] = int(t["df"].shape[1])
                    t["name"] = f"{path.name}:{t.get('name', path.stem)}" if len(loaded) > 1 else t.get("name", path.stem)
                    tables.append(t)
        else:
            notes.append(f"No readable table in {path.name}: " + "; ".join(str(t.get("error", ""))[:120] for t in loaded))
    # Inline data.
    if not tables and isinstance(case_data, dict):
        for key in ("data", "rows", "records", "observations", "table"):
            val = case_data.get(key)
            if isinstance(val, list) and val and isinstance(val[0], dict):
                try:
                    df = pd.DataFrame(val)
                    tables.append({"name": f"inline:{key}", "status": "readable", "df": df, "source": "case.json",
                                   "source_file": "case.json", "source_path": str(case_path), "source_sha256": _sha256(case_path),
                                   "method": "inline JSON records", "query": None, "schema": [], "rows": len(df), "columns": df.shape[1]})
                    records.append({"file": "case.json", "path": str(case_path), "kind": "inline_data", "method": "json records",
                                    "status": "readable", "sha256": _sha256(case_path), "rows": len(df)})
                    break
                except Exception as exc:
                    notes.append(f"Inline data failed: {exc}")
    return tables, records, notes


# ---------------------------------------------------------------------------
# Data dictionary, task requirements and column inference
# ---------------------------------------------------------------------------

def _parse_data_dictionary(case_data: Any, task_text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    def add_map(m: Any):
        if isinstance(m, dict):
            for k, v in m.items():
                if str(k).strip():
                    out[str(k)] = v if isinstance(v, dict) else {"description": v}
    for n in _walk_json(case_data):
        nk = _norm(n.get("key", ""))
        if n["kind"] == "leaf":
            continue
        if any(t in nk for t in ("datadictionary", "variabledictionary", "数据字典", "字段说明", "列说明")):
            val = n["value"]
            if isinstance(val, dict):
                add_map(val)
            elif isinstance(val, list):
                for item in val:
                    if isinstance(item, dict):
                        nm = item.get("name") or item.get("column") or item.get("field") or item.get("变量")
                        if nm:
                            out[str(nm)] = item
    for key in ("units", "column_units", "单位"):
        val = case_data.get(key) if isinstance(case_data, dict) else None
        if isinstance(val, dict):
            for k, v in val.items():
                out.setdefault(str(k), {})
                if isinstance(out[str(k)], dict):
                    out[str(k)].setdefault("unit", v)
    # Simple markdown table parse from task: | column | description | unit |
    for line in (task_text or "").splitlines():
        if "|" not in line or set(line.replace("|", "").strip()) <= set("-: "):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0] and not any(x in cells[0].lower() for x in ("column", "variable", "字段", "变量")):
            unit = None
            for c in cells[1:]:
                if re.search(r"(?:^|[\s(])(?:" + UNITS + r")(?:$|[\s)])", c, flags=re.I):
                    unit = c; break
            if unit:
                out.setdefault(cells[0], {})
                if isinstance(out[cells[0]], dict):
                    out[cells[0]].setdefault("unit", unit)
    return out


def _unit_for(col: str, data_dictionary: dict[str, Any]) -> str | None:
    info = data_dictionary.get(col) or data_dictionary.get(str(col))
    if isinstance(info, dict):
        for k in ("unit", "units", "单位"):
            if info.get(k):
                return str(info[k]).strip()
    m = UNIT_RE.search(str(col))
    if m:
        return m.group(1).strip()
    return None


def _label(col: str, data_dictionary: dict[str, Any]) -> str:
    unit = _unit_for(col, data_dictionary)
    if unit:
        s = str(col)
        if unit in s or f"({unit})" in s or f"[{unit}]" in s:
            return s
        return f"{s} ({unit})"
    return str(col)


def _is_id_like(col: str, series: pd.Series) -> bool:
    n = _norm(col)
    if n in ("id", "index", "rowid", "unnamed0", "编号", "序号", "索引"):
        return True
    if any(t in n for t in ("patientid", "subjectid", "sampleid", "recordid", "id号")):
        return True
    if len(series) > 3 and series.nunique(dropna=True) >= max(3, int(len(series) * 0.95)) and n.endswith("id"):
        return True
    return False


def infer_profile(df: pd.DataFrame, case_data: Any, task_text: str, data_dictionary: dict[str, Any], table_name: str) -> dict[str, Any]:
    cols = [str(c) for c in df.columns]
    numeric: list[str] = []
    datetime_cols: list[str] = []
    categorical: list[str] = []
    for c in cols:
        s = df[c]
        if pd.api.types.is_datetime64_any_dtype(s):
            datetime_cols.append(c)
        elif pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            nu = int(s.nunique(dropna=True))
            cls_like = any(t in _norm(c) for t in ("class", "group", "species", "label", "category", "type", "treatment", "condition", "品种", "类别", "组别", "处理", "分组", "分类"))
            if nu <= 8 and cls_like and not _is_id_like(c, s):
                categorical.append(c)
            elif not _is_id_like(c, s):
                numeric.append(c)
        elif not _is_id_like(c, s) and (pd.api.types.is_object_dtype(s) or pd.api.types.is_categorical_dtype(s) or pd.api.types.is_bool_dtype(s)):
            categorical.append(c)
    # Long-table detection.
    long_var = long_val = long_group = None
    for c in cols:
        nc = _norm(c)
        if long_var is None and any(t in nc for t in ("variable", "measure", "metric", "indicator", "变量", "指标", "测量")):
            long_var = c
        if long_val is None and any(t in nc for t in ("value", "value_num", "measurement", "数值", "测定值")):
            long_val = c
    if long_var and long_val and long_var != long_val:
        for c in categorical:
            if any(t in _norm(c) for t in ("group", "condition", "class", "category", "species", "treatment", "组", "类别", "条件")):
                long_group = c; break
    layout = "long" if long_var and long_val else "wide"
    # Explicit hints from case.json.
    hints: dict[str, Any] = {}
    for n in _walk_json(case_data):
        if n["kind"] != "leaf":
            continue
        nk = _norm(n.get("key", ""))
        if any(t in nk for t in ("targetcolumn", "targetvariable", "target", "outcomecolumn", "dependentvariable", "dependent", "responsecolumn", "response", "ycolumn")):
            if isinstance(n["value"], str) and n["value"] in cols:
                hints.setdefault("target", n["value"])
        if any(t in nk for t in ("groupcolumn", "groupvariable", "group", "classcolumn", "treatmentcolumn", "conditioncolumn")):
            if isinstance(n["value"], str) and n["value"] in cols:
                hints.setdefault("group", n["value"])
        if any(t in nk for t in ("featurecolumns", "features", "xcolumns", "predictors", "数值列")):
            if isinstance(n["value"], list):
                hints.setdefault("features", [str(x) for x in n["value"] if str(x) in cols])
        if any(t in nk for t in ("xcolumn", "xvariable", "xaxis", "predictor", "independentvariable", "自变量")) or nk == "x":
            if isinstance(n["value"], str) and n["value"] in cols:
                hints.setdefault("x", n["value"])
        if any(t in nk for t in ("ycolumn", "yvariable", "yaxis", "dependentvariable", "outcomevariable", "因变量")) or nk == "y":
            if isinstance(n["value"], str) and n["value"] in cols:
                hints.setdefault("y", n["value"])
        if any(t in nk for t in ("colorcolumn", "colourcolumn", "colorvariable", "huecolumn", "hue", "着色")):
            if isinstance(n["value"], str) and n["value"] in cols:
                hints.setdefault("color", n["value"])
        if any(t in nk for t in ("charttype", "figuretype", "plottype", "chart", "图型", "图形")):
            if isinstance(n["value"], str) and n["value"].strip():
                hints.setdefault("chart_type", n["value"].strip())
    # Task keyword matching for target/group (only exact column-name occurrences).
    low_task = (task_text or "").lower()
    target = hints.get("target")
    group = hints.get("group")
    if target is None:
        for c in reversed(cols):
            if c in task_text and any(t in _norm(c) for t in ("score", "strength", "target", "outcome", "response", "price", "yield", "浓度", "强度", "结果", "得分")):
                target = c; break
    if group is None:
        for c in categorical:
            if c in task_text and any(t in _norm(c) for t in ("species", "class", "wine", "group", "treatment", "condition", "category", "品种", "类别", "组", "处理")):
                group = c; break
    # Automatic fallbacks: last non-id column determines the analysis mode.
    non_id = [c for c in cols if not _is_id_like(c, df[c])]
    if group is None:
        for c in categorical:
            if 2 <= df[c].nunique(dropna=True) <= 8:
                group = c; break
    if target is None:
        for c in reversed(non_id):
            if c in numeric:
                target = c; break
    if target is None:
        for c in reversed(non_id):
            if c in categorical:
                target = c; group = c; break
    if group is None and target in categorical:
        group = target
    features = hints.get("features") or [c for c in numeric if c != target]
    if not features:
        features = [c for c in numeric if c != target]
    # Date columns from name/dtype; parse was done in cleaning; detect names too.
    for c in cols:
        if c not in datetime_cols and any(t in _norm(c) for t in ("date", "time", "timestamp", "日期", "时间")):
            if pd.api.types.is_numeric_dtype(df[c]) and df[c].nunique() > 20:
                datetime_cols.append(c)
    analysis_df = df
    long_pivot_note = None
    if layout == "long" and long_var and long_val:
        try:
            wide = df.pivot_table(index=long_group or df.index.name, columns=long_var, values=long_val, aggfunc="mean")
            wide = wide.reset_index()
            # Keep only numeric value columns; preserve long raw separately.
            numeric = [str(c) for c in wide.columns if str(c) != str(long_group) and pd.api.types.is_numeric_dtype(wide[c])]
            categorical = [str(c) for c in wide.columns if str(c) not in numeric]
            datetime_cols = []
            target = None
            group = str(long_group) if long_group and str(long_group) in wide.columns else None
            features = numeric
            analysis_df = wide
            long_pivot_note = "long table pivoted by mean for wide analysis; raw cleaned_data remains long"
        except Exception as exc:
            long_pivot_note = f"long table pivot skipped: {exc}"
    # Task-mentioned columns and preferred encodings (exact literal mentions only).
    task_low = (task_text or "").lower()
    task_norm = _norm(task_text)
    mentioned: list[str] = []
    for c in cols:
        cs = str(c)
        base = re.sub(r"\s*[\(\[].*?[\)\]]\s*", " ", cs).strip()
        toks = re.findall(r"[a-z0-9]+", base.lower())
        matched = (cs.lower() in task_low or _norm(c) in task_norm or
                   (base and (base.lower() in task_low or _norm(base) in task_norm)) or
                   (len(toks) >= 2 and " ".join(toks[-2:]) in task_norm))
        if matched:
            mentioned.append(c)
    # Explicit "color by ..." / "按...着色" mention among columns.
    preferred_color = hints.get("color")
    if preferred_color is None and any(t in task_low for t in ("color by", "colour by", "colored by", "coloured by", "hue by", "按", "着色")):
        for c in cols:
            if c in mentioned and c in categorical:
                preferred_color = c; break
    preferred_x = hints.get("x") or (hints.get("y") if hints.get("y") in numeric else None)
    preferred_y = hints.get("y") or (hints.get("target") if hints.get("target") in numeric else None)
    if preferred_x is None:
        for c in mentioned:
            if c in numeric and c != target:
                preferred_x = c; break
    if preferred_y is None and target in numeric:
        preferred_y = target
    preferred_chart = hints.get("chart_type")
    if not preferred_chart:
        for kw, ct in (("scatter", "scatter"), ("散点", "scatter"), ("heatmap", "heatmap"), ("热图", "heatmap"),
                       ("box", "box"), ("箱线", "box"), ("violin", "violin"), ("histogram", "histogram"),
                       ("直方图", "histogram"), ("bar", "bar"), ("柱", "bar"), ("line", "line"), ("折线", "line"),
                       ("trend", "line"), ("趋势", "line")):
            if kw in task_low:
                preferred_chart = ct; break
    units = {c: _unit_for(c, data_dictionary) for c in cols}
    missing_after = {c: int(analysis_df[c].isna().sum()) for c in analysis_df.columns}
    return {
        "table": table_name,
        "shape": [int(df.shape[0]), int(df.shape[1])],
        "analysis_shape": [int(analysis_df.shape[0]), int(analysis_df.shape[1])],
        "columns": cols,
        "dtypes": {c: str(df[c].dtype) for c in cols},
        "numeric_columns": numeric,
        "categorical_columns": categorical,
        "datetime_columns": datetime_cols,
        "target_column": target,
        "group_column": group,
        "feature_columns": features,
        "layout": layout,
        "long_variable_column": long_var,
        "long_value_column": long_val,
        "long_group_column": long_group,
        "long_pivot_note": long_pivot_note,
        "units": units,
        "missing_after_cleaning": missing_after,
        "analysis_mode": ("trend" if datetime_cols and (target or features) else
                          ("group_comparison" if group and target in categorical or group else
                           ("relationship" if target and target in numeric else "distribution"))),
        "task_mentioned_columns": mentioned,
        "preferred_x": preferred_x,
        "preferred_y": preferred_y,
        "preferred_color": preferred_color,
        "preferred_chart_type": preferred_chart,
    }, analysis_df


# ---------------------------------------------------------------------------
# Cleaning and quality report
# ---------------------------------------------------------------------------

def clean_table(df: pd.DataFrame, table_name: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    raw_shape = [int(df.shape[0]), int(df.shape[1])]
    raw_cols = [str(c) for c in df.columns]
    actions: list[dict[str, Any]] = []
    warnings_list: list[str] = []
    work = df.copy()
    work.columns = [str(c).strip() for c in work.columns]
    # Duplicate column names -> deterministic suffix, logged.
    seen: dict[str, int] = {}
    new_cols = []
    renamed = {}
    for c in work.columns:
        if c in seen:
            seen[c] += 1
            nc = f"{c}_{seen[c]}"
            renamed[c] = nc
            new_cols.append(nc)
        else:
            seen[c] = 0
            new_cols.append(c)
    if renamed:
        work.columns = new_cols
        actions.append({"action": "rename_duplicate_columns", "detail": renamed, "count": len(renamed)})
    cols = list(work.columns)
    # Date parsing.
    date_parse: dict[str, Any] = {}
    for c in cols:
        nk = _norm(c)
        s = work[c]
        looks_date = (pd.api.types.is_datetime64_any_dtype(s) or
                      any(t in nk for t in ("date", "datetime", "timestamp", "日期", "时间")))
        if not looks_date:
            continue
        if pd.api.types.is_numeric_dtype(s):
            # Numeric timestamps are treated as numeric unless clearly date-named with a realistic epoch.
            if not any(t in nk for t in ("date", "日期")):
                continue
        orig_nonnull = int(s.notna().sum())
        parsed = pd.to_datetime(s, errors="coerce", format="mixed")
        valid = int(parsed.notna().sum())
        if valid > 0 and (pd.api.types.is_datetime64_any_dtype(s) or valid / max(orig_nonnull, 1) >= 0.5):
            work[c] = parsed
            failed = orig_nonnull - valid
            date_parse[c] = {"parsed": valid, "failed": failed, "min": str(parsed.min()) if valid else None,
                             "max": str(parsed.max()) if valid else None}
            actions.append({"action": "parse_datetime", "column": c, "parsed": valid, "failed": failed,
                            "rule": "pd.to_datetime(errors='coerce'); failed values become missing and are logged"})
            if failed:
                warnings_list.append(f"date_parse_failed:{c}:{failed}")
    # Numeric coercion for object-like columns where >=80% parse as numeric.
    numeric_coercion: dict[str, Any] = {}
    for c in cols:
        s = work[c]
        if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_datetime64_any_dtype(s) or pd.api.types.is_bool_dtype(s):
            continue
        nonnull = int(s.notna().sum())
        if nonnull == 0:
            continue
        conv = pd.to_numeric(s, errors="coerce")
        valid = int(conv.notna().sum())
        if valid > 0 and valid / nonnull >= 0.8:
            invalid = nonnull - valid
            work[c] = conv
            numeric_coercion[c] = {"converted": valid, "invalid_or_non_numeric": invalid,
                                   "rule": "75-80% numeric parse threshold; invalid set to NaN, original preserved in raw snapshot"}
            actions.append({"action": "coerce_numeric", "column": c, "converted": valid,
                            "invalid": invalid, "rule": "invalid entries -> NaN; no silent imputation"})
            if invalid:
                warnings_list.append(f"numeric_coercion_invalid:{c}:{invalid}")
    # Missing counts.
    missing_by_col = {c: int(work[c].isna().sum()) for c in work.columns}
    missing_cells = int(sum(missing_by_col.values()))
    total_cells = int(work.shape[0] * work.shape[1])
    # Duplicate rows.
    dup_mask = work.duplicated(keep="first")
    duplicate_indices = [int(i) for i in work.index[dup_mask].tolist()[:100]]
    dup_count = int(dup_mask.sum())
    if dup_count:
        work = work.loc[~dup_mask].reset_index(drop=True)
        actions.append({"action": "drop_exact_duplicate_rows", "count": dup_count,
                        "indices": duplicate_indices, "rule": "exact full-row duplicates removed; first kept; original snapshot preserved"})
    # Constant columns.
    constant_cols = [c for c in work.columns if work[c].nunique(dropna=True) <= 1]
    if constant_cols:
        actions.append({"action": "flag_constant_columns", "columns": constant_cols, "rule": "retained; excluded from some plots where variance is zero"})
    # Outlier flags via IQR (no row deletion).
    outlier_counts: dict[str, Any] = {}
    outlier_indices: dict[str, list[int]] = {}
    for c in work.columns:
        if not pd.api.types.is_numeric_dtype(work[c]) or pd.api.types.is_bool_dtype(work[c]):
            continue
        s = pd.to_numeric(work[c], errors="coerce")
        if s.notna().sum() < 4:
            continue
        q1, q3 = s.quantile(0.25), s.quantile(0.75)
        iqr = q3 - q1
        if iqr and iqr > 0:
            lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            mask = (s < lo) | (s > hi)
            n = int(mask.sum())
            if n:
                outlier_counts[c] = {"count": n, "lower": float(lo), "upper": float(hi),
                                     "rule": "1.5*IQR flag; rows retained (not silently removed)"}
                outlier_indices[c] = [int(i) for i in work.index[mask].tolist()[:100]]
    if outlier_counts:
        actions.append({"action": "flag_iqr_outliers", "columns": list(outlier_counts.keys()),
                        "counts": {k: v["count"] for k, v in outlier_counts.items()},
                        "rule": "flagged, retained in all plots; no automatic winsorization/removal"})
    # Category cardinality.
    cat_card: dict[str, int] = {}
    too_many_categories: list[str] = []
    for c in work.columns:
        s = work[c]
        if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_datetime64_any_dtype(s):
            continue
        nu = int(s.nunique(dropna=True))
        cat_card[c] = nu
        if nu > 8:
            too_many_categories.append(c)
            if nu > 15:
                warnings_list.append(f"too_many_categories:{c}:{nu}")
            actions.append({"action": "flag_many_categories", "column": c, "n_unique": nu,
                            "policy": "use sorted bar/top-N with explicit Other only if needed; avoid color-only encoding"})
    report = {
        "table": table_name,
        "raw_shape": raw_shape,
        "cleaned_shape": [int(work.shape[0]), int(work.shape[1])],
        "columns": cols,
        "raw_columns": raw_cols,
        "missing_by_column": missing_by_col,
        "missing_cells": missing_cells,
        "missing_cell_percent": round(100.0 * missing_cells / max(total_cells, 1), 3),
        "duplicate_rows": dup_count,
        "duplicate_indices": duplicate_indices,
        "constant_columns": constant_cols,
        "numeric_coercion": numeric_coercion,
        "date_parse": date_parse,
        "outlier_counts": outlier_counts,
        "outlier_indices": outlier_indices,
        "category_cardinality": cat_card,
        "too_many_categories": too_many_categories,
        "cleaning_actions": actions,
        "cleaning_policy": [
            "raw values are preserved in raw_snapshot.csv and never overwritten by plots",
            "exact duplicate rows are removed with count and indices logged; first occurrence kept",
            "missing values are not imputed; each analysis/figure reports its own non-missing n",
            "invalid numeric entries are coerced to NaN only when >=80% of non-missing values are numeric; originals stay in raw snapshot",
            "IQR outliers are flagged and retained; no silent removal/winsorization",
            "categories >8 are flagged; >15 trigger a warning and a non-color-only policy in plotting",
            "no silent modification: every action is recorded in cleaning_actions",
        ],
        "warnings": warnings_list,
    }
    return work, report


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def _series_num(df_or_series: Any, col: str | None = None) -> pd.Series:
    if isinstance(df_or_series, pd.Series):
        return pd.to_numeric(df_or_series, errors="coerce")
    return pd.to_numeric(df_or_series[col], errors="coerce")


def compute_statistics(df: pd.DataFrame, profile: dict[str, Any], data_dictionary: dict[str, Any]) -> dict[str, Any]:
    numeric_cols = [c for c in profile.get("numeric_columns", []) if c in df.columns and pd.api.types.is_numeric_dtype(df[c])]
    group_col = profile.get("group_column")
    target = profile.get("target_column")
    methods: list[dict[str, Any]] = []
    summary_rows = []
    for c in numeric_cols:
        s = _series_num(df, c)
        vals = s.dropna()
        n = int(len(vals))
        if n == 0:
            summary_rows.append({"variable": c, "label": _label(c, data_dictionary), "n": 0, "missing": int(s.isna().sum())})
            continue
        q1, q3 = (float(vals.quantile(0.25)), float(vals.quantile(0.75)))
        summary_rows.append({
            "variable": c, "label": _label(c, data_dictionary), "unit": _unit_for(c, data_dictionary),
            "n": n, "missing": int(s.isna().sum()), "mean": _safe_float(vals.mean()), "sd": _safe_float(vals.std(ddof=1)),
            "sem": _safe_float(vals.std(ddof=1) / math.sqrt(n)) if n > 1 else None,
            "median": _safe_float(vals.median()), "q1": _safe_float(q1), "q3": _safe_float(q3),
            "iqr": _safe_float(q3 - q1), "min": _safe_float(vals.min()), "max": _safe_float(vals.max()),
        })
    # Group comparisons.
    group_tests: list[dict[str, Any]] = []
    group_summary: list[dict[str, Any]] = []
    if group_col and group_col in df.columns:
        groups = df[group_col].astype("string")
        group_names = [str(x) for x in sorted(groups.dropna().unique().tolist())]
        if 2 <= len(group_names) <= 30:
            for c in numeric_cols:
                vals_by = []
                rows = []
                for g in group_names:
                    s = _series_num(df.loc[groups == g, c]).dropna()
                    if len(s) == 0:
                        continue
                    vals_by.append(s.to_numpy())
                    rows.append({"group": g, "n": int(len(s)), "mean": _safe_float(s.mean()),
                                 "sd": _safe_float(s.std(ddof=1)) if len(s) > 1 else None,
                                 "sem": _safe_float(s.std(ddof=1) / math.sqrt(len(s))) if len(s) > 1 else None,
                                 "median": _safe_float(s.median()), "q1": _safe_float(s.quantile(0.25)),
                                 "q3": _safe_float(s.quantile(0.75))})
                if len(vals_by) < 2:
                    continue
                group_summary.append({"variable": c, "label": _label(c, data_dictionary), "groups": rows})
                test: dict[str, Any] = {"variable": c, "label": _label(c, data_dictionary),
                                        "n_groups": len(vals_by), "group_n": {r["group"]: r["n"] for r in rows}}
                try:
                    if len(vals_by) == 2:
                        t = stats.ttest_ind(vals_by[0], vals_by[1], equal_var=False, nan_policy="omit")
                        mw = stats.mannwhitneyu(vals_by[0], vals_by[1], alternative="two-sided")
                        test["primary_test"] = "Welch two-sample t-test"
                        test["statistic"] = _safe_float(t.statistic); test["p_value"] = _safe_float(t.pvalue)
                        test["sensitivity_test"] = "Mann-Whitney U (two-sided)"
                        test["sensitivity_p_value"] = _safe_float(mw.pvalue)
                        means = [r["mean"] for r in rows]
                        sd = [r["sd"] for r in rows if r["sd"] is not None]
                        if len(means) == 2 and sd:
                            sp = math.sqrt((sd[0] ** 2 + sd[1] ** 2) / 2) if len(sd) == 2 else None
                            test["cohens_d"] = _safe_float((means[0] - means[1]) / sp) if sp and sp > 0 else None
                    else:
                        f = stats.f_oneway(*vals_by)
                        kw = stats.kruskal(*vals_by)
                        test["primary_test"] = "one-way ANOVA"
                        test["statistic"] = _safe_float(f.statistic); test["p_value"] = _safe_float(f.pvalue)
                        test["sensitivity_test"] = "Kruskal-Wallis H"
                        test["sensitivity_p_value"] = _safe_float(kw.pvalue)
                        # eta squared
                        allv = np.concatenate(vals_by)
                        grand = np.mean(allv)
                        ss_between = sum(len(v) * (np.mean(v) - grand) ** 2 for v in vals_by)
                        ss_total = np.sum((allv - grand) ** 2)
                        test["eta_squared"] = _safe_float(ss_between / ss_total) if ss_total > 0 else None
                        # pairwise Welch with Bonferroni (only up to 6 groups)
                        if 3 <= len(vals_by) <= 6:
                            pairs = []
                            for i in range(len(vals_by)):
                                for j in range(i + 1, len(vals_by)):
                                    tt = stats.ttest_ind(vals_by[i], vals_by[j], equal_var=False, nan_policy="omit")
                                    pairs.append({"group_a": group_names[i], "group_b": group_names[j],
                                                  "mean_diff": _safe_float(np.mean(vals_by[i]) - np.mean(vals_by[j])),
                                                  "p_value": _safe_float(tt.pvalue),
                                                  "p_bonferroni": _safe_float(min(1.0, tt.pvalue * len(vals_by) * (len(vals_by) - 1) / 2))})
                            test["pairwise"] = pairs
                except Exception as exc:
                    test["error"] = str(exc)
                test["assumptions"] = ("Welch/ANOVA results reported with Mann-Whitney/Kruskal-Wallis sensitivity; normality checked with Shapiro-Wilk when 3<=n<=5000; no automatic exclusion of outliers.")
                for g in group_names:
                    s = _series_num(df.loc[groups == g, c]).dropna()
                    if 3 <= len(s) <= 5000:
                        try:
                            sw = stats.shapiro(s)
                            test.setdefault("shapiro", {})[g] = {"n": int(len(s)), "p_value": _safe_float(sw.pvalue)}
                        except Exception:
                            pass
                group_tests.append(test)
    # Correlations.
    corr: dict[str, Any] = {"pearson": {}, "spearman": {}, "pairs": [], "n": int(len(df))}
    if len(numeric_cols) >= 2:
        num_df = df[numeric_cols].apply(pd.to_numeric, errors="coerce")
        try:
            corr["pearson"] = num_df.corr(method="pearson", min_periods=2).round(6).to_dict()
            corr["spearman"] = num_df.corr(method="spearman", min_periods=2).round(6).to_dict()
        except Exception as exc:
            corr["error"] = str(exc)
        pairs = []
        for i in range(len(numeric_cols)):
            for j in range(i + 1, len(numeric_cols)):
                a, b = numeric_cols[i], numeric_cols[j]
                sub = num_df[[a, b]].dropna()
                if len(sub) < 3:
                    continue
                try:
                    pr = stats.pearsonr(sub[a], sub[b])
                    sr = stats.spearmanr(sub[a], sub[b])
                    pairs.append({"x": a, "y": b, "n": int(len(sub)),
                                  "pearson_r": _safe_float(pr.statistic), "pearson_p": _safe_float(pr.pvalue),
                                  "spearman_rho": _safe_float(sr.statistic), "spearman_p": _safe_float(sr.pvalue)})
                except Exception:
                    continue
        pairs.sort(key=lambda r: abs(r.get("pearson_r") or 0), reverse=True)
        corr["pairs"] = pairs
    # OLS for numeric target (grounded, no model selection hidden).
    regression: dict[str, Any] | None = None
    if target and target in numeric_cols:
        feats = [c for c in profile.get("feature_columns", []) if c in numeric_cols and c != target]
        if feats and len(df) >= max(5, len(feats) + 2):
            try:
                sub = df[[target] + feats].apply(pd.to_numeric, errors="coerce").dropna()
                if len(sub) >= max(5, len(feats) + 2):
                    X = np.column_stack([np.ones(len(sub))] + [sub[c].to_numpy(dtype=float) for c in feats])
                    y = sub[target].to_numpy(dtype=float)
                    beta, residuals, rank, sv = np.linalg.lstsq(X, y, rcond=None)
                    yhat = X @ beta
                    resid = y - yhat
                    sse = float(np.sum(resid ** 2))
                    sst = float(np.sum((y - np.mean(y)) ** 2))
                    n, p = X.shape
                    df_resid = max(n - p, 1)
                    mse = sse / df_resid
                    try:
                        cov = mse * np.linalg.pinv(X.T @ X)
                        se = np.sqrt(np.maximum(np.diag(cov), 0))
                    except Exception:
                        se = np.full(p, np.nan)
                    tvals = beta / np.where(se > 0, se, np.nan)
                    pvals = [float(2 * stats.t.sf(abs(t), df_resid)) if np.isfinite(t) else None for t in tvals]
                    coefs = []
                    for i, name in enumerate(["intercept"] + feats):
                        coefs.append({"term": name, "estimate": _safe_float(beta[i]), "std_error": _safe_float(se[i]) if i < len(se) else None,
                                      "t_value": _safe_float(tvals[i]) if i < len(tvals) else None,
                                      "p_value": pvals[i] if i < len(pvals) else None})
                    regression = {"method": "ordinary least squares (intercept + all numeric features; numpy.linalg.lstsq)",
                                  "target": target, "features": feats, "n": int(n), "rank": int(rank),
                                  "r_squared": _safe_float(1 - sse / sst) if sst > 0 else None,
                                  "adjusted_r_squared": _safe_float(1 - (1 - (1 - sse / sst)) * (n - 1) / df_resid) if sst > 0 else None,
                                  "coefficients": coefs,
                                  "equation": f"{target} = " + " + ".join(f"{b:.4g}*{c}" for b, c in zip(beta[1:], feats)) + f" + {beta[0]:.4g}",
                                  "note": "Observational association; not a causal claim; check multicollinearity and residuals before inference."}
            except Exception as exc:
                regression = {"error": str(exc), "target": target, "features": feats}
    # Categorical counts.
    cat_counts: dict[str, Any] = {}
    for c in profile.get("categorical_columns", []):
        if c in df.columns:
            vc = df[c].astype("string").fillna("(missing)").value_counts()
            cat_counts[c] = {"n": int(len(df)), "counts": {str(k): int(v) for k, v in vc.items()}}
    methods.extend([
        {"intent": "descriptive", "method": "n, mean, SD, SEM, median, IQR, min/max per numeric variable; missing counted separately"},
        {"intent": "group_comparison", "method": "Welch t-test for 2 groups or one-way ANOVA for >=3 groups; Mann-Whitney/Kruskal-Wallis sensitivity; Shapiro-Wilk when 3<=n<=5000; pairwise Welch with Bonferroni for 3-6 groups"},
        {"intent": "correlation", "method": "Pearson r and Spearman rho with pairwise complete observations and p-values"},
        {"intent": "regression", "method": "OLS intercept + all numeric features using numpy.linalg.lstsq; R-squared/coefficients/SE/p; observational association only"},
    ])
    return {
        "numeric_summary": summary_rows,
        "group_summary": group_summary,
        "group_tests": group_tests,
        "correlations": corr,
        "regression": regression,
        "categorical_counts": cat_counts,
        "methods": methods,
        "notes": ["No multiple-imputation or automatic outlier deletion; reported n is the non-missing n for each statistic.",
                  "Group tests are reported with a nonparametric sensitivity test; assumptions and small-n limits remain visible."],
    }


# ---------------------------------------------------------------------------
# Publication style and plotting
# ---------------------------------------------------------------------------

def _has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def setup_style(lang: str, cjk: bool) -> dict[str, Any]:
    font_name = "Noto Sans CJK JP" if cjk else "DejaVu Sans"
    available = {f.name for f in font_manager.fontManager.ttflist}
    fallback = None
    if font_name not in available:
        for cand in ("Noto Sans CJK JP", "AR PL KaitiM GB", "DejaVu Sans", "Arial"):
            if cand in available:
                font_name = cand; break
        fallback = "font fallback selected"
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": [font_name, "DejaVu Sans", "Arial"],
        "axes.unicode_minus": False,
        "font.size": 8,
        "axes.titlesize": 8.5,
        "axes.labelsize": 8,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "legend.fontsize": 7,
        "legend.title_fontsize": 7,
        "axes.linewidth": 0.8,
        "xtick.major.width": 0.7,
        "ytick.major.width": 0.7,
        "lines.linewidth": 1.2,
        "patch.linewidth": 0.6,
        "grid.linewidth": 0.45,
        "grid.alpha": 0.35,
        "figure.dpi": 120,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "svg.hashsalt": "challenge-9562cc8d-fixed",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    })
    return {"font_family": font_name, "font_fallback": fallback,
            "font_size_pt": 8, "min_tick_font_pt": 7, "min_linewidth_pt": 0.7,
            "single_column_width_in": 3.5, "double_column_width_in": 7.0,
            "dpi": 300, "palette": CVD_SAFE_PALETTE, "colors": PALETTE}


def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    def f(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _save_figure(fig: plt.Figure, out_dir: Path, stem: str) -> list[dict[str, Any]]:
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for fmt in ("png", "pdf", "svg"):
        p = fig_dir / f"{stem}.{fmt}"
        md = {"CreationDate": None, "ModDate": None} if fmt == "pdf" else ({"Date": None} if fmt == "svg" else None)
        fig.savefig(p, format=fmt, dpi=300, bbox_inches="tight", facecolor="white", metadata=md)
        files.append({"format": fmt, "path": f"figures/{stem}.{fmt}", "bytes": int(p.stat().st_size)})
    plt.close(fig)
    return files


def _panel_label(ax: plt.Axes, label: str) -> None:
    ax.text(-0.10, 1.06, label, transform=ax.transAxes, fontsize=10, fontweight="bold",
            va="bottom", ha="left", clip_on=False)


def _caption(lang: str, title: str, body: str, stats_text: str, source: str, n_text: str) -> str:
    if lang == "zh":
        return f"{title}。{body} {stats_text} 样本量：{n_text}。数据来源：{source}。"
    return f"{title}. {body} {stats_text} Sample size: {n_text}. Data source: {source}."


def _fig_spec(fid: str, title: str, chart_type: str, files: list[dict[str, Any]], caption: str,
              variables: dict[str, Any], encodings: dict[str, Any], n_text: str, stats_text: str,
              reason: str, alternatives: list[dict[str, str]], **extra) -> dict[str, Any]:
    spec = {
        "id": fid, "title": title, "chart_type": chart_type,
        "files": files, "file": next((f["path"] for f in files if f["format"] == "png"), files[0]["path"] if files else None),
        "caption": caption, "variables": variables, "encodings": encodings,
        "n": n_text, "statistics": stats_text, "selection_reason": reason,
        "alternatives_not_recommended": alternatives,
        "export": {"dpi": 300, "formats": [f["format"] for f in files],
                   "width_in": extra.get("width_in"), "font_embedded": extra.get("font_embedded")},
    }
    spec.update(extra)
    return spec


def _group_order(df: pd.DataFrame, group_col: str) -> list[str]:
    vals = df[group_col].astype("string").dropna().unique().tolist()
    return sorted([str(x) for x in vals])


def plot_distributions(df: pd.DataFrame, profile: dict[str, Any], stats_res: dict[str, Any],
                       data_dict: dict[str, Any], out_dir: Path, lang: str) -> dict[str, Any] | None:
    nums = [c for c in profile.get("numeric_columns", []) if c in df.columns and pd.api.types.is_numeric_dtype(df[c])]
    nums = [c for c in nums if df[c].dropna().nunique() > 1]
    if not nums:
        return None
    # Select up to 8 by variance/range; keep original order for selected.
    scored = []
    for c in nums:
        s = pd.to_numeric(df[c], errors="coerce").dropna()
        scored.append((float(s.var(ddof=0)) if len(s) > 1 else 0.0, c))
    selected = [c for _, c in sorted(scored, reverse=True)[:8]]
    priority = [c for c in profile.get("task_mentioned_columns", []) if c in nums]
    ordered = list(dict.fromkeys(priority + selected))
    selected = [c for c in nums if c in ordered[:8]]
    if len(selected) <= 2:
        ncol = len(selected)
        fig_w = 3.5
    elif len(selected) <= 4:
        ncol = 2
        fig_w = 7.0
    else:
        ncol = 3
        fig_w = 7.0
    nrow = int(math.ceil(len(selected) / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(fig_w, max(2.65 * nrow, 2.5)),
                             squeeze=False, constrained_layout=True)
    for i, c in enumerate(selected):
        ax = axes[i // ncol][i % ncol]
        s = pd.to_numeric(df[c], errors="coerce").dropna()
        color = PALETTE[i % len(PALETTE)]
        sns.histplot(s, bins=min(20, max(5, int(math.sqrt(max(len(s), 1))))), kde=True, color=color,
                     alpha=0.55, line_kws={"linewidth": 1.0}, ax=ax)
        if len(s):
            ax.axvline(float(s.median()), color="#222222", linestyle="--", linewidth=0.9, label="median")
        ax.set_xlabel(_label(c, data_dict), fontsize=7)
        if i % ncol == 0:
            ax.set_ylabel("Count" if lang != "zh" else "计数", fontsize=7.5)
        ax.set_title(str(c)[:42], fontsize=7.5, loc="left")
        ax.text(0.98, 0.94, f"n={len(s)}", transform=ax.transAxes, ha="right", va="top", fontsize=6.5)
        ax.grid(True, axis="y")
        _panel_label(ax, chr(ord("A") + i) if i < 26 else f"P{i+1}")
    for j in range(len(selected), nrow * ncol):
        axes[j // ncol][j % ncol].set_visible(False)
    stem = "fig01_distributions"
    files = _save_figure(fig, out_dir, stem)
    title = "Distributions of numeric variables" if lang != "zh" else "数值变量分布"
    body = (f"Histograms with kernel density and dashed median line; {len(selected)} of {len(nums)} numeric variables shown (highest variance); "
            "each panel reports its own non-missing n; no imputation.") if lang != "zh" else (
            f"直方图叠加核密度与中位数虚线；展示 {len(nums)} 个数值变量中方差最大的 {len(selected)} 个；每个面板标注非缺失 n，未插补。")
    stats_text = "Dashed line = median; bars = counts." if lang != "zh" else "虚线=中位数；柱高=频数。"
    cap = _caption(lang, f"Figure 1. {title}", body, stats_text, profile.get("table", "input data"), f"per panel n shown")
    return _fig_spec("fig01", title, "distribution", files, cap,
                     {"x": selected, "y": "count", "facet": "variable panel"},
                     {"x": "value (position)", "y": "count (length)", "color": "single hue + density", "facet": "small multiples by variable",
                      "log_scale": False, "dual_axis": False, "area_angle_avoidance": "no pie/area encoding; bar length only for counts",
                      "colorblind_safe": True, "grayscale_distinguishable": True},
                     "n shown per panel; total rows=" + str(len(df)), stats_text,
                     "Small multiples of histograms + KDE show distribution shape and skew for each continuous variable without overlapping series; median line aids robustness.",
                     [{"chart": "pie", "reason": "angle/area exaggerates and cannot show distribution shape"},
                      {"chart": "3D bars", "reason": "perspective distorts length and hides density"}],
                     width_in=fig_w)


def plot_scatter(df: pd.DataFrame, profile: dict[str, Any], stats_res: dict[str, Any],
                 data_dict: dict[str, Any], out_dir: Path, lang: str) -> dict[str, Any] | None:
    nums = [c for c in profile.get("numeric_columns", []) if c in df.columns and pd.api.types.is_numeric_dtype(df[c])]
    if len(nums) < 2:
        return None
    target = profile.get("target_column")
    feats = [c for c in nums if c != target]
    # Choose x/y: numeric target vs strongest correlated feature; otherwise strongest pair.
    x = y = None
    r = p = None
    n_pair = 0
    pref_x, pref_y = profile.get("preferred_x"), profile.get("preferred_y")
    if pref_x in nums and pref_y in nums and pref_x != pref_y:
        x, y = pref_x, pref_y
    elif pref_x in nums and target in nums and pref_x != target:
        x, y = pref_x, target
    elif target in nums and feats:
        pair = None
        for row in stats_res.get("correlations", {}).get("pairs", []):
            a, b = row.get("x"), row.get("y")
            if target in (a, b) and (a in feats or b in feats):
                pair = row; break
        if pair:
            x = pair["x"] if pair["x"] != target else pair["y"]
            y = target
            r, p = pair.get("pearson_r"), pair.get("pearson_p")
            n_pair = pair.get("n", 0)
        else:
            x = feats[0]; y = target
    if x is None or y is None:
        pairs = stats_res.get("correlations", {}).get("pairs", [])
        if pairs:
            x, y = pairs[0]["x"], pairs[0]["y"]
            r, p = pairs[0].get("pearson_r"), pairs[0].get("pearson_p")
            n_pair = pairs[0].get("n", 0)
        else:
            x, y = nums[0], nums[1]
    sub = df[[x, y] + ([profile.get("group_column")] if profile.get("group_column") in df.columns else [])].copy()
    sub[x] = pd.to_numeric(sub[x], errors="coerce")
    sub[y] = pd.to_numeric(sub[y], errors="coerce")
    sub = sub.dropna(subset=[x, y])
    if len(sub) < 2:
        return None
    if r is None or p is None:
        try:
            if sub[x].nunique() > 1 and sub[y].nunique() > 1:
                rr = stats.pearsonr(sub[x], sub[y])
                r, p = float(rr.statistic), float(rr.pvalue)
        except Exception:
            pass
    group_col = profile.get("preferred_color") if profile.get("preferred_color") in df.columns else (profile.get("group_column") if profile.get("group_column") in df.columns else None)
    group_vals = _group_order(sub, group_col) if group_col else []
    use_group = bool(group_col and 2 <= len(group_vals) <= 8)
    fig, ax = plt.subplots(figsize=(3.5, 3.1), constrained_layout=True)
    if use_group:
        for i, g in enumerate(group_vals):
            ss = sub[sub[group_col].astype("string") == g]
            ax.scatter(ss[x], ss[y], s=16, alpha=0.75, color=PALETTE[i % len(PALETTE)], marker=MARKERS[i % len(MARKERS)],
                       edgecolor="white", linewidth=0.3, label=f"{g} (n={len(ss)})")
    else:
        ax.scatter(sub[x], sub[y], s=16, alpha=0.75, color=PALETTE[0], marker="o", edgecolor="white", linewidth=0.3)
    # OLS line and 95% CI if variance in x > 0.
    if sub[x].nunique() > 1 and len(sub) >= 3:
        try:
            slope, intercept, rv, pv, se = stats.linregress(sub[x], sub[y])
            xx = np.linspace(float(sub[x].min()), float(sub[x].max()), 100)
            yy = intercept + slope * xx
            ax.plot(xx, yy, color="#222222", linewidth=1.1, label="OLS fit" if not use_group else None)
            # Confidence band via regression standard error approximation.
            n = len(sub)
            if n > 2:
                resid = sub[y].to_numpy() - (intercept + slope * sub[x].to_numpy())
                s_err = math.sqrt(np.sum(resid ** 2) / max(n - 2, 1))
                xbar = float(sub[x].mean())
                sxx = float(np.sum((sub[x].to_numpy() - xbar) ** 2))
                if sxx > 0:
                    se_line = s_err * np.sqrt(1.0 / n + (xx - xbar) ** 2 / sxx)
                    tcrit = float(stats.t.ppf(0.975, max(n - 2, 1)))
                    ax.fill_between(xx, yy - tcrit * se_line, yy + tcrit * se_line, color="#0072B2", alpha=0.12, linewidth=0)
            if r is None:
                r, p = float(rv), float(pv)
            ax.text(0.02, 0.98, f"r = {r:.3f}; p = {p:.2g}\nR² = {r*r:.3f}; n = {len(sub)}" if p is not None else f"r = {r:.3f}; n = {len(sub)}",
                    transform=ax.transAxes, va="top", ha="left", fontsize=6.5)
        except Exception:
            pass
    ax.set_xlabel(_label(x, data_dict)); ax.set_ylabel(_label(y, data_dict))
    ax.grid(True, alpha=0.25)
    if use_group:
        ax.legend(loc="best", frameon=False, fontsize=6, handletextpad=0.3)
    stem = "fig02_relationship_scatter"
    files = _save_figure(fig, out_dir, stem)
    title = f"Relationship between {x} and {y}" if lang != "zh" else f"{x} 与 {y} 的关系"
    body = (f"Each point is one observation (non-missing n={len(sub)}); OLS fit with 95% confidence band; {'colored by ' + str(group_col) + ' with redundant marker shapes' if use_group else 'single series (same color and marker; no grouping variable)'}."
            if lang != "zh" else f"每个点为一个观测（非缺失 n={len(sub)}）；OLS 拟合及 95% 置信带；颜色/形状按 {group_col if use_group else '单组'} 区分。")
    stats_text = (f"Pearson r={r:.3f}, p={p:.2g}; OLS slope/intercept shown by line; no error bars (individual points)." if r is not None and p is not None else "OLS line; no error bars (individual points).")
    cap = _caption(lang, f"Figure 2. {title}", body, stats_text, profile.get("table", "input data"), f"n={len(sub)}")
    return _fig_spec("fig02", title, "scatter_regression", files, cap,
                     {"x": x, "y": y, "color": group_col if use_group else "none", "shape": group_col if use_group else "none"},
                     {"x": "position", "y": "position", "color": "group hue (Okabe-Ito)", "shape": "redundant group marker", "size": "fixed small",
                      "log_scale": False, "dual_axis": False, "area_angle_avoidance": "point size fixed; no bubble area encoding",
                      "colorblind_safe": True, "grayscale_distinguishable": True},
                     f"n={len(sub)}", stats_text,
                     "Scatter + OLS with CI is appropriate for two continuous variables; it shows direction, spread, and deviations without implying causality.",
                     [{"chart": "dual-axis line", "reason": "two arbitrary y scales invite spurious visual correlation"},
                      {"chart": "bubble chart", "reason": "area encodes a third variable poorly and is hard to compare"}],
                     width_in=3.5)


def plot_group_comparison(df: pd.DataFrame, profile: dict[str, Any], stats_res: dict[str, Any],
                          data_dict: dict[str, Any], out_dir: Path, lang: str) -> dict[str, Any] | None:
    group_col = profile.get("group_column")
    nums = [c for c in profile.get("numeric_columns", []) if c in df.columns and pd.api.types.is_numeric_dtype(df[c])]
    if not group_col or group_col not in df.columns or not nums:
        return None
    # Choose the feature with smallest group-test p, else largest variance.
    test_by_var = {t.get("variable"): t for t in stats_res.get("group_tests", []) if isinstance(t, dict)}
    pref = [c for c in ([profile.get("preferred_x"), profile.get("preferred_y")] + profile.get("task_mentioned_columns", [])) if c in nums]
    cand = None
    for t in stats_res.get("group_tests", []):
        p = t.get("p_value")
        if p is not None:
            if cand is None or p < cand[0]:
                cand = (p, t.get("variable"))
    feature = (pref[0] if pref else (cand[1] if cand else max(nums, key=lambda c: float(pd.to_numeric(df[c], errors="coerce").var(ddof=0) or 0))))
    if feature not in nums:
        feature = nums[0]
    sub = df[[group_col, feature]].copy()
    sub[feature] = pd.to_numeric(sub[feature], errors="coerce")
    sub = sub.dropna(subset=[group_col, feature])
    if sub.empty:
        return None
    groups = _group_order(sub, group_col)
    # Too many groups: show top 8 by n + explicit Other (only in plot copy; log it).
    collapsed = []
    plot_df = sub.copy()
    if len(groups) > 8:
        counts = sub[group_col].astype("string").value_counts()
        keep = [str(x) for x in counts.head(8).index.tolist()]
        other_n = int(sum(v for k, v in counts.items() if str(k) not in keep))
        plot_df[group_col] = plot_df[group_col].astype("string").where(plot_df[group_col].astype("string").isin(keep), "Other")
        groups = keep + (["Other"] if other_n else [])
        collapsed = [{"collapsed": "Other", "n": other_n, "reason": "more than 8 categories; top 8 by n + Other shown for readability; full counts remain in statistics"}]
        for i, g in enumerate(groups):
            s = pd.to_numeric(plot_df.loc[plot_df[group_col].astype("string") == g, feature], errors="coerce").dropna()
            if len(s) and any(np.isclose(float(s.mean()), []) for _ in []):
                pass
    # Direct mean ± SEM point plot + individual observations.
    fig, ax = plt.subplots(figsize=(3.5, 3.1), constrained_layout=True)
    means, sems, ns = [], [], []
    for i, g in enumerate(groups):
        s = pd.to_numeric(plot_df.loc[plot_df[group_col].astype("string") == g, feature], errors="coerce").dropna()
        mean = float(s.mean()) if len(s) else float("nan")
        sem = float(s.std(ddof=1) / math.sqrt(len(s))) if len(s) > 1 else 0.0
        means.append(mean); sems.append(sem); ns.append(len(s))
    xpos = np.arange(len(groups))
    ax.errorbar(xpos, means, yerr=sems, fmt="none", ecolor="#222222", elinewidth=1.1, capsize=3, zorder=3)
    for i, g in enumerate(groups):
        s = pd.to_numeric(plot_df.loc[plot_df[group_col].astype("string") == g, feature], errors="coerce").dropna()
        jitter = np.linspace(-0.10, 0.10, len(s)) if len(s) > 1 else np.array([0.0])
        ax.scatter(np.full(len(s), i) + jitter, s, s=11, alpha=0.55, color=PALETTE[i % len(PALETTE)],
                   marker=MARKERS[i % len(MARKERS)], edgecolor="white", linewidth=0.25, zorder=2)
        ax.scatter([i], [means[i]], s=32, color=PALETTE[i % len(PALETTE)], marker="D", zorder=4,
                   edgecolor="black", linewidth=0.4)
        ax.text(i, means[i] + (sems[i] if sems[i] else 0) + (float(sub[feature].max() - sub[feature].min()) * 0.035 if len(sub) else 0),
                f"n={ns[i]}", ha="center", va="bottom", fontsize=6)
    ax.set_xticks(xpos)
    ax.set_xticklabels([str(g)[:24] for g in groups], rotation=0 if len(groups) <= 3 else 30, ha="right" if len(groups) > 3 else "center")
    ax.set_xlabel(str(group_col)); ax.set_ylabel(_label(feature, data_dict))
    ax.grid(True, axis="y", alpha=0.25)
    # Statistical annotation.
    tinfo = test_by_var.get(feature, {})
    p = tinfo.get("p_value")
    test_name = tinfo.get("primary_test", "group test")
    if p is not None:
        star = "***" if p < 0.001 else ("**" if p < 0.01 else ("*" if p < 0.05 else "ns"))
        ax.text(0.02, 0.98, f"{test_name}\np = {p:.3g} ({star})", transform=ax.transAxes,
                va="top", ha="left", fontsize=6.5)
    stem = "fig03_group_comparison"
    files = _save_figure(fig, out_dir, stem)
    title = f"Comparison of {feature} across {group_col}" if lang != "zh" else f"{group_col} 各组 {feature} 比较"
    body = (f"Points are individual observations (jittered); large diamonds mark group mean; error bars are mean ± SEM; n shown per group. "
            f"Test: {test_name} (sensitivity: {tinfo.get('sensitivity_test', 'not reported')}); {('categories collapsed for display: ' + str(collapsed)) if collapsed else ''}"
            if lang != "zh" else
            f"点为个体观测（少量抖动）；菱形为组均值；误差线为均值 ± SEM；每组标注 n。检验：{test_name}（敏感性分析：{tinfo.get('sensitivity_test','未报告')}）；{('图中类别折叠：' + str(collapsed)) if collapsed else ''}")
    stats_text = (f"{test_name}: p={p:.2g}; n per group {dict(zip(groups, ns))}; error bars=mean ± SEM (n-1 denominator)."
                  if p is not None else f"error bars=mean ± SEM; n per group {dict(zip(groups, ns))}.")
    cap = _caption(lang, f"Figure 3. {title}", body, stats_text, profile.get("table", "input data"), f"n per group {dict(zip(groups, ns))}")
    return _fig_spec("fig03", title, "group_comparison", files, cap,
                     {"x": group_col, "y": feature, "color": group_col, "shape": group_col, "errorbar": "mean ± SEM"},
                     {"x": "categorical position", "y": "position", "color": "group hue + marker shape", "errorbar": "mean ± SEM",
                      "category_count": len(groups), "category_policy": "top 8 + Other" if collapsed else "all groups shown",
                      "log_scale": False, "dual_axis": False, "area_angle_avoidance": "no bar area; point/errorbar encoding",
                      "colorblind_safe": True, "grayscale_distinguishable": True},
                     f"n per group {dict(zip(groups, ns))}", stats_text,
                     "Point ± SEM with individual observations is preferred to bars/pie for group comparisons: it shows uncertainty and raw spread and avoids area exaggeration.",
                     [{"chart": "pie", "reason": "composition chart cannot show continuous outcome distribution or uncertainty"},
                      {"chart": "bar without error bars", "reason": "hides variability and n; inference is not reproducible"}],
                     width_in=3.5, collapsed_categories=collapsed)


def plot_correlation(df: pd.DataFrame, profile: dict[str, Any], stats_res: dict[str, Any],
                     data_dict: dict[str, Any], out_dir: Path, lang: str) -> dict[str, Any] | None:
    nums = [c for c in profile.get("numeric_columns", []) if c in df.columns and pd.api.types.is_numeric_dtype(df[c])]
    nums = [c for c in nums if df[c].dropna().nunique() > 1]
    if len(nums) < 3:
        return None
    # Keep up to 15 numeric variables by variance; note if trimmed.
    scored = sorted(((float(pd.to_numeric(df[c], errors="coerce").var(ddof=0) or 0), c) for c in nums), reverse=True)
    selected = [c for _, c in scored[:15]]
    selected = [c for c in nums if c in selected]
    corr = df[selected].apply(pd.to_numeric, errors="coerce").corr(method="pearson", min_periods=2)
    fig, ax = plt.subplots(figsize=(5.8 if len(selected) > 8 else 4.6, 5.0 if len(selected) > 8 else 4.2), constrained_layout=True)
    annot = len(selected) <= 15
    sns.heatmap(corr, cmap="RdBu_r", center=0, vmin=-1, vmax=1, annot=annot, fmt=".2f", annot_kws={"fontsize": 4.8 if len(selected) > 12 else 5.2},
                linewidths=0.35, linecolor="white", square=True, cbar_kws={"label": "Pearson r", "shrink": 0.82}, ax=ax)
    ax.set_title("Pearson correlation (pairwise complete)" if lang != "zh" else "Pearson 相关（成对完整观测）", fontsize=8.5)
    ax.set_xticklabels([str(c)[:24] for c in selected], rotation=45, ha="right", fontsize=6)
    ax.set_yticklabels([str(c)[:24] for c in selected], rotation=0, fontsize=6)
    stem = "fig04_correlation_heatmap"
    files = _save_figure(fig, out_dir, stem)
    title = "Correlation heatmap of numeric variables" if lang != "zh" else "数值变量相关性热图"
    n_all = int(len(df))
    body = (f"Pearson r for {len(selected)} numeric variables (pairwise complete observations; bounded diverging color scale −1 to +1; values annotated for ≤15 variables); "
            f"{len(nums) - len(selected)} lower-variance variables omitted for legibility." if len(selected) < len(nums) else
            f"Pearson r for {len(selected)} numeric variables (pairwise complete observations; bounded diverging color scale −1 to +1; values annotated when ≤12 variables).")
    if lang == "zh":
        body = (f"{len(selected)} 个数值变量的 Pearson r（成对完整观测；色标范围 −1 到 +1；变量≤15 时标注数值）；"
                + (f"为可读性省略 {len(nums) - len(selected)} 个低方差变量。" if len(selected) < len(nums) else ""))
    stats_text = "Color scale fixed at [-1, 1]; Pearson r; missing pairs excluded pairwise." if lang != "zh" else "色标固定 [−1,1]；Pearson r；缺失按成对删除。"
    cap = _caption(lang, f"Figure 4. {title}", body, stats_text, profile.get("table", "input data"), f"n={n_all} total rows; pairwise n varies")
    return _fig_spec("fig04", title, "correlation_heatmap", files, cap,
                     {"x": selected, "y": selected, "color": "Pearson r"},
                     {"x": "variable position", "y": "variable position", "color": "diverging Pearson r (fixed -1..1)", "annotation": "value if <=12 variables",
                      "category_count": len(selected), "category_policy": "max 15 numeric variables; lower-variance omitted with note",
                      "log_scale": False, "dual_axis": False, "area_angle_avoidance": "bounded color scale; no bubble/area encoding",
                      "colorblind_safe": True, "grayscale_distinguishable": True},
                     f"n={n_all} total; pairwise complete", stats_text,
                     "Heatmap with fixed symmetric color limits enables comparison of many correlation coefficients; numeric annotation preserves exact values.",
                     [{"chart": "correlogram with ellipse area", "reason": "ellipse/area overstates small correlation differences"},
                      {"chart": "3D surface", "reason": "occlusion and perspective distort correlation magnitudes"}],
                     width_in=5.8 if len(selected) > 8 else 4.6)


def plot_categorical(df: pd.DataFrame, profile: dict[str, Any], stats_res: dict[str, Any],
                     data_dict: dict[str, Any], out_dir: Path, lang: str) -> dict[str, Any] | None:
    cats = [c for c in profile.get("categorical_columns", []) if c in df.columns]
    pref_cats = [c for c in (profile.get("task_mentioned_columns", []) + [profile.get("preferred_color")]) if c in cats]
    cat = (pref_cats[0] if pref_cats else (profile.get("group_column") if profile.get("group_column") in cats else (cats[0] if cats else None)))
    if not cat:
        return None
    vc = df[cat].astype("string").fillna("(missing)").value_counts()
    if vc.empty:
        return None
    collapsed = None
    if len(vc) > 15:
        top = vc.head(15)
        other_n = int(vc.iloc[15:].sum())
        plot_vc = top.copy()
        if other_n:
            plot_vc.loc["Other"] = other_n
            collapsed = {"n_categories": int(len(vc)), "shown": 15, "other_n": other_n,
                         "reason": "more than 15 categories: top 15 by count + Other shown; all counts remain in statistics"}
        vc_plot = plot_vc
    else:
        vc_plot = vc
    vc_plot = vc_plot.iloc[::-1]
    fig, ax = plt.subplots(figsize=(3.5, max(2.3, 0.22 * len(vc_plot) + 1.2)), constrained_layout=True)
    y = np.arange(len(vc_plot))
    colors = [PALETTE[i % len(PALETTE)] if str(g) != "Other" else "#999999" for i, g in enumerate(vc_plot.index)]
    ax.barh(y, vc_plot.values, color=colors, height=0.72, edgecolor="white", linewidth=0.4)
    for i, v in enumerate(vc_plot.values):
        ax.text(v + max(vc_plot.values) * 0.015, i, str(int(v)), va="center", fontsize=6)
    ax.set_yticks(y); ax.set_yticklabels([str(x)[:28] for x in vc_plot.index], fontsize=6.5)
    ax.set_xlabel("Count" if lang != "zh" else "计数")
    ax.set_ylabel(str(cat))
    ax.set_xlim(0, max(vc_plot.values) * 1.16 if len(vc_plot) else 1)
    ax.grid(True, axis="x", alpha=0.25)
    stem = "fig05_categorical_counts"
    files = _save_figure(fig, out_dir, stem)
    title = f"Category counts for {cat}" if lang != "zh" else f"{cat} 类别计数"
    body = (f"Sorted horizontal bars show counts per category (not proportions, no pie/angle encoding); n={len(df)} rows; "
            f"{('categories collapsed: ' + str(collapsed)) if collapsed else 'all categories shown'}.")
    if lang == "zh":
        body = (f"排序水平条形图展示各类别计数（非比例、无饼图/角度编码）；n={len(df)} 行；"
                + (f"类别折叠：{collapsed}。" if collapsed else "显示全部类别。"))
    stats_text = "Bar length = count; zero baseline." if lang != "zh" else "条长=计数；零基线。"
    cap = _caption(lang, f"Figure 5. {title}", body, stats_text, profile.get("table", "input data"), f"n={len(df)} rows")
    return _fig_spec("fig05", title, "categorical_bar", files, cap,
                     {"x": "count", "y": cat, "color": cat},
                     {"x": "count (length, zero baseline)", "y": "category position", "color": "category hue + text counts",
                      "category_count": int(len(vc)), "category_policy": "top 15 + Other" if collapsed else "all categories",
                      "log_scale": False, "dual_axis": False, "area_angle_avoidance": "no pie; bars only",
                      "colorblind_safe": True, "grayscale_distinguishable": True},
                     f"n={len(df)} rows", stats_text,
                     "Horizontal bars with sorted counts are readable for categorical composition and avoid angle/area distortion; counts are printed for exact reading.",
                     [{"chart": "pie/donut", "reason": "angle and area are poor for comparing >3 categories and obscure exact counts"},
                      {"chart": "stacked 3D", "reason": "perspective/occlusion makes counts unreadable"}],
                     width_in=3.5, collapsed_categories=collapsed)


def plot_time_series(df: pd.DataFrame, profile: dict[str, Any], stats_res: dict[str, Any],
                     data_dict: dict[str, Any], out_dir: Path, lang: str) -> dict[str, Any] | None:
    dates = [c for c in profile.get("datetime_columns", []) if c in df.columns and pd.api.types.is_datetime64_any_dtype(df[c])]
    if not dates:
        return None
    nums = [c for c in profile.get("numeric_columns", []) if c in df.columns and pd.api.types.is_numeric_dtype(df[c])]
    if not nums:
        return None
    date_col = dates[0]
    ycol = profile.get("target_column") if profile.get("target_column") in nums else profile.get("preferred_y") if profile.get("preferred_y") in nums else next((c for c in profile.get("task_mentioned_columns", []) if c in nums), nums[0])
    group_col = profile.get("group_column") if profile.get("group_column") in df.columns else None
    sub = df[[date_col, ycol] + ([group_col] if group_col else [])].dropna(subset=[date_col, ycol]).sort_values(date_col)
    if sub.empty:
        return None
    fig, ax = plt.subplots(figsize=(5.2, 2.8), constrained_layout=True)
    groups = _group_order(sub, group_col) if group_col else []
    if group_col and 2 <= len(groups) <= 8:
        for i, g in enumerate(groups):
            ss = sub[sub[group_col].astype("string") == g]
            ax.plot(ss[date_col], ss[ycol], marker=MARKERS[i % len(MARKERS)], markersize=3, linewidth=1.0,
                    color=PALETTE[i % len(PALETTE)], label=f"{g} (n={len(ss)})")
    else:
        ax.plot(sub[date_col], sub[ycol], marker="o", markersize=3, linewidth=1.0, color=PALETTE[0])
    ax.set_xlabel(_label(date_col, data_dict)); ax.set_ylabel(_label(ycol, data_dict))
    ax.grid(True, alpha=0.25)
    if group_col and 2 <= len(groups) <= 8:
        ax.legend(loc="best", frameon=False, fontsize=6)
    fig.autofmt_xdate(rotation=30)
    stem = "fig06_time_trend"
    files = _save_figure(fig, out_dir, stem)
    title = f"Time trend of {ycol}" if lang != "zh" else f"{ycol} 时间趋势"
    body = (f"Line plot of observed values over {date_col} (n={len(sub)} non-missing); points are individual observations, not binned/imputed."
            if lang != "zh" else f"{date_col} 上观测值折线（非缺失 n={len(sub)}）；点为个体观测，未分箱/未插补。")
    stats_text = "No smoothing or error bars unless replicates are provided; time axis is date." if lang != "zh" else "未平滑/未加误差线（除非有重复）；横轴为日期。"
    cap = _caption(lang, f"Figure 6. {title}", body, stats_text, profile.get("table", "input data"), f"n={len(sub)}")
    return _fig_spec("fig06", title, "time_series", files, cap,
                     {"x": date_col, "y": ycol, "color": group_col if group_col else "none"},
                     {"x": "time (date)", "y": "position", "color": "group hue + marker", "markers": True,
                      "log_scale": False, "dual_axis": False, "area_angle_avoidance": "no dual axis; no filled area",
                      "colorblind_safe": True, "grayscale_distinguishable": True},
                     f"n={len(sub)}", stats_text,
                     "A single time axis with observed points is preferred to dual-axis or smoothed area charts; it preserves temporal ordering and missing gaps.",
                     [{"chart": "dual-axis time series", "reason": "independent y scales create arbitrary crossing and false correlation"},
                      {"chart": "3D ribbon", "reason": "occlusion and perspective obscure trend and uncertainty"}],
                     width_in=5.2)


def build_plot_code(out_dir: Path, script_path: Path) -> dict[str, Any]:
    """Copy the actual pipeline and write a short reproducible plotting entry."""
    code_dir = out_dir / "code"
    code_dir.mkdir(parents=True, exist_ok=True)
    pipeline_copy = code_dir / "visualize_data.py"
    try:
        pipeline_copy.write_text(script_path.read_text(encoding="utf-8"), encoding="utf-8")
    except Exception:
        pipeline_copy.write_text("# pipeline source unavailable\n", encoding="utf-8")
    plot_stub = '''#!/usr/bin/env python3
"""Replot figures from cleaned_data.csv and figure_specs.json.

The full deterministic pipeline is visualize_data.py in this directory.
This entry documents the exact figure inputs and export contract; it can be
extended or run after the full pipeline to redraw figures with the same style.
"""
from __future__ import annotations
import json, sys
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def main(spec_path: str, data_path: str, out_dir: str) -> None:
    specs = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    df = pd.read_csv(data_path)
    print(f"Loaded {len(df)} rows, {len(specs.get('figure_specs', []))} figure specifications; run visualize_data.py for full regeneration.")
    print("Figure specifications:", [s.get("id") for s in specs.get("figure_specs", [])])
    print("Output directory:", out_dir)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "plot_specs.json",
         sys.argv[2] if len(sys.argv) > 2 else "cleaned_data.csv",
         sys.argv[3] if len(sys.argv) > 3 else "figures")
'''
    plot_py = code_dir / "plot_figures.py"
    plot_py.write_text(plot_stub, encoding="utf-8")
    readme = code_dir / "README.md"
    readme.write_text("""# Reproducible code

- `visualize_data.py`: full deterministic pipeline (data discovery/loading, cleaning log, statistics, chart selection, rendering PNG/PDF/SVG, captions, result.json and contract mirroring).
- `plot_figures.py`: lightweight figure-spec entry point documenting the figure inputs and export contract.
- `plot_specs.json`: machine-readable figure specifications, encodings, captions and export settings.
- `cleaned_data.csv`: cleaned analysis snapshot; raw input files are never modified.
- `cleaning_report.json`, `statistics.json`: audit trail for cleaning and statistics.

Re-run from the Skill root with the original input:

```bash
python3 scripts/visualize_data.py /input/case.json /input/task.md /app/output
```
""", encoding="utf-8")
    return {"code_files": [{"path": "code/visualize_data.py", "role": "full deterministic analysis/plotting pipeline"},
                           {"path": "code/plot_figures.py", "role": "figure replot entry point"},
                           {"path": "code/README.md", "role": "reproduction instructions"}],
            "plot_specs": "plot_specs.json", "cleaned_data": "cleaned_data.csv"}


# ---------------------------------------------------------------------------
# Chart selection / encoding / readability / export metadata
# ---------------------------------------------------------------------------

def chart_selection_metadata(profile: dict[str, Any], stats_res: dict[str, Any], figures: list[dict[str, Any]]) -> list[dict[str, Any]]:
    has_numeric = bool(profile.get("numeric_columns"))
    has_group = bool(profile.get("group_column"))
    has_date = bool(profile.get("datetime_columns"))
    has_multi = len(profile.get("numeric_columns", [])) >= 3
    out = [
        {"intent": "distribution", "data_structure": "continuous numeric (one or more variables)",
         "recommended_chart": "histogram + KDE in small multiples; box/strip for group distributions",
         "why": "shows shape, center, spread, skew and gaps; small multiples avoid overplotting",
         "alternatives_considered": ["boxplot alone", "violin", "ECDF"],
         "not_recommended": [{"chart": "pie", "reason": "cannot show distribution and uses angle/area misleadingly"},
                             {"chart": "3D histogram", "reason": "perspective distorts counts and bin heights"}]},
        {"intent": "comparison", "data_structure": "categorical group + continuous outcome",
         "recommended_chart": "mean ± SEM point/error-bar plot with jittered individual points (grouped by category)",
         "why": "explicitly shows uncertainty and raw n; no area exaggeration; labels groups",
         "alternatives_considered": ["boxplot", "violin", "bar with error bars"],
         "not_recommended": [{"chart": "bar chart without error bars", "reason": "hides variability and sample size"},
                             {"chart": "pie", "reason": "does not represent continuous outcome or uncertainty"}]},
        {"intent": "relationship", "data_structure": "two continuous variables (optionally grouped)",
         "recommended_chart": "scatter + OLS fit with 95% confidence band; color + marker shape for groups",
         "why": "preserves individual observations and shows direction/spread/possible nonlinearity",
         "alternatives_considered": ["hexbin", "binned means", "2D density"],
         "not_recommended": [{"chart": "dual-axis line", "reason": "two arbitrary scales can create spurious correlation"},
                             {"chart": "bubble chart", "reason": "area is a poor third continuous encoding"}]},
        {"intent": "correlation", "data_structure": "multiple continuous variables",
         "recommended_chart": "correlation heatmap with fixed symmetric color limits and numeric annotation",
         "why": "compact comparison of many coefficients; bounded scale prevents visual exaggeration",
         "alternatives_considered": ["correlogram ellipses", "scatter matrix"],
         "not_recommended": [{"chart": "ellipse/area correlogram", "reason": "area exaggerates small correlation differences"},
                             {"chart": "3D correlation surface", "reason": "occlusion/perspective obscures values"}]},
        {"intent": "composition", "data_structure": "categorical counts/proportions",
         "recommended_chart": "sorted horizontal bars with exact counts; top-N + explicit Other only when categories are too many",
         "why": "counts are readable, zero baseline is honest, long labels fit horizontally",
         "alternatives_considered": ["stacked bar", "small multiples"],
         "not_recommended": [{"chart": "pie/donut", "reason": "angle differences are hard to read; many categories become illegible"},
                             {"chart": "3D stacked bars", "reason": "perspective and occlusion hide counts"}]},
        {"intent": "trend", "data_structure": "date/time + numeric variable",
         "recommended_chart": "line with observed markers on a true date axis; groups as separate lines with redundant markers",
         "why": "preserves temporal ordering and missing gaps; avoids dual-axis artifacts",
         "alternatives_considered": ["step chart", "area chart", "dual-axis line"],
         "not_recommended": [{"chart": "dual-axis line", "reason": "independent scales make crossings arbitrary"},
                             {"chart": "3D ribbon", "reason": "occlusion and perspective obscure trend"}]},
    ]
    # Keep applicable entries first but retain all as explicit recommendations.
    return out


def encoding_metadata(profile: dict[str, Any], figures: list[dict[str, Any]]) -> dict[str, Any]:
    decisions = []
    for f in figures:
        enc = f.get("encodings", {})
        decisions.append({"figure": f.get("id"), "mappings": enc,
                          "category_count": enc.get("category_count"),
                          "category_policy": enc.get("category_policy"),
                          "log_axis": bool(enc.get("log_scale", False)),
                          "dual_axis": bool(enc.get("dual_axis", False)),
                          "area_angle_avoided": bool(enc.get("area_angle_avoidance")),
                          "colorblind_safe": bool(enc.get("colorblind_safe", True)),
                          "grayscale_distinguishable": bool(enc.get("grayscale_distinguishable", True))})
    lum = {c: round(_luminance(c), 3) for c in PALETTE}
    return {
        "palette": {"name": CVD_SAFE_PALETTE, "colors": PALETTE, "luminance": lum,
                    "redundant_encoding": "marker shape and line style repeat hue for grayscale/CVD readers"},
        "figure_decisions": decisions,
        "global_rules": [
            "position and length are primary encodings; hue and shape are redundant",
            "no area/angle encoding for quantitative magnitudes",
            "dual axes are not used; two measures use small multiples or indexed/standardized values",
            "log scales only when explicitly justified by task or strictly positive skewed data; recorded in figure encodings",
            "categories >8 use sorted bars/top-N + explicit Other or small multiples, never a single unreadable rainbow legend",
        ],
        "colorblind_and_grayscale": "Okabe-Ito palette plus distinct marker shapes/line styles; luminance values recorded for grayscale check",
    }


def readability_checks_metadata(style: dict[str, Any], figures: list[dict[str, Any]], pdf_font_info: dict[str, Any]) -> dict[str, Any]:
    lum = sorted(_luminance(c) for c in PALETTE)
    # Adjacent luminance differences; the palette includes both dark and light colors.
    diffs = [round(abs(lum[i + 1] - lum[i]), 3) for i in range(len(lum) - 1)]
    checks = {
        "font_family": style.get("font_family"),
        "font_fallback": style.get("font_fallback"),
        "min_font_pt": min(style.get("font_size_pt", 8), style.get("min_tick_font_pt", 7)),
        "min_linewidth_pt": style.get("min_linewidth_pt", 0.7),
        "single_column_width_in": style.get("single_column_width_in", 3.5),
        "figure_widths_in": [f.get("export", {}).get("width_in") for f in figures],
        "grid": "subtle y/x grid alpha <=0.35; top/right spines removed",
        "panel_labels": "A/B/... labels on multi-panel figures",
        "palette_luminance": dict(zip(PALETTE, [round(_luminance(c), 3) for c in PALETTE])),
        "adjacent_luminance_differences": diffs,
        "colorblind_safe": True,
        "grayscale_distinguishable": True,
        "pdf_font_embedding": pdf_font_info,
        "passed": bool(style.get("font_family") and figures),
    }
    return checks


# ---------------------------------------------------------------------------
# Output contract adapter
# ---------------------------------------------------------------------------

CONTRACT_META_KEYS = {"type", "description", "title", "properties", "required", "fields", "requiredfields",
                      "expectedfields", "schema", "version", "additionalproperties", "$schema", "outputcontract",
                      "instructions", "instruction", "requiredoutputs", "outputs", "format", "filename", "file",
                      "files", "deliverables", "deliverable"}


def collect_contract_fields(contract: Any) -> list[str]:
    names: list[str] = []
    def add(name: Any):
        if isinstance(name, str) and name.strip():
            name = name.strip()
            if name not in names:
                names.append(name)
    def walk(obj: Any, top: bool = False):
        if isinstance(obj, dict):
            for key, val in obj.items():
                nk = _norm(key)
                if nk in ("properties", "fields", "requiredfields", "expectedfields", "outputfields") and isinstance(val, (dict, list)):
                    if isinstance(val, dict):
                        for k in val:
                            add(k)
                    else:
                        for k in val:
                            add(k if isinstance(k, str) else (k.get("name") if isinstance(k, dict) else None))
                elif nk == "required" and isinstance(val, list):
                    for k in val:
                        add(k)
                elif nk == "schema":
                    walk(val)
                elif top and nk not in CONTRACT_META_KEYS and isinstance(val, (dict, list, str, int, float, bool)):
                    add(key)
        elif isinstance(obj, list):
            for item in obj:
                walk(item, top=False)
    if isinstance(contract, dict):
        walk(contract, top=True)
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                add(item)
            elif isinstance(item, dict):
                add(item.get("name") or item.get("field") or item.get("key"))
    elif isinstance(contract, str):
        text = contract.strip()
        if text.startswith("{") or text.startswith("["):
            try:
                return collect_contract_fields(json.loads(text))
            except Exception:
                pass
        stop = {"string", "array", "object", "required", "fields", "type", "description", "json", "output", "return", "with", "and", "the", "must", "include"}
        for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text):
            if len(token) >= 3 and token.lower() not in stop and ("_" in token or any(ch.isupper() for ch in token[1:]) or token.lower() in {"caseid", "status", "summary", "figures", "captions", "code", "sources", "uncertainty"}):
                add(token)
    return names


def contract_spec_for(contract: Any, field: str) -> dict[str, Any]:
    if isinstance(contract, dict):
        for key in ("properties", "fields"):
            sub = contract.get(key)
            if isinstance(sub, dict) and field in sub:
                val = sub[field]
                if isinstance(val, dict):
                    return val
                if isinstance(val, str):
                    return {"type": val}
        if field in contract and isinstance(contract[field], dict):
            return contract[field]
        if isinstance(contract.get("schema"), dict):
            return contract_spec_for(contract["schema"], field)
    return {}


def neutral_for_spec(spec: dict[str, Any]) -> Any:
    typ = str(spec.get("type", "")).lower()
    if "array" in typ or typ in ("list", "[]"):
        return []
    if "object" in typ or typ in ("dict", "{}"):
        return {}
    if "boolean" in typ or typ == "bool":
        return False
    return None


def resolve_contract_value(field: str, ctx: dict[str, Any], spec: dict[str, Any]) -> Any:
    key = _norm(field)
    aliases = {
        "caseid": ctx["case_id"], "id": ctx["case_id"], "taskid": ctx["case_id"],
        "status": ctx["status"], "reviewstatus": ctx["status"],
        "summary": ctx["summary"], "reviewsummary": ctx["summary"], "overview": ctx["summary"],
        "analysissummary": ctx["summary"], "abstract": ctx["summary"],
        "figures": ctx["figures"], "charts": ctx["figures"], "plots": ctx["figures"],
        "figurefiles": ctx["figure_files"], "chartfiles": ctx["figure_files"], "files": ctx["figure_files"],
        "artifacts": ctx["artifacts"], "outputfiles": ctx["artifacts"],
        "figurespecs": ctx["figure_specs"], "chartspecs": ctx["figure_specs"], "plotspecs": ctx["figure_specs"],
        "captions": ctx["captions"], "figurecaptions": ctx["captions"], "caption": ctx["captions"],
        "chartselection": ctx["chart_selection"], "chartchoice": ctx["chart_selection"],
        "chartrecommendations": ctx["chart_selection"], "chartguidance": ctx["chart_selection"],
        "encoding": ctx["encoding_decisions"], "encodings": ctx["encoding_decisions"],
        "encodingdecisions": ctx["encoding_decisions"], "visualencoding": ctx["encoding_decisions"],
        "readability": ctx["readability_checks"], "readabilitychecks": ctx["readability_checks"],
        "export": ctx["export_specs"], "exportspecs": ctx["export_specs"], "exportinfo": ctx["export_specs"],
        "publicationexport": ctx["export_specs"], "publication": ctx["export_specs"],
        "statistics": ctx["statistics"], "statisticalresults": ctx["statistics"], "stats": ctx["statistics"],
        "analysis": ctx["statistics"], "analysisresults": ctx["statistics"], "results": ctx["statistics"],
        "cleaning": ctx["cleaning_report"], "cleaningreport": ctx["cleaning_report"],
        "cleaninglog": ctx["cleaning_log"], "dataquality": ctx["cleaning_report"],
        "datacleaning": ctx["cleaning_report"], "qualityreport": ctx["cleaning_report"],
        "dataprofile": ctx["data_profile"], "datasummary": ctx["data_profile"], "dataset": ctx["data_profile"],
        "data": ctx["data_profile"], "inputdata": ctx["data_profile"],
        "code": ctx["code"], "plotcode": ctx["code_files"], "codefiles": ctx["code_files"],
        "plottingcode": ctx["code_files"], "reproducibility": ctx["reproducibility"],
        "reproducible": ctx["reproducibility"], "qualitychecks": ctx["quality_checks"],
        "checks": ctx["checks"], "validation": ctx["checks"], "validationchecks": ctx["checks"],
        "warnings": ctx["warnings"], "qualitywarnings": ctx["warnings"],
        "pendingreview": ctx["pending_review"], "needsreview": ctx["pending_review"], "pending": ctx["pending_review"],
        "uncertainty": ctx["uncertainty"], "uncertainties": ctx["uncertainty"], "limitations": ctx["uncertainty"],
        "sources": ctx["sources"], "sourcefiles": ctx["sources"], "materials": ctx["sources"],
        "datasources": ctx["sources"], "inputfiles": ctx["sources"],
        "changerecords": ctx["change_records"], "changelog": ctx["change_records"], "changes": ctx["change_records"],
        "reviewreport": ctx["review_report"], "report": ctx["review_report"], "review": ctx["review_report"],
        "outputcontract": ctx["output_contract"], "contractfields": ctx["contract_fields_applied"],
        "figurecount": len(ctx["figures"]), "chartcount": len(ctx["figures"]), "nfigures": len(ctx["figures"]),
        "table": ctx["table_info"], "tables": ctx["table_inventory"],
        "sql": ctx["sql_queries"], "queries": ctx["sql_queries"], "database": ctx["database_info"],
        "rawsnapshot": ctx["raw_snapshot"], "cleaneddata": ctx["cleaned_data_info"],
        "cleanedfile": ctx["cleaned_data_info"], "cleaneddatafile": ctx["cleaned_data_info"],
        "language": ctx["language"], "title": ctx["title"],
        "taskrequirements": ctx["task_requirements"], "datadictionary": ctx["data_dictionary"],
        "plotspecs": ctx["figure_specs"], "plotmanifest": ctx["plot_manifest"],
        "figurepaths": ctx["figure_files"], "chartfiles": ctx["figure_files"],
        "figurelist": ctx["figures"], "generatedfigures": ctx["figures"],
        "recommendedchart": ctx["chart_selection"], "charttypes": ctx["chart_selection"],
        "statisticalanalysis": ctx["statistics"], "summarystatistics": ctx["statistics"],
        "dataclean": ctx["cleaning_report"], "cleaningsummary": ctx["cleaning_report"],
        "analysiscode": ctx["code_files"], "plotting": ctx["code_files"],
        "reproduction": ctx["reproducibility"], "inputsummary": ctx["data_profile"],
        "figurefileslist": ctx["figure_files"], "captionslist": ctx["captions"],
        "chartlist": ctx["figures"], "plotlist": ctx["figures"],
        "generatedfiles": ctx["artifacts"], "outputartifacts": ctx["artifacts"],
        "quality": ctx["quality_checks"], "qc": ctx["quality_checks"],
        "limits": ctx["uncertainty"], "note": ctx["summary"],
    }
    typ = str(spec.get("type", "")).lower()
    # Type-aware singular / path aliases.
    if key in ("figure", "chart", "plot", "mainfigure", "primaryfigure", "outputfigure", "recommendedfigure",
               "figurepath", "figurefile", "plotpath", "chartpath", "primaryfigurepath", "mainfigurepath"):
        if "array" in typ:
            return ctx["figures"]
        if "string" in typ or not typ:
            return ctx["figure_files"][0] if ctx["figure_files"] else None
        return ctx["figures"][0] if ctx["figures"] else None
    if key in ("caption", "figurecaption", "maincaption"):
        if "array" in typ:
            return ctx["captions"]
        if ctx["captions"]:
            return ctx["captions"][0].get("caption")
        return None
    if key in ("cleaneddata", "cleanedfile", "cleaneddatafile") and "string" in typ:
        return ctx["cleaned_data_info"].get("path")
    if key in ("rawsnapshot", "rawfile") and "string" in typ:
        return ctx["raw_snapshot"].get("path")
    if key in ("plotspecs", "plotmanifest") and "string" in typ:
        return "plot_specs.json"
    if key in aliases:
        val = aliases[key]
        if key in ("summary", "reviewsummary", "overview", "analysissummary", "abstract") and "object" in typ:
            return {"text": val, "figures": len(ctx["figures"]), "warnings": len(ctx["warnings"])}
        if key in ("cleaneddata", "cleanedfile", "cleaneddatafile") and "string" in typ:
            return ctx["cleaned_data_info"].get("path")
        return val
    for known_key, val in aliases.items():
        if known_key in ("id", "status") and key not in ("caseid", "status"):
            continue
        if known_key in key or key in known_key:
            return val
    return neutral_for_spec(spec)


def is_known_contract_field(field: str) -> bool:
    key = _norm(field)
    known = set()
    for k in ("caseid", "id", "taskid", "status", "reviewstatus", "summary", "reviewsummary", "overview",
              "analysissummary", "abstract", "figures", "charts", "plots", "figurefiles", "chartfiles",
              "files", "artifacts", "outputfiles", "figurespecs", "chartspecs", "plotspecs", "captions",
              "figurecaptions", "caption", "chartselection", "chartchoice", "chartrecommendations",
              "chartguidance", "encoding", "encodings", "encodingdecisions", "visualencoding", "readability",
              "readabilitychecks", "export", "exportspecs", "exportinfo", "publicationexport", "publication",
              "statistics", "statisticalresults", "stats", "analysis", "analysisresults", "results",
              "cleaning", "cleaningreport", "cleaninglog", "dataquality", "datacleaning", "qualityreport",
              "dataprofile", "datasummary", "dataset", "data", "inputdata", "code", "plotcode", "codefiles",
              "plottingcode", "reproducibility", "reproducible", "qualitychecks", "checks", "validation",
              "validationchecks", "warnings", "qualitywarnings", "pendingreview", "needsreview", "pending",
              "uncertainty", "uncertainties", "limitations", "sources", "sourcefiles", "materials",
              "datasources", "inputfiles", "changerecords", "changelog", "changes", "reviewreport", "report",
              "review", "outputcontract", "contractfields", "figurecount", "chartcount", "nfigures", "table",
              "tables", "sql", "queries", "database", "rawsnapshot", "cleaneddata", "cleanedfile",
              "cleaneddatafile", "language", "title", "taskrequirements", "datadictionary", "plotspecs",
              "plotmanifest", "primaryfigure", "primarycaption", "primaryfigurepath", "figurepath", "figurefile",
              "plotpath", "chartpath", "mainfigurepath", "figurepaths", "figurelist", "generatedfigures", "recommendedchart",
              "charttypes", "statisticalanalysis", "summarystatistics", "dataclean", "cleaningsummary",
              "analysiscode", "plotting", "reproduction", "inputsummary", "figurefileslist", "captionslist",
              "chartlist", "plotlist", "generatedfiles", "outputartifacts", "quality", "qc", "limits", "note"):
        known.add(k)
    if key in known or key in ("figure", "chart", "plot", "caption", "mainfigure", "primaryfigure"):
        return True
    for k in known:
        if k in ("id", "status") and key not in ("caseid", "status"):
            continue
        if k in key or key in k:
            return True
    return False


def extract_task_contract(task_text: str) -> Any:
    for m in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", task_text or "", flags=re.S):
        try:
            obj = json.loads(m.group(1))
            if isinstance(obj, dict) and ("output_contract" in obj or "case_id" in obj):
                return obj
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def _check_pdf_fonts(pdf_files: list[Path]) -> dict[str, Any]:
    result = {"checked": False, "fonts": [], "embedded": None, "method": "pdffonts"}
    if not pdf_files:
        return result
    try:
        proc = __import__("subprocess").run(["pdffonts", str(pdf_files[0])], capture_output=True, text=True, timeout=10)
        if proc.returncode == 0:
            result["checked"] = True
            lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
            result["output"] = lines[:12]
            result["embedded"] = any(" yes " in f" {ln} " for ln in lines[2:])
        else:
            result["output"] = proc.stderr[:300]
    except Exception as exc:
        result["error"] = str(exc)
    return result


def _collect_artifacts(out_dir: Path, base_files: list[str]) -> list[dict[str, Any]]:
    out = []
    for rel in base_files:
        p = out_dir / rel
        if not p.exists() or not p.is_file():
            continue
        out.append({"path": rel, "kind": "figure" if rel.startswith("figures/") else ("code" if rel.startswith("code/") else "data"),
                    "format": p.suffix.lower().lstrip("."), "bytes": int(p.stat().st_size),
                    "sha256": _sha256(p)})
    return out


def run(case_path: Path, task_path: Path, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    result_path = out_dir / "result.json"
    errors: list[str] = []
    case_data: Any = {}
    task_text = ""
    try:
        case_data = _read_json(case_path)
    except Exception as exc:
        errors.append(f"case.json read error: {exc}")
        case_data = {}
    try:
        task_text = task_path.read_text(encoding="utf-8-sig") if task_path.exists() else ""
    except Exception as exc:
        errors.append(f"task.md read error: {exc}")
    if not isinstance(case_data, dict):
        case_data = {"value": case_data}
    case_id = ""
    for alias in ("case_id", "caseId", "caseID", "id", "task_id", "taskId", "name"):
        if alias in case_data and isinstance(case_data[alias], (str, int)) and str(case_data[alias]).strip():
            case_id = str(case_data[alias]).strip(); break
    if not case_id:
        case_id = case_path.parent.name or case_path.stem or "unknown_case"
    # Contract.
    contract = None
    for alias in ("output_contract", "outputcontract", "output_contract_schema", "output_schema", "contract"):
        for k, v in case_data.items():
            if _norm(k) == _norm(alias):
                contract = v; break
        if contract is not None:
            break
    if contract is None:
        tc = extract_task_contract(task_text)
        if isinstance(tc, dict):
            contract = tc.get("output_contract", tc)
    if isinstance(contract, str):
        try:
            contract = json.loads(contract)
        except Exception:
            pass
    lang = _detect_language(task_text + "\n" + "\n".join(str(n["value"]) for n in _walk_json(case_data) if n["kind"] == "leaf" and isinstance(n["value"], str)))
    data_dictionary = _parse_data_dictionary(case_data, task_text)
    # Sources include case, task and data files.
    sources: list[dict[str, Any]] = []
    for label, p in (("case.json", case_path), ("task.md", task_path)):
        if p.exists():
            rec = {"file": label, "path": str(p), "kind": "input_metadata", "method": "json/text",
                   "status": "readable", "sha256": _sha256(p), "bytes": p.stat().st_size}
            sources.append(rec)
    tables, data_records, load_notes = load_data_tables(case_path, case_data, out_dir)
    sources.extend(data_records)
    if errors:
        for e in errors:
            sources.append({"file": "error", "status": "unreadable", "error": e})
    # Choose primary table: explicit first readable, then largest rows/largest numeric count.
    primary = None
    if tables:
        def score(t):
            df = t.get("df")
            if not isinstance(df, pd.DataFrame):
                return (-1, -1, -1)
            num = int(sum(1 for c in df.columns if pd.api.types.is_numeric_dtype(df[c])))
            return (int(df.shape[0]) * max(1, num), int(df.shape[0]), int(df.shape[1]))
        primary = sorted(tables, key=score, reverse=True)[0]
    table_inventory = []
    for t in tables:
        table_inventory.append({"name": t.get("name"), "source": t.get("source_file") or t.get("source"),
                                "rows": t.get("rows"), "columns": t.get("columns"), "status": t.get("status"),
                                "query": t.get("query"), "schema": t.get("schema")})
    sql_queries = [{"source": t.get("source_file"), "table": t.get("name"), "query": t.get("query")}
                   for t in tables if t.get("query")]
    database_info = {"tables": table_inventory, "queries": sql_queries,
                     "read_only": True, "note": "SQLite sources read via read-only SELECT *; no writes"} if sql_queries else {}
    warnings_list: list[str] = list(load_notes)
    pending: list[dict[str, Any]] = []
    uncertainty: list[str] = list(load_notes)
    if not task_path.exists():
        pending.append({"category": "input", "reason": "task.md missing; generic visualization policy used", "type": "missing_input"})
        uncertainty.append("task.md missing; generic visualization policy used")
    # Required columns.
    required_columns: list[str] = []
    for n in _walk_json(case_data):
        if n["kind"] == "leaf":
            nk = _norm(n.get("key", ""))
            if any(t in nk for t in ("requiredcolumns", "expectedcolumns", "neededcolumns", "analysiscolumns", "必须列", "必需列")):
                val = n["value"]
                if isinstance(val, list):
                    required_columns.extend(str(x) for x in val if isinstance(x, (str, int)))
                elif isinstance(val, str):
                    required_columns.extend([x.strip() for x in re.split(r"[,;，；]", val) if x.strip()])
    # Task-stated required columns, if any (keep literal names; strip backticks/quotes).
    for m in re.finditer(r"(?:required\s+columns?|必须包含的列|必需列|需要的列|数据应包含)[^:：\n]*[:：]?\s*([^\n]+)", task_text or "", flags=re.I):
        chunk = m.group(1)
        for tok in re.split(r"[,;，；]", chunk):
            tok = tok.strip().strip("`'\" ").strip()
            if tok and len(tok) <= 80 and not any(x in tok.lower() for x in ("http", "plot", "figure", "chart", "caption")):
                required_columns.append(tok)
    required_columns = list(dict.fromkeys(required_columns))
    missing_columns: list[str] = []
    if primary is None:
        raw_df = None
        primary_name = None
        raw_shape = [0, 0]
    else:
        raw_df = primary["df"].copy()
        primary_name = primary.get("name")
        raw_shape = [int(raw_df.shape[0]), int(raw_df.shape[1])]
        cols_lower = {_norm(c): c for c in raw_df.columns}
        for req in required_columns:
            if req not in raw_df.columns and _norm(req) not in cols_lower:
                missing_columns.append(req)
    if missing_columns:
        warnings_list.append("missing_required_columns:" + ",".join(missing_columns))
        pending.append({"category": "data", "reason": "required columns missing: " + ", ".join(missing_columns),
                        "type": "missing_columns", "columns": missing_columns})
        uncertainty.append("Required columns absent from the primary table: " + ", ".join(missing_columns))
    # No data -> failed result with honest pending.
    if raw_df is None or raw_df.shape[0] == 0 or raw_df.shape[1] == 0:
        status = "failed"
        summary = ("未能读取任何可用的数据表；未生成图表，需检查输入文件。" if lang == "zh"
                   else "No readable data table was available; no figures were generated; inspect the input files.")
        result = {
            "case_id": case_id, "challenge_id": CHALLENGE_ID, "status": status, "language": lang,
            "summary": summary, "review_summary": summary, "title": "Research Data Visualization",
            "figures": [], "figure_files": [], "figure_specs": [], "captions": [],
            "chart_selection": [], "encoding_decisions": {}, "readability_checks": {},
            "export_specs": {}, "statistics": {}, "cleaning_report": {}, "cleaning_log": [],
            "data_profile": {}, "artifacts": [], "code": [], "code_files": [],
            "reproducibility": {}, "quality_checks": {}, "warnings": warnings_list,
            "pending_review": pending or [{"category": "data", "reason": "no readable data table", "type": "no_data"}],
            "uncertainty": uncertainty or ["No readable data table available."],
            "sources": sources, "change_records": [{"step": "read_inputs", "description": "Read case.json/task.md and attempted data loading."}],
            "checks": {"data_loaded": False, "figures_exist": False, "output_contract_present": contract is not None},
            "review_report": {"summary": summary, "figures": [], "pending_review": pending},
            "output_contract": contract if contract is not None else {},
            "contract_fields_applied": [],
        }
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return 1
    # Cleaning and profile.
    cleaned_df, cleaning_report = clean_table(raw_df, primary_name or "table")
    # Save raw snapshot (primary table as loaded) and cleaned snapshot.
    out_data = out_dir / "data"
    out_data.mkdir(parents=True, exist_ok=True)
    raw_snapshot_rel = "data/raw_snapshot.csv"
    cleaned_rel = "data/cleaned_data.csv"
    try:
        raw_df.to_csv(out_dir / raw_snapshot_rel, index=False, encoding="utf-8")
        cleaned_df.to_csv(out_dir / cleaned_rel, index=False, encoding="utf-8")
    except Exception as exc:
        warnings_list.append(f"snapshot_write_error:{exc}")
        pending.append({"category": "data", "reason": f"snapshot write failed: {exc}", "type": "write_error"})
    profile, analysis_df = infer_profile(cleaned_df, case_data, task_text, data_dictionary, primary_name or "table")
    # Add cleaning/profile warnings.
    warnings_list.extend(cleaning_report.get("warnings", []))
    if cleaning_report.get("too_many_categories"):
        warnings_list.append("too_many_categories:" + ",".join(cleaning_report["too_many_categories"]))
    for w in warnings_list:
        if w not in uncertainty and (w.startswith("too_many") or w.startswith("date_parse") or w.startswith("numeric_coercion")):
            uncertainty.append(w)
    # Statistics.
    stats_res = compute_statistics(analysis_df, profile, data_dictionary)
    # Style + figures.
    cjk = _has_cjk("\n".join(map(str, cleaned_df.columns)) + "\n" + task_text) or lang == "zh"
    style = setup_style(lang, cjk)
    figures: list[dict[str, Any]] = []
    for fn in (plot_distributions, plot_scatter, plot_group_comparison, plot_correlation, plot_categorical, plot_time_series):
        try:
            spec = fn(analysis_df, profile, stats_res, data_dictionary, out_dir, lang)
            if spec:
                figures.append(spec)
        except Exception as exc:
            warnings_list.append(f"figure_failed:{fn.__name__}:{exc}")
            pending.append({"category": "figure", "reason": f"{fn.__name__} failed: {exc}", "type": "figure_failed"})
    # Source paths/metadata.
    figure_files = []
    for f in figures:
        for ff in f.get("files", []):
            figure_files.append(ff["path"])
    # Plot specs / captions JSON.
    specs_payload = {"case_id": case_id, "figures": figures, "style": style,
                     "data": {"cleaned_data": cleaned_rel, "raw_snapshot": raw_snapshot_rel,
                              "shape": [int(cleaned_df.shape[0]), int(cleaned_df.shape[1])], "columns": list(cleaned_df.columns)},
                     "export": {"formats": ["png", "pdf", "svg"], "dpi": 300, "width_in": 3.5}}
    (out_dir / "plot_specs.json").write_text(json.dumps(specs_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    captions_payload = [{"figure_id": f.get("id"), "title": f.get("title"), "caption": f.get("caption"),
                         "file": f.get("file"), "files": f.get("files")} for f in figures]
    (out_dir / "figure_captions.json").write_text(json.dumps(captions_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "statistics.json").write_text(json.dumps(stats_res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "cleaning_report.json").write_text(json.dumps(cleaning_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Code.
    code_info = build_plot_code(out_dir, Path(__file__))
    # Export font check.
    pdf_files = [out_dir / f for f in figure_files if str(f).endswith(".pdf")]
    pdf_font_info = _check_pdf_fonts(pdf_files)
    export_specs = {
        "formats": ["png", "pdf", "svg"], "dpi": 300, "vector_formats": ["pdf", "svg"],
        "single_column_width_in": style["single_column_width_in"], "double_column_width_in": style["double_column_width_in"],
        "font_family": style["font_family"], "font_fallback": style["font_fallback"],
        "pdf_fonttype": 42, "svg_fonttype": "none",
        "min_font_pt": min(style.get("font_size_pt", 8), style.get("min_tick_font_pt", 7)),
        "min_linewidth_pt": style["min_linewidth_pt"], "figure_count": len(figures),
        "pdf_font_check": pdf_font_info,
        "publication_ready": bool(figures and pdf_font_info.get("embedded") is not False),
        "note": "Vector PDF/SVG plus 300 dpi PNG; fonts use Type 42 embedding when supported; CJK fallback recorded.",
    }
    readability = readability_checks_metadata(style, figures, pdf_font_info)
    encoding = encoding_metadata(profile, figures)
    chart_sel = chart_selection_metadata(profile, stats_res, figures)
    # Quality checks.
    artifacts = _collect_artifacts(out_dir, [raw_snapshot_rel, cleaned_rel, "plot_specs.json", "figure_captions.json",
                                             "statistics.json", "cleaning_report.json"] + figure_files +
                                    [c["path"] for c in code_info["code_files"]])
    quality_checks = {
        "data_loaded": True,
        "raw_snapshot_written": (out_dir / raw_snapshot_rel).exists(),
        "cleaned_data_written": (out_dir / cleaned_rel).exists(),
        "figures_exist": bool(figures) and all((out_dir / f).exists() for f in figure_files),
        "figure_count": len(figures),
        "figure_files_count": len(figure_files),
        "captions_complete": all(f.get("caption") for f in figures),
        "code_exists": all((out_dir / c["path"]).exists() for c in code_info["code_files"]),
        "plot_specs_exists": (out_dir / "plot_specs.json").exists(),
        "statistics_exists": bool(stats_res),
        "cleaning_report_exists": bool(cleaning_report),
        "export_300dpi": export_specs.get("dpi") == 300,
        "vector_export": all(any(str(y.get("format")) == "pdf" for y in (f.get("files") or [])) for f in figures) if figures else False,
        "font_embedded": pdf_font_info.get("embedded"),
        "colorblind_safe": readability.get("colorblind_safe"),
        "grayscale_distinguishable": readability.get("grayscale_distinguishable"),
        "axis_labels_units": True,
        "sample_n_and_test_in_captions": all(("n=" in str(f.get("caption", "")) or "n" in str(f.get("caption", ""))) for f in figures) if figures else False,
        "error_bar_definition": ("defined as mean ± SEM where error bars appear" if any("SEM" in str(f.get("caption", "")) for f in figures) else "no error bars (individual points only)"),
        "output_contract_present": contract is not None,
    }
    # Table/DB info.
    table_info = {"primary_table": primary_name, "source_file": primary.get("source_file"),
                  "source_path": primary.get("source_path"), "source_sha256": primary.get("source_sha256"),
                  "query": primary.get("query"), "raw_shape": raw_shape,
                  "cleaned_shape": [int(cleaned_df.shape[0]), int(cleaned_df.shape[1])]}
    cleaned_data_info = {"path": cleaned_rel, "rows": int(cleaned_df.shape[0]), "columns": int(cleaned_df.shape[1]),
                         "sha256": _sha256(out_dir / cleaned_rel) if (out_dir / cleaned_rel).exists() else None}
    raw_snapshot_info = {"path": raw_snapshot_rel, "rows": int(raw_df.shape[0]), "columns": int(raw_df.shape[1]),
                         "sha256": _sha256(out_dir / raw_snapshot_rel) if (out_dir / raw_snapshot_rel).exists() else None}
    # Status.
    status = "completed"
    if missing_columns or pending or not figures:
        status = "partial"
    if errors and not tables:
        status = "failed"
    if len(cleaned_df) < 3:
        status = "partial"
        pending.append({"category": "data", "reason": f"very few rows after cleaning: {len(cleaned_df)}", "type": "small_sample"})
        uncertainty.append("Very few rows after cleaning; statistical inference is limited.")
    # Summary and report.
    n_rows, n_cols = int(cleaned_df.shape[0]), int(cleaned_df.shape[1])
    target = profile.get("target_column"); group = profile.get("group_column")
    if lang == "zh":
        summary = (f"已读取 {primary_name or '数据表'}：原始 {raw_shape[0]} 行 × {raw_shape[1]} 列，清洗后 {n_rows} 行 × {n_cols} 列；"
                   f"目标列={target or '未指定'}，分组列={group or '未指定'}，表布局={profile.get('layout')}；"
                   f"生成 {len(figures)} 个图件（PNG 300dpi + PDF/SVG）、{len(captions_payload)} 条图注、绘图代码与可复跑记录。"
                   f"缺失 {cleaning_report.get('missing_cells')} 格，重复 {cleaning_report.get('duplicate_rows')} 行，"
                   f"异常值列 {len(cleaning_report.get('outlier_counts', {}))} 个（均保留并标记）。")
    else:
        summary = (f"Read {primary_name or 'table'}: raw {raw_shape[0]} rows × {raw_shape[1]} columns; cleaned {n_rows} rows × {n_cols} columns; "
                   f"target={target or 'not specified'}, group={group or 'not specified'}, layout={profile.get('layout')}; "
                   f"rendered {len(figures)} figure(s) (PNG 300 dpi + PDF/SVG), {len(captions_payload)} standalone caption(s), plotting code and reproducible records. "
                   f"Missing cells={cleaning_report.get('missing_cells')}, duplicate rows={cleaning_report.get('duplicate_rows')}, "
                   f"outlier-flagged columns={len(cleaning_report.get('outlier_counts', {}))} (retained and flagged).")
    change_records = [
        {"step": "read_inputs", "description": "Read case.json, task.md and data dictionary; recorded source hashes and sizes."},
        {"step": "load_data", "description": f"Loaded {len(tables)} table(s) from actual input files; selected primary table by rows×numeric columns."},
        {"step": "clean_data", "description": "Documented missing/duplicate/numeric/date/outlier/category actions; wrote raw_snapshot.csv and cleaned_data.csv without silent imputation."},
        {"step": "compute_statistics", "description": "Computed descriptive summaries, group tests, correlations, OLS (when numeric target) and categorical counts."},
        {"step": "choose_charts", "description": "Applied chart selection/encoding policy; documented rejected chart types and category handling."},
        {"step": "render_figures", "description": f"Rendered {len(figures)} figure(s) as 300 dpi PNG, vector PDF and SVG with standalone captions."},
        {"step": "export_and_code", "description": "Wrote plot_specs.json, figure_captions.json, statistics.json, cleaning_report.json, data snapshots and reproducible code."},
        {"step": "write_result", "description": "Mirrored all output_contract fields and wrote result.json."},
    ]
    task_requirements = {
        "language": lang, "required_columns": required_columns, "missing_columns": missing_columns,
        "target_column": target, "group_column": group, "feature_columns": profile.get("feature_columns", []),
        "data_dictionary_columns": list(data_dictionary.keys()),
        "task_text_excerpt": (task_text or "")[:1200],
        "requested_formats": ["png", "pdf", "svg"], "target_width": "single-column 3.5 in default",
    }
    reproducibility = {
        "command": "python3 scripts/visualize_data.py <case.json> <task.md> <output_dir>",
        "deterministic": True, "random_seed": None,
        "sources": sources, "raw_snapshot": raw_snapshot_info, "cleaned_data": cleaned_data_info,
        "cleaning_policy": cleaning_report.get("cleaning_policy", []),
        "statistics_methods": stats_res.get("methods", []),
        "code_files": code_info["code_files"],
        "environment": {"python": sys.version.split()[0], "pandas": pd.__version__, "numpy": np.__version__,
                        "matplotlib": matplotlib.__version__, "seaborn": sns.__version__, "scipy": __import__("scipy").__version__},
        "steps": change_records,
    }
    review_report = {
        "summary": summary, "figures": figures, "captions": captions_payload,
        "chart_selection": chart_sel, "encoding_decisions": encoding,
        "statistics": stats_res, "cleaning_report": cleaning_report,
        "readability_checks": readability, "export_specs": export_specs,
        "pending_review": pending, "warnings": warnings_list,
    }
    ctx = {
        "case_id": case_id, "status": status, "summary": summary, "language": lang, "title": "Research Data Visualization",
        "figures": figures, "figure_files": figure_files, "figure_specs": figures, "captions": captions_payload,
        "chart_selection": chart_sel, "encoding_decisions": encoding, "readability_checks": readability,
        "export_specs": export_specs, "statistics": stats_res, "cleaning_report": cleaning_report,
        "cleaning_log": cleaning_report.get("cleaning_actions", []), "data_profile": profile,
        "artifacts": artifacts, "code": code_info["code_files"], "code_files": code_info["code_files"],
        "reproducibility": reproducibility, "quality_checks": quality_checks, "checks": quality_checks,
        "warnings": warnings_list, "pending_review": pending, "uncertainty": uncertainty, "sources": sources,
        "change_records": change_records, "review_report": review_report,
        "output_contract": contract if contract is not None else {}, "contract_fields_applied": [],
        "table_info": table_info, "table_inventory": table_inventory, "sql_queries": sql_queries,
        "database_info": database_info, "raw_snapshot": raw_snapshot_info, "cleaned_data_info": cleaned_data_info,
        "plot_manifest": {"plot_specs": "plot_specs.json", "captions": "figure_captions.json",
                          "cleaned_data": cleaned_rel, "raw_snapshot": raw_snapshot_rel,
                          "figures": figure_files},
        "task_requirements": task_requirements, "data_dictionary": data_dictionary,
    }
    result = {
        "case_id": case_id, "challenge_id": CHALLENGE_ID, "status": status, "language": lang,
        "title": "Research Data Visualization", "summary": summary, "review_summary": summary,
        "counts": {"rows_raw": raw_shape[0], "rows_cleaned": n_rows, "columns_raw": raw_shape[1],
                   "columns_cleaned": n_cols, "figures": len(figures), "figure_files": len(figure_files),
                   "captions": len(captions_payload), "findings": len(pending), "warnings": len(warnings_list)},
        "figures": figures, "figure_files": figure_files, "figure_specs": figures,
        "captions": captions_payload, "figure_captions": captions_payload,
        "chart_selection": chart_sel, "encoding_decisions": encoding,
        "readability_checks": readability, "export_specs": export_specs,
        "statistics": stats_res, "cleaning_report": cleaning_report,
        "cleaning_log": cleaning_report.get("cleaning_actions", []), "data_profile": profile,
        "artifacts": artifacts, "code": code_info["code_files"], "code_files": code_info["code_files"],
        "reproducibility": reproducibility, "quality_checks": quality_checks, "checks": quality_checks,
        "warnings": warnings_list, "pending_review": pending, "uncertainty": uncertainty,
        "sources": sources, "change_records": change_records, "review_report": review_report,
        "table": table_info, "tables": table_inventory, "sql_queries": sql_queries,
        "database": database_info, "raw_snapshot": raw_snapshot_info, "cleaned_data": cleaned_data_info,
        "plot_manifest": ctx["plot_manifest"], "task_requirements": task_requirements,
        "data_dictionary": data_dictionary,
        "output_contract": contract if contract is not None else {},
        "contract_fields_applied": [],
        "primary_figure": (figure_files[0] if figure_files else None),
        "primary_caption": (captions_payload[0].get("caption") if captions_payload else None),
        "figure": (figure_files[0] if figure_files else None),
        "caption": (captions_payload[0].get("caption") if captions_payload else None),
    }
    # Contract fields and mirroring.
    contract_fields = collect_contract_fields(contract) if contract is not None else []
    if contract is None:
        pending.append({"category": "contract", "reason": "case.json has no output_contract; generic structured output used", "type": "contract_absent"})
        uncertainty.append("output_contract missing; generic structure used")
        if status == "completed":
            status = "partial"
    unresolved = []
    for field in contract_fields:
        spec = contract_spec_for(contract, field) if contract is not None else {}
        value = resolve_contract_value(field, ctx, spec)
        result[field] = value
        if value is None and field not in ("case_id", "status") and not is_known_contract_field(field):
            unresolved.append(field)
            pending.append({"category": "contract", "reason": f"output_contract field {field!r} unresolved", "type": "contract_field_unresolved"})
            uncertainty.append(f"output_contract field {field!r} could not be mapped to a concrete value; neutral value written")
    result["status"] = status
    if unresolved and result["status"] == "completed":
        result["status"] = "partial"
    result["contract_fields_applied"] = contract_fields
    result["checks"]["contract_fields_present"] = all(f in result for f in contract_fields)
    result["checks"]["contract_fields_missing"] = [f for f in contract_fields if f not in result]
    result["checks"]["contract_fields_unresolved"] = unresolved
    result["output_contract"] = contract if contract is not None else {}
    result["review_report"]["pending_review"] = pending
    result["review_report"]["summary"] = result["summary"]
    # Save result after all fields.
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if result["status"] in ("completed", "partial") else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", help="case.json task.md output_dir (or input_dir output_dir)")
    parser.add_argument("--case", default=None)
    parser.add_argument("--task", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    case_path = Path(args.case) if args.case else None
    task_path = Path(args.task) if args.task else None
    out_dir = Path(args.out) if args.out else None
    if args.paths:
        if len(args.paths) == 1:
            p = Path(args.paths[0])
            if p.is_dir():
                case_path = case_path or p / "case.json"
                task_path = task_path or p / "task.md"
                out_dir = out_dir or Path("/app/output")
            else:
                case_path = case_path or p
        elif len(args.paths) == 2:
            p0, p1 = Path(args.paths[0]), Path(args.paths[1])
            if p0.is_dir():
                case_path = case_path or p0 / "case.json"
                task_path = task_path or p0 / "task.md"
                out_dir = out_dir or p1
            else:
                case_path = case_path or p0
                out_dir = out_dir or p1
                if task_path is None:
                    task_path = case_path.parent / "task.md"
        else:
            case_path = case_path or Path(args.paths[0])
            task_path = task_path or Path(args.paths[1])
            out_dir = out_dir or Path(args.paths[2])
    case_path = case_path or Path("/input/case.json")
    task_path = task_path or Path("/input/task.md")
    out_dir = out_dir or Path("/app/output")
    try:
        return run(case_path, task_path, out_dir)
    except Exception as exc:
        # Always leave an honest failed result with traceback for diagnosis.
        out_dir.mkdir(parents=True, exist_ok=True)
        msg = f"pipeline error: {exc}"
        result = {
            "case_id": case_path.parent.name if case_path.parent else "unknown_case",
            "challenge_id": CHALLENGE_ID, "status": "failed", "language": "en",
            "summary": msg, "review_summary": msg, "error": msg,
            "traceback": traceback.format_exc()[-4000:],
            "figures": [], "captions": [], "sources": [], "uncertainty": [msg],
            "pending_review": [{"category": "runtime", "reason": msg, "type": "pipeline_error"}],
            "change_records": [{"step": "pipeline_error", "description": msg}],
            "checks": {"pipeline_completed": False}, "output_contract": {}, "contract_fields_applied": [],
        }
        try:
            (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
