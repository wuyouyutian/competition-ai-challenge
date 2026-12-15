#!/usr/bin/env python3
"""v4 数据与约束表接入。

把 case.json / constraints_file / data_files / tables 中的表格统一读成
带文件、sheet、行、列、单元格 locator 的记录。解析失败只记录 uncertainty，
不补造数值，也不把坏表当成数据。
"""
from __future__ import annotations
import csv
import hashlib
import json
import os
import re
import zipfile
from typing import Any


ALIASES = {
    "minutes": {
        "minutes", "min", "mins", "duration", "duration_min", "duration_minutes",
        "time", "time_min", "time_minutes", "time_limit", "talk_minutes", "talk_time",
    },
    "slide_limit": {
        "slide_limit", "max_slides", "page_limit", "slide_count", "max_slide_count",
        "slides", "max_pages", "page_count", "n_slides",
    },
    "qna_minutes": {
        "qna_minutes", "qna_min", "qna_time", "qa_minutes", "qa_time", "qna",
    },
    "language": {"language", "lang"},
}
CANONICAL = ("minutes", "slide_limit", "qna_minutes", "language", "must_cover")


def _key(k: str) -> str:
    k = (k or "").strip().lstrip("\ufeff").lower()
    k = re.sub(r"[^a-z0-9]+", "_", k).strip("_")
    return k


def _sha(path: str) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _num(v: Any):
    """解析 8 / '8 页' / '10 min'；无法解析返回 None。"""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v) if float(v).is_integer() else float(v)
    s = str(v).strip()
    m = re.search(r"[-+]?\d+(?:\.\d+)?", s)
    if not m:
        return None
    x = float(m.group(0))
    return int(x) if x.is_integer() else x


def _list_specs(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        # {"path": ...} 是一个 spec；否则是 filename -> spec 的映射
        if any(k in value for k in ("path", "file", "filename")):
            return [value]
        out = []
        for k, v in value.items():
            if isinstance(v, dict):
                out.append({"path": k, **v})
            else:
                out.append({"path": k, "schema": v if isinstance(v, dict) else None})
        return out
    return [value]


def _spec_path(item: Any) -> str | None:
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for k in ("path", "file", "filename", "source"):
            if item.get(k):
                return str(item[k])
    return None


def _read_csv(path: str, delimiter: str = ",") -> dict:
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=delimiter)
        raw = list(reader)
    if not raw:
        return {"headers": [], "rows": []}
    headers = [str(x).strip() for x in raw[0]]
    rows = []
    for i, vals in enumerate(raw[1:], start=2):
        if not any(str(x).strip() for x in vals):
            continue
        values = {}
        for j, h in enumerate(headers):
            values[h] = vals[j].strip() if j < len(vals) else ""
        rows.append({"row": i, "values": values, "cells": [str(x).strip() for x in vals]})
    return {"headers": headers, "rows": rows}


def _json_rows(data: Any) -> tuple[list[str], list[dict]]:
    rows = None
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for k in ("rows", "data", "records", "items", "table", "values"):
            if isinstance(data.get(k), list):
                rows = data[k]
                break
        if rows is None and data and all(isinstance(v, list) for v in data.values()):
            keys = list(data)
            n = max(len(v) for v in data.values())
            rows = [{k: (data[k][i] if i < len(data[k]) else None) for k in keys}
                    for i in range(n)]
    if rows is None:
        if isinstance(data, dict):
            rows = [data]
        else:
            rows = []
    headers = []
    clean = []
    for i, r in enumerate(rows, start=1):
        if isinstance(r, dict):
            for k in r:
                if k not in headers:
                    headers.append(str(k))
            clean.append({"row": i, "values": {str(k): v for k, v in r.items()}, "cells": None})
        else:
            clean.append({"row": i, "values": {"value": r}, "cells": [r]})
    return headers, clean


def _read_xlsx(path: str) -> list[dict]:
    try:
        from openpyxl import load_workbook
    except Exception as e:  # pragma: no cover
        return [{"sheet": None, "headers": [], "rows": [],
                 "errors": [{"kind": "xlsx_dependency_missing", "detail": str(e)}]}]
    out = []
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as e:
        return [{"sheet": None, "headers": [], "rows": [],
                 "errors": [{"kind": "xlsx_read_error", "detail": str(e)}]}]
    for ws in wb.worksheets:
        vals = list(ws.iter_rows(values_only=True))
        if not vals:
            out.append({"sheet": ws.title, "headers": [], "rows": [],
                        "errors": [{"kind": "empty_table", "sheet": ws.title}]})
            continue
        headers = [str(x).strip() if x is not None else "" for x in vals[0]]
        rows = []
        for i, r in enumerate(vals[1:], start=2):
            if not any(x is not None and str(x).strip() for x in r):
                continue
            values = {headers[j] if j < len(headers) and headers[j] else f"col{j + 1}": r[j]
                      for j in range(len(r))}
            rows.append({"row": i, "values": values, "cells": list(r)})
        out.append({"sheet": ws.title, "headers": headers, "rows": rows})
    return out


def _parse_file(path: str) -> list[dict]:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".tsv", ".txt"):
        return [{"sheet": None, **_read_csv(path, "\t" if ext == ".tsv" else ",")}]
    if ext == ".json":
        data = json.load(open(path, encoding="utf-8-sig"))
        headers, rows = _json_rows(data)
        return [{"sheet": None, "headers": headers, "rows": rows}]
    if ext in (".xlsx", ".xlsm"):
        return _read_xlsx(path)
    if ext == ".docx":
        # 只抽取表格文本；失败明确记录，不猜内容
        try:
            from docx import Document
            doc = Document(path)
            tables = []
            for ti, table in enumerate(doc.tables, start=1):
                vals = [[c.text for c in row.cells] for row in table.rows]
                if not vals:
                    tables.append({"sheet": f"table{ti}", "headers": [], "rows": [],
                                   "errors": [{"kind": "empty_table", "sheet": f"table{ti}"}]})
                    continue
                headers = vals[0]
                rows = [{"row": i, "values": {headers[j]: row[j] for j in range(min(len(headers), len(row)))},
                         "cells": row} for i, row in enumerate(vals[1:], start=2)]
                tables.append({"sheet": f"table{ti}", "headers": headers, "rows": rows})
            return tables or [{"sheet": None, "headers": [], "rows": [],
                               "errors": [{"kind": "no_table_found"}]}]
        except Exception as e:
            return [{"sheet": None, "headers": [], "rows": [],
                     "errors": [{"kind": "docx_read_error", "detail": str(e)}]}]
    return [{"sheet": None, "headers": [], "rows": [],
             "errors": [{"kind": "unsupported_table_format", "ext": ext}]}]


def _schema_for(spec: dict, case: dict, path: str) -> dict:
    schema = {}
    ds = case.get("data_schema")
    if isinstance(ds, dict):
        for key in (path, os.path.basename(path), os.path.splitext(os.path.basename(path))[0]):
            if isinstance(ds.get(key), dict):
                schema.update(ds[key])
    for k in ("schema", "data_schema"):
        if isinstance(spec.get(k), dict):
            schema.update(spec[k])
    if isinstance(spec.get("required_columns"), list):
        schema["required_columns"] = spec["required_columns"]
    if isinstance(spec.get("types"), dict):
        schema["types"] = spec["types"]
    if isinstance(spec.get("key_column"), str):
        schema["key_column"] = spec["key_column"]
    return schema


def _type_ok(value: Any, typ: str) -> bool:
    if value is None:
        return typ in ("text", "string", "str", "any", None, "")
    s = str(value).strip()
    if typ in ("text", "string", "str", "any", "", None):
        return True
    if typ in ("number", "float", "decimal"):
        try:
            float(s.replace(",", ""))
            return True
        except Exception:
            return False
    if typ in ("int", "integer"):
        try:
            int(float(s.replace(",", "")))
            return True
        except Exception:
            return False
    if typ in ("bool", "boolean"):
        return s.lower() in ("true", "false", "1", "0", "yes", "no")
    return True


def _cell_locator(rel: str, sheet, row: int, col: str | None = None) -> str:
    base = f"{rel}"
    if sheet:
        base += f":{sheet}"
    base += f":row={row}"
    if col:
        base += f":col={col}"
    return base


def _validate_table(table: dict, schema: dict | None) -> None:
    schema = schema or {}
    errors = list(table.get("errors") or [])
    headers = table.get("headers") or []
    rows = table.get("rows") or []
    if not headers:
        errors.append({"kind": "missing_header"})
    if not rows:
        errors.append({"kind": "empty_table"})
    required = schema.get("required_columns")
    if isinstance(required, dict):
        required = list(required)
    if isinstance(required, list):
        for c in required:
            if c not in headers:
                errors.append({"kind": "missing_column", "column": c, "sheet": table.get("sheet")})
    types = schema.get("types") or {}
    if not isinstance(types, dict):
        types = {}
    key_column = schema.get("key_column")
    seen_keys = {}
    for r in rows:
        vals = r.get("values") or {}
        rerrs = []
        for col, typ in types.items():
            if col not in headers:
                continue
            val = vals.get(col)
            if not _type_ok(val, str(typ)):
                rerrs.append({"kind": "type_error", "row": r.get("row"), "column": col,
                              "expected": typ, "value": val, "locator": _cell_locator(
                                  table.get("path", ""), table.get("sheet"), r.get("row"), col)})
        if key_column and key_column in vals:
            key = str(vals.get(key_column))
            if key in seen_keys and seen_keys[key].get("values") != vals:
                rerrs.append({"kind": "conflicting_rows", "row": r.get("row"),
                              "column": key_column, "value": key,
                              "previous_row": seen_keys[key].get("row")})
            seen_keys[key] = r
        r["errors"] = rerrs
        if rerrs:
            errors.extend(rerrs)
    table["errors"] = errors
    table["schema"] = schema


def load_tables(case: dict, base: str) -> list[dict]:
    """读取 data_files / tables 并返回 source_index.tables 列表。"""
    tables = []
    specs = []
    specs.extend(_list_specs(case.get("data_files")))
    specs.extend(_list_specs(case.get("tables")))
    # 去重同一路径，保留第一次出现的 spec
    seen_paths = set()
    for idx, item in enumerate(specs, start=1):
        path_raw = _spec_path(item)
        if not path_raw:
            tables.append({"table_id": f"table:missing:{idx}", "path": None, "format": None,
                           "sheet": None, "headers": [], "rows": [], "locators": [],
                           "errors": [{"kind": "missing_path", "index": idx}],
                           "sha256": None, "label": f"Table {idx}"})
            continue
        path = path_raw if os.path.isabs(path_raw) else os.path.join(base, path_raw)
        rel = os.path.relpath(path, base) if not os.path.isabs(path_raw) else path_raw
        if rel in seen_paths:
            continue
        seen_paths.add(rel)
        if not os.path.exists(path):
            tables.append({"table_id": f"table:{rel}", "path": rel, "format": None,
                           "sheet": None, "headers": [], "rows": [], "locators": [],
                           "errors": [{"kind": "file_missing", "path": rel}],
                           "sha256": None, "label": (item.get("label") if isinstance(item, dict) else f"Table {idx}")})
            continue
        spec = item if isinstance(item, dict) else {}
        schema = _schema_for(spec, case, path)
        label = spec.get("label") or f"Table {idx}"
        try:
            parsed = _parse_file(path)
        except Exception as e:
            parsed = [{"sheet": None, "headers": [], "rows": [],
                       "errors": [{"kind": "table_parse_error", "detail": str(e)}]}]
        file_sha = _sha(path)
        for ti, t in enumerate(parsed):
            sheet = t.get("sheet")
            rel_sheet = rel + (f":{sheet}" if sheet else "")
            table = {
                "table_id": f"table:{rel_sheet}:{ti}",
                "path": rel,
                "format": os.path.splitext(path)[1].lower().lstrip("."),
                "sheet": sheet,
                "headers": t.get("headers") or [],
                "rows": t.get("rows") or [],
                "errors": list(t.get("errors") or []),
                "sha256": file_sha,
                "label": label,
                "schema": schema,
            }
            for r in table["rows"]:
                r["locator"] = _cell_locator(rel, sheet, r.get("row"))
                r["cell_locators"] = {
                    col: _cell_locator(rel, sheet, r.get("row"), col)
                    for col in table["headers"]
                }
            _validate_table(table, schema)
            for r in table["rows"]:
                vals = r.get("values") or {}
                r["text"] = f"{label}: " + "; ".join(
                    f"{h}={vals.get(h, '')}" for h in table["headers"] if h in vals)
            table["locators"] = [r.get("locator") for r in table["rows"]]
            tables.append(table)
    return tables


def _constraint_value(canon: str, value: Any):
    if canon in ("minutes", "slide_limit", "qna_minutes"):
        return _num(value)
    if canon == "must_cover":
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            return [x.strip() for x in re.split(r"[,，;；]+", value) if x.strip()]
        return []
    return value


def _constraint_dict_from_rows(headers: list[str], rows: list[dict], rel: str) -> list[tuple[dict, dict]]:
    """返回 [(raw_row, source_refs)]。支持一行宽表和 key/value 长表。"""
    out = []
    if not rows:
        return out
    keys = {_key(h): h for h in headers}
    if ("key" in keys or "name" in keys or "field" in keys) and ("value" in keys or "val" in keys):
        kcol = keys.get("key") or keys.get("name") or keys.get("field")
        vcol = keys.get("value") or keys.get("val")
        for r in rows:
            vals = r.get("values") or {}
            raw = {str(vals.get(kcol)): vals.get(vcol)}
            row_no = r.get("locator", f"{rel}:row={r.get('row')}")
            refs = {str(vals.get(kcol)): row_no}
            out.append((raw, refs))
    else:
        if len(rows) == 1:
            vals = rows[0].get("values") or {}
            refs = {str(k): _cell_locator(rel, None, rows[0].get("row"), str(k)) for k in vals}
            out.append((dict(vals), refs))
        else:
            # 多行宽表：按行收集，后续冲突检测
            for r in rows:
                vals = r.get("values") or {}
                refs = {str(k): _cell_locator(rel, None, r.get("row"), str(k)) for k in vals}
                out.append((dict(vals), refs))
    return out


def load_constraints(case: dict, base: str) -> dict:
    normalized = {k: None for k in CANONICAL}
    source_refs = {}
    uncertainty = []
    raw_sources = []
    seen = {}

    def add_raw(raw: dict, refs: dict | None = None, source_label: str = "case:constraints"):
        raw_sources.append({"source": source_label, "values": raw})
        for k, v in raw.items():
            nk = _key(k)
            canon = None
            for c, names in ALIASES.items():
                if nk == c or nk in names:
                    canon = c
                    break
            if canon is None:
                continue
            val = _constraint_value(canon, v)
            ref = (refs or {}).get(str(k)) or f"{source_label}[{k}]"
            if val is None:
                uncertainty.append({"kind": "constraint_value_unparsed", "field": canon,
                                    "raw_key": k, "value": v, "source_ref": ref})
                continue
            if canon in seen:
                if seen[canon] != val:
                    uncertainty.append({"kind": "constraint_conflict", "field": canon,
                                        "values": [seen[canon], val],
                                        "source_refs": [source_refs.get(canon), ref]})
                continue
            normalized[canon] = val
            source_refs[canon] = ref
            seen[canon] = val

    raw_constraints = case.get("constraints")
    if isinstance(raw_constraints, dict):
        add_raw(raw_constraints, None, "case:constraints")
    elif isinstance(raw_constraints, str) and raw_constraints.lower().endswith((".json", ".csv", ".tsv")):
        # 容错：constraints 本身写成文件路径
        case = dict(case)
        case.setdefault("constraints_file", raw_constraints)
        raw_constraints = None

    files = []
    cf = case.get("constraints_file") or case.get("constraint_table") or case.get("constraints_table")
    if cf:
        files.extend(cf if isinstance(cf, list) else [cf])
    for spec in files:
        path_raw = _spec_path(spec)
        if not path_raw:
            continue
        path = path_raw if os.path.isabs(path_raw) else os.path.join(base, path_raw)
        rel = os.path.relpath(path, base) if not os.path.isabs(path_raw) else path_raw
        if not os.path.exists(path):
            uncertainty.append({"kind": "constraints_file_missing", "path": rel})
            continue
        try:
            ext = os.path.splitext(path)[1].lower()
            if ext == ".json":
                data = json.load(open(path, encoding="utf-8-sig"))
                if isinstance(data, dict):
                    raw_obj = data.get("constraints") if isinstance(data.get("constraints"), dict) else data
                    add_raw(raw_obj, None, rel)
                elif isinstance(data, list):
                    for i, row in enumerate(data, start=1):
                        if isinstance(row, dict):
                            add_raw(row, None, f"{rel}:row={i}")
                else:
                    uncertainty.append({"kind": "constraints_file_parse_error", "path": rel,
                                        "detail": "json must be object or list"})
            else:
                parsed = _parse_file(path)
                for t in parsed:
                    headers = t.get("headers") or []
                    rows = t.get("rows") or []
                    if t.get("errors"):
                        uncertainty.extend([{"kind": "constraints_file_error", "path": rel,
                                             **e} for e in t["errors"]])
                    for raw, refs in _constraint_dict_from_rows(headers, rows, rel):
                        add_raw(raw, refs, rel)
        except Exception as e:
            uncertainty.append({"kind": "constraints_file_parse_error", "path": rel,
                                "detail": str(e)})

    # 语言与 must_cover 直接来自 case 顶层（若约束里没给）
    if normalized.get("language") is None:
        normalized["language"] = case.get("language", "zh")
        source_refs["language"] = "case:language"
    if normalized.get("must_cover") is None:
        normalized["must_cover"] = _constraint_value("must_cover", case.get("must_cover", []))
        source_refs["must_cover"] = "case:must_cover"
    if normalized.get("qna_minutes") is None:
        normalized["qna_minutes"] = 0
        source_refs["qna_minutes"] = "default:0"
    for field in ("minutes", "slide_limit"):
        if normalized.get(field) is None:
            uncertainty.append({"kind": "constraint_missing", "field": field})
    # 统一 qna 为数字
    qna = normalized.get("qna_minutes")
    if qna is not None:
        normalized["qna_minutes"] = _num(qna) or 0
    if normalized.get("minutes") is not None:
        normalized["minutes"] = _num(normalized["minutes"])
    if normalized.get("slide_limit") is not None:
        x = _num(normalized["slide_limit"])
        normalized["slide_limit"] = int(x) if x is not None and float(x).is_integer() else x
        if normalized["slide_limit"] is not None and int(normalized["slide_limit"]) < 1:
            uncertainty.append({"kind": "constraint_invalid", "field": "slide_limit",
                                "value": normalized["slide_limit"]})
            normalized["slide_limit"] = None
    out = {
        "case_id": case.get("case_id"),
        **normalized,
        "normalized": {k: normalized.get(k) for k in ("minutes", "slide_limit", "qna_minutes", "language", "must_cover")},
        "raw": raw_sources[0]["values"] if raw_sources else {},
        "raw_sources": raw_sources,
        "source_refs": source_refs,
        "constraints_file": files,
        "uncertainty": uncertainty,
    }
    return out
