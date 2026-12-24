#!/usr/bin/env python3
"""Deterministic versioned feasibility audit + plan generation/refinement layer for challenge-cf1995b5.

Usage:
    feasibility_audit.py <case.json> <task.md> <output_dir>
    feasibility_audit.py <input_dir> <output_dir>

Reads the organizer resource/price/booking contracts and every candidate plan,
recomputes cost/time/lead-time/sample/parameter checks with explicit arithmetic,
selects a version under the stated constraints, and writes result.json. No
network, no fabricated prices/approvals/quotes; missing evidence is pending.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET


CHALLENGE_ID = "challenge-cf1995b5"
SCRIPT_DIR = Path(__file__).resolve().parent
RULES_PATH = SCRIPT_DIR.parent / "rules" / "plan_rules.json"

CATEGORIES = [
    "hypotheses_variables",
    "control_group",
    "equipment_materials",
    "time_cost",
    "parameter_range",
    "risks_exceptions",
    "ethics_safety",
]
CATEGORY_ZH = {
    "hypotheses_variables": "假设与变量",
    "control_group": "对照组",
    "equipment_materials": "设备材料",
    "time_cost": "时间成本",
    "parameter_range": "参数范围",
    "risks_exceptions": "风险与异常",
    "ethics_safety": "伦理与安全",
}
CATEGORY_EN = {
    "hypotheses_variables": "Hypotheses and variables",
    "control_group": "Control group",
    "equipment_materials": "Equipment and materials",
    "time_cost": "Time and cost",
    "parameter_range": "Parameter range",
    "risks_exceptions": "Risks and exceptions",
    "ethics_safety": "Ethics and safety",
}
SEVERITY_ORDER = {"critical": 4, "major": 3, "moderate": 2, "minor": 1, "suggestion": 0}


# ---------------------------------------------------------------------------
# Basic helpers
# ---------------------------------------------------------------------------

def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value if value is not None else "")).lower()
    text = text.replace("μ", "u").replace("µ", "u").replace("°", "deg")
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text)


def _norm_ws(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value if value is not None else "")).lower()
    text = text.replace("μ", "u").replace("µ", "u").replace("−", "-").replace("–", "-")
    return re.sub(r"\s+", " ", text).strip()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(float(value)) else None
    text = str(value).strip().replace(",", "").replace("−", "-").replace("–", "-")
    m = re.search(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", text)
    if not m:
        return None
    try:
        out = float(m.group(0))
    except Exception:
        return None
    return out if math.isfinite(out) else None


def _detect_language(text: str) -> str:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return "zh" if cjk >= max(12, latin * 0.18) else "en"


def _pick_lang(mapping: dict[str, str] | str | None, lang: str) -> str:
    if mapping is None:
        return ""
    if isinstance(mapping, str):
        return mapping
    return str(mapping.get(lang) or mapping.get("en") or mapping.get("zh") or "")


def _safe_json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except Exception:
        return str(value)


def _inside(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + ".") or path.startswith(prefix + "[")


# ---------------------------------------------------------------------------
# Units, duration, money
# ---------------------------------------------------------------------------

def parse_duration(value: Any, key: str = "", unit_hint: str = "") -> dict[str, Any] | None:
    """Return {'days': float, 'raw': ..., 'unit': ..., 'assumed_unit': bool}."""
    if value is None:
        return None
    hint = _norm_ws((unit_hint or "") + " " + (key or ""))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        num = float(value)
        if not math.isfinite(num):
            return None
        unit = "day"
        assumed = True
        if any(k in hint for k in ("week", "wk", "周")):
            unit, assumed = "week", False
        elif any(k in hint for k in ("month", "月")):
            unit, assumed = "month", False
        elif any(k in hint for k in ("year", "年")):
            unit, assumed = "year", False
        elif re.search(r"(?<![a-z])day(?![a-z])", hint) or "day" in hint or "天" in hint or "日" in hint:
            unit, assumed = "day", False
        elif re.search(r"(?<![a-z])h(?![a-z])", hint) or "hour" in hint or "hr" in hint or "小时" in hint:
            unit, assumed = "hour", False
        elif "min" in hint or "分钟" in hint:
            unit, assumed = "minute", False
        elif re.search(r"(?<![a-z])d(?![a-z])", hint):
            unit, assumed = "day", False
        factor = {"day": 1.0, "week": 7.0, "month": 30.0, "year": 365.0,
                  "hour": 1.0 / 24.0, "minute": 1.0 / 1440.0}[unit]
        return {"days": num * factor, "raw": value, "unit": unit, "assumed_unit": assumed}
    text = str(value)
    m = re.search(r"([-+]?\d+(?:\.\d+)?)\s*(days?|d\b|weeks?|wks?|months?|mos?|years?|yrs?|hours?|hrs?|h\b|minutes?|mins?|天|日|周|星期|个月|月|小时|分钟|年)", text, flags=re.I)
    if not m:
        num = _num(text)
        if num is None:
            return None
        return {"days": num, "raw": value, "unit": "day", "assumed_unit": True}
    num = _num(m.group(1))
    if num is None:
        return None
    u = _norm_ws(m.group(2))
    if any(k in u for k in ("week", "wk", "周", "星期")):
        factor, unit = 7.0, "week"
    elif any(k in u for k in ("month", "月")):
        factor, unit = 30.0, "month"
    elif any(k in u for k in ("year", "年")):
        factor, unit = 365.0, "year"
    elif any(k in u for k in ("hour", "hr", "小时")) or u == "h":
        factor, unit = 1.0 / 24.0, "hour"
    elif any(k in u for k in ("min", "分钟")):
        factor, unit = 1.0 / 1440.0, "minute"
    else:
        factor, unit = 1.0, "day"
    return {"days": num * factor, "raw": value, "unit": unit, "assumed_unit": False}


def parse_money(value: Any, key: str = "", default_currency: str = "") -> dict[str, Any] | None:
    """Return {'amount': float, 'currency': str, 'raw': ...} or None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            return None
        return {"amount": float(value), "currency": default_currency, "raw": value, "inferred_currency": bool(default_currency)}
    text = str(value).strip()
    if not text:
        return None
    currency = ""
    patterns = [
        (r"USD|US\$|\$", "USD"), (r"CNY|RMB|￥|¥|元", "CNY"), (r"EUR|€", "EUR"),
        (r"GBP|£", "GBP"), (r"JPY|日元", "JPY"),
    ]
    for pat, cur in patterns:
        if re.search(pat, text, flags=re.I):
            currency = cur
            break
    if not currency:
        currency = default_currency
    num = _num(text)
    if num is None:
        return None
    return {"amount": num, "currency": currency, "raw": value, "inferred_currency": not bool(currency)}


def _unit_info(unit: str) -> tuple[str | None, float | None]:
    u = _norm_ws(unit).replace(" ", "")
    u = u.replace("°", "").replace("º", "").replace("℃", "c").replace("°c", "c")
    mass = {"ug": 1e-6, "mcg": 1e-6, "mg": 1e-3, "g": 1.0, "kg": 1000.0}
    volume = {"ul": 1e-6, "ml": 1e-3, "l": 1.0, "liter": 1.0, "litre": 1.0}
    time_ = {"s": 1.0, "sec": 1.0, "min": 60.0, "h": 3600.0, "hr": 3600.0, "d": 86400.0, "day": 86400.0}
    if u in mass:
        return "mass", mass[u]
    if u in volume:
        return "volume", volume[u]
    if u in time_:
        return "time", time_[u]
    if u in ("c", "degc", "celsius", "centigrade"):
        return "temp_c", 1.0
    if u in ("f", "degf", "fahrenheit"):
        return "temp_f", 1.0
    if u in ("k", "kelvin"):
        return "temp_k", 1.0
    if u in ("", "unitless", "1", "%", "percent", "none"):
        return "ratio", 1.0
    return None, None


def convert_value(value: float, from_unit: str, to_unit: str) -> float | None:
    if not from_unit or not to_unit:
        return None
    d1, _ = _unit_info(from_unit)
    d2, _ = _unit_info(to_unit)
    if d1 is None or d2 is None:
        return None
    if d1 != d2 and not (d1 in ("temp_c", "temp_f", "temp_k") and d2 in ("temp_c", "temp_f", "temp_k")):
        return None
    # Temperature conversions to Celsius.
    if d1 in ("temp_c", "temp_f", "temp_k") and d2 in ("temp_c", "temp_f", "temp_k"):
        if d1 == "temp_c":
            c = value
        elif d1 == "temp_f":
            c = (value - 32.0) * 5.0 / 9.0
        else:
            c = value - 273.15
        if d2 == "temp_c":
            return c
        if d2 == "temp_f":
            return c * 9.0 / 5.0 + 32.0
        return c + 273.15
    _, f1 = _unit_info(from_unit)
    _, f2 = _unit_info(to_unit)
    if f1 is None or f2 is None or f2 == 0:
        return None
    return value * f1 / f2


# ---------------------------------------------------------------------------
# Scientific text materials (PDF/text/DOCX) and case JSON walking
# ---------------------------------------------------------------------------

def _sentence_split(text: str) -> list[str]:
    text = str(text).strip()
    if not text:
        return []
    protected = re.sub(r"(\d)\.(\d)", lambda m: m.group(1) + "\u0001" + m.group(2), text)
    for abbr in ("et al.", "e.g.", "i.e.", "Fig.", "Table.", "No.", "vs."):
        protected = protected.replace(abbr, abbr.replace(".", "\u0001"))
    out = []
    start = 0
    boundary = re.compile(r"(?:[!?]+(?=\s+[A-Z\u4e00-\u9fff0-9(（]|\s*$)|\.(?=\s+[A-Z\u4e00-\u9fff0-9(（]|\s*$)|[。！？]+)")
    for m in boundary.finditer(protected):
        chunk = protected[start:m.end()]
        if chunk.strip():
            out.append(chunk.replace("\u0001", ".").strip())
        start = m.end()
    tail = protected[start:]
    if tail.strip():
        out.append(tail.replace("\u0001", ".").strip())
    return out


def _pdf_pages(path: Path) -> tuple[list[str] | None, str]:
    try:
        import fitz  # type: ignore
        doc = fitz.open(str(path))
        pages = [p.get_text("text") or "" for p in doc]
        if any(p.strip() for p in pages):
            return pages, "pymupdf"
    except Exception:
        pass
    try:
        import pdfplumber  # type: ignore
        with pdfplumber.open(str(path)) as pdf:
            pages = [(p.extract_text() or "") for p in pdf.pages]
        if any(p.strip() for p in pages):
            return pages, "pdfplumber"
    except Exception:
        pass
    try:
        from pypdf import PdfReader  # type: ignore
        pages = [(p.extract_text() or "") for p in PdfReader(str(path)).pages]
        if any(p.strip() for p in pages):
            return pages, "pypdf"
    except Exception:
        pass
    exe = shutil.which("pdftotext")
    if exe:
        try:
            proc = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True, text=True, timeout=60)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.split("\f"), "pdftotext"
        except Exception:
            pass
    return None, "unreadable"


def _docx_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml")
        root = ET.fromstring(xml)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paras = []
        for p in root.findall(".//w:p", ns):
            texts = [t.text or "" for t in p.findall(".//w:t", ns)]
            if texts:
                paras.append("".join(texts))
        return "\n\n".join(paras)
    except Exception:
        return ""


def _load_text_sources(case_path: Path, task_path: Path, out_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    input_dir = case_path.parent
    docs: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    notes: list[str] = []
    ignore = {case_path.resolve(), task_path.resolve() if task_path.exists() else Path("/__none__")}
    ignore_dirs = set()
    try:
        ignore_dirs.add(out_dir.resolve())
    except Exception:
        pass
    try:
        for sub in input_dir.iterdir():
            if sub.is_dir() and (sub.name.lower() in ("out", "output") or (sub / "result.json").exists()):
                ignore_dirs.add(sub.resolve())
    except Exception:
        pass
    supported = {".pdf", ".txt", ".md", ".markdown", ".tex", ".docx", ".json", ".csv", ".tsv"}
    files = []
    seen = set()
    for p in sorted(input_dir.rglob("*")):
        try:
            rp = p.resolve()
        except Exception:
            rp = p
        if not rp.is_file() or rp in ignore or rp.suffix.lower() not in supported:
            continue
        if any(rp == d or rp.is_relative_to(d) for d in ignore_dirs):
            continue
        if str(rp) in seen:
            continue
        seen.add(str(rp))
        files.append(rp)
    for idx, p in enumerate(files, start=1):
        rel = str(p.relative_to(input_dir)) if p.is_relative_to(input_dir) else p.name
        sid = f"source_{idx}"
        method = "text"
        status = "readable"
        text = ""
        pages = 0
        if p.suffix.lower() == ".pdf":
            page_texts, method = _pdf_pages(p)
            if page_texts is None or not any(x.strip() for x in page_texts):
                status = "unreadable"
                notes.append(f"{rel}: no readable PDF text layer")
                pages = 0
            else:
                pages = len(page_texts)
                text = "\n\n".join(page_texts)
        elif p.suffix.lower() == ".docx":
            text = _docx_text(p)
            method = "docx-xml"
            if not text.strip():
                status = "unreadable"
        else:
            for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
                try:
                    text = p.read_text(encoding=enc)
                    break
                except Exception:
                    continue
            if not text.strip():
                status = "unreadable"
        if status == "unreadable":
            docs.append({"id": sid, "file": rel, "blocks": [], "sentences": [], "method": method, "status": status})
        else:
            blocks = []
            section = ""
            para_no = 0
            for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
                line_s = line.strip()
                if not line_s:
                    continue
                if _looks_like_heading(line_s):
                    section = line_s.strip("#*_ ")
                    para_no = 0
                    continue
                para_no += 1
                blocks.append({"section": section, "paragraph": para_no, "text": line_s})
            sentences = []
            for b in blocks:
                for s_idx, sentence in enumerate(_sentence_split(b["text"]), start=1):
                    sentences.append({
                        "file": rel, "section": b["section"], "paragraph": b["paragraph"],
                        "sentence": s_idx, "text": sentence,
                    })
            docs.append({"id": sid, "file": rel, "blocks": blocks, "sentences": sentences,
                         "method": method, "status": status, "pages": pages})
        rec = {"file": rel, "path": str(p), "kind": "material", "method": method, "status": status,
               "pages": pages, "chars": len(text), "sha256": _sha256(p)}
        sources.append(rec)
    for label, p in (("case.json", case_path), ("task.md", task_path)):
        if p.exists():
            sources.append({"file": label, "path": str(p), "kind": "input_metadata",
                            "method": "json/text", "status": "readable", "sha256": _sha256(p)})
    return docs, sources, notes


def _looks_like_heading(line: str) -> bool:
    t = line.strip()
    if not t:
        return False
    if re.match(r"^#{1,6}\s+\S", t):
        return True
    if re.match(r"^\d+(?:\.\d+)*[.)]?\s+[A-Za-z\u4e00-\u9fff][^.!?。！？]{1,60}$", t):
        return True
    return False


def walk_json(obj: Any, path: str = "$", key: str = "", parent_key: str = ""):
    if isinstance(obj, dict):
        yield {"kind": "object", "path": path, "key": key, "value": obj, "parent_key": parent_key}
        for k, v in obj.items():
            child = f"{path}.{k}" if path != "$" else f"$.{k}"
            yield from walk_json(v, child, str(k), key)
    elif isinstance(obj, list):
        yield {"kind": "list", "path": path, "key": key, "value": obj, "parent_key": parent_key}
        for i, v in enumerate(obj):
            yield from walk_json(v, f"{path}[{i}]", "", key)
    else:
        yield {"kind": "leaf", "path": path, "key": key, "value": obj, "parent_key": parent_key}


def _node_text(n: dict[str, Any]) -> str:
    if n["kind"] == "leaf":
        return f"{n['key']}={n['value']}" if n["key"] else str(n["value"])
    return ""


# ---------------------------------------------------------------------------
# Candidate plan extraction
# ---------------------------------------------------------------------------

PLAN_CONTAINER_TOKENS = ("candidateplan", "candidateplans", "candidates", "plans", "versions",
                         "planversions", "candidateversions", "options", "scenarios", "proposals",
                         "alternatives", "designs", "候选方案", "方案", "版本")
PLAN_CONTAINER_BAD = ("price", "pricing", "cost", "budget", "booking", "resource", "parameter",
                      "contract", "sample", "approval", "domain", "inventory", "schedule")


def _container_items(node: dict[str, Any]) -> list[dict[str, Any]]:
    path = node["path"]
    val = node["value"]
    items = []
    if isinstance(val, list):
        for i, v in enumerate(val):
            if isinstance(v, dict):
                items.append({"path": f"{path}[{i}]", "data": v, "version_hint": None,
                              "index": i})
            elif isinstance(v, str) and len(v.strip()) >= 20:
                items.append({"path": f"{path}[{i}]", "data": {"description": v}, "version_hint": None,
                              "index": i})
    elif isinstance(val, dict):
        # A mapping version -> plan object.
        dict_items = [(k, v) for k, v in val.items() if isinstance(v, dict)]
        if len(dict_items) >= 2:
            for i, (k, v) in enumerate(dict_items):
                items.append({"path": f"{path}.{k}", "data": v, "version_hint": str(k), "index": i})
    return items


def extract_candidates(root: Any) -> list[dict[str, Any]]:
    nodes = list(walk_json(root))
    scored = []
    for node in nodes:
        if node["kind"] not in ("object", "list"):
            continue
        nk = _norm(node["key"])
        if not any(t in nk for t in PLAN_CONTAINER_TOKENS):
            continue
        if any(b in nk for b in PLAN_CONTAINER_BAD):
            continue
        items = _container_items(node)
        if not items:
            continue
        score = 0
        if len(items) >= 3:
            score += 5
        elif len(items) == 2:
            score += 3
        else:
            score += 1
        if "candidateplan" in nk or "candidate" in nk:
            score += 3
        if "plan" in nk or "version" in nk:
            score += 2
        score -= min(5, node["path"].count(".") // 2 + node["path"].count("[") // 2)
        scored.append((score, node["path"], items))
    if scored:
        scored.sort(key=lambda x: (-x[0], len(x[1])))
        best_path = scored[0][1]
        # Exclude containers nested inside the selected container.
        items = scored[0][2]
        # Ensure candidate plans are not accidentally found inside one plan.
        return items
    # Fallback: a single plan object.
    for node in nodes:
        if node["kind"] == "object":
            nk = _norm(node["key"])
            if nk in ("plan", "candidate", "proposal", "protocol", "experiment", "方案"):
                return [{"path": node["path"], "data": node["value"], "version_hint": None, "index": 0}]
    return []


def plan_label(data: dict[str, Any], idx: int, hint: str | None) -> str:
    nks = {_norm(k): v for k, v in data.items() if isinstance(v, (str, int, float))}
    for key in ("version", "versionid", "versiontag", "planid", "candidateid", "optionid",
                "versionlabel", "label", "id", "name", "title", "v", "版本", "方案编号"):
        nk = _norm(key)
        if nk in nks and str(nks[nk]).strip():
            val = str(nks[nk]).strip()
            if len(val) <= 80:
                return val
    if hint:
        return str(hint)
    return f"v{idx + 1}"


def _first_scalar(d: dict[str, Any], tokens: tuple[str, ...]) -> tuple[str | None, Any]:
    for k, v in d.items():
        nk = _norm(k)
        if any(t in nk for t in tokens) and isinstance(v, (str, int, float)) and not isinstance(v, bool):
            return k, v
    return None, None


def _parse_param_value(value: Any) -> tuple[float | None, str | None, Any]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value), None, value
    text = str(value).strip()
    m = re.search(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", text)
    num = float(m.group(0)) if m else None
    unit = None
    if m:
        rest = (text[:m.start()] + " " + text[m.end():]).strip()
        u = re.search(r"(°\s*[CFK]|℃|kg|mg|ug|mcg|g|ml|ul|l|mm|cm|m|nm|um|µm|%|rpm|hours?|hrs?|h|days?|min|s|K|C|F)\b", rest, flags=re.I)
        if u:
            unit = u.group(1).replace(" ", "")
    return num, unit, value


def _find_duration_in_text(text: str) -> dict[str, Any] | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(days?|d\b|weeks?|wks?|months?|hours?|hrs?|h\b|天|日|周|个月|月|小时)", text, flags=re.I)
    if not m:
        return None
    return parse_duration(m.group(0), key="duration")


def _extract_plan_model(raw: dict[str, Any], path: str, idx: int, version_hint: str | None) -> dict[str, Any]:
    label = plan_label(raw, idx, version_hint)
    nodes = list(walk_json(raw, path=path))
    leaves = [n for n in nodes if n["kind"] == "leaf"]
    strings = [n for n in leaves if isinstance(n["value"], str) and n["value"].strip()]
    text = "\n".join(str(n["value"]) for n in strings)
    full_text = text + "\n" + _safe_json(raw)
    model: dict[str, Any] = {
        "version": label,
        "id": label,
        "index": idx,
        "path": path,
        "raw": raw,
        "leaves": leaves,
        "nodes": nodes,
        "text": full_text,
        "text_lower": _norm_ws(full_text),
        "norm": _norm(full_text),
        "strings": strings,
    }
    # Explicit scalar fields at plan level (prefer shallow paths).
    def shallow_leaves(tokens: tuple[str, ...], exclude: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        out = []
        for n in leaves:
            nk = _norm(n["key"])
            if any(t in nk for t in tokens) and not any(e in nk for e in exclude):
                if isinstance(n["value"], (str, int, float)) and not isinstance(n["value"], bool):
                    out.append(n)
        out.sort(key=lambda n: (n["path"].count("."), n["path"].count("[")))
        return out
    # Sample size and group counts.
    sample_nodes = shallow_leaves(("samplesize", "sampletotal", "totaln", "ntotal", "participants",
                                  "subjects", "animals", "replicates", "samplenumber", "样本量",
                                  "受试者", "例数"), exclude=("limit", "max", "available", "min"))
    sample_direct = None
    for n in sample_nodes:
        v = _num(n["value"])
        if v is not None and v > 0:
            sample_direct = {"value": v, "path": n["path"], "quote": _node_text(n), "field": n["key"]}
            break
    if sample_direct is None:
        # direct "n" only when parent looks like sample/group/arm
        for n in leaves:
            if _norm(n["key"]) == "n" and any(t in _norm(n["parent_path"]) for t in ("sample", "group", "arm", "cohort", "组", "sample")):
                v = _num(n["value"])
                if v is not None:
                    sample_direct = {"value": v, "path": n["path"], "quote": _node_text(n), "field": n["key"]}
                    break
    if sample_direct is None:
        m = re.search(r"(?:sample\s*size|n\s*=|\(n\s*=|样本量|例数)[^\d]{0,12}(\d+)", text, flags=re.I)
        if m and _num(m.group(1)) is not None:
            sample_direct = {"value": _num(m.group(1)), "path": path, "quote": m.group(0), "field": "text", "from_text": True}
    groups = []
    for node in nodes:
        if node["kind"] in ("object", "list") and any(t in _norm(node["key"]) for t in ("group", "arm", "cohort", "组", "分支")):
            val = node["value"]
            vals = []
            if isinstance(val, list):
                vals = val
            elif isinstance(val, dict):
                vals = [{"name": k, **(v if isinstance(v, dict) else {"n": v})} for k, v in val.items()]
            for i, g in enumerate(vals):
                if isinstance(g, dict):
                    name_k, name_v = _first_scalar(g, ("name", "label", "group", "arm", "组", "名称"))
                    n_keys = ("n", "size", "count", "samplesize", "number", "例数", "数量")
                    num = None
                    for kk in n_keys:
                        for gk, gv in g.items():
                            if _norm(gk) == _norm(kk) and _num(gv) is not None:
                                num = _num(gv)
                                break
                        if num is not None:
                            break
                    if num is not None:
                        groups.append({"name": str(name_v if name_v is not None else f"group_{i+1}"),
                                       "n": num, "path": f"{node['path']}[{i}]" if isinstance(val, list) else f"{node['path']}.{name_v}"})
    if sample_direct is None and groups:
        total = sum(g["n"] for g in groups)
        sample_direct = {"value": total, "path": node["path"], "quote": f"sum of group n = {total:g}",
                         "field": "groups", "derived": True}
    model["sample"] = {"direct": sample_direct, "groups": groups}

    # Explicit cost fields.
    cost_nodes = shallow_leaves(("totalcost", "estimatedcost", "cost", "budget", "expense", "费用", "成本", "预算", "经费"),
                                exclude=("max", "limit", "cap", "unitprice", "price", "currency", "margin"))
    explicit_cost = None
    for n in cost_nodes:
        # Ignore nested item-level costs if a total/plan-level field exists later.
        if n["path"].count(".") > path.count(".") + 4:
            continue
        pm = parse_money(n["value"], n["key"])
        if pm and pm["amount"] is not None:
            explicit_cost = {"amount": pm["amount"], "currency": pm["currency"], "path": n["path"],
                             "quote": _node_text(n), "field": n["key"],
                             "inferred_currency": pm.get("inferred_currency", False)}
            break
    model["explicit_cost"] = explicit_cost
    if explicit_cost is None:
        m = re.search(r"(?:total\s+cost|cost|budget|费用|预算|成本)[^\d]{0,20}(?:USD|CNY|RMB|\$|¥|€|£)?\s*([\d,]+(?:\.\d+)?)", text, flags=re.I)
        if m:
            pm = parse_money(m.group(0))
            if pm:
                model["explicit_cost"] = {"amount": pm["amount"], "currency": pm["currency"],
                                          "path": path, "quote": m.group(0), "field": "text",
                                          "inferred_currency": pm.get("inferred_currency", False), "from_text": True}

    # Explicit duration fields.
    dur_nodes = shallow_leaves(("duration", "timeline", "totaltime", "totalduration", "周期", "工期", "耗时", "总时长"),
                               exclude=("limit", "max", "deadline", "unit", "days", "weeks"))
    explicit_duration = None
    for n in dur_nodes:
        pnorm = _norm(n["path"])
        if any(tok in pnorm for tok in ("steps", "step", "procedure", "workflow", "activity", "stage", "phase", "步骤")):
            continue
        # Only accept plan-level or shallow summary fields, not per-resource/per-step durations.
        tail = n["path"][len(path):] if n["path"].startswith(path) else n["path"]
        if tail.count(".") > 2:
            continue
        d = parse_duration(n["value"], n["key"])
        if d:
            explicit_duration = {"days": d["days"], "unit": d["unit"], "path": n["path"],
                                 "quote": _node_text(n), "field": n["key"], "assumed_unit": d["assumed_unit"]}
            break
    if explicit_duration is None:
        m = re.search(r"(?:total\s+duration|duration|timeline|周期|总时长|耗时)[^\d]{0,20}(\d+(?:\.\d+)?\s*(?:days?|weeks?|months?|days?|天|周|个月|月))", text, flags=re.I)
        if m:
            d = parse_duration(m.group(0), key="duration")
            if d:
                model["explicit_duration"] = {"days": d["days"], "unit": d["unit"], "path": path,
                                              "quote": m.group(0), "field": "text", "assumed_unit": d["assumed_unit"]}
    else:
        model["explicit_duration"] = explicit_duration

    # Steps and their durations.
    steps = []
    step_nodes = [n for n in nodes if n["kind"] in ("object", "list")
                  and any(t in _norm(n["key"]) for t in ("step", "steps", "procedure", "workflow", "activity",
                                                         "stage", "phase", "operation", "protocol", "步骤", "流程"))]
    for node in step_nodes:
        val = node["value"]
        vals = val if isinstance(val, list) else ([val] if isinstance(val, dict) else [])
        if isinstance(val, dict) and not any(k in _norm(k) for k in ("duration", "time", "days", "weeks", "name", "step", "阶段")):
            # mapping step name -> duration/object
            vals = [{"name": k, **(v if isinstance(v, dict) else {"duration": v})} for k, v in val.items()]
        for i, st in enumerate(vals):
            if isinstance(st, dict):
                name_k, name_v = _first_scalar(st, ("name", "step", "title", "activity", "label", "description", "步骤", "名称"))
                dur = None
                for k, v in st.items():
                    if any(t in _norm(k) for t in ("duration", "time", "days", "weeks", "hours", "耗时", "时长", "周期")):
                        dd = parse_duration(v, k)
                        if dd:
                            dur = dd
                            break
                steps.append({"name": str(name_v if name_v is not None else f"step_{i+1}"),
                              "duration_days": dur["days"] if dur else None,
                              "unit": dur["unit"] if dur else None,
                              "quote": _safe_json(st)[:400], "path": f"{node['path']}[{i}]" if isinstance(val, list) else node["path"]})
            elif isinstance(st, str):
                dd = _find_duration_in_text(st)
                steps.append({"name": st[:160], "duration_days": dd["days"] if dd else None,
                              "unit": dd["unit"] if dd else None, "quote": st[:400], "path": node["path"]})
    # Deduplicate step containers when nested.
    if len(steps) > 1:
        seen_q = set()
        uniq = []
        for st in steps:
            k = st["quote"][:150]
            if k not in seen_q:
                seen_q.add(k)
                uniq.append(st)
        steps = uniq
    model["steps"] = steps

    # Resource/material requests.
    requests = []
    req_nodes = [n for n in nodes if n["kind"] in ("object", "list")
                 and any(t in _norm(n["key"]) for t in ("resource", "equipment", "device", "instrument",
                                                        "material", "reagent", "consumable", "supply",
                                                        "supplies", "asset", "设备", "仪器", "材料", "试剂", "耗材", "资源"))]
    for node in req_nodes:
        val = node["value"]
        vals = []
        if isinstance(val, list):
            vals = val
        elif isinstance(val, dict):
            # dict mapping item name -> quantity/dict
            if any(_norm(k) in ("name", "item", "resource", "equipment") for k in val.keys()):
                vals = [val]
            else:
                for k, v in val.items():
                    if isinstance(v, dict):
                        item = {"name": k, **v}
                    else:
                        item = {"name": k, "quantity": v}
                    vals.append(item)
        for i, item in enumerate(vals):
            if isinstance(item, str):
                requests.append({"name": item.strip(), "quantity": None, "path": f"{node['path']}[{i}]",
                                 "quote": item.strip(), "from_text": True})
            elif isinstance(item, dict):
                nk, nv = _first_scalar(item, ("name", "item", "resource", "equipment", "device", "material",
                                               "reagent", "consumable", "supply", "label", "名称", "设备", "材料", "试剂"))
                if nv is None:
                    continue
                qty = None
                unit = None
                for k, v in item.items():
                    if any(t in _norm(k) for t in ("quantity", "qty", "count", "amount", "number", "n", "数量")):
                        qty = _num(v)
                        if qty is not None:
                            break
                unit_v = None
                for _k, _v in item.items():
                    if _norm(_k) in ("unit", "units", "unitname", "单位") and isinstance(_v, (str, int, float)) and not isinstance(_v, bool):
                        unit_v = _v
                        break
                unit = str(unit_v) if unit_v is not None else None
                requests.append({"name": str(nv).strip(), "quantity": qty, "unit": unit,
                                 "path": f"{node['path']}[{i}]" if isinstance(val, list) else f"{node['path']}.{nv}",
                                 "quote": _safe_json(item)[:400], "raw": item})
    # Explicit "equipment"/"materials" scalar strings: split if short list.
    for n in leaves:
        if isinstance(n["value"], str) and any(t in _norm(n["key"]) for t in ("equipment", "materials", "reagents", "设备", "材料", "试剂")):
            txt = n["value"].strip()
            if txt and len(txt) < 200 and not any(r["name"] == txt for r in requests):
                requests.append({"name": txt, "quantity": None, "path": n["path"], "quote": txt, "from_text": True})
    model["requests"] = requests

    # plan group counts / control mention handled by text and groups.
    model["groups"] = groups
    return model


# ---------------------------------------------------------------------------
# Contract extraction
# ---------------------------------------------------------------------------

def _norm_status(raw: Any) -> str:
    if isinstance(raw, bool):
        return "available_in_house" if raw else "unavailable"
    s = _norm_ws(raw)
    sc = _norm(raw)
    # Negative states must be checked before "available" because "unavailable" contains it.
    if any(k in s for k in ("unavailable", "not available", "notavailable", "out of service", "outofservice", "broken",
                            "missing", "none", "不具备", "没有", "不可用", "故障", "无")):
        return "unavailable"
    if any(k in s for k in ("purchase", "buy", "procure", "order", "commercial", "vendor", "supplier",
                            "采购", "购买", "订购", "外购", "供应商")):
        return "purchase"
    if any(k in s for k in ("outsource", "external", "third party", "thirdparty", "third-party", "service",
                            "collaborate", "collaboration", "外协", "外包", "第三方", "合作", "委托")):
        return "outsource"
    if any(k in s for k in ("available", "in house", "in-house", "owned", "existing", "present", "yes",
                            "有", "已有", "现有", "具备", "本实验室", "内部")) or any(k in sc for k in ("inhouse", "available")):
        return "available_in_house"
    return "unknown"


def _infer_name(d: dict[str, Any], node: dict[str, Any]) -> str:
    _, nv = _first_scalar(d, ("name", "item", "resource", "equipment", "device", "instrument", "material",
                              "reagent", "consumable", "supply", "service", "asset", "label", "title",
                              "名称", "设备", "材料", "试剂", "服务"))
    if nv is not None and str(nv).strip():
        return str(nv).strip()
    # Infer from key/path segment.
    last = node["key"]
    if not last:
        p = re.sub(r"\[\d+\]", "", node["path"])
        parts = p.split(".")
        last = parts[-1] if parts else ""
    if _norm(last) in ("equipment", "resources", "items", "list", "data", "inventory", "materials", "reagents"):
        p = node["path"].split(".")
        last = p[-2] if len(p) >= 2 else last
    return str(last).strip("[]$. ")


def _parse_resource_dict(d: dict[str, Any], node: dict[str, Any]) -> dict[str, Any] | None:
    # Skip contract containers that merely contain a "resource"/"price"/"booking" section.
    explicit_name = any(_norm(k) in ("name", "item", "resource", "equipment", "device", "instrument", "material",
                                     "reagent", "consumable", "supply", "service", "asset", "label", "title",
                                     "名称", "设备", "材料", "试剂", "服务") for k in d.keys())
    if not explicit_name and any(_norm(k) in ("resource", "price", "booking", "budget", "deadline", "samples",
                                              "sample", "parameters", "approval", "contracts", "contract") for k in d.keys()):
        return None
    name = _infer_name(d, node)
    if not name:
        return None
    status_raw = None
    for k, v in d.items():
        if any(t in _norm(k) for t in ("status", "availability", "available", "provision", "mode", "access", "ownership", "source", "state", "状态", "来源", "可用")):
            if isinstance(v, (str, bool)):
                status_raw = v
                break
    qty = None
    for k, v in d.items():
        if any(t in _norm(k) for t in ("quantity", "qty", "capacity", "count", "availableunits", "unitsavailable", "数量", "容量")):
            qty = _num(v)
            if qty is not None:
                break
    price = None
    currency = ""
    for k, v in d.items():
        if any(t in _norm(k) for t in ("unitprice", "price", "cost", "fee", "rate", "quote", "单价", "价格", "费用")):
            pm = parse_money(v, k)
            if pm:
                price = pm["amount"]
                currency = pm["currency"]
                break
    lead = None
    lead_raw = None
    for k, v in d.items():
        if any(t in _norm(k) for t in ("leadtime", "delivery", "waiting", "wait", "booking", "lead", "到货", "货期", "等待", "预约", "提前期")):
            dd = parse_duration(v, k)
            if dd:
                lead = dd["days"]
                lead_raw = dd
                break
    unit_v = None
    for _k, _v in d.items():
        if _norm(_k) in ("unit", "units", "unitname", "单位") and isinstance(_v, (str, int, float)) and not isinstance(_v, bool):
            unit_v = _v
            break
    capability = None
    for k, v in d.items():
        if any(t in _norm(k) for t in ("capability", "spec", "specification", "precision", "range", "capacity", "能力", "规格", "精度", "量程")) and isinstance(v, (str, int, float)):
            capability = v
            break
    rec = {
        "name": name, "norm": _norm(name), "status": _norm_status(status_raw) if status_raw is not None else "unknown",
        "status_raw": status_raw, "quantity": qty, "unit": str(unit_v) if unit_v is not None else None,
        "price": price, "currency": currency, "lead_days": lead, "lead_raw": lead_raw,
        "capability": capability, "path": node["path"], "raw": d,
    }
    return rec


def extract_contracts(root: Any, candidate_paths: list[str]) -> dict[str, Any]:
    nodes = []
    for n in walk_json(root):
        if any(_inside(n["path"], cp) for cp in candidate_paths):
            continue
        nodes.append(n)
    leaves = [n for n in nodes if n["kind"] == "leaf"]
    contract_text = "\n".join(str(n["value"]) for n in leaves if isinstance(n["value"], str))
    contract_norm = _norm_ws(contract_text)

    def path_has(n: dict[str, Any], tokens: tuple[str, ...]) -> bool:
        s = _norm(n["path"] + " " + str(n["key"]))
        return any(t in s for t in tokens)

    # Currency.
    currency = ""
    for n in leaves:
        if any(t in _norm(n["key"]) for t in ("currency", "币种")) and isinstance(n["value"], str):
            currency = n["value"].upper()
            break
    if not currency:
        m = re.search(r"\b(USD|CNY|RMB|EUR|GBP|JPY)\b", contract_text)
        if m:
            currency = m.group(1).upper()

    # Budget limit.
    budget_hits = []
    for n in leaves:
        nk = _norm(n["key"])
        pn = _norm(n["path"])
        if any(t in nk for t in ("budgetmax", "maxbudget", "budgetlimit", "budgetcap", "availablebudget",
                                 "maximum budget", "预算上限", "经费上限", "可用预算")) or (
                nk in ("budget", "totalbudget", "budgettotal") and any(t in pn for t in ("contract", "limit", "rule", "constraint", "预算"))):
            pm = parse_money(n["value"], n["key"], currency)
            if pm and pm["amount"] is not None:
                budget_hits.append({"amount": pm["amount"], "currency": pm["currency"] or currency,
                                    "path": n["path"], "quote": _node_text(n), "key": n["key"]})
    # Also inspect budget-like objects with max/limit fields.
    for n in nodes:
        if n["kind"] == "object" and "budget" in _norm(n["path"]):
            d = n["value"]
            for k, v in d.items():
                if any(t in _norm(k) for t in ("max", "limit", "cap", "available", "total", "上限")):
                    pm = parse_money(v, k, currency)
                    if pm and pm["amount"] is not None:
                        budget_hits.append({"amount": pm["amount"], "currency": pm["currency"] or currency,
                                            "path": f"{n['path']}.{k}", "quote": f"{k}={v}", "key": k})
    budget_limit = None
    if budget_hits:
        budget_hits.sort(key=lambda h: (0 if any(t in _norm(h["key"] + h["path"]) for t in ("max", "limit", "cap", "上限")) else 1, h["path"]))
        budget_limit = budget_hits[0]

    # Deadline / timeline limit.
    deadline_hits = []
    for n in leaves:
        nk = _norm(n["key"])
        pn = _norm(n["path"])
        deadline_key = any(t in nk for t in ("deadline", "maxduration", "timelinelimit", "timelimit", "projectduration",
                                            "availabletime", "horizon", "dueday", "截止", "工期上限", "时间上限", "周期上限", "项目周期"))
        deadline_path = any(t in pn for t in ("deadline", "timelinelimit", "maxduration", "projectduration", "horizon", "dueday", "截止", "工期上限", "时间上限", "周期上限"))
        if deadline_key or (deadline_path and any(t in nk for t in ("max", "limit", "days", "duration", "time", "值", "上限"))):
            dd = parse_duration(n["value"], n["key"])
            if dd:
                deadline_hits.append({"days": dd["days"], "raw": n["value"], "unit": dd["unit"],
                                      "path": n["path"], "quote": _node_text(n), "key": n["key"]})
    deadline = None
    if deadline_hits:
        deadline_hits.sort(key=lambda h: h["path"])
        deadline = deadline_hits[0]

    # Sample limits.
    sample_limits = []
    sample_mins = []
    for n in leaves:
        nk = _norm(n["key"])
        pn = _norm(n["path"])
        sample_path = any(t in pn for t in ("samplecontract", "samplelimit", "samples", "sample", "cohort", "样本"))
        if any(t in nk for t in ("samplelimit", "maxsample", "maxsamples", "availablesamples", "sampleavailable",
                                 "cohortsize", "samplecap", "samplequota", "样本上限", "可用样本", "库存样本",
                                 "最大样本量", "样本量上限")) or (
                sample_path and any(t in nk for t in ("max", "available", "limit", "cap", "quota", "上限", "可用", "总数"))):
            val = _num(n["value"])
            if val is not None:
                sample_limits.append({"value": float(val), "path": n["path"], "quote": _node_text(n), "key": n["key"]})
        if any(t in nk for t in ("minsample", "requiredsample", "requiredn", "minimumsample", "targetsample",
                                 "最小样本量", "所需样本量", "目标样本量")) or (
                sample_path and any(t in nk for t in ("min", "required", "minimum", "target", "最低", "所需", "目标"))):
            val = _num(n["value"])
            if val is not None:
                sample_mins.append({"value": float(val), "path": n["path"], "quote": _node_text(n), "key": n["key"]})
    sample_limit = min(sample_limits, key=lambda x: x["value"]) if sample_limits else None
    sample_min = max(sample_mins, key=lambda x: x["value"]) if sample_mins else None

    # Parameter domains.
    domains: list[dict[str, Any]] = []

    def parse_domain_obj(name: str, d: dict[str, Any], path: str) -> dict[str, Any]:
        mn = mx = None
        allowed = None
        unit = None
        required = False
        for k, v in d.items():
            nk = _norm(k)
            if nk in ("min", "minimum", "lower", "lowerbound", "low", "minvalue", "最小值", "下限"):
                mn = _num(v)
            elif nk in ("max", "maximum", "upper", "upperbound", "high", "maxvalue", "最大值", "上限"):
                mx = _num(v)
            elif nk in ("allowed", "enum", "values", "options", "set", "allowedvalues", "可选值", "允许值"):
                if isinstance(v, list):
                    allowed = v
                else:
                    allowed = [x.strip() for x in re.split(r"[,;/，；]", str(v)) if x.strip()]
            elif nk in ("unit", "units", "单位"):
                unit = str(v)
            elif nk in ("required", "mandatory", "must", "必需"):
                required = bool(v) if isinstance(v, bool) else str(v).lower() in ("true", "yes", "1", "是", "required", "必须")
        # range strings
        if (mn is None or mx is None) and isinstance(d.get("range"), (str, list)):
            rng = d.get("range")
            if isinstance(rng, list) and len(rng) == 2:
                mn, mx = _num(rng[0]), _num(rng[1])
            elif isinstance(rng, str):
                m = re.search(r"([-+]?\d+(?:\.\d+)?)\s*(?:-|to|~|–)\s*([-+]?\d+(?:\.\d+)?)", rng)
                if m:
                    mn, mx = _num(m.group(1)), _num(m.group(2))
        return {"name": name, "norm": _norm(name), "min": mn, "max": mx, "allowed": allowed,
                "unit": unit, "required": required, "path": path, "raw": d}

    domain_roots = []
    for n in nodes:
        if n["kind"] not in ("object", "list"):
            continue
        npn = _norm(n["path"] + " " + str(n["key"]))
        if any(n["path"].startswith(cp) for cp in candidate_paths):
            continue
        if any(t in npn for t in (
                "parameterdomain", "parameterrange", "parameterlimit", "paramdomain", "paramrange",
                "parameterbounds", "parametercontract", "parameters", "contracts.parameters",
                "参数范围", "参数域", "参数约束")):
            domain_roots.append(n)
    accepted_domain_paths = set()
    for n in domain_roots:
        val = n["value"]
        if isinstance(val, dict):
            # Single domain object?
            if any(_norm(k) in ("min", "max", "minimum", "maximum", "allowed", "enum", "range", "unit") for k in val.keys()):
                name = n["key"] or "parameter"
                domains.append(parse_domain_obj(name, val, n["path"]))
                accepted_domain_paths.add(n["path"])
            else:
                for k, v in val.items():
                    if isinstance(v, dict):
                        domains.append(parse_domain_obj(str(k), v, f"{n['path']}.{k}"))
                        accepted_domain_paths.add(f"{n['path']}.{k}")
                    elif isinstance(v, list):
                        # [min,max] or allowed enum
                        nums = [_num(x) for x in v]
                        if len(v) == 2 and all(x is not None for x in nums):
                            domains.append({"name": str(k), "norm": _norm(k), "min": nums[0], "max": nums[1],
                                            "allowed": None, "unit": None, "required": False,
                                            "path": f"{n['path']}.{k}", "raw": v})
                        else:
                            domains.append({"name": str(k), "norm": _norm(k), "min": None, "max": None,
                                            "allowed": v, "unit": None, "required": False,
                                            "path": f"{n['path']}.{k}", "raw": v})
                        accepted_domain_paths.add(f"{n['path']}.{k}")
                    elif isinstance(v, (int, float)) and not isinstance(v, bool):
                        # scalar allowed/example value: not a bounded domain by itself
                        continue
        elif isinstance(val, list):
            for i, item in enumerate(val):
                if isinstance(item, dict):
                    name = str(item.get("name") or item.get("parameter") or item.get("param") or item.get("id") or f"parameter_{i+1}")
                    domains.append(parse_domain_obj(name, item, f"{n['path']}[{i}]"))
                    accepted_domain_paths.add(f"{n['path']}[{i}]")
    # Flat min/max leaves (e.g., temperature_min / temperature_max).
    grouped: dict[str, dict[str, Any]] = {}
    for n in leaves:
        nk = _norm(n["key"])
        pn = _norm(n["path"])
        if not any(t in pn for t in ("parameter", "domain", "range", "limit", "参数")):
            continue
        m = re.match(r"(.+?)(min|minimum|max|maximum|lower|upper|allowed|enum|unit)$", nk)
        if not m:
            continue
        stem, suffix = m.group(1), m.group(2)
        if any(b in stem for b in ("budget", "sample", "time", "deadline", "cost", "price", "approval")):
            continue
        rec = grouped.setdefault(stem, {"name": stem, "norm": stem, "min": None, "max": None,
                                        "allowed": None, "unit": None, "required": False,
                                        "path": n["path"], "raw": {}})
        if suffix in ("min", "minimum", "lower"):
            rec["min"] = _num(n["value"])
        elif suffix in ("max", "maximum", "upper"):
            rec["max"] = _num(n["value"])
        elif suffix in ("allowed", "enum"):
            rec["allowed"] = n["value"] if isinstance(n["value"], list) else [x.strip() for x in re.split(r"[,;/，；]", str(n["value"])) if x.strip()]
        elif suffix == "unit":
            rec["unit"] = str(n["value"])
        rec["raw"][n["key"]] = n["value"]
    for rec in grouped.values():
        if rec["min"] is not None or rec["max"] is not None or rec["allowed"]:
            domains.append(rec)
    # Deduplicate domains by (norm, path).
    seen_dom = set()
    unique_domains = []
    for d in domains:
        key = (d.get("norm"), d.get("path"))
        if key not in seen_dom:
            seen_dom.add(key)
            unique_domains.append(d)
    domains = unique_domains

    # Resource inventory.
    resources: list[dict[str, Any]] = []
    res_nodes = []
    for n in nodes:
        if n["kind"] not in ("object", "list"):
            continue
        pn = _norm(n["path"] + " " + str(n["key"]))
        if any(t in pn for t in ("resourcecontract", "resourceinventory", "resources", "equipment", "inventory",
                                 "device", "instrument", "facility", "capability", "materials", "reagents",
                                 "consumables", "supplies", "service", "资源", "设备", "仪器", "库存", "材料", "试剂", "耗材")):
            # Skip pure price/booking wrappers unless they contain resource entities.
            if any(t in _norm(n["key"] + " " + n["path"]) for t in ("price", "pricing", "cost", "booking", "schedule")):
                continue
            res_nodes.append(n)
    seen_res_paths = set()
    for n in res_nodes:
        val = n["value"]
        if isinstance(val, list):
            for i, item in enumerate(val):
                if isinstance(item, dict):
                    rec = _parse_resource_dict(item, {"path": f"{n['path']}[{i}]", "key": ""})
                    if rec and rec["path"] not in seen_res_paths:
                        resources.append(rec)
                        seen_res_paths.add(rec["path"])
                elif isinstance(item, str) and item.strip():
                    rec = {"name": item.strip(), "norm": _norm(item), "status": "unknown", "quantity": None,
                           "unit": None, "price": None, "currency": "", "lead_days": None, "path": f"{n['path']}[{i}]",
                           "raw": item}
                    if rec["path"] not in seen_res_paths:
                        resources.append(rec)
                        seen_res_paths.add(rec["path"])
        elif isinstance(val, dict):
            # If this dict itself is an entity (has name/status/price), parse it; else mapping name->dict.
            if any(_norm(k) in ("name", "item", "resource", "equipment", "device", "instrument", "material", "reagent") for k in val.keys()):
                rec = _parse_resource_dict(val, n)
                if rec and rec["path"] not in seen_res_paths:
                    resources.append(rec)
                    seen_res_paths.add(rec["path"])
            else:
                for k, v in val.items():
                    if isinstance(v, dict):
                        item = {"name": str(k), **v}
                        rec = _parse_resource_dict(item, {"path": f"{n['path']}.{k}", "key": ""})
                        if rec and rec["path"] not in seen_res_paths:
                            resources.append(rec)
                            seen_res_paths.add(rec["path"])
                    elif isinstance(v, (str, int, float)) and not isinstance(v, bool):
                        # mapping name -> status string
                        rec = {"name": str(k), "norm": _norm(k), "status": _norm_status(v),
                               "quantity": None, "unit": None, "price": None, "currency": "",
                               "lead_days": None, "path": f"{n['path']}.{k}", "raw": v}
                        if rec["path"] not in seen_res_paths:
                            resources.append(rec)
                            seen_res_paths.add(rec["path"])
    # Also scan all dict objects that look like resource entities even under different keys.
    for n in nodes:
        if n["kind"] != "object" or n["path"] in seen_res_paths:
            continue
        d = n["value"]
        if not isinstance(d, dict):
            continue
        has_name = any(_norm(k) in ("name", "item", "resource", "equipment", "device", "instrument", "material", "reagent") for k in d.keys())
        has_status = any(any(t in _norm(k) for t in ("status", "availability", "provision", "access", "ownership")) for k in d.keys())
        has_price = any(any(t in _norm(k) for t in ("price", "unitprice", "fee", "quote")) for k in d.keys())
        has_lead = any(any(t in _norm(k) for t in ("leadtime", "delivery", "waiting", "booking")) for k in d.keys())
        pn = _norm(n["path"])
        if has_name and (has_status or has_price or has_lead) and not any(t in pn for t in (
                "candidate", "plan", "version", "booking", "price", "pricing", "cost", "budget")):
            rec = _parse_resource_dict(d, n)
            if rec and rec["path"] not in seen_res_paths:
                resources.append(rec)
                seen_res_paths.add(rec["path"])

    # Price items.
    prices: list[dict[str, Any]] = []
    for rec in resources:
        if rec.get("price") is not None:
            prices.append({"name": rec["name"], "norm": rec["norm"], "unit_price": rec["price"],
                           "currency": rec.get("currency", ""), "unit": rec.get("unit"),
                           "path": rec["path"], "source": "resource"})
    for n in nodes:
        if n["kind"] == "object":
            pn = _norm(n["path"] + " " + str(n["key"]))
            if not any(t in pn for t in ("price", "pricing", "cost", "fee", "tariff", "quote", "rate", "单价", "价格", "费用", "报价")):
                continue
            d = n["value"]
            if isinstance(d, dict):
                # A price item object such as {"name": "Kit", "unit_cost": 200}.
                item_name = None
                for _k, _v in d.items():
                    if _norm(_k) in ("name", "item", "resource", "material", "reagent", "equipment", "名称", "材料"):
                        if isinstance(_v, str) and _v.strip():
                            item_name = _v.strip()
                            break
                if item_name:
                    p = None
                    cur = currency
                    u = None
                    for kk, vv in d.items():
                        if any(t in _norm(kk) for t in ("unitprice", "price", "unitcost", "cost", "fee", "rate", "quote", "单价", "价格", "费用")):
                            pm = parse_money(vv, kk, currency)
                            if pm:
                                p, cur = pm["amount"], pm["currency"] or currency
                        if _norm(kk) in ("unit", "units", "单位"):
                            u = str(vv)
                    if p is not None:
                        prices.append({"name": item_name, "norm": _norm(item_name), "unit_price": p,
                                       "currency": cur, "unit": u, "path": n["path"], "source": "price-item"})
                    continue
                for k, v in d.items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        pm = parse_money(v, str(k), currency)
                        if pm:
                            prices.append({"name": str(k), "norm": _norm(k), "unit_price": pm["amount"],
                                           "currency": pm["currency"] or currency, "unit": None,
                                           "path": f"{n['path']}.{k}", "source": "price-map"})
                    elif isinstance(v, dict):
                        p = None
                        u = None
                        cur = currency
                        for kk, vv in v.items():
                            if any(t in _norm(kk) for t in ("unitprice", "price", "cost", "fee", "rate", "quote", "单价", "价格")):
                                pm = parse_money(vv, kk, currency)
                                if pm:
                                    p, cur = pm["amount"], pm["currency"] or currency
                            if _norm(kk) in ("unit", "units", "单位"):
                                u = str(vv)
                        if p is not None:
                            prices.append({"name": str(k), "norm": _norm(k), "unit_price": p,
                                           "currency": cur, "unit": u, "path": f"{n['path']}.{k}", "source": "price-dict"})
    for n in leaves:
        if not isinstance(n["value"], (int, float)) or isinstance(n["value"], bool):
            continue
        pn = _norm(n["path"])
        nk = _norm(n["key"])
        if any(t in pn for t in ("price", "pricing", "cost", "fee", "tariff", "quote", "rate", "单价", "价格", "费用", "报价")):
            if any(t in nk for t in ("total", "budget", "max", "limit", "currency", "sum")):
                continue
            pm = parse_money(n["value"], n["key"], currency)
            if pm:
                name = n["key"] if not _norm(n["key"]) in ("value", "amount", "unitprice", "price", "cost") else n["path"].split(".")[-2]
                prices.append({"name": name, "norm": _norm(name), "unit_price": pm["amount"],
                               "currency": pm["currency"] or currency, "unit": None, "path": n["path"], "source": "leaf"})
    # Deduplicate price records by name/path (prefer resource/price-dict).
    seen_prices = set()
    unique_prices = []
    for p in prices:
        key = (p.get("norm"), round(float(p["unit_price"]), 6), p.get("path"))
        if key not in seen_prices:
            seen_prices.add(key)
            unique_prices.append(p)
    prices = unique_prices

    # Booking records.
    bookings: list[dict[str, Any]] = []
    for n in nodes:
        if n["kind"] != "object":
            continue
        pn = _norm(n["path"] + " " + str(n["key"]))
        if not any(t in pn for t in ("booking", "schedule", "availability", "leadtime", "delivery", "waiting",
                                     "queue", "slot", "calendar", "预约", "排期", "档期", "到货", "货期")):
            continue
        d = n["value"]
        # entity or mapping name -> dict
        candidates = []
        if any(_norm(k) in ("name", "item", "resource", "equipment", "device", "instrument") for k in d.keys()):
            candidates.append((_infer_name(d, n), d, n["path"]))
        else:
            for k, v in d.items():
                if isinstance(v, dict):
                    candidates.append((str(k), v, f"{n['path']}.{k}"))
        for name, item, path in candidates:
            lead = None
            lead_raw = None
            for k, v in item.items():
                if any(t in _norm(k) for t in ("leadtime", "delivery", "waiting", "wait", "booking", "lead", "到货", "货期", "等待", "预约", "提前期")):
                    dd = parse_duration(v, k)
                    if dd:
                        lead, lead_raw = dd["days"], dd
                        break
            available_from = None
            for k, v in item.items():
                if any(t in _norm(k) for t in ("availablefrom", "nextavailable", "firstslot", "startday", "availableday", "可预约", "开始")):
                    dd = parse_duration(v, k) if not isinstance(v, (int, float)) else parse_duration(v, k)
                    if dd:
                        available_from = dd["days"]
            capacity = None
            for k, v in item.items():
                if any(t in _norm(k) for t in ("capacity", "slots", "slotcount", "num", "数量", "容量", "机时")):
                    capacity = _num(v)
                    if capacity is not None:
                        break
            bookings.append({"name": name, "norm": _norm(name), "lead_days": lead, "lead_raw": lead_raw,
                             "available_from_days": available_from, "capacity": capacity,
                             "path": path, "raw": item})

    # Approval records.
    approval_records = []
    for n in nodes:
        pn = _norm(n["path"] + " " + str(n["key"]))
        if any(t in pn for t in ("approval", "ethic", "irb", "iacuc", "reviewtime", "安全审批", "伦理审批", "审批")):
            if n["kind"] == "object":
                for k, v in n["value"].items():
                    if any(t in _norm(k) for t in ("time", "days", "weeks", "duration", "周期", "时间", "days")) or isinstance(v, (int, float, str)):
                        dd = parse_duration(v, k)
                        if dd and any(t in _norm(k) for t in ("time", "days", "weeks", "duration", "周期", "时间")):
                            approval_records.append({"name": n["key"] or "approval", "days": dd["days"],
                                                     "path": f"{n['path']}.{k}", "quote": f"{k}={v}"})
            elif n["kind"] == "leaf":
                dd = parse_duration(n["value"], n["key"])
                if dd and any(t in _norm(n["key"]) for t in ("days", "time", "weeks", "duration", "周期", "时间")):
                    approval_records.append({"name": n["key"], "days": dd["days"], "path": n["path"],
                                             "quote": _node_text(n)})

    # Deduplicate approval records by path.
    _seen_appr = set()
    _uniq_appr = []
    for a in approval_records:
        if a.get("path") not in _seen_appr:
            _seen_appr.add(a.get("path"))
            _uniq_appr.append(a)
    approval_records = _uniq_appr

    # Parameter domain aliases.
    return {
        "currency": currency,
        "budget_limit": budget_limit,
        "budget_hits": budget_hits,
        "deadline": deadline,
        "deadline_hits": deadline_hits,
        "sample_limit": sample_limit,
        "sample_min": sample_min,
        "sample_limits": sample_limits,
        "sample_mins": sample_mins,
        "domains": domains,
        "resources": resources,
        "prices": prices,
        "bookings": bookings,
        "approvals": approval_records,
        "text": contract_text,
        "nodes": nodes,
    }


# ---------------------------------------------------------------------------
# Matching helpers
# ---------------------------------------------------------------------------

def _best_name_match(name: str, items: list[dict[str, Any]], key: str = "norm") -> dict[str, Any] | None:
    n = _norm(name)
    if not n:
        return None
    exact = [x for x in items if x.get(key) == n]
    if exact:
        return exact[0]
    contains = [x for x in items if x.get(key) and (x[key] in n or n in x[key]) and min(len(x[key]), len(n)) >= 2]
    if contains:
        contains.sort(key=lambda x: abs(len(x.get(key, "")) - len(n)))
        return contains[0]
    # token overlap
    toks = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", _norm_ws(name)))
    best = None
    best_score = 0
    for x in items:
        xt = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", _norm_ws(x.get("name", ""))))
        if not xt:
            continue
        ov = len(toks & xt)
        if ov > best_score:
            best_score, best = ov, x
    return best if best_score >= 1 and best_score >= min(len(toks), 2) else None


def _match_domain(param_key: str, domains: list[dict[str, Any]]) -> dict[str, Any] | None:
    nk = _norm(param_key)
    if not nk:
        return None
    for d in domains:
        if d.get("norm") == nk:
            return d
    # suffix/unit-stripped match
    for d in domains:
        dn = d.get("norm", "")
        if dn and (dn in nk or nk in dn) and min(len(dn), len(nk)) >= 3:
            return d
    return None


# ---------------------------------------------------------------------------
# Audit / check creation
# ---------------------------------------------------------------------------

class Auditor:
    def __init__(self, contract: dict[str, Any], lang: str, case_path: Path):
        self.contract = contract
        self.lang = lang
        self.case_path = case_path
        self.sources: list[dict[str, Any]] = []
        self.findings: list[dict[str, Any]] = []
        self.pending: list[dict[str, Any]] = []
        self._seen = set()

    def t(self, zh: str, en: str) -> str:
        return zh if self.lang == "zh" else en

    def loc_case(self, path: str, quote: Any = None, field: str | None = None,
                 candidate: str | None = None) -> dict[str, Any]:
        return {
            "file": "case.json", "json_path": path, "field": field,
            "candidate_id": candidate,
            "quote": str(quote) if quote is not None else "",
        }

    def add_check(self, candidate: dict[str, Any], category: str, check_id: str, status: str,
                  severity: str, title: str, description: str, location: dict[str, Any] | None,
                  quote: str = "", calculation: dict[str, Any] | None = None,
                  recommendation: str = "", blocking: bool = False,
                  evidence: list[dict[str, Any]] | None = None,
                  defect_type: str | None = None) -> dict[str, Any]:
        check = {
            "id": check_id,
            "candidate_version": candidate.get("version"),
            "category": category,
            "category_zh": CATEGORY_ZH.get(category, category),
            "status": status,  # pass / issue / insufficient / not_applicable
            "severity": severity,
            "title": title,
            "description": description,
            "location": location or {},
            "quote": quote,
            "evidence": evidence or ([location] if location else []),
            "calculation": calculation or {},
            "recommendation": recommendation,
            "blocking": blocking,
            "defect_type": defect_type or ("error" if blocking else ("insufficient_evidence" if status == "insufficient" else ("suggestion" if status == "pass" else "norm_issue"))),
        }
        candidate.setdefault("checks", []).append(check)
        if status in ("issue", "insufficient"):
            key = (check_id, candidate.get("version"), _norm_ws(quote)[:100], _norm_ws(description)[:100])
            if key not in self._seen:
                self._seen.add(key)
                finding = dict(check)
                finding["id"] = f"F{len(self.findings) + 1:03d}"
                finding["candidate_version"] = candidate.get("version")
                self.findings.append(finding)
        if status == "insufficient" or (status == "issue" and not blocking and defect_type == "insufficient_evidence"):
            item = {"candidate_version": candidate.get("version"), "category": category,
                    "reason": description, "location": location or {},
                    "quote": quote, "recommendation": recommendation}
            if item not in self.pending:
                self.pending.append(item)
        return check

    def pending_add(self, reason: str, category: str = "general", candidate_version: str | None = None,
                    location: dict[str, Any] | None = None, detail: str = "") -> None:
        item = {"candidate_version": candidate_version, "category": category, "reason": reason,
                "location": location or {}, "detail": detail or reason, "type": "pending_review"}
        if item not in self.pending:
            self.pending.append(item)


def _text_has(text_norm: str, terms: list[str]) -> bool:
    for term in terms:
        t = _norm_ws(term)
        if not t:
            continue
        if re.search(r"[\u4e00-\u9fff]", t):
            if t in text_norm:
                return True
        else:
            if re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", text_norm):
                return True
    return False


def _first_text_match(model: dict[str, Any], terms: list[str]) -> dict[str, Any] | None:
    """Find the first field whose key or string value matches a term; return path/quote."""
    # Prefer explicit field names such as hypothesis, variables, control_group.
    for n in model.get("leaves", []):
        if n.get("key") is None:
            continue
        k = _norm_ws(n.get("key", ""))
        for term in terms:
            t = _norm_ws(term)
            if (re.search(r"[\u4e00-\u9fff]", t) and t in k) or (not re.search(r"[\u4e00-\u9fff]", t) and re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", k)):
                quote = f"{n.get('key')}={n.get('value')}" if not isinstance(n.get("value"), (dict, list)) else str(n.get("key"))
                return {"path": n["path"], "key": n["key"], "quote": quote}
    for n in model.get("strings", []):
        s = _norm_ws(n["value"])
        for term in terms:
            t = _norm_ws(term)
            if (re.search(r"[\u4e00-\u9fff]", t) and t in s) or (not re.search(r"[\u4e00-\u9fff]", t) and re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", s)):
                quote = str(n["value"])
                return {"path": n["path"], "key": n["key"], "quote": quote}
    return None


def _plan_resource_requests(model: dict[str, Any], contract: dict[str, Any]) -> list[dict[str, Any]]:
    reqs = []
    seen = set()
    for req in model.get("requests", []):
        matched = _best_name_match(req.get("name", ""), contract.get("resources", []))
        req2 = dict(req)
        req2["matched"] = matched
        reqs.append(req2)
        seen.add(_norm(req.get("name", "")))
    # If plan has no structured resource requests, detect contract resource names in plan text.
    if not reqs:
        for rec in contract.get("resources", []):
            name = rec.get("name", "")
            if name and _text_has(model.get("text_lower", ""), [name]):
                reqs.append({"name": name, "quantity": None, "path": model.get("path", "$"),
                             "quote": name, "matched": rec, "from_text": True})
    # Dedupe matched/unknown names.
    out = []
    seen2 = set()
    for r in reqs:
        key = (_norm(r.get("name", "")), r.get("path"))
        if key not in seen2:
            seen2.add(key)
            out.append(r)
    return out


def _get_contract_limits(contract: dict[str, Any]) -> dict[str, Any]:
    budget = contract.get("budget_limit")
    deadline = contract.get("deadline")
    sample_limit = contract.get("sample_limit")
    sample_min = contract.get("sample_min")
    return {"budget": budget, "deadline": deadline, "sample_limit": sample_limit, "sample_min": sample_min}


def _parameter_values_from_plan(model: dict[str, Any], contract: dict[str, Any]) -> list[dict[str, Any]]:
    vals = []
    domains = contract.get("domains", [])
    # structured parameter dicts/lists
    for n in model.get("nodes", []):
        if n["kind"] not in ("object", "list"):
            continue
        nk = _norm(n["key"])
        if not any(t in nk for t in ("parameter", "params", "param", "condition", "setting", "参数", "条件")):
            continue
        val = n["value"]
        items = []
        if isinstance(val, dict):
            for k, v in val.items():
                if isinstance(v, dict):
                    # e.g. {"value": 37, "unit": "C"}
                    vv = v.get("value", v.get("val", v.get("set")))
                    unit = v.get("unit") or v.get("units")
                    items.append((k, vv, unit, f"{n['path']}.{k}", _safe_json(v)))
                else:
                    items.append((k, v, None, f"{n['path']}.{k}", f"{k}={v}"))
        elif isinstance(val, list):
            for i, item in enumerate(val):
                if isinstance(item, dict):
                    k = item.get("name") or item.get("parameter") or item.get("key") or f"param_{i+1}"
                    vv = item.get("value", item.get("val", item.get("set")))
                    unit = item.get("unit") or item.get("units")
                    items.append((str(k), vv, unit, f"{n['path']}[{i}]", _safe_json(item)))
        for k, v, unit, path, quote in items:
            num, parsed_unit, raw = _parse_param_value(v)
            vals.append({"key": str(k), "norm": _norm(k), "value": num if num is not None else v,
                         "raw_value": raw, "unit": unit or parsed_unit, "path": path, "quote": quote})
    # direct leaves whose key matches a domain name
    for n in model.get("leaves", []):
        nk = _norm(n["key"])
        dom = _match_domain(n["key"], domains)
        if dom is None:
            continue
        if any(v["path"] == n["path"] for v in vals):
            continue
        num, unit, raw = _parse_param_value(n["value"])
        vals.append({"key": n["key"], "norm": nk, "value": num if num is not None else raw,
                     "raw_value": raw, "unit": unit, "path": n["path"], "quote": _node_text(n), "matched_domain": dom})
    # text patterns for domain names with numbers (e.g., temperature 37 °C)
    for dom in domains:
        name = dom.get("name", "")
        if not name:
            continue
        stem = name
        stem = re.sub(r"(_?[a-zA-Z]|_?(min|max|range))$", "", stem)
        pattern = re.escape(stem) + r"[^\d\n]{0,20}([-+]?\d+(?:\.\d+)?)\s*(°\s*[CFK]|℃|[a-zA-Zµμ%/]+)?"
        m = re.search(pattern, model.get("text", ""), flags=re.I)
        if m:
            num = _num(m.group(1))
            if num is not None and not any(_match_domain(v["key"], [dom]) for v in vals):
                vals.append({"key": name, "norm": _norm(name), "value": num, "raw_value": m.group(0),
                             "unit": m.group(2), "path": model.get("path", "$"), "quote": m.group(0),
                             "matched_domain": dom, "from_text": True})
    return vals


def audit_candidate(model: dict[str, Any], contract: dict[str, Any], auditor: Auditor) -> dict[str, Any]:
    c = model
    lang = auditor.lang
    # category checks container initialized.
    c["checks"] = []
    c["findings"] = []
    c["conditions"] = []
    c["calculations"] = {}
    # ---------------------------------------------------------------
    # 1. Hypotheses and variables
    hyp_match = _first_text_match(c, ["hypothesis", "hypotheses", "research question", "objective", "aim", "假设", "研究问题", "研究目标", "目标"])
    var_match = _first_text_match(c, ["variable", "variables", "outcome", "endpoint", "primary outcome", "secondary outcome", "independent variable", "dependent variable", "covariate", "confounder", "指标", "变量", "结局", "终点", "自变量", "因变量", "协变量", "测量"])
    if not hyp_match:
        auditor.add_check(c, "hypotheses_variables", f"{c['version']}_hypothesis_missing", "issue", "major",
                          auditor.t("未明确研究假设/目标", "Hypothesis/objective not specified"),
                          auditor.t("方案未写明可检验的假设、研究问题或目标，无法判断后续变量和对照是否服务于同一问题。",
                                    "The plan does not state a testable hypothesis, research question, or objective, so variables and controls cannot be aligned to it."),
                          auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "hypothesis", c["version"]),
                          quote=_safe_json(c["raw"])[:200],
                          recommendation=auditor.t("补充主要假设/研究目标，并给出可检验的结局指标。", "Add the primary hypothesis/objective and a testable endpoint."))
    else:
        auditor.add_check(c, "hypotheses_variables", f"{c['version']}_hypothesis", "pass", "minor",
                          auditor.t("研究假设/目标已报告", "Hypothesis/objective reported"),
                          auditor.t("方案报告了研究目标/假设。", "The plan reports an objective/hypothesis."),
                          auditor.loc_case(hyp_match["path"], hyp_match["quote"], hyp_match["key"], c["version"]),
                          quote=hyp_match["quote"])
    if not var_match:
        auditor.add_check(c, "hypotheses_variables", f"{c['version']}_variables_missing", "issue", "major",
                          auditor.t("变量/结局定义缺失", "Variables/outcomes not defined"),
                          auditor.t("方案未给出自变量、因变量、主要结局或测量指标，无法复核假设的可检验性和统计方案。",
                                    "The plan does not define independent/dependent variables or primary outcomes, so hypothesis testability cannot be verified."),
                          auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "variables", c["version"]),
                          quote=_safe_json(c["raw"])[:200],
                          recommendation=auditor.t("列出主要/次要结局、自变量、协变量及测量单位/时间点。", "List primary/secondary outcomes, independent variables, covariates, units, and measurement times."))
    else:
        auditor.add_check(c, "hypotheses_variables", f"{c['version']}_variables", "pass", "minor",
                          auditor.t("变量/结局已报告", "Variables/outcomes reported"),
                          auditor.t("方案报告了变量或结局指标。", "The plan reports variables or outcome measures."),
                          auditor.loc_case(var_match["path"], var_match["quote"], var_match["key"], c["version"]),
                          quote=var_match["quote"])

    # ---------------------------------------------------------------
    # 2. Control group
    no_control = _first_text_match(c, ["no control", "without control", "no comparator", "uncontrolled", "无对照", "没有对照", "不设对照"])
    control_match = _first_text_match(c, ["control group", "control", "comparator", "placebo", "sham", "vehicle", "negative control", "blank", "对照组", "对照", "安慰剂", "假手术", "空白对照"])
    control_groups = [g for g in c.get("groups", []) if any(t in _norm(g.get("name", "")) for t in ("control", "sham", "placebo", "vehicle", "空白", "对照", "阴性"))]
    if no_control:
        auditor.add_check(c, "control_group", f"{c['version']}_no_control", "issue", "major",
                          auditor.t("方案明确不设对照", "Plan explicitly has no control"),
                          auditor.t("方案写明不设对照/比较组，无法区分干预效应与时间、批次或操作因素。",
                                    "The plan explicitly has no control/comparator, so intervention effects cannot be separated from time, batch, or handling effects."),
                          auditor.loc_case(no_control["path"], no_control["quote"], no_control["key"], c["version"]),
                          quote=no_control["quote"],
                          recommendation=auditor.t("增加匹配的对照组/安慰剂/假手术/阴性对照，并说明分配方式和样本量。",
                                                  "Add a matched control/placebo/sham/negative control and state allocation and sample size."))
    elif not control_match:
        auditor.add_check(c, "control_group", f"{c['version']}_control_missing", "issue", "major",
                          auditor.t("未报告对照组/比较组", "No control/comparator reported"),
                          auditor.t("方案没有对照组、比较组、安慰剂、假手术或阴性对照的描述；不能默认方案满足对照要求。",
                                    "The plan does not describe a control/comparator/placebo/sham/negative control; absence of mention is not evidence of compliance."),
                          auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "control", c["version"]),
                          quote=_safe_json(c["raw"])[:200],
                          recommendation=auditor.t("补充对照/比较组的类型、样本量、匹配因素和分组方法。", "Add control/comparator type, sample size, matching factors, and allocation."))
    else:
        calc = {"control_groups": control_groups, "threshold": "one or more comparator/control arms"}
        explicit_control_field = any(t in _norm(control_match.get("key", "")) for t in (
            "control", "comparator", "placebo", "sham", "vehicle", "negativecontrol", "对照", "安慰剂", "假手术"))
        if c.get("groups") and not control_groups and not explicit_control_field:
            auditor.add_check(c, "control_group", f"{c['version']}_control_groups_missing", "insufficient", "moderate",
                              auditor.t("有组别但未标明对照组", "Groups reported without a labeled control arm"),
                              auditor.t("方案列出了分组，但未把任何一组标为对照/比较组，无法确认比较结构。",
                                        "Groups are listed but none is labeled as a control/comparator arm."),
                              auditor.loc_case(control_match["path"], control_match["quote"], control_match["key"], c["version"]),
                              quote=control_match["quote"], calculation=calc,
                              recommendation=auditor.t("明确对照组及其样本量/分配比例。", "Label the control arm and its sample size/allocation."))
            calc["confirmed_control_arm"] = False
        else:
            auditor.add_check(c, "control_group", f"{c['version']}_control", "pass", "minor",
                              auditor.t("对照组已报告", "Control/comparator reported"),
                              auditor.t("方案报告了对照/比较组设置。", "The plan reports a control/comparator."),
                              auditor.loc_case(control_match["path"], control_match["quote"], control_match["key"], c["version"]),
                              quote=control_match["quote"], calculation=calc)
            calc["confirmed_control_arm"] = bool(control_match)

    # ---------------------------------------------------------------
    # 3. Equipment and materials / resources
    reqs = _plan_resource_requests(c, contract)
    c["calculations"]["resource_requests"] = reqs
    resource_rows = []
    unknown_req = False
    blocking_resource = False
    assumed_qty = False
    for req in reqs:
        match = req.get("matched")
        qty = req.get("quantity") if req.get("quantity") is not None else None
        if qty is None:
            qty = 1.0
            assumed_qty = True
        row = {"request": req.get("name"), "quantity": qty, "quantity_assumed": req.get("quantity") is None,
               "request_path": req.get("path"), "quote": req.get("quote")}
        if match is None:
            unknown_req = True
            row.update({"status": "unknown", "status_zh": "状态不明/待复核", "contract_path": None})
            auditor.add_check(c, "equipment_materials", f"{c['version']}_resource_unknown_{len(resource_rows)+1}",
                              "insufficient", "moderate",
                              auditor.t(f"资源“{req.get('name')}”不在资源合同中", f"Resource “{req.get('name')}” not in resource contract"),
                              auditor.t(f"方案请求的资源“{req.get('name')}”在组织方资源/库存合同中没有匹配条目，无法判断是已具备、可外协、需采购还是不具备。",
                                        f"Requested resource “{req.get('name')}” has no matching entry in the organizer resource/inventory contract, so its availability cannot be established."),
                              auditor.loc_case(req.get("path", c["path"]), req.get("quote"), "resource", c["version"]),
                              quote=str(req.get("quote", "")), calculation={"request": req.get("name")},
                              recommendation=auditor.t("补充该资源的库存/外协/采购/不可用状态、价格和货期，或更换为合同内资源。",
                                                      "Add the resource's inventory/outsource/purchase/unavailable status, price, and lead time, or switch to a contracted resource."))
            resource_rows.append(row)
            continue
        status = match.get("status", "unknown")
        row.update({"status": status, "status_zh": {"available_in_house": "已具备", "outsource": "可外协",
                                                     "purchase": "需采购", "unavailable": "不具备",
                                                     "unknown": "状态不明/待复核"}.get(status, status),
                    "contract_path": match.get("path"), "contract_name": match.get("name"),
                    "unit_price": match.get("price"), "lead_days": match.get("lead_days")})
        # Capacity check for in-house/available resources.
        capacity = match.get("quantity")
        if status in ("available_in_house", "outsource", "purchase", "unknown"):
            if status == "available_in_house" and capacity is not None and qty > capacity:
                blocking_resource = True
                row["capacity"] = capacity
                auditor.add_check(c, "equipment_materials", f"{c['version']}_resource_capacity_{len(resource_rows)+1}",
                                  "issue", "major",
                                  auditor.t(f"资源“{match['name']}”需求超过可用数量", f"Requested quantity exceeds available capacity for “{match['name']}”"),
                                  auditor.t(f"方案请求 {qty:g}，合同可用数量/容量为 {capacity:g}，超出 {qty - capacity:g}；若不能外协/采购则构成阻塞。",
                                            f"Plan requests {qty:g} but contract capacity is {capacity:g}, a shortfall of {qty - capacity:g}; unless outsourced/purchased this blocks execution."),
                                  auditor.loc_case(req.get("path", c["path"]), req.get("quote"), "quantity", c["version"]),
                                  quote=str(req.get("quote", "")),
                                  calculation={"requested": qty, "capacity": capacity, "shortfall": qty - capacity},
                                  recommendation=auditor.t("降低单次需求、增加外协/采购或调整排期。", "Reduce the request, add outsourcing/purchase, or reschedule."),
                                  blocking=True)
            elif status == "unavailable":
                blocking_resource = True
                auditor.add_check(c, "equipment_materials", f"{c['version']}_resource_unavailable_{len(resource_rows)+1}",
                                  "issue", "major",
                                  auditor.t(f"资源“{match['name']}”不具备", f"Resource “{match['name']}” unavailable"),
                                  auditor.t(f"合同明确资源“{match['name']}”不具备/不可用，而方案依赖该资源。",
                                            f"The contract marks “{match['name']}” unavailable, and the plan depends on it."),
                                  auditor.loc_case(req.get("path", c["path"]), req.get("quote"), "resource", c["version"]),
                                  quote=str(req.get("quote", "")),
                                  calculation={"status": status, "contract_path": match.get("path")},
                                  evidence=[auditor.loc_case(match.get("path", c["path"]), _safe_json(match.get("raw"))[:250], match.get("name"), c["version"])],
                                  recommendation=auditor.t("替换为可用资源、申请外协或修改方案；无法替代时不得开工。",
                                                          "Replace with an available resource, arrange outsourcing, or revise the plan; do not start if no alternative."),
                                  blocking=True)
            elif status == "unknown":
                auditor.add_check(c, "equipment_materials", f"{c['version']}_resource_status_unknown_{len(resource_rows)+1}",
                                  "insufficient", "moderate",
                                  auditor.t(f"资源“{match['name']}”状态不明", f"Resource “{match['name']}” status unknown"),
                                  auditor.t(f"资源合同匹配到“{match['name']}”，但没有明确的已具备/可外协/需采购/不具备状态，且价格/货期信息不足。",
                                            f"The contract matches “{match['name']}” but does not specify available/outsource/purchase/unavailable status or sufficient price/lead-time data."),
                                  auditor.loc_case(req.get("path", c["path"]), req.get("quote"), "resource", c["version"]),
                                  quote=str(req.get("quote", "")),
                                  calculation={"contract_path": match.get("path"), "raw": match.get("raw")},
                                  recommendation=auditor.t("向设备/采购管理部门确认状态、价格和货期后再判断。", "Confirm status, price, and lead time with the facility/procurement office."))
            else:
                # available / purchase / outsource: record pass or conditional at final aggregation
                pass
        resource_rows.append(row)
    if assumed_qty:
        auditor.pending_add(auditor.t("部分资源请求未给出数量，已按 1 计并标记；需确认实际用量。",
                                      "Some resource requests lack a quantity; assumed 1 and flagged; confirm actual usage."),
                            "equipment_materials", c["version"])
    if not reqs:
        auditor.add_check(c, "equipment_materials", f"{c['version']}_resource_list_missing", "insufficient", "moderate",
                          auditor.t("未列出设备/材料需求", "No equipment/material needs listed"),
                          auditor.t("方案没有给出设备、材料、试剂或耗材需求清单，无法与资源/价格合同逐项核对；缺失不等于已满足。",
                                    "The plan gives no equipment/material/reagent list, so it cannot be matched against resource/price contracts; absence is not compliance."),
                          auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "resources", c["version"]),
                          quote=_safe_json(c["raw"])[:200],
                          recommendation=auditor.t("列出所需设备/材料、规格、数量和用途，并标注已具备/外协/采购/不具备。",
                                                  "List equipment/materials, specifications, quantities, and purpose, marking available/outsource/purchase/unavailable."))
    else:
        # overall resource check: summarize statuses; pass only if no blocking/unknown issues.
        n_bad = sum(1 for r in resource_rows if r.get("status") in ("unavailable", "unknown"))
        n_purchase = sum(1 for r in resource_rows if r.get("status") == "purchase")
        n_out = sum(1 for r in resource_rows if r.get("status") == "outsource")
        base_status = "issue" if any(r.get("status") == "unavailable" for r in resource_rows) else ("insufficient" if n_bad else "pass")
        auditor.add_check(c, "equipment_materials", f"{c['version']}_resources_summary", base_status,
                          "major" if base_status == "issue" else ("moderate" if base_status == "insufficient" else "minor"),
                          auditor.t("设备材料需求与资源合同核对", "Equipment/material needs matched to resource contract"),
                          auditor.t(f"方案列出 {len(resource_rows)} 项资源需求；已具备/可外协/需采购/不具备/不明分别为 "
                                    f"{sum(1 for r in resource_rows if r.get('status')=='available_in_house')}/"
                                    f"{sum(1 for r in resource_rows if r.get('status')=='outsource')}/"
                                    f"{sum(1 for r in resource_rows if r.get('status')=='purchase')}/"
                                    f"{sum(1 for r in resource_rows if r.get('status')=='unavailable')}/"
                                    f"{sum(1 for r in resource_rows if r.get('status')=='unknown')}。",
                                    f"{len(resource_rows)} resource requests: available/outsource/purchase/unavailable/unknown = "
                                    f"{sum(1 for r in resource_rows if r.get('status')=='available_in_house')}/"
                                    f"{sum(1 for r in resource_rows if r.get('status')=='outsource')}/"
                                    f"{sum(1 for r in resource_rows if r.get('status')=='purchase')}/"
                                    f"{sum(1 for r in resource_rows if r.get('status')=='unavailable')}/"
                                    f"{sum(1 for r in resource_rows if r.get('status')=='unknown')}."),
                          auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "resources", c["version"]),
                          quote=_safe_json(c["raw"])[:200],
                          calculation={"resource_rows": resource_rows, "counts": {"available": sum(1 for r in resource_rows if r.get('status')=='available_in_house'), "outsource": n_out, "purchase": n_purchase, "unavailable": sum(1 for r in resource_rows if r.get('status')=='unavailable'), "unknown": sum(1 for r in resource_rows if r.get('status')=='unknown')}},
                          recommendation=auditor.t("对需采购/外协项确认报价和货期，对不具备/不明项先解决再执行。",
                                                  "Confirm quotes/lead times for purchase/outsource items and resolve unavailable/unknown items before execution."))

    # ---------------------------------------------------------------
    # 4. Time and cost: line items, explicit cost, budget, steps, lead, approval, deadlines
    # Costs
    cost_items = []
    for req in reqs:
        match = req.get("matched")
        qty = req.get("quantity") if req.get("quantity") is not None else 1.0
        if match and match.get("status") == "available_in_house":
            cost_items.append({"item": req.get("name"), "quantity": qty, "unit_price": 0.0,
                               "subtotal": 0.0, "note": "available in-house", "path": req.get("path"),
                               "contract_path": match.get("path")})
            continue
        price_rec = None
        if match:
            if match.get("price") is not None:
                price_rec = {"unit_price": match["price"], "currency": match.get("currency", ""),
                             "path": match.get("path"), "name": match.get("name")}
            else:
                p = _best_name_match(req.get("name", ""), contract.get("prices", []))
                if p:
                    price_rec = {"unit_price": p["unit_price"], "currency": p.get("currency", ""),
                                 "path": p.get("path"), "name": p.get("name")}
        if price_rec:
            subtotal = qty * float(price_rec["unit_price"])
            cost_items.append({"item": req.get("name"), "quantity": qty,
                               "unit_price": float(price_rec["unit_price"]), "subtotal": subtotal,
                               "currency": price_rec.get("currency", contract.get("currency", "")),
                               "path": req.get("path"), "contract_path": price_rec.get("path")})
        else:
            cost_items.append({"item": req.get("name"), "quantity": qty, "unit_price": None,
                               "subtotal": None, "note": "price missing from contract",
                               "path": req.get("path"), "contract_path": match.get("path") if match else None})
    # Add direct plan line items with cost fields? explicit cost handled below.
    computed_cost = sum(x["subtotal"] for x in cost_items if x["subtotal"] is not None)
    all_priced = all(x["subtotal"] is not None for x in cost_items) if cost_items else None
    cost_calc = {
        "items": cost_items,
        "computed_from_items": computed_cost if any(x["subtotal"] is not None for x in cost_items) else None,
        "all_items_priced": all_priced,
        "explicit_cost": c.get("explicit_cost"),
        "currency": contract.get("currency", ""),
    }
    if c.get("explicit_cost") and any(x["subtotal"] is not None for x in cost_items):
        diff = abs(c["explicit_cost"]["amount"] - computed_cost)
        cost_calc["difference_explicit_vs_items"] = diff
        if diff > max(0.5, 0.01 * max(abs(computed_cost), 1.0)):
            auditor.add_check(c, "time_cost", f"{c['version']}_cost_contradiction", "issue", "moderate",
                              auditor.t("方案自报总成本与合同明细计算不一致", "Explicit total cost conflicts with line-item calculation"),
                              auditor.t(f"方案自报成本 {c['explicit_cost']['amount']:.2f}，按合同单价×数量重算为 {computed_cost:.2f}，差额 {diff:.2f}；需要统一口径或修正。",
                                        f"The plan states {c['explicit_cost']['amount']:.2f} but the contract-based line-item calculation gives {computed_cost:.2f} (difference {diff:.2f})."),
                              auditor.loc_case(c["explicit_cost"].get("path", c["path"]), c["explicit_cost"].get("quote"), "cost", c["version"]),
                              quote=str(c["explicit_cost"].get("quote", "")),
                              calculation=cost_calc,
                              recommendation=auditor.t("核对单价、数量、币种和是否含外协/运费，统一方案成本。", "Reconcile unit prices, quantities, currency, and included services; correct the total."))
    # choose total cost for budget check: computed if priced else explicit
    total_cost = None
    cost_basis = "complete"
    if all_priced and cost_items:
        total_cost = computed_cost
        cost_basis = "complete"
    elif c.get("explicit_cost"):
        total_cost = c["explicit_cost"]["amount"]
        cost_basis = "explicit"
    elif computed_cost is not None and any(x["subtotal"] is not None for x in cost_items):
        # Known line items give a lower bound when an unpriced/unavailable item exists.
        total_cost = computed_cost
        cost_basis = "lower_bound_missing_price"
    else:
        total_cost = None
        cost_basis = "unknown"
    currency = contract.get("currency") or (c.get("explicit_cost") or {}).get("currency") or ""
    cost_calc["total_cost"] = total_cost
    cost_calc["cost_basis"] = cost_basis
    cost_calc["currency"] = currency
    budget_limit = contract.get("budget_limit")
    budget_ok = None
    if budget_limit:
        cost_calc["budget_limit"] = budget_limit.get("amount")
        cost_calc["budget_limit_path"] = budget_limit.get("path")
        if total_cost is None:
            auditor.add_check(c, "time_cost", f"{c['version']}_cost_unknown", "insufficient", "major",
                              auditor.t("无法计算总成本", "Total cost cannot be computed"),
                              auditor.t("方案未给出完整成本，且资源请求中部分单价缺失，无法与预算上限比较。",
                                        "The plan lacks a complete cost, and some requested items have no contract unit price, so budget compliance cannot be verified."),
                              auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "cost", c["version"]),
                              quote=_safe_json(c["raw"])[:200], calculation=cost_calc,
                              recommendation=auditor.t("补齐缺失单价/数量或方案总成本，再按币种比较预算。", "Supply missing prices/quantities or total cost, then compare in one currency."))
        else:
            limit_amount = budget_limit.get("amount")
            limit_cur = budget_limit.get("currency") or currency
            cur = currency or limit_cur
            if limit_cur and cur and limit_cur != cur:
                auditor.add_check(c, "time_cost", f"{c['version']}_currency_mismatch", "insufficient", "moderate",
                                  auditor.t("方案成本与预算币种不同", "Cost and budget currencies differ"),
                                  auditor.t(f"方案成本币种为 {cur}，预算上限币种为 {limit_cur}；合同未给汇率，不能直接比较。",
                                            f"Cost currency is {cur} while budget limit is {limit_cur}; no exchange rate is provided, so they cannot be compared directly."),
                                  auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "currency", c["version"]),
                                  quote=_safe_json(c["raw"])[:200],
                                  calculation={"cost_currency": cur, "budget_currency": limit_cur, "total_cost": total_cost},
                                  recommendation=auditor.t("统一币种或提供合同规定的汇率换算依据。", "Use one currency or provide the contract-specified exchange rate."))
                cost_calc["budget_check"] = "currency mismatch"
                budget_ok = None
            else:
                margin = float(limit_amount) - total_cost
                cost_calc["margin"] = margin
                budget_ok = total_cost <= float(limit_amount) + 1e-9
                if budget_ok and cost_basis == "lower_bound_missing_price":
                    auditor.add_check(c, "time_cost", f"{c['version']}_budget_incomplete", "insufficient", "major",
                                      auditor.t("已知成本未超预算，但缺单价项使预算无法确认", "Known costs are within budget, but missing prices prevent budget confirmation"),
                                      auditor.t(f"已计价金额 {total_cost:.2f} {cur} 未超上限 {float(limit_amount):.2f} {limit_cur}，但有请求项缺少单价/状态不明，当前总额只是下界。",
                                                f"Priced items total {total_cost:.2f} {cur}, below limit {float(limit_amount):.2f} {limit_cur}, but at least one requested item has no price/unknown status; this is only a lower bound."),
                                      auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "cost", c["version"]),
                                      quote=str((c.get("explicit_cost") or {}).get("quote", "")),
                                      calculation=cost_calc,
                                      recommendation=auditor.t("补齐缺单价项的合同价格，或确认其可用状态后重算预算。", "Supply contract prices for unpriced items, or confirm availability and recompute."))
                    budget_ok = None
                elif budget_ok:
                    auditor.add_check(c, "time_cost", f"{c['version']}_budget", "pass", "minor",
                                      auditor.t("预算在合同上限内", "Budget within contract limit"),
                                      auditor.t(f"总成本 {total_cost:.2f} {cur}，预算上限 {float(limit_amount):.2f} {limit_cur}，余量 {margin:.2f}。",
                                                f"Total cost {total_cost:.2f} {cur} vs budget limit {float(limit_amount):.2f} {limit_cur}; margin {margin:.2f}."),
                                      auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "cost", c["version"]),
                                      quote=str((c.get("explicit_cost") or {}).get("quote", "")),
                                      calculation=cost_calc)
                else:
                    auditor.add_check(c, "time_cost", f"{c['version']}_budget_exceeded", "issue", "major",
                                      auditor.t("总成本超过预算上限", "Total cost exceeds budget limit"),
                                      auditor.t(f"总成本 {total_cost:.2f} {cur} 超过预算上限 {float(limit_amount):.2f} {limit_cur}，超出 {-margin:.2f}。",
                                                f"Total cost {total_cost:.2f} {cur} exceeds budget limit {float(limit_amount):.2f} {limit_cur} by {-margin:.2f}."),
                                      auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "cost", c["version"]),
                                      quote=str((c.get("explicit_cost") or {}).get("quote", "")),
                                      calculation=cost_calc,
                                      evidence=[auditor.loc_case(budget_limit.get("path", c["path"]), budget_limit.get("quote"), "budget_limit", c["version"])],
                                      recommendation=auditor.t("降低数量/更换低价资源、增加预算或调整设计；未解决前不可执行。",
                                                              "Reduce quantities/use cheaper resources, raise budget, or revise the design; do not execute until resolved."),
                                      blocking=True)
        c["calculations"]["cost"] = cost_calc
    else:
        cost_calc["budget_check"] = "budget limit missing"
        if total_cost is not None:
            auditor.add_check(c, "time_cost", f"{c['version']}_budget_limit_missing", "insufficient", "moderate",
                              auditor.t("合同缺预算上限", "Budget limit missing from contract"),
                              auditor.t(f"方案成本为 {total_cost:.2f} {currency}，但组织方合同没有给出预算上限，无法判断是否超预算。",
                                        f"The plan cost is {total_cost:.2f} {currency}, but the organizer contract gives no budget limit, so budget compliance cannot be determined."),
                              auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "budget", c["version"]),
                              quote=_safe_json(c["raw"])[:200], calculation=cost_calc,
                              recommendation=auditor.t("补充合同预算上限及币种后再比较。", "Add the contract budget limit and currency before comparison."))
        else:
            auditor.pending_add(auditor.t("预算上限与方案成本均缺失，无法核算成本。", "Neither budget limit nor plan cost is available."),
                                "time_cost", c["version"])
        c["calculations"]["cost"] = cost_calc

    # Timeline
    step_days = [s["duration_days"] for s in c.get("steps", []) if s.get("duration_days") is not None]
    step_sum = sum(step_days) if step_days else None
    step_missing = any(s.get("duration_days") is None for s in c.get("steps", [])) if c.get("steps") else False
    lead_items = []
    for req in reqs:
        match = req.get("matched")
        if match:
            lead = match.get("lead_days")
            # booking record may hold lead
            book = _best_name_match(match.get("name", ""), contract.get("bookings", []) if contract.get("bookings") else [])
            if book and book.get("lead_days") is not None:
                lead = book.get("lead_days") if lead is None else max(lead, book.get("lead_days"))
                lead_source = book.get("path")
            else:
                lead_source = match.get("path")
            if match.get("status") in ("purchase", "outsource") or match.get("status") == "unknown" or lead is not None:
                lead_items.append({"item": match.get("name"), "status": match.get("status"),
                                   "lead_days": lead, "path": lead_source,
                                   "contract_path": match.get("path")})
        else:
            lead_items.append({"item": req.get("name"), "status": "unknown", "lead_days": None,
                               "path": req.get("path")})
    known_leads = [x["lead_days"] for x in lead_items if x.get("lead_days") is not None]
    max_lead = max(known_leads) if known_leads else 0.0
    sum_lead = sum(known_leads) if known_leads else 0.0
    missing_leads = [x for x in lead_items if x.get("lead_days") is None]
    explicit_dur = c.get("explicit_duration")
    if step_sum is not None:
        computed_base = step_sum
        duration_source = "sum of step durations"
    elif explicit_dur:
        computed_base = explicit_dur["days"]
        duration_source = "explicit plan duration"
    else:
        computed_base = None
        duration_source = "missing"
    # Approval days (if required; detect later ethics, but also include from contract if plan mentions approval)
    approval_days = 0.0
    approval_used = []
    plan_mentions_approval = _text_has(c.get("text_lower", ""), ["ethics", "approval", "irb", "iacuc", "伦理", "审批", "审查"])
    approval_obtained = bool(re.search(r"(?i)(approval|ethics|irb|iacuc).{0,40}(obtained|approved|granted|completed)|已(经)?(获得|取得|通过).{0,20}(审批|伦理)", c.get("text", "")))
    if plan_mentions_approval and not approval_obtained:
        for rec in contract.get("approvals", []):
            approval_days += float(rec.get("days", 0) or 0)
            approval_used.append({"name": rec.get("name"), "days": rec.get("days"), "path": rec.get("path")})
    total_parallel = None
    total_sequential = None
    if computed_base is not None:
        total_parallel = computed_base + max_lead + approval_days
        total_sequential = computed_base + sum_lead + approval_days
    timeline_calc = {
        "step_count": len(c.get("steps", [])),
        "step_duration_sum_days": step_sum,
        "step_missing_duration": step_missing,
        "explicit_duration_days": explicit_dur.get("days") if explicit_dur else None,
        "duration_source": duration_source,
        "base_days": computed_base,
        "lead_items": lead_items,
        "max_lead_days": max_lead,
        "sum_lead_days": sum_lead,
        "missing_lead_items": missing_leads,
        "approval_items": approval_used,
        "approval_obtained_claimed": approval_obtained,
        "approval_days_added": approval_days,
        "total_days_parallel_leads": total_parallel,
        "total_days_sequential_leads": total_sequential,
        "formula": "base + max(resource lead times) + approval_days (parallel); all components separately reported",
    }
    if explicit_dur and step_sum is not None:
        diff = abs(explicit_dur["days"] - step_sum)
        timeline_calc["explicit_vs_step_sum_diff_days"] = diff
        if diff > max(1.0, 0.05 * max(step_sum, 1.0)):
            auditor.add_check(c, "time_cost", f"{c['version']}_duration_contradiction", "issue", "moderate",
                              auditor.t("方案自报总时长与步骤加总不一致", "Explicit duration conflicts with step sum"),
                              auditor.t(f"方案自报总时长 {explicit_dur['days']:.1f} 天，步骤时长加总 {step_sum:.1f} 天，差 {diff:.1f} 天。",
                                        f"Plan states {explicit_dur['days']:.1f} days while step durations sum to {step_sum:.1f} days (difference {diff:.1f})."),
                              auditor.loc_case(explicit_dur.get("path", c["path"]), explicit_dur.get("quote"), "duration", c["version"]),
                              quote=str(explicit_dur.get("quote", "")), calculation=timeline_calc,
                              recommendation=auditor.t("核对步骤漏项、并行/串行假设和等待时间，统一工期。", "Check missing steps, parallel/sequential assumptions, and waiting time; reconcile the duration."))
    if total_parallel is None:
        auditor.add_check(c, "time_cost", f"{c['version']}_duration_missing", "insufficient", "major",
                          auditor.t("工序时长缺失，无法计算周期", "Step durations missing; timeline cannot be computed"),
                          auditor.t("方案没有给出步骤耗时或总时长，无法与合同截止时间核对；不能用默认工期替代。",
                                    "The plan gives neither step durations nor total duration, so it cannot be compared to the deadline; no default duration is assumed."),
                          auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "duration", c["version"]),
                          quote=_safe_json(c["raw"])[:200], calculation=timeline_calc,
                          recommendation=auditor.t("按步骤列出设备占用、人工操作、等待、检测周转时间及并行关系。",
                                                  "List equipment occupancy, manual work, waiting, turnaround, and parallel/sequential dependencies by step."))
    else:
        if step_missing:
            auditor.pending_add(auditor.t("部分步骤缺少耗时，当前工期仅使用已有步骤时长，可能低估。",
                                          "Some steps lack durations; the current total uses only known durations and may be underestimated."),
                                "time_cost", c["version"])
        if missing_leads:
            auditor.pending_add(auditor.t("部分资源缺少合同货期/等待时间，工期未计入这些项。",
                                          "Some resources have no contract lead/wait time; these are not included in the timeline."),
                                "time_cost", c["version"])
        deadline = contract.get("deadline")
        timeline_calc["deadline"] = deadline
        if deadline is None:
            auditor.add_check(c, "time_cost", f"{c['version']}_deadline_missing", "insufficient", "moderate",
                              auditor.t("合同缺截止时间/工期上限", "Deadline/time limit missing from contract"),
                              auditor.t(f"方案估算周期约 {total_parallel:.1f}–{total_sequential:.1f} 天，但合同没有明确的截止时间或工期上限，无法判断是否超期。",
                                        f"Estimated timeline is about {total_parallel:.1f}–{total_sequential:.1f} days, but the contract has no deadline/time limit, so schedule compliance cannot be determined."),
                              auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "deadline", c["version"]),
                              quote=_safe_json(c["raw"])[:200], calculation=timeline_calc,
                              recommendation=auditor.t("补充项目截止/可用时间窗口，并确认审批与采购是否可与实验并行。",
                                                      "Add the project deadline/window and confirm whether approval/procurement can overlap with experiments."))
        else:
            lim = float(deadline["days"])
            timeline_calc["deadline_days"] = lim
            timeline_calc["margin_parallel_days"] = lim - total_parallel
            timeline_calc["margin_sequential_days"] = lim - total_sequential
            if total_parallel > lim + 1e-9:
                auditor.add_check(c, "time_cost", f"{c['version']}_timeline_exceeded", "issue", "major",
                                  auditor.t("估算周期超过合同截止时间", "Estimated timeline exceeds contract deadline"),
                                  auditor.t(f"按步骤+最长资源货期+审批时间估算 {total_parallel:.1f} 天，超过合同上限 {lim:.1f} 天，超出 {total_parallel-lim:.1f} 天。",
                                            f"Step duration + longest resource lead + approval = {total_parallel:.1f} days, exceeding the {lim:.1f}-day limit by {total_parallel-lim:.1f} days."),
                                  auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "duration", c["version"]),
                                  quote=_safe_json(c["raw"])[:200], calculation=timeline_calc,
                                  evidence=[auditor.loc_case(deadline.get("path", c["path"]), deadline.get("quote"), "deadline", c["version"])],
                                  recommendation=auditor.t("压缩步骤/并行化、减少等待或更换可在期限内到货/预约的资源；否则不可行。",
                                                          "Compress/parallelize steps, reduce waiting, or switch to resources deliverable/bookable within the deadline; otherwise infeasible."),
                                  blocking=True)
            elif total_sequential > lim + 1e-9:
                auditor.add_check(c, "time_cost", f"{c['version']}_timeline_conditional", "insufficient", "moderate",
                                  auditor.t("周期仅在资源并行到货时满足截止时间", "Timeline meets deadline only if resource leads overlap"),
                                  auditor.t(f"按并行取最长货期估算 {total_parallel:.1f} 天 ≤ 上限 {lim:.1f} 天；若各项货期串行相加则为 {total_sequential:.1f} 天，超过上限 {total_sequential-lim:.1f} 天。需确认采购/预约可并行。",
                                            f"With leads in parallel: {total_parallel:.1f} days ≤ {lim:.1f}-day limit; if leads are sequential: {total_sequential:.1f} days (over by {total_sequential-lim:.1f}). Parallel procurement/booking must be confirmed."),
                                  auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "duration", c["version"]),
                                  quote=_safe_json(c["raw"])[:200], calculation=timeline_calc,
                                  recommendation=auditor.t("确认各采购/预约可并行启动，并设置到货延误触发点。", "Confirm all purchases/bookings can start in parallel and set lead-time triggers."))
            else:
                auditor.add_check(c, "time_cost", f"{c['version']}_timeline", "pass", "minor",
                                  auditor.t("估算周期在合同截止内", "Estimated timeline within deadline"),
                                  auditor.t(f"按并行最长货期估算 {total_parallel:.1f} 天（串行上界 {total_sequential:.1f} 天），合同上限 {lim:.1f} 天，余量 {lim-total_parallel:.1f} 天。",
                                            f"Estimated {total_parallel:.1f} days with parallel leads (sequential upper bound {total_sequential:.1f}) vs {lim:.1f}-day limit; margin {lim-total_parallel:.1f} days."),
                                  auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "duration", c["version"]),
                                  quote=_safe_json(c["raw"])[:200], calculation=timeline_calc)
    c["calculations"]["timeline"] = timeline_calc

    # Sample size
    sample = c.get("sample", {})
    sample_direct = sample.get("direct")
    groups = sample.get("groups", [])
    sample_calc = {"direct": sample_direct, "groups": groups, "group_sum": sum(g["n"] for g in groups) if groups else None}
    if sample_direct and groups:
        diff = abs(sample_direct["value"] - sample_calc["group_sum"])
        sample_calc["group_sum_diff"] = diff
        if diff > 1e-6:
            auditor.add_check(c, "time_cost", f"{c['version']}_sample_sum_contradiction", "issue", "moderate",
                              auditor.t("样本总数与分组样本量加总不一致", "Total sample size conflicts with group sum"),
                              auditor.t(f"方案总样本量为 {sample_direct['value']:g}，分组样本量加总为 {sample_calc['group_sum']:g}，差 {diff:g}。",
                                        f"Plan total sample is {sample_direct['value']:g}, while group sizes sum to {sample_calc['group_sum']:g} (difference {diff:g})."),
                              auditor.loc_case(sample_direct.get("path", c["path"]), sample_direct.get("quote"), "sample_size", c["version"]),
                              quote=str(sample_direct.get("quote", "")), calculation=sample_calc,
                              recommendation=auditor.t("核对分组/脱落人数和总数，统一样本量口径。", "Check group sizes, dropouts, and total; reconcile the sample size."))
    sample_limit = contract.get("sample_limit")
    sample_min = contract.get("sample_min")
    sample_calc["sample_limit"] = sample_limit
    sample_calc["sample_min"] = sample_min
    if sample_direct is None:
        auditor.add_check(c, "time_cost", f"{c['version']}_sample_size_missing", "insufficient", "major",
                          auditor.t("未给出计划样本量", "Sample size not stated"),
                          auditor.t("方案未报告计划样本量/受试者数/动物数/重复数，无法判断样本来源与合同可用量是否匹配。",
                                    "The plan states no sample size/participants/animals/replicates, so sample availability cannot be checked."),
                          auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "sample_size", c["version"]),
                          quote=_safe_json(c["raw"])[:200], calculation=sample_calc,
                          recommendation=auditor.t("给出总样本量和分组样本量，并说明来源、纳入/排除和保存条件。", "State total and group sample sizes, source, eligibility, and storage conditions."))
    else:
        n = sample_direct["value"]
        sample_calc["planned"] = n
        if sample_limit and sample_limit.get("value") is not None:
            limit_n = float(sample_limit["value"])
            sample_calc["available_limit"] = limit_n
            if n > limit_n + 1e-9:
                auditor.add_check(c, "time_cost", f"{c['version']}_sample_exceeds_limit", "issue", "major",
                                  auditor.t("计划样本量超过合同可用量", "Planned sample size exceeds available sample limit"),
                                  auditor.t(f"计划样本量 {n:g} 超过合同可用/上限 {limit_n:g}，缺口 {n-limit_n:g}；样本来源不足，不能按现方案完成。",
                                            f"Planned n={n:g} exceeds contracted availability/limit {limit_n:g} by {n-limit_n:g}; the sample source cannot support the plan."),
                                  auditor.loc_case(sample_direct.get("path", c["path"]), sample_direct.get("quote"), "sample_size", c["version"]),
                                  quote=str(sample_direct.get("quote", "")), calculation=sample_calc,
                                  evidence=[auditor.loc_case(sample_limit.get("path", c["path"]), sample_limit.get("quote"), "sample_limit", c["version"])],
                                  recommendation=auditor.t("减少样本量并重算效能、扩大来源/多中心，或调整设计；不得假定可获得超额样本。",
                                                          "Reduce sample and recalculate power, expand sources/multicenter, or revise the design; do not assume extra sample."),
                                  blocking=True)
            else:
                auditor.add_check(c, "time_cost", f"{c['version']}_sample", "pass", "minor",
                                  auditor.t("样本量在合同可用量内", "Sample size within contracted availability"),
                                  auditor.t(f"计划样本量 {n:g} ≤ 合同可用/上限 {limit_n:g}，余量 {limit_n-n:g}。",
                                            f"Planned n={n:g} ≤ contracted limit/availability {limit_n:g}; margin {limit_n-n:g}."),
                                  auditor.loc_case(sample_direct.get("path", c["path"]), sample_direct.get("quote"), "sample_size", c["version"]),
                                  quote=str(sample_direct.get("quote", "")), calculation=sample_calc)
        else:
            auditor.add_check(c, "time_cost", f"{c['version']}_sample_limit_missing", "insufficient", "moderate",
                              auditor.t("合同缺样本可用量/上限", "Sample availability/limit missing from contract"),
                              auditor.t(f"计划样本量为 {n:g}，但合同没有给出可用样本量或样本上限，无法判断来源是否足够。",
                                        f"Planned n={n:g}, but the contract gives no available sample count or limit, so source adequacy cannot be verified."),
                              auditor.loc_case(sample_direct.get("path", c["path"]), sample_direct.get("quote"), "sample_size", c["version"]),
                              quote=str(sample_direct.get("quote", "")), calculation=sample_calc,
                              recommendation=auditor.t("补充样本库/队列可用量、来源和审批状态。", "Add available sample count, source, and approval status."))
        if sample_min and sample_min.get("value") is not None:
            min_n = float(sample_min["value"])
            sample_calc["required_min"] = min_n
            if n < min_n - 1e-9:
                auditor.add_check(c, "time_cost", f"{c['version']}_sample_below_min", "issue", "major",
                                  auditor.t("计划样本量低于合同最低要求", "Planned sample below contractual minimum"),
                                  auditor.t(f"计划样本量 {n:g} 低于合同/目标最低样本量 {min_n:g}，缺口 {min_n-n:g}；检验效能/样本代表性不足。",
                                            f"Planned n={n:g} is below the required minimum {min_n:g} by {min_n-n:g}; power/representativeness is insufficient."),
                                  auditor.loc_case(sample_direct.get("path", c["path"]), sample_direct.get("quote"), "sample_size", c["version"]),
                                  quote=str(sample_direct.get("quote", "")), calculation=sample_calc,
                                  evidence=[auditor.loc_case(sample_min.get("path", c["path"]), sample_min.get("quote"), "sample_min", c["version"])],
                                  recommendation=auditor.t("增加样本量、调整效应量/设计或延长招募；未达到最低要求前不能执行。",
                                                          "Increase sample, revise effect size/design, or extend recruitment; do not execute below the minimum."),
                                  blocking=True)
    c["calculations"]["sample_size"] = sample_calc

    # ---------------------------------------------------------------
    # 5. Parameter ranges
    param_vals = _parameter_values_from_plan(c, contract)
    domains = contract.get("domains", [])
    c["calculations"]["parameters"] = {"domain_count": len(domains), "plan_values": param_vals}
    if not domains:
        auditor.add_check(c, "parameter_range", f"{c['version']}_domain_missing", "insufficient", "moderate",
                          auditor.t("合同缺参数范围/有限参数域", "Parameter domains missing from contract"),
                          auditor.t("组织方合同没有给出可核对的参数上下限、允许值或容差，方案参数是否越界无法判断。",
                                    "The organizer contract provides no parameter bounds/allowed values/tolerances, so compliance cannot be checked."),
                          auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "parameters", c["version"]),
                          quote=_safe_json(c["raw"])[:200], calculation={"domains": domains},
                          recommendation=auditor.t("补充每个关键参数的允许范围、单位和容差。", "Add allowed range, unit, and tolerance for each key parameter."))
    else:
        issues = []
        missing_params = []
        covered = set()
        for d in domains:
            match_val = None
            for v in param_vals:
                if v.get("path") and _match_domain(v.get("key", ""), [d]):
                    match_val = v
                    break
            if match_val is None:
                missing_params.append(d.get("name"))
                continue
            covered.add(d.get("name"))
            raw_val = match_val.get("value")
            val_num = raw_val if isinstance(raw_val, (int, float)) else _num(raw_val)
            dom_unit = d.get("unit")
            val_unit = match_val.get("unit")
            calc = {"parameter": d.get("name"), "plan_value": raw_val, "plan_unit": val_unit,
                    "domain_min": d.get("min"), "domain_max": d.get("max"),
                    "allowed": d.get("allowed"), "domain_unit": dom_unit,
                    "path": match_val.get("path"), "domain_path": d.get("path")}
            converted = val_num
            unit_note = None
            if val_num is not None and val_unit and dom_unit and _norm_ws(val_unit) != _norm_ws(dom_unit):
                cval = convert_value(float(val_num), str(val_unit), str(dom_unit))
                if cval is not None:
                    converted = cval
                    unit_note = f"converted {val_num} {val_unit} -> {cval:g} {dom_unit}"
                else:
                    calc["unit_mismatch"] = True
                    auditor.add_check(c, "parameter_range", f"{c['version']}_param_unit_{_norm(d.get('name',''))}",
                                      "insufficient", "moderate",
                                      auditor.t(f"参数“{d.get('name')}”单位不一致", f"Unit mismatch for parameter “{d.get('name')}”"),
                                      auditor.t(f"方案值 {val_num} {val_unit} 与参数域单位 {dom_unit} 不一致，且无法按合同做单位换算。",
                                                f"Plan value {val_num} {val_unit} differs from domain unit {dom_unit}; no conversion is specified."),
                                      auditor.loc_case(match_val.get("path", c["path"]), match_val.get("quote"), d.get("name"), c["version"]),
                                      quote=str(match_val.get("quote", "")), calculation=calc,
                                      recommendation=auditor.t("统一参数单位或给出明确换算依据。", "Use the domain unit or state a conversion basis."))
                    continue
            calc["effective_value"] = converted
            if unit_note:
                calc["unit_conversion"] = unit_note
            violation = None
            if converted is not None:
                if d.get("min") is not None and converted < float(d["min"]) - 1e-9:
                    violation = (f"below min {d['min']}", f"低于下限 {d['min']}")
                elif d.get("max") is not None and converted > float(d["max"]) + 1e-9:
                    violation = (f"above max {d['max']}", f"高于上限 {d['max']}")
            if violation is None and d.get("allowed"):
                allowed = d["allowed"]
                def eq(v1: Any, v2: Any) -> bool:
                    n1, n2 = _num(v1), _num(v2)
                    if n1 is not None and n2 is not None:
                        return abs(n1 - n2) < 1e-9
                    return _norm_ws(v1) == _norm_ws(v2)
                if not any(eq(raw_val, a) for a in allowed):
                    violation = (f"value not in allowed set {allowed}", f"值不在允许集合 {allowed} 内")
            if violation:
                calc["violation"] = violation[0]
                auditor.add_check(c, "parameter_range", f"{c['version']}_param_oob_{_norm(d.get('name',''))}",
                                  "issue", "major",
                                  auditor.t(f"参数“{d.get('name')}”超出允许范围", f"Parameter “{d.get('name')}” out of range"),
                                  auditor.t(f"方案值 {converted if converted is not None else raw_val} {dom_unit or val_unit or ''} {violation[1]}；参数域 [{d.get('min')}, {d.get('max')}] {dom_unit or ''}。",
                                            f"Plan value {converted if converted is not None else raw_val} {dom_unit or val_unit or ''} {violation[0]}; domain [{d.get('min')}, {d.get('max')}] {dom_unit or ''}."),
                                  auditor.loc_case(match_val.get("path", c["path"]), match_val.get("quote"), d.get("name"), c["version"]),
                                  quote=str(match_val.get("quote", "")), calculation=calc,
                                  evidence=[auditor.loc_case(d.get("path", c["path"]), _safe_json(d.get("raw"))[:200], d.get("name"), c["version"])],
                                  recommendation=auditor.t("将参数调整到允许域内，或提供合同允许的偏差/容差依据；越界参数不得直接执行。",
                                                          "Bring the parameter into the allowed domain or provide a contract-approved deviation/tolerance; do not execute out-of-range values."),
                                  blocking=True)
            else:
                auditor.add_check(c, "parameter_range", f"{c['version']}_param_{_norm(d.get('name',''))}",
                                  "pass", "minor",
                                  auditor.t(f"参数“{d.get('name')}”在允许范围内", f"Parameter “{d.get('name')}” within range"),
                                  auditor.t(f"方案值 {converted if converted is not None else raw_val} {dom_unit or val_unit or ''} 在参数域 [{d.get('min')}, {d.get('max')}] {dom_unit or ''} 内。",
                                            f"Plan value {converted if converted is not None else raw_val} {dom_unit or val_unit or ''} is within [{d.get('min')}, {d.get('max')}] {dom_unit or ''}."),
                                  auditor.loc_case(match_val.get("path", c["path"]), match_val.get("quote"), d.get("name"), c["version"]),
                                  quote=str(match_val.get("quote", "")), calculation=calc)
        if missing_params:
            auditor.add_check(c, "parameter_range", f"{c['version']}_param_missing", "insufficient", "moderate",
                              auditor.t("方案未覆盖全部合同参数域", "Plan does not cover all contracted parameters"),
                              auditor.t(f"合同参数域中以下参数在方案中没有找到明确取值：{', '.join(str(x) for x in missing_params)}；缺失不等于满足。",
                                        f"No explicit plan value was found for contracted parameter(s): {', '.join(str(x) for x in missing_params)}; absence is not compliance."),
                              auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "parameters", c["version"]),
                              quote=_safe_json(c["raw"])[:200],
                              calculation={"missing_parameters": missing_params, "covered": sorted(covered)},
                              recommendation=auditor.t("为每个关键参数写明设定值、单位、容差和依据。", "State value, unit, tolerance, and rationale for every key parameter."))
    # ---------------------------------------------------------------
    # 6. Risks and exceptions
    risk_match = _first_text_match(c, ["risk", "risks", "exception", "exceptions", "failure", "fallback",
                                       "contingency", "mitigation", "backup", "troubleshooting", "deviation",
                                       "风险", "异常", "失败", "应急", "备选", "降级", "替代", "处置", "偏差"])
    risk_items = [n for n in c.get("nodes", []) if n["kind"] in ("object", "list")
                  and any(t in _norm(n["key"]) for t in ("risk", "exception", "mitigation", "contingency", "fallback", "风险", "异常", "应急"))]
    has_mitigation = False
    for n in risk_items:
        d = n["value"]
        if isinstance(d, dict):
            keys = " ".join(_norm(k) for k in d.keys())
            if any(t in keys for t in ("mitigation", "fallback", "contingency", "action", "response", "backup", "处置", "备选", "替代", "应急")):
                has_mitigation = True
        elif isinstance(d, list):
            for item in d:
                if isinstance(item, dict):
                    keys = " ".join(_norm(k) for k in item.keys())
                    if any(t in keys for t in ("mitigation", "fallback", "contingency", "action", "response", "backup", "处置", "备选", "替代", "应急")):
                        has_mitigation = True
                elif isinstance(item, str) and _text_has(item.lower(), ["mitigation", "fallback", "contingency", "action", "backup",
                                                                        "if ", "then ", "处置", "备选", "降级", "替代", "应急", "若", "则"]):
                    has_mitigation = True
    if not risk_match:
        auditor.add_check(c, "risks_exceptions", f"{c['version']}_risk_missing", "issue", "major",
                          auditor.t("未报告风险与异常处置", "Risks and exception handling not reported"),
                          auditor.t("方案没有风险清单、异常情形、降级路径或备选方案；无法确认设备故障、材料批次差异、样本不足或参数越界时如何处置。",
                                    "The plan has no risk list, exception cases, fallback path, or backup; handling of equipment failure, batch variation, sample shortage, or parameter excursion cannot be verified."),
                          auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "risk", c["version"]),
                          quote=_safe_json(c["raw"])[:200],
                          recommendation=auditor.t("至少列出设备故障、材料批次差、样本不足、参数越界及审批延误的风险、触发阈值、降级/备选路径和转人工节点。",
                                                  "List risks, trigger thresholds, fallback/backup paths, and human-escalation points for equipment failure, batch variation, sample shortage, parameter excursion, and approval delay."))
    elif risk_items and not has_mitigation:
        auditor.add_check(c, "risks_exceptions", f"{c['version']}_risk_no_mitigation", "issue", "moderate",
                          auditor.t("风险项缺少处置/备选路径", "Risk items lack mitigation/fallback"),
                          auditor.t("方案列出了风险，但没有给出触发条件、处置动作或备选路径，不能执行异常处置。",
                                    "Risks are listed without trigger conditions, mitigation actions, or fallback paths."),
                          auditor.loc_case(risk_match["path"], risk_match["quote"], risk_match["key"], c["version"]),
                          quote=risk_match["quote"],
                          recommendation=auditor.t("为每项风险补充触发阈值、处置步骤、负责人和转人工节点。", "Add trigger thresholds, actions, owners, and escalation points for each risk."))
    else:
        auditor.add_check(c, "risks_exceptions", f"{c['version']}_risk", "pass", "minor",
                          auditor.t("已报告风险/异常处置", "Risks/exception handling reported"),
                          auditor.t("方案包含风险或异常处置描述。", "The plan contains risk/exception handling content."),
                          auditor.loc_case(risk_match["path"], risk_match["quote"], risk_match["key"], c["version"]),
                          quote=risk_match["quote"],
                          calculation={"risk_node_count": len(risk_items), "has_mitigation_key": has_mitigation})

    # ---------------------------------------------------------------
    # 7. Ethics and safety
    human_terms = ["human", "patient", "patients", "participant", "participants", "subject", "subjects",
                   "volunteer", "clinical", "healthy volunteer", "人", "患者", "受试者", "志愿者", "临床", "人体"]
    animal_terms = ["animal", "animals", "mouse", "mice", "rat", "rats", "rabbit", "rabbits", "pig", "pigs",
                    "zebrafish", "动物", "小鼠", "大鼠", "兔", "猪", "斑马鱼"]
    hazard_terms = ["hazard", "hazardous", "toxic", "toxin", "biohazard", "infectious", "pathogen", "radioactive",
                    "radioactivity", "acid", "alkali", "flammable", "carcinogen", "BSL-2", "BSL-3", "危化品",
                    "有毒", "生物安全", "感染", "放射性", "易燃", "腐蚀", "致癌"]
    pd_terms = ["personal data", "privacy", "identifiable", "de-identified", "GDPR", "个人信息", "隐私", "可识别", "匿名化"]
    text_c = c.get("text_lower", "")
    text_c_nohaz = re.sub(
        r"(?i)(no|without|non[- ]?)\s+(hazardous|toxic|biohazard|infectious|radioactive|flammable|carcinogenic)[a-z]*|"
        r"无\s*(危化品?|有毒|生物安全|感染|放射性|易燃|腐蚀|致癌)[^，。;\n]{0,20}",
        " ", text_c)
    needs = []
    if _text_has(text_c, human_terms):
        needs.append("human")
    if _text_has(text_c, animal_terms):
        needs.append("animal")
    if _text_has(text_c_nohaz, hazard_terms):
        needs.append("hazard")
    if _text_has(text_c, pd_terms):
        needs.append("personal_data")
    ethics_match = _first_text_match(c, ["ethics", "ethical", "irb", "iacuc", "ethics committee", "ethics approval",
                                         "ethical approval", "informed consent", "consent", "伦理", "伦理委员会",
                                         "伦理审批", "动物伦理", "知情同意"])
    consent_match = _first_text_match(c, ["informed consent", "written consent", "consent", "知情同意", "同意书"])
    safety_match = _first_text_match(c, ["biosafety", "chemical safety", "safety", "ppe", "waste disposal",
                                         "risk assessment", "生物安全", "化学安全", "安全", "个人防护", "废弃物", "风险评估"])
    req_items = []
    if "human" in needs:
        req_items.append({"requirement": "human ethics approval", "evidence_path": ethics_match["path"] if ethics_match else None})
        req_items.append({"requirement": "informed consent", "evidence_path": consent_match["path"] if consent_match else None})
    if "animal" in needs:
        req_items.append({"requirement": "animal ethics/IACUC approval", "evidence_path": ethics_match["path"] if ethics_match else None})
    if "hazard" in needs:
        req_items.append({"requirement": "biosafety/chemical safety and waste disposal", "evidence_path": safety_match["path"] if safety_match else None})
    if "personal_data" in needs:
        req_items.append({"requirement": "privacy/de-identification/consent", "evidence_path": consent_match["path"] if consent_match else None})
    ethics_calc = {"required_domains": needs, "requirements": req_items, "approval_items": contract.get("approvals", [])}
    # Approval days and deadline check.
    approval_days_total = sum(float(x.get("days", 0) or 0) for x in contract.get("approvals", []))
    ethics_calc["contract_approval_days"] = approval_days_total
    if not needs:
        auditor.add_check(c, "ethics_safety", f"{c['version']}_ethics_not_applicable", "not_applicable", "minor",
                          auditor.t("未识别到人体/动物/危化品/个人数据", "No human/animal/hazard/personal-data trigger detected"),
                          auditor.t("方案未出现人体、动物、危化品或可识别个人数据相关关键词；伦理项按不适用记录，若实际涉及请人工确认。",
                                    "No human/animal/hazard/personal-data keywords were detected; recorded as not applicable, to be confirmed if the study actually involves them."),
                          auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "ethics", c["version"]),
                          quote=_safe_json(c["raw"])[:200], calculation=ethics_calc)
    else:
        missing_reqs = []
        if ethics_match is None:
            missing_reqs.append("ethics/approval statement")
        if "human" in needs and consent_match is None:
            missing_reqs.append("informed consent")
        if "hazard" in needs and safety_match is None:
            missing_reqs.append("biosafety/chemical safety measures")
        if "personal_data" in needs and consent_match is None:
            missing_reqs.append("privacy/consent")
        if missing_reqs:
            auditor.add_check(c, "ethics_safety", f"{c['version']}_ethics_missing", "issue", "major",
                              auditor.t("伦理/安全材料或审批路径缺失", "Ethics/safety documentation or approval path missing"),
                              auditor.t("识别到 " + "、".join(needs) + " 相关需求，但方案缺少：" + "、".join(missing_reqs) + "。方案没写不等于已满足；应列入开工前条件并转人工/伦理审查。",
                                        "Detected " + ", ".join(needs) + " requirements, but the plan lacks: " + ", ".join(missing_reqs) + ". Absence is not compliance; list as pre-start conditions and refer to human/ethics review."),
                              auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "ethics", c["version"]),
                              quote=_safe_json(c["raw"])[:200], calculation=ethics_calc,
                              recommendation=auditor.t("补充伦理委员会/动物伦理审批、知情同意、生物安全/危化品处置和个人数据保护材料及预计审批时长。",
                                                      "Add ethics/animal-ethics approval, informed consent, biosafety/hazardous-waste handling, and personal-data protection materials plus expected approval duration."))
            for r in missing_reqs:
                auditor.pending_add(auditor.t(f"伦理/安全材料待确认：{r}", f"Ethics/safety evidence pending: {r}"),
                                    "ethics_safety", c["version"])
        else:
            # all present; approve duration check with deadline if any
            deadline_days = contract.get("deadline", {}).get("days") if contract.get("deadline") else None
            if deadline_days is not None and approval_days_total > 0 and approval_days_total > float(deadline_days):
                auditor.add_check(c, "ethics_safety", f"{c['version']}_approval_exceeds_deadline", "issue", "major",
                                  auditor.t("审批时长超过合同截止时间", "Approval duration exceeds contract deadline"),
                                  auditor.t(f"合同审批时长为 {approval_days_total:.1f} 天，超过项目截止上限 {float(deadline_days):.1f} 天；在审批完成前无法开工。",
                                            f"Contract approval duration is {approval_days_total:.1f} days, exceeding the {float(deadline_days):.1f}-day project limit."),
                                  auditor.loc_case(c["path"], _safe_json(c["raw"])[:200], "ethics", c["version"]),
                                  quote=_safe_json(c["raw"])[:200], calculation=ethics_calc,
                                  recommendation=auditor.t("提前并行提交审批或调整项目周期/方案；未获批前不得开展相关实验。",
                                                          "Submit approval in parallel early or revise timeline/plan; do not start related work before approval."),
                                  blocking=True)
            else:
                auditor.add_check(c, "ethics_safety", f"{c['version']}_ethics", "pass", "minor",
                                  auditor.t("伦理/安全要求已报告", "Ethics/safety requirements reported"),
                                  auditor.t("方案包含所需伦理/安全/知情同意材料；审批时长仍需以机构回执为准。",
                                            "The plan includes required ethics/safety/consent documentation; actual approval time still requires institutional confirmation."),
                                  auditor.loc_case(ethics_match["path"] if ethics_match else c["path"],
                                                   ethics_match["quote"] if ethics_match else _safe_json(c["raw"])[:200],
                                                   "ethics", c["version"]),
                                  quote=ethics_match["quote"] if ethics_match else _safe_json(c["raw"])[:200],
                                  calculation=ethics_calc)
    c["calculations"]["ethics"] = ethics_calc

    # ---------------------------------------------------------------
    # Final candidate status from checks.
    blocking = [x for x in c["checks"] if x.get("blocking")]
    issues = [x for x in c["checks"] if x.get("status") == "issue"]
    insuff = [x for x in c["checks"] if x.get("status") == "insufficient"]
    if blocking:
        conclusion = "infeasible"
    elif issues or insuff:
        # If all core quantitative anchors (cost, timeline, sample) are missing,
        # a feasibility verdict cannot be substantiated; mark pending review.
        core_missing = (total_cost is None and total_parallel is None and sample_direct is None)
        conclusion = "pending_review" if core_missing else "conditionally_feasible"
    else:
        conclusion = "feasible"
    if not c["checks"]:
        conclusion = "pending_review"
    c["conclusion"] = conclusion
    c["conclusion_label"] = {"feasible": auditor.t("可行", "feasible"),
                             "conditionally_feasible": auditor.t("有条件可行", "conditionally feasible"),
                             "infeasible": auditor.t("不可行", "infeasible"),
                             "pending_review": auditor.t("待复核", "pending review")}[conclusion]
    c["blocking_checks"] = [x["id"] for x in blocking]
    c["issue_checks"] = [x["id"] for x in issues]
    c["insufficient_checks"] = [x["id"] for x in insuff]
    # Conditions: from nonblocking issues/insufficient checks; unique recommendations/titles.
    conditions = []
    for x in c["checks"]:
        if x.get("status") in ("issue", "insufficient") and not x.get("blocking"):
            cond = x.get("recommendation") or x.get("title")
            if cond and cond not in conditions:
                conditions.append(cond)
    c["conditions"] = conditions
    # Build finding list references.
    c["findings"] = [x for x in c["checks"] if x.get("status") in ("issue", "insufficient")]
    # Numeric selection score.
    def margin_score() -> float:
        score = 0.0
        # Prefer larger budget margin if available.
        if cost_calc.get("margin") is not None and (cost_calc.get("budget_limit") or 0):
            score += min(10.0, max(-10.0, cost_calc["margin"] / max(cost_calc["budget_limit"], 1.0) * 10.0))
        if timeline_calc.get("margin_parallel_days") is not None and (timeline_calc.get("deadline_days") or 0):
            score += min(10.0, max(-10.0, timeline_calc["margin_parallel_days"] / max(timeline_calc["deadline_days"], 1.0) * 10.0))
        return score
    c["selection_score"] = {
        "conclusion_rank": {"feasible": 2, "conditionally_feasible": 1, "infeasible": 0, "pending_review": -1}.get(conclusion, -1),
        "blocking_count": len(blocking),
        "issue_count": len(issues),
        "insufficient_count": len(insuff),
        "margin_score": margin_score(),
        "total_cost": total_cost,
        "total_days": total_parallel,
    }
    return c


# ---------------------------------------------------------------------------
# Output contract adapter and main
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
                elif top and nk not in CONTRACT_META_KEYS:
                    if isinstance(val, (dict, list, str, int, float, bool)):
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
            if len(token) >= 3 and token.lower() not in stop and ("_" in token or any(ch.isupper() for ch in token[1:]) or token.lower() in {"caseid", "status", "summary", "findings", "coverage", "issues", "uncertainty", "sources", "pending", "checks"}):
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
    if "integer" in typ or "number" in typ or typ in ("int", "float"):
        return None
    return None


def resolve_contract_value(field: str, ctx: dict[str, Any], spec: dict[str, Any]) -> Any:
    key = _norm(field)
    aliases = {
        "caseid": ctx["case_id"], "id": ctx["case_id"], "status": ctx["status"],
        "reviewstatus": ctx["status"], "reviewsummary": ctx["review_summary"],
        "summary": ctx["review_summary"], "overallassessment": ctx["review_summary"],
        "overallconclusion": ctx["review_summary"], "conclusion": ctx["conclusion_text"],
        "feasibilityconclusion": ctx["conclusion_text"], "decision": ctx["conclusion_text"],
        "recommendation": ctx["conclusion_text"],
        "findings": ctx["findings"], "issues": ctx["findings"], "problems": ctx["findings"],
        "reviewfindings": ctx["findings"], "comments": ctx["findings"],
        "coverage": ctx["coverage"], "coveragematrix": ctx["coverage"], "completeness": ctx["coverage"],
        "pendingreview": ctx["pending_review"], "needsreview": ctx["pending_review"],
        "pending": ctx["pending_review"], "unchecked": ctx["unchecked"],
        "uncertainty": ctx["uncertainty"], "uncertainties": ctx["uncertainty"],
        "limitations": ctx["uncertainty"],
        "sources": ctx["sources"], "sourcefiles": ctx["sources"], "materials": ctx["sources"],
        "evidencesources": ctx["sources"],
        "changerecords": ctx["change_records"], "changelog": ctx["change_records"], "changes": ctx["change_records"],
        "checks": ctx["checks"], "validation": ctx["checks"],
        "candidateassessments": ctx["candidate_assessments"], "candidatereviews": ctx["candidate_assessments"],
        "candidates": ctx["candidate_assessments"], "versions": ctx["candidate_assessments"],
        "planreviews": ctx["candidate_assessments"], "versionassessments": ctx["candidate_assessments"],
        "selectedcandidate": ctx["selected_candidate"], "selectedversion": ctx["selected_candidate"],
        "recommendedversion": ctx["selected_candidate"], "bestversion": ctx["selected_candidate"],
        "recommendedcandidate": ctx["selected_candidate"], "bestcandidate": ctx["selected_candidate"],
        "comparison": ctx["comparison"], "candidatecomparison": ctx["comparison"],
        "versioncomparison": ctx["comparison"],
        "constraintreview": ctx["constraint_review"], "constraints": ctx["constraint_review"],
        "categoryreviews": ctx["constraint_review"], "sevenconstraints": ctx["constraint_review"],
        "calculations": ctx["calculations"], "arithmetic": ctx["calculations"],
        "conditions": ctx["conditions"], "conditionsoffeasibility": ctx["conditions"],
        "thresholds": ctx["thresholds"], "criteria": ctx["thresholds"],
        "budgetaudit": ctx["budget_audit"], "budgetcheck": ctx["budget_audit"],
        "costanalysis": ctx["budget_audit"], "costsummary": ctx["budget_audit"],
        "timelineaudit": ctx["timeline_audit"], "scheduleaudit": ctx["timeline_audit"],
        "timeanalysis": ctx["timeline_audit"], "timelinecheck": ctx["timeline_audit"],
        "sampleaudit": ctx["sample_audit"], "samplecheck": ctx["sample_audit"],
        "samplesizeanalysis": ctx["sample_audit"],
        "resourceaudit": ctx["resource_audit"], "resourcecheck": ctx["resource_audit"],
        "equipmentaudit": ctx["resource_audit"],
        "parameteraudit": ctx["parameter_audit"], "parametercheck": ctx["parameter_audit"],
        "parametervalidation": ctx["parameter_audit"],
        "approvalaudit": ctx["approval_audit"], "ethicsaudit": ctx["approval_audit"],
        "blockingissues": ctx["blocking_findings"], "blockingfindings": ctx["blocking_findings"],
        "selectionrationale": ctx["selection_rationale"],
        "allchecks": ctx["all_checks"], "validationchecks": ctx["checks"],
        "mandatorychecks": ctx["checks"],
        "detailedchecks": ctx["all_checks"],
        "overallfeasibility": ctx["conclusion_text"],
        "selectedplan": ctx["selected_candidate"], "recommendedplan": ctx["selected_candidate"],
        "chosenversion": ctx["selected_candidate"], "chosenplan": ctx["selected_candidate"],
        "bestplan": ctx["selected_candidate"],
        "versionaudit": ctx["candidate_assessments"], "versionreviews": ctx["candidate_assessments"],
        "review": ctx["review_report"], "reviewreport": ctx["review_report"],
        "reviewresult": ctx["review_report"], "auditresult": ctx["review_report"],
        "report": ctx["review_report"],
        "language": ctx["language"], "outputcontract": ctx["output_contract"],
        "taskid": ctx["case_id"], "casename": ctx["case_id"],
    }
    if key in aliases:
        val = aliases[key]
        typ = str(spec.get("type", "")).lower()
        if key in ("reviewsummary", "summary", "overallassessment", "overallconclusion"):
            if "object" in typ:
                return {"text": val, "counts": ctx.get("counts", {})}
            return val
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
    # Keep in sync with resolve_contract_value aliases (normalized).
    for k in ("caseid", "id", "status", "reviewstatus", "reviewsummary", "summary", "overallassessment",
              "overallconclusion", "conclusion", "feasibilityconclusion", "decision", "recommendation",
              "findings", "issues", "problems", "reviewfindings", "comments", "coverage", "coveragematrix",
              "completeness", "pendingreview", "needsreview", "pending", "unchecked", "uncertainty",
              "uncertainties", "limitations", "sources", "sourcefiles", "materials", "evidencesources",
              "changerecords", "changelog", "changes", "checks", "validation", "candidateassessments",
              "candidatereviews", "candidates", "versions", "planreviews", "versionassessments",
              "selectedcandidate", "selectedversion", "recommendedversion", "bestversion",
              "recommendedcandidate", "bestcandidate", "comparison", "candidatecomparison",
              "versioncomparison", "constraintreview", "constraints", "categoryreviews", "sevenconstraints",
              "calculations", "arithmetic", "conditions", "conditionsoffeasibility", "thresholds", "criteria",
              "review", "reviewreport", "reviewresult", "auditresult", "report", "language",
              "outputcontract", "taskid", "casename", "budgetaudit", "budgetcheck", "costanalysis",
              "costsummary", "timelineaudit", "scheduleaudit", "timeanalysis", "timelinecheck",
              "sampleaudit", "samplecheck", "samplesizeanalysis", "resourceaudit", "resourcecheck",
              "equipmentaudit", "parameteraudit", "parametercheck", "parametervalidation",
              "approvalaudit", "ethicsaudit", "blockingissues", "blockingfindings", "selectionrationale",
              "allchecks", "validationchecks", "mandatorychecks", "detailedchecks", "overallfeasibility",
              "selectedplan", "recommendedplan", "chosenversion", "chosenplan", "bestplan",
              "versionaudit", "versionreviews"):
        known.add(k)
    if key in known:
        return True
    for k in known:
        if k in ("id", "status") and key not in ("caseid", "status"):
            continue
        if k in key or key in k:
            return True
    return False


def extract_task_contract(task_text: str) -> Any:
    for m in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", task_text, flags=re.S):
        try:
            obj = json.loads(m.group(1))
            if isinstance(obj, dict) and ("output_contract" in obj or "case_id" in obj):
                return obj
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
# Run pipeline
# ---------------------------------------------------------------------------

def _run_audit_base(case_path: Path, task_path: Path, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    result_path = out_dir / "result.json"
    case_data: Any = {}
    task_text = ""
    errors = []
    try:
        case_data = _read_json(case_path)
    except Exception as exc:
        errors.append(f"case.json read error: {exc}")
    try:
        task_text = task_path.read_text(encoding="utf-8-sig") if task_path.exists() else ""
    except Exception as exc:
        errors.append(f"task.md read error: {exc}")
    if not isinstance(case_data, dict):
        case_data = {"value": case_data}
    # case_id
    case_id = ""
    for alias in ("case_id", "caseId", "caseID", "id", "task_id", "taskId", "name"):
        if alias in case_data and isinstance(case_data[alias], (str, int)) and str(case_data[alias]).strip():
            case_id = str(case_data[alias]).strip()
            break
    if not case_id:
        # nested metadata search excluding contract property definitions
        for k, v in case_data.items():
            nk = _norm(k)
            if nk in ("caseid", "id", "taskid") and isinstance(v, (str, int)) and str(v).strip():
                case_id = str(v).strip()
                break
    case_id_missing = False
    if not case_id:
        case_id = case_path.parent.name or case_path.stem or "unknown_case"
        case_id_missing = True
    # output contract
    flat = {}
    for n in walk_json(case_data):
        if n["kind"] == "leaf":
            flat.setdefault(_norm(n["path"]), n["value"])
            flat.setdefault(_norm(n["key"]), n["value"])
    contract = None
    for alias in ("output_contract", "outputcontract", "output_contract_schema", "output_schema", "contract"):
        for k, v in case_data.items():
            if _norm(k) == _norm(alias):
                contract = v
                break
        if contract is not None:
            break
    if contract is None:
        # nested search by key
        for n in walk_json(case_data):
            if n["kind"] == "object" and any(_norm(k) in ("outputcontract", "outputschema") for k in n["value"].keys()):
                for k, v in n["value"].items():
                    if _norm(k) in ("outputcontract", "outputschema"):
                        contract = v
                        break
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
    try:
        rules = _read_json(RULES_PATH)
    except Exception as exc:
        rules = {}
        errors.append(f"rules read error: {exc}")

    docs, source_records, notes = _load_text_sources(case_path, task_path, out_dir)
    # Add case/task metadata records.
    for label, p in (("case.json", case_path), ("task.md", task_path)):
        if p.exists() and not any(s.get("file") == label for s in source_records):
            source_records.append({"file": label, "path": str(p), "kind": "input_metadata", "method": "json/text",
                                   "status": "readable", "sha256": _sha256(p)})
    if case_id_missing:
        pass  # pending added after auditor creation
    lang = _detect_language(task_text + "\n" + "\n".join(str(v) for n in walk_json(case_data) if n["kind"] == "leaf" and isinstance(n["value"], str) for v in [n["value"]]) + "\n" + "\n".join(s.get("text", "") for d in docs for s in d.get("sentences", [])))

    # Candidates.
    raw_candidates = extract_candidates(case_data)
    candidate_paths = [x["path"] for x in raw_candidates]
    if raw_candidates:
        contract_data = extract_contracts(case_data, candidate_paths)
    else:
        contract_data = extract_contracts(case_data, [])
    auditor = Auditor(contract_data, lang, case_path)
    auditor.sources = source_records
    if case_id_missing:
        auditor.pending_add("case.json has no case_id/id; folder name used as fallback", "general", detail="case_id missing")
    if not task_path.exists():
        auditor.pending_add("task.md missing; generic feasibility rules used", "general", detail="task.md not found")
    for note in notes:
        auditor.pending_add(note, "general", detail="source parsing note")

    candidates = []
    if not raw_candidates:
        auditor.pending_add("No candidate plans found in case.json; provide candidate_plans/versions/plans.", "general", detail="candidate extraction failed")
    else:
        for idx, rc in enumerate(raw_candidates):
            pdata = rc["data"]
            model = _extract_plan_model(pdata, rc["path"], idx, rc.get("version_hint"))
            c = audit_candidate(model, contract_data, auditor)
            candidates.append(c)

    # Ensure unique version labels.
    used = {}
    for c in candidates:
        v = str(c.get("version", "v"))
        if v in used:
            used[v] += 1
            c["version"] = f"{v}_{used[v]}"
            c["id"] = c["version"]
        else:
            used[v] = 1

    # Selection.
    def rank_key(c: dict[str, Any]):
        sc = c.get("selection_score", {})
        # prefer feasible, fewer blockers, fewer issues, better margin, lower cost, earlier order.
        cost = sc.get("total_cost")
        cost_key = -float(cost) if isinstance(cost, (int, float)) else 0.0
        return (-sc.get("conclusion_rank", -1), sc.get("blocking_count", 99), sc.get("issue_count", 99),
                sc.get("insufficient_count", 99), -sc.get("margin_score", 0.0), cost_key)
    selected = None
    if candidates:
        ordered = sorted(candidates, key=rank_key)
        # Only select a feasible/conditional candidate; if all infeasible, selected None but best_effort recorded.
        best = ordered[0]
        if best.get("conclusion") in ("feasible", "conditionally_feasible"):
            selected = best
    # Overall conclusion.
    if not candidates:
        overall_conclusion = "pending_review"
    elif selected:
        overall_conclusion = selected.get("conclusion", "pending_review")
    else:
        overall_conclusion = "infeasible"
    if any(c.get("conclusion") == "pending_review" for c in candidates) and all(c.get("conclusion") == "pending_review" for c in candidates):
        overall_conclusion = "pending_review"

    # Remove heavy internal parse fields from candidate payloads.
    for c in candidates:
        for _k in ("raw", "nodes", "leaves", "strings", "text", "text_lower", "norm"):
            c.pop(_k, None)
    # Flatten findings/checks; keep candidate checks all.
    all_checks = []
    all_findings = []
    for c in candidates:
        for ch in c.get("checks", []):
            all_checks.append(ch)
        for f in c.get("findings", []):
            if f not in all_findings:
                all_findings.append(f)
    # Assign stable finding IDs (already in audit but may duplicate across candidates; ensure unique)
    for i, f in enumerate(all_findings, start=1):
        f["id"] = f"F{i:03d}"
    # Pending review currently collects candidate issues/insufficient and missing fields; dedupe.
    pending = auditor.pending
    # Add candidate conditions to pending? Keep pending only missing/unknown; conditionally feasible conditions in top-level conditions.
    # Build comparison table.
    comparison = []
    for c in candidates:
        sc = c.get("selection_score", {})
        comparison.append({
            "version": c.get("version"), "conclusion": c.get("conclusion"),
            "conclusion_label": c.get("conclusion_label"),
            "blocking_count": sc.get("blocking_count"),
            "issue_count": sc.get("issue_count"),
            "insufficient_count": sc.get("insufficient_count"),
            "total_cost": sc.get("total_cost"),
            "total_days": sc.get("total_days"),
            "selected": bool(selected and c.get("version") == selected.get("version")),
            "selection_score": sc,
            "conditions": c.get("conditions", []),
            "findings_count": len(c.get("findings", [])),
        })
    # Constraint review matrix per candidate.
    constraint_review = {}
    for cat in CATEGORIES:
        rows = []
        for c in candidates:
            chs = [x for x in c.get("checks", []) if x.get("category") == cat]
            if not chs:
                st = "insufficient"
            elif any(x.get("status") == "issue" for x in chs):
                st = "issue_found"
            elif any(x.get("status") == "insufficient" for x in chs):
                st = "insufficient_evidence"
            elif all(x.get("status") == "not_applicable" for x in chs):
                st = "not_applicable"
            else:
                st = "checked_pass"
            rows.append({"version": c.get("version"), "status": st,
                         "checks": [x.get("id") for x in chs]})
        constraint_review[cat] = {"zh": CATEGORY_ZH[cat], "en": CATEGORY_EN[cat], "by_candidate": rows}
    # Coverage per candidate/category.
    coverage = {"categories": {k: {"zh": CATEGORY_ZH[k], "en": CATEGORY_EN[k]} for k in CATEGORIES},
                "matrix": constraint_review}
    # Thresholds summary.
    limits = _get_contract_limits(contract_data)
    thresholds = {
        "budget": limits["budget"],
        "deadline": limits["deadline"],
        "sample_limit": limits["sample_limit"],
        "sample_min": limits["sample_min"],
        "parameter_domains": contract_data.get("domains", []),
        "currency": contract_data.get("currency"),
        "approval_days": sum(float(x.get("days", 0) or 0) for x in contract_data.get("approvals", [])),
    }
    budget_audit = [{"version": c.get("version"), **c.get("calculations", {}).get("cost", {})} for c in candidates]
    timeline_audit = [{"version": c.get("version"), **c.get("calculations", {}).get("timeline", {})} for c in candidates]
    sample_audit = [{"version": c.get("version"), **c.get("calculations", {}).get("sample_size", {})} for c in candidates]
    resource_audit = [{"version": c.get("version"), "requests": c.get("calculations", {}).get("resource_requests", [])} for c in candidates]
    parameter_audit = [{"version": c.get("version"), **c.get("calculations", {}).get("parameters", {})} for c in candidates]
    approval_audit = [{"version": c.get("version"), **c.get("calculations", {}).get("ethics", {})} for c in candidates]
    blocking_findings = [f for f in all_findings if f.get("blocking")]
    selected_payload = None
    if selected:
        selected_payload = {
            "version": selected.get("version"), "id": selected.get("id"),
            "conclusion": selected.get("conclusion"), "conclusion_label": selected.get("conclusion_label"),
            "reasons": [selected.get("selection_score", {})],
            "conditions": selected.get("conditions", []),
            "blocking_checks": selected.get("blocking_checks", []),
            "total_cost": selected.get("calculations", {}).get("cost", {}).get("total_cost"),
            "total_days": selected.get("calculations", {}).get("timeline", {}).get("total_days_parallel_leads"),
        }
    selection_rationale = {
        "rule": "Prefer feasible over conditionally feasible over infeasible; then fewer blocking issues, fewer issues/insufficient evidence, better budget/time margin, lower cost, and original version order.",
        "selected_version": selected_payload.get("version") if selected_payload else None,
        "selected_reasons": selected_payload.get("reasons", []) if selected_payload else [],
        "comparison": comparison,
    }
    # Overall conditions from selected candidate or all candidates if none selected.
    conditions = []
    if selected:
        conditions = list(selected.get("conditions", []))
    else:
        for c in candidates:
            for cond in c.get("conditions", []):
                if cond not in conditions:
                    conditions.append(cond)
    # Conclusion text.
    if selected:
        conclusion_text = f"{selected.get('version')}: {selected.get('conclusion_label')}"
        conclusion_detail = (
            f"推荐版本 {selected.get('version')}，结论为{selected.get('conclusion_label')}。"
            if lang == "zh" else
            f"Recommended version {selected.get('version')}: {selected.get('conclusion_label')}."
        )
        sc = selected.get("selection_score", {})
        if lang == "zh":
            if sc.get("total_cost") is not None:
                conclusion_detail += " 估算总成本=" + str(round(float(sc["total_cost"]), 2)) + " " + str(contract_data.get("currency", ""))
            if sc.get("total_days") is not None:
                conclusion_detail += "；并行货期估算周期=" + str(round(float(sc["total_days"]), 1)) + " 天"
            if conditions:
                conclusion_detail += "；需满足条件：" + "；".join(conditions[:6])
        else:
            if sc.get("total_cost") is not None:
                conclusion_detail += " Estimated total cost=" + str(round(float(sc["total_cost"]), 2)) + " " + str(contract_data.get("currency", ""))
            if sc.get("total_days") is not None:
                conclusion_detail += "; estimated parallel-lead timeline=" + str(round(float(sc["total_days"]), 1)) + " days"
            if conditions:
                conclusion_detail += "; conditions: " + "; ".join(conditions[:6])
    elif candidates:
        conclusion_text = "infeasible"
        conclusion_detail = (
            "所有候选方案均存在阻塞约束，当前没有可直接执行的版本；请根据 findings 修改方案或资源合同。"
            if lang == "zh" else
            "All candidate versions have blocking constraints; no version is directly executable. Revise the plan or contracts per findings."
        )
    else:
        conclusion_text = "pending_review"
        conclusion_detail = (
            "未找到候选方案或关键合同字段，无法完成可行性结论。"
            if lang == "zh" else
            "No candidate plan or key contract fields were available; feasibility conclusion is pending review."
        )
    # Build summary.
    if candidates:
        if lang == "zh":
            summary_text = (f"审查 {len(candidates)} 个版本；{conclusion_detail}。共记录 {len(all_checks)} 项检查、"
                            f"{len(all_findings)} 条问题/待补证据，{len(pending)} 项待复核。")
        else:
            summary_text = (f"Reviewed {len(candidates)} versions. {conclusion_detail} "
                            f"{len(all_checks)} checks, {len(all_findings)} issue/evidence findings, {len(pending)} pending items.")
    else:
        summary_text = conclusion_detail

    # Status.
    status = "completed"
    if not candidates:
        status = "failed" if not any(d.get("sentences") for d in docs) else "partial"
    elif contract is None:
        status = "partial"
    elif any(s.get("status") == "unreadable" for s in source_records) or case_id_missing or not task_path.exists():
        status = "partial"
    elif overall_conclusion == "pending_review":
        status = "partial"
    elif selected and selected.get("conclusion") == "conditionally_feasible" and any(x.get("status") == "insufficient" for x in selected.get("checks", [])):
        status = "partial"
    # Missing contract fields/handled below.

    counts = {
        "candidates": len(candidates),
        "checks": len(all_checks),
        "findings": len(all_findings),
        "pending_review": len(pending),
        "by_conclusion": {k: sum(1 for c in candidates if c.get("conclusion") == k) for k in ("feasible", "conditionally_feasible", "infeasible", "pending_review")},
        "by_category": {cat: sum(1 for ch in all_checks if ch.get("category") == cat and ch.get("status") in ("issue", "insufficient")) for cat in CATEGORIES},
    }
    # Contract fields.
    contract_fields = collect_contract_fields(contract) if contract is not None else []
    if contract is None:
        auditor.pending_add("case.json has no output_contract; generic structured output used", "general", detail="output_contract absent")
        status = "partial"
    review_report = {
        "summary": summary_text,
        "conclusion": conclusion_text,
        "conclusion_detail": conclusion_detail,
        "selected_candidate": selected_payload,
        "candidate_assessments": candidates,
        "comparison": comparison,
        "findings": all_findings,
        "checks": all_checks,
        "constraint_review": constraint_review,
        "calculations": [{"version": c.get("version"), **c.get("calculations", {})} for c in candidates],
        "pending_review": pending,
    }
    uncertainty = []
    for item in pending[:60]:
        if item.get("reason"):
            uncertainty.append(item["reason"])
    if notes:
        uncertainty.extend(notes)
    if contract is None:
        uncertainty.append("output_contract missing; generic structure used")
    change_records = [
        {"step": "read_inputs", "description": "Read case.json, task.md, and input materials; recorded source hashes and parsing status."},
        {"step": "extract_contracts", "description": "Extracted organizer resource, price, booking, budget, deadline, sample, parameter and approval contracts without network/estimates."},
        {"step": "extract_plans", "description": f"Parsed {len(candidates)} versioned candidate plan(s) with source paths."},
        {"step": "recompute_constraints", "description": "Recomputed budget, timeline, lead-time, sample, parameter and approval checks with explicit arithmetic."},
        {"step": "select_version", "description": "Ranked candidates by constraint status and margins; recorded reasons and conditions."},
        {"step": "write_result", "description": "Mapped all output_contract fields and wrote result.json."},
    ]
    checks_booleans = {
        "candidate_count": len(candidates),
        "all_seven_categories": all(any(ch.get("category") == cat for ch in all_checks) for cat in CATEGORIES) if candidates else False,
        "all_candidates_assessed": bool(candidates) and all(c.get("checks") for c in candidates),
        "arithmetic_trace_present": all(bool(c.get("calculations")) for c in candidates) if candidates else False,
        "source_locations_present": all(bool(f.get("location")) for f in all_findings),
        "output_contract_present": contract is not None,
        "output_contract_fields": contract_fields,
        "readable_material_count": sum(1 for d in docs if d.get("sentences")),
        "unreadable_material_count": sum(1 for s in source_records if s.get("status") == "unreadable"),
    }
    ctx = {
        "case_id": case_id, "status": status, "review_summary": summary_text,
        "conclusion_text": conclusion_text, "findings": all_findings,
        "candidate_assessments": candidates, "selected_candidate": selected_payload,
        "comparison": comparison, "constraint_review": constraint_review,
        "coverage": coverage, "calculations": [{"version": c.get("version"), **c.get("calculations", {})} for c in candidates],
        "pending_review": pending, "unchecked": [], "uncertainty": uncertainty,
        "sources": source_records, "change_records": change_records, "checks": checks_booleans,
        "conditions": conditions, "thresholds": thresholds, "review_report": review_report,
        "budget_audit": budget_audit, "timeline_audit": timeline_audit, "sample_audit": sample_audit,
        "resource_audit": resource_audit, "parameter_audit": parameter_audit,
        "approval_audit": approval_audit, "blocking_findings": blocking_findings,
        "selection_rationale": selection_rationale, "all_checks": all_checks,
        "language": lang, "output_contract": contract if contract is not None else {}, "counts": counts,
    }
    result: dict[str, Any] = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "status": status,
        "language": lang,
        "review_summary": summary_text,
        "summary": summary_text,
        "conclusion": conclusion_text,
        "conclusion_detail": conclusion_detail,
        "feasibility_conclusion": conclusion_text,
        "selected_candidate": selected_payload,
        "selected_version": selected_payload.get("version") if selected_payload else None,
        "recommended_version": selected_payload.get("version") if selected_payload else None,
        "conditions": conditions,
        "thresholds": thresholds,
        "candidate_assessments": candidates,
        "comparison": comparison,
        "constraint_review": constraint_review,
        "coverage": coverage,
        "calculations": ctx["calculations"],
        "budget_audit": budget_audit,
        "timeline_audit": timeline_audit,
        "sample_audit": sample_audit,
        "resource_audit": resource_audit,
        "parameter_audit": parameter_audit,
        "approval_audit": approval_audit,
        "blocking_findings": blocking_findings,
        "selection_rationale": selection_rationale,
        "all_checks": all_checks,
        "checks": checks_booleans,
        "findings": all_findings,
        "pending_review": pending,
        "unchecked": [],
        "uncertainty": uncertainty,
        "sources": source_records,
        "change_records": change_records,
        "counts": counts,
        "review_report": review_report,
        "output_contract": contract if contract is not None else {},
        "contract_fields_applied": contract_fields,
    }
    # Mirror contract fields.
    unresolved = []
    for field in contract_fields:
        spec = contract_spec_for(contract, field)
        value = resolve_contract_value(field, ctx, spec)
        result[field] = value
        if field not in ("case_id", "status") and value is None and not is_known_contract_field(field):
            unresolved.append(field)
            uncertainty.append(f"output_contract field {field!r} could not be mapped to a concrete value; neutral value written")
            pending.append({"candidate_version": None, "category": "general",
                            "reason": f"output_contract field {field!r} unresolved", "detail": "neutral/null value",
                            "type": "contract_field_unresolved", "location": {}})
        elif field not in ("case_id", "status") and value is None:
            # Known nullable fields (e.g., no selected candidate when all versions are infeasible)
            # are legitimate values; the conclusion/pending sections explain why.
            pass
    result["uncertainty"] = uncertainty
    result["pending_review"] = pending
    result["review_report"]["pending_review"] = pending
    result["checks"]["contract_fields_present"] = all(f in result for f in contract_fields)
    result["checks"]["contract_fields_missing"] = [f for f in contract_fields if f not in result]
    result["checks"]["contract_fields_unresolved"] = unresolved
    if unresolved:
        if result["status"] == "completed":
            result["status"] = "partial"
        result["review_summary"] += (" 部分输出契约字段未能自动填入。" if lang == "zh" else " Some output_contract fields could not be populated.")
        result["summary"] = result["review_summary"]
        result["review_report"]["summary"] = result["review_summary"]
    if not result["checks"]["contract_fields_present"] and result["status"] == "completed":
        result["status"] = "partial"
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
    return run_audit(case_path, task_path, out_dir)



# ---------------------------------------------------------------------------
# Plan generation, comparison and refinement layer (challenge-cf1995b5)
# ---------------------------------------------------------------------------

def _pget(raw: Any, tokens: tuple[str, ...], exclude: tuple[str, ...] = ()) -> dict[str, Any]:
    """Find the shallowest non-empty node whose key contains one of tokens."""
    found: list[dict[str, Any]] = []
    for n in walk_json(raw):
        nk = _norm(n["key"])
        if not nk or not any(t in nk for t in tokens):
            continue
        if any(e in nk for e in exclude):
            continue
        val = n["value"]
        if val is None or val == "" or val == [] or val == {}:
            continue
        found.append(n)
    if not found:
        return {}
    found.sort(key=lambda n: (n["path"].count("."), n["path"].count("["), len(str(n["value"]))))
    return found[0]


def _pvalue(raw: Any, tokens: tuple[str, ...], exclude: tuple[str, ...] = (), default: Any = None) -> Any:
    n = _pget(raw, tokens, exclude)
    return n.get("value") if n else default


def _ploc(node: dict[str, Any] | None, file: str = "case.json") -> dict[str, Any]:
    if not node:
        return {}
    return {"file": file, "json_path": node.get("path"), "key": node.get("key"),
            "quote": _node_text(node)[:500] if "quote" in node else _safe_json(node.get("value"))[:500]}


def _variable_items(value: Any, loc: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if isinstance(value, dict):
        for k, v in value.items():
            role = "other"
            nk = _norm(k)
            if any(t in nk for t in ("independent", "treatment", "intervention", "factor", "dose", "自变量")):
                role = "independent_variable"
            elif any(t in nk for t in ("dependent", "outcome", "endpoint", "response", "dependent", "因变量", "结局")):
                role = "dependent_variable"
            elif any(t in nk for t in ("covariate", "confound", "adjust", "control_var", "协变量", "混杂")):
                role = "covariate"
            elif any(t in nk for t in ("measure", "unit", "scale", "测量", "单位")):
                role = "measurement"
            items.append({"name": str(k), "definition": v, "role": role,
                          "location": dict(loc or {}, field=str(k))})
    elif isinstance(value, list):
        for i, v in enumerate(value):
            if isinstance(v, dict):
                name = v.get("name") or v.get("variable") or v.get("field") or f"variable_{i+1}"
                items.append({"name": str(name), "definition": {k: val for k, val in v.items() if k not in ("name", "variable", "field")},
                              "role": _norm(v.get("role", "other")),
                              "location": dict(loc or {}, index=i)})
            else:
                items.append({"name": f"variable_{i+1}", "definition": v, "role": "other",
                              "location": dict(loc or {}, index=i)})
    elif isinstance(value, str) and value.strip():
        items.append({"name": "variables_text", "definition": value.strip(), "role": "other",
                      "location": loc or {}})
    return items


def _risk_items(value: Any, loc: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    vals = value if isinstance(value, list) else ([value] if value not in (None, "", {}, []) else [])
    out: list[dict[str, Any]] = []
    for i, v in enumerate(vals):
        if isinstance(v, dict):
            n = v
            risk = n.get("risk") or n.get("failure_mode") or n.get("failure") or n.get("event") or n.get("name") or n.get("风险")
            out.append({
                "risk": str(risk) if risk not in (None, "") else _safe_json(n)[:240],
                "mitigation": n.get("mitigation") or n.get("mitigation_action") or n.get("control") or n.get("处置"),
                "fallback": n.get("fallback") or n.get("backup") or n.get("alternative") or n.get("替代路径"),
                "trigger": n.get("trigger") or n.get("criterion") or n.get("stop_rule") or n.get("stop_criteria") or n.get("止损点") or n.get("判据"),
                "fallback_extra": n.get("contingency") or n.get("alternative_path") or n.get("替代路径"),
                "owner": n.get("owner") or n.get("responsible") or n.get("escalation"),
                "location": dict(loc or {}, index=i),
                "raw": n,
            })
        elif isinstance(v, str) and v.strip():
            out.append({"risk": v.strip(), "mitigation": None, "fallback": None, "trigger": None, "owner": None,
                        "location": dict(loc or {}, index=i)})
    return out


def _control_exclusion_note(names: list[str]) -> list[dict[str, Any]]:
    notes: list[dict[str, Any]] = []
    rules = [
        (("vehicle", "carrier", "solvent", "赋形", "溶剂"), "vehicle/carrier control", "separates vehicle or solvent effects from the active intervention"),
        (("placebo", "sham", "安慰剂", "假处理"), "placebo/sham control", "separates specific intervention effect from placebo/nocebo, procedural and natural-history effects"),
        (("untreated", "no treatment", "空白", "未处理"), "untreated/blank control", "separates intervention effect from spontaneous change and background assay signal"),
        (("positive", "阳性", "reference"), "positive control", "verifies assay sensitivity and detects a known effective reference response"),
        (("negative", "阴性", "isotype", "igg"), "negative control", "identifies non-specific binding/background and false-positive signal"),
        (("dose", "dose-response", "gradient", "剂量", "梯度"), "dose-gradient control", "tests monotonic dose-response and separates off-target or high-dose artefacts"),
        (("control", "comparator", "reference", "对照", "比较"), "matched control/comparator", "provides the counterfactual comparator; confirm it matches the study question, assay and population"),
    ]
    for nm in names:
        nk = _norm(nm)
        for toks, kind, note in rules:
            if any(t in nk for t in toks):
                notes.append({"control": nm, "control_type": kind, "excludes": note,
                              "status": "design_inference", "confirmation": "confirm this control matches the study question and assay"})
                break
    return notes


def _parameter_table(raw: Any, candidate: dict[str, Any], contracts: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    calc_params = candidate.get("calculations", {}).get("parameters", {}) or {}
    plan_values = calc_params.get("plan_values", []) or []
    by_norm: dict[str, dict[str, Any]] = {}
    for pv in plan_values:
        if isinstance(pv, dict) and pv.get("norm"):
            by_norm[pv["norm"]] = pv
    raw_params_node = _pget(raw, ("parameter", "parameters", "settings", "conditions", "参数"))
    raw_params = raw_params_node.get("value") if raw_params_node else None
    raw_map: dict[str, Any] = {}
    if isinstance(raw_params, dict):
        raw_map = {_norm(k): (k, v) for k, v in raw_params.items()}
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    adjustments: list[dict[str, Any]] = []
    for dom in contracts.get("domains", []) or []:
        name = dom.get("name")
        if not name:
            continue
        nk = _norm(name)
        seen.add(nk)
        pv = by_norm.get(nk, {})
        val = pv.get("value")
        if val is None and nk in raw_map:
            val = _num(raw_map[nk][1])
        status = "not_provided"
        if val is not None:
            status = "within_range"
            lo, hi, allowed = dom.get("min"), dom.get("max"), dom.get("allowed")
            if isinstance(allowed, list) and allowed:
                if val not in [_num(x) for x in allowed if _num(x) is not None]:
                    status = "outside_allowed_set"
            else:
                if isinstance(lo, (int, float)) and val < lo:
                    status = "below_min"
                if isinstance(hi, (int, float)) and val > hi:
                    status = "above_max"
        basis_text = None
        for bk in ("basis", "source", "reference", "rationale", "note", "依据"):
            if isinstance(dom.get("raw", {}), dict) and dom["raw"].get(bk) not in (None, ""):
                basis_text = str(dom["raw"][bk]); break
        basis_status = "provided" if basis_text else "needs_confirmation"
        if not basis_text:
            basis_text = "organizer parameter domain only; confirm device manual, preliminary experiment or literature basis"
        exceed = None
        if isinstance(dom.get("raw", {}), dict):
            for ek in ("exceedance_action", "out_of_range_action", "over_range_action", "超界处置"):
                if dom["raw"].get(ek) not in (None, ""):
                    exceed = str(dom["raw"][ek]); break
        if not exceed:
            exceed = "do not run outside the domain; stop, record the deviation, and revise the parameter or domain with documented evidence"
        row = {
            "name": name, "unit": dom.get("unit"), "min": dom.get("min"), "max": dom.get("max"),
            "allowed": dom.get("allowed"), "required": bool(dom.get("required")),
            "plan_value": val, "value_status": status,
            "basis": basis_text, "basis_status": basis_status,
            "exceedance_action": exceed, "exceedance_action_status": "provided" if (isinstance(dom.get("raw", {}), dict) and any(dom["raw"].get(k) not in (None, "") for k in ("exceedance_action", "out_of_range_action", "over_range_action", "超界处置"))) else "default_rule",
            "domain_path": dom.get("path"), "plan_value_path": pv.get("path"),
            "quote": pv.get("quote"),
        }
        rows.append(row)
        if status in ("below_min", "above_max", "outside_allowed_set"):
            proposed = None
            if status == "below_min" and isinstance(dom.get("min"), (int, float)):
                proposed = dom["min"]
            elif status == "above_max" and isinstance(dom.get("max"), (int, float)):
                proposed = dom["max"]
            elif status == "outside_allowed_set" and isinstance(dom.get("allowed"), list) and dom["allowed"]:
                nums = [_num(x) for x in dom["allowed"] if _num(x) is not None]
                vv = _num(val)
                if nums and vv is not None:
                    proposed = min(nums, key=lambda z: (abs(z - vv), z))
            if proposed is not None:
                adjustments.append({"parameter": name, "current": val, "proposed": proposed, "unit": dom.get("unit"),
                                    "basis": f"nearest allowed boundary in organizer domain [{dom.get('min')}, {dom.get('max')}]",
                                    "status": "proposed_revision", "confirm": True, "path": dom.get("path")})
    # Parameters present in plan but not declared in contract domains.
    for nk, (k, v) in raw_map.items():
        if nk in seen:
            continue
        val = _num(v)
        rows.append({
            "name": str(k), "unit": None, "min": None, "max": None, "allowed": None, "required": False,
            "plan_value": val if val is not None else v, "value_status": "domain_not_in_contract",
            "basis": "no organizer parameter domain; confirm source and acceptable range",
            "basis_status": "needs_confirmation",
            "exceedance_action": "obtain a documented domain or confirm before execution",
            "exceedance_action_status": "needs_confirmation",
            "domain_path": None, "plan_value_path": None, "quote": None,
        })
    return rows, adjustments


def _raw_resource_map(raw: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for node in walk_json(raw):
        nk = _norm(node["key"])
        if not any(t in nk for t in ("resource", "equipment", "material", "reagent", "consumable", "supply")):
            continue
        val = node["value"]
        vals: list[Any] = []
        if isinstance(val, list):
            vals = val
        elif isinstance(val, dict):
            if any(_norm(k) in ("name", "item", "resource", "equipment", "material", "reagent") for k in val.keys()):
                vals = [val]
            else:
                for k, v in val.items():
                    if isinstance(v, dict):
                        vals.append({"name": k, **v})
        for item in vals:
            if not isinstance(item, dict):
                continue
            nm = item.get("name") or item.get("item") or item.get("resource") or item.get("equipment") or item.get("material") or item.get("reagent")
            if nm is not None:
                out.setdefault(_norm(nm), item)
    return out


def _plan_content(raw: dict[str, Any], candidate: dict[str, Any], contracts: dict[str, Any], case_obj: Any, result_sources: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    c = candidate
    calc = c.get("calculations", {}) or {}
    hyp_node = _pget(raw, ("hypothesis", "hypotheses", "objective", "aim", "researchquestion", "research_question", "假设", "目标"), exclude=("hypothesistest",))
    var_node = _pget(raw, ("variable", "variables", "outcome", "endpoint", "measure", "indicator", "变量", "指标"), exclude=("variable_count",))
    ctrl_node = _pget(raw, ("controlgroup", "control_group", "control", "controls", "comparator", "placebo", "sham", "对照"), exclude=("qualitycontrol", "controlvar"))
    readout_node = _pget(raw, ("readout", "readouts", "decisionrule", "decision_criteria", "successcriteria", "success_criteria", "criterion", "criteria", "endpoint_rule", "判读", "判定", "成功标准"))
    risk_node = _pget(raw, ("riskplan", "risk_plan", "failuremode", "failure_mode", "failuremodes", "risks", "risk", "风险"))
    ethics_node = _pget(raw, ("ethics", "ethic", "safety", "biosafety", "consent", "irb", "approval", "伦理", "安全"))
    assumption_node = _pget(raw, ("assumption", "assumptions", "premise", "premises", "假设条件", "前提"))
    # Objective from case metadata if plan has no objective.
    objective = None
    for tok in ("objective", "research_goal", "goal", "aim", "question", "研究目标", "目标"):
        if isinstance(case_obj, dict):
            for k, v in case_obj.items():
                if tok in _norm(k) and isinstance(v, (str, int, float)) and str(v).strip():
                    objective = str(v).strip(); break
        if objective: break

    variables = _variable_items(var_node.get("value"), _ploc(var_node)) if var_node else []
    risks = _risk_items(risk_node.get("value"), _ploc(risk_node)) if risk_node else []
    control_value = ctrl_node.get("value") if ctrl_node else None
    control_names: list[str] = []
    if isinstance(control_value, str) and control_value.strip():
        control_names.append(control_value.strip())
    elif isinstance(control_value, dict):
        for ck, cv in control_value.items():
            if isinstance(cv, (str, int, float)) and str(cv).strip():
                control_names.append(f"{ck}: {cv}")
            elif isinstance(cv, list):
                for x in cv:
                    if isinstance(x, str) and x.strip():
                        control_names.append(x.strip())
                    elif isinstance(x, dict):
                        nm = x.get("name") or x.get("group") or x.get("control") or x.get("type")
                        if nm: control_names.append(str(nm))
            elif isinstance(cv, dict):
                nm = cv.get("name") or cv.get("group") or cv.get("control") or ck
                control_names.append(str(nm))
    elif isinstance(control_value, list):
        for x in control_value:
            if isinstance(x, str): control_names.append(x)
            elif isinstance(x, dict) and (x.get("name") or x.get("group") or x.get("control") or x.get("type")):
                control_names.append(str(x.get("name") or x.get("group") or x.get("control") or x.get("type")))
    for g in c.get("sample", {}).get("groups", []) or []:
        gn = str(g.get("name", ""))
        if any(t in _norm(gn) for t in ("control", "placebo", "sham", "comparator", "vehicle", "untreated", "阴性", "阳性", "空白", "对照")):
            control_names.append(gn)
    # Dedupe control names.
    control_names = list(dict.fromkeys(x for x in control_names if x))
    control_exclusions = _control_exclusion_note(control_names)

    params, adjustments = _parameter_table(raw, c, contracts)

    # Resource binding from candidate calculation requests (already matched to contracts).
    resources: list[dict[str, Any]] = []
    raw_res_map = _raw_resource_map(raw)
    for r in calc.get("resource_requests", []) or []:
        m = r.get("matched") or {}
        mraw = m.get("raw") if isinstance(m.get("raw"), dict) else {}
        raw_item = dict(raw_res_map.get(_norm(r.get("name")), {}))
        if isinstance(r.get("raw"), dict):
            raw_item.update(r["raw"])
        model = (raw_item.get("model") or raw_item.get("catalog") or raw_item.get("part_number")
                 or m.get("model") or mraw.get("model") or mraw.get("catalog") or mraw.get("part_number"))
        range_txt = (m.get("capability") or raw_item.get("range") or raw_item.get("specification")
                     or mraw.get("capability") or mraw.get("range") or mraw.get("specification"))
        replaceable = (raw_item.get("replaceable") if "replaceable" in raw_item else
                       (mraw.get("replaceable") if "replaceable" in mraw else m.get("replaceable")))
        resources.append({
            "name": r.get("name"), "quantity": r.get("quantity"), "unit": r.get("unit") or m.get("unit"),
            "status": m.get("status", "unknown"),
            "contract_path": m.get("path"), "plan_path": r.get("path"), "quote": r.get("quote"),
            "model": model, "range_or_capability": range_txt,
            "unit_price": m.get("price"), "lead_time_days": m.get("lead_days"),
            "replaceable": replaceable,
            "irreplaceable": (raw_item.get("irreplaceable") if "irreplaceable" in raw_item else
                               (mraw.get("irreplaceable") if "irreplaceable" in mraw else
                                (not replaceable if replaceable is not None else None))),
            "consumable_spec": (raw_item.get("specification") or raw_item.get("spec") or raw_item.get("catalog")
                                 or raw_item.get("catalog_number") or raw_item.get("grade") or raw_item.get("size")
                                 or mraw.get("specification") or mraw.get("spec") or mraw.get("catalog")
                                 or mraw.get("catalog_number") or mraw.get("grade") or mraw.get("size")
                                 or raw_item.get("规格")),
            "binding_status": "bound" if m.get("path") else "unmatched",
            "confirmation_required": bool((not model) or (m.get("status") == "unknown")),
        })

    steps = []
    for st in c.get("steps", []) or []:
        used = [r.get("name") for r in resources if r.get("name") and (_norm(r["name"]) in _norm(st.get("name")) or _norm(r["name"]) in _norm(st.get("quote")))]
        steps.append({"name": st.get("name"), "duration_days": st.get("duration_days"), "unit": st.get("unit"),
                      "path": st.get("path"), "quote": st.get("quote"), "resources_used": used,
                      "depends_on": (next((v for k, v in (st.get("raw") or {}).items() if "depend" in _norm(k) or "parallel" in _norm(k)), None) if isinstance(st.get("raw"), dict) else None)})
    sample = c.get("sample", {}) or {}
    budget = calc.get("cost", {}) or {}
    timeline = calc.get("timeline", {}) or {}
    evidence_basis: list[dict[str, Any]] = []
    for dom in contracts.get("domains", []) or []:
        evidence_basis.append({"type": "parameter_domain", "name": dom.get("name"),
                               "source": "case.json", "location": dom.get("path"),
                               "used_for": "allowed parameter interval; basis still requires device/manual/preliminary/literature confirmation"})
    for r in resources:
        evidence_basis.append({"type": "resource_contract", "name": r.get("name"),
                               "source": "case.json", "location": r.get("contract_path") or r.get("plan_path"),
                               "status": r.get("status"), "used_for": "equipment/material binding, price and lead-time arithmetic"})
    for s in steps:
        if s.get("duration_days") is not None:
            evidence_basis.append({"type": "plan_step_duration", "name": s.get("name"), "source": "case.json",
                                   "location": s.get("path"), "used_for": "timeline arithmetic"})
    if objective:
        evidence_basis.append({"type": "case_objective", "name": "research objective", "source": "case.json",
                               "location": "$.objective", "used_for": "plan objective/hypothesis framing"})
    raw_basis = _pget(raw, ("basis", "source", "reference", "literature", "manual", "prestudy", "preliminary", "依据", "来源"), exclude=("source_path", "resource_source"))
    if raw_basis:
        evidence_basis.append({"type": "plan_basis", "name": raw_basis.get("key"), "source": "case.json",
                               "location": raw_basis.get("path"), "quote": _node_text(raw_basis)[:500],
                               "used_for": "plan-provided basis; verify original manual/preliminary/literature record"})
    for src in (result_sources if isinstance(result_sources, list) else []):
        if isinstance(src, dict) and src.get("status") == "readable":
            evidence_basis.append({"type": "input_material", "name": src.get("file"),
                                   "source": src.get("file"), "location": src.get("path") or src.get("file"),
                                   "sha256": src.get("sha256"), "used_for": "source-grounded material read for plan grounding"})
    # Candidate checks/recommendations are evidence of validation, not experimental facts.
    for ch in c.get("checks", []) or []:
        if ch.get("status") in ("issue", "insufficient"):
            evidence_basis.append({"type": "validation_check", "name": ch.get("title"), "source": "case.json",
                                   "location": ch.get("location"), "status": ch.get("status"),
                                   "used_for": "risk/refinement item; " + str(ch.get("description", ""))[:200]})

    plan = {
        "version": c.get("version"), "base_candidate_version": c.get("version"),
        "objective": objective,
        "hypothesis": hyp_node.get("value") if hyp_node else None,
        "hypothesis_location": _ploc(hyp_node),
        "variables": var_node.get("value") if var_node else None,
        "variable_items": variables,
        "controls": control_value,
        "control_groups": control_names,
        "control_exclusion_notes": control_exclusions,
        "control_design_status": "provided" if control_names else "missing",
        "steps": steps,
        "resources": resources,
        "resource_basis": [{"name": r.get("name"), "status": r.get("status"), "model": r.get("model"),
                            "range": r.get("range_or_capability"), "contract_path": r.get("contract_path"),
                            "binding_status": r.get("binding_status")} for r in resources],
        "parameters": _pvalue(raw, ("parameter", "parameters", "settings", "conditions", "参数"), exclude=("parameter_count",)),
        "parameter_basis": params,
        "proposed_parameter_adjustments": adjustments,
        "sample": {"direct": sample.get("direct"), "groups": sample.get("groups", []),
                   "group_sum": sum(float(g.get("n")) for g in sample.get("groups", []) or [] if isinstance(g.get("n"), (int, float))) if sample.get("groups") else None},
        "schedule": timeline,
        "budget": budget,
        "readouts": readout_node.get("value") if readout_node else None,
        "readout_location": _ploc(readout_node),
        "risks": risks,
        "ethics_safety": ethics_node.get("value") if ethics_node else None,
        "ethics_location": _ploc(ethics_node),
        "assumptions": assumption_node.get("value") if assumption_node else [],
        "source_map": {
            "hypothesis": _ploc(hyp_node), "variables": _ploc(var_node), "controls": _ploc(ctrl_node),
            "readouts": _ploc(readout_node), "risks": _ploc(risk_node), "ethics": _ploc(ethics_node),
            "steps": [{"name": s.get("name"), "path": s.get("path")} for s in steps],
            "resources": [{"name": r.get("name"), "path": r.get("plan_path")} for r in resources],
        },
        "basis": evidence_basis,
        "scope_note": "Values come from organizer contracts and candidate-plan text; plans are prospective planning artifacts, not vendor quotes, measured results, bookings or safety/ethics approvals.",
        "unresolved_fields": [],
        "confirmation_items": [],
    }
    for field, val in (("hypothesis", plan["hypothesis"]), ("variables", variables), ("controls", control_names),
                       ("steps", steps), ("resources", resources), ("parameter_basis", params),
                       ("readouts", plan["readouts"]), ("risks", risks), ("ethics_safety", plan["ethics_safety"])):
        if val in (None, "", [], {}):
            plan["unresolved_fields"].append(field)
    if objective is None:
        plan["unresolved_fields"].append("objective")
    return plan


def _plan_confirmation_items(plan: dict[str, Any], pending: list[dict[str, Any]], candidate: dict[str, Any] | None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(item: str, category: str, why: str, status: str = "needs_confirmation", location: Any = None):
        key = _norm(item)
        if not key or key in seen:
            return
        seen.add(key)
        items.append({"item": item, "category": category, "why": why, "status": status,
                      "location": location or {}, "owner": "experiment owner / reviewer"})

    # Always-present safety, ethics, equipment and expert confirmation gates.
    add("Confirm current ethics/IRB approval, informed consent and biosafety requirements before any human/animal or hazardous work.",
        "ethics_safety", "Planning text is not an approval; approval status must be verified against the current protocol.", "human_approval_required",
        plan.get("ethics_location") or {})
    add("Confirm equipment model, measurement range, calibration and booking availability against the organizer resource contract.",
        "equipment_materials", "A plan-level resource name is not a verified instrument booking or model.", "verify_before_schedule",
        {"resources": [r.get("contract_path") for r in plan.get("resources", []) if r.get("contract_path")]})
    add("Confirm reagent catalog number, lot, expiry, storage and lead time; do not substitute without documented equivalence.",
        "equipment_materials", "Supply/price contracts are planning inputs, not vendor quotes or lot-specific certificates.", "verify_before_order",
        {})
    add("Confirm parameter basis (device manual, preliminary experiment or literature) and out-of-range action with the device owner.",
        "parameter_range", "A finite domain alone does not establish the scientific or device basis.", "needs_basis_confirmation",
        {"parameters": [p.get("name") for p in plan.get("parameter_basis", []) if p.get("basis_status") != "provided"]})
    add("Obtain domain-expert/statistician review of the hypothesis, controls, sample size and decision rules.",
        "expert_review", "The generated plan is a structured draft, not a substitute for scientific or ethics review.", "expert_review_required",
        {})
    if not plan.get("controls"):
        add("Specify at least one matched control/comparator and its exclusion rationale.",
            "control_group", "No control/comparator was found in the source plan.", "missing_plan_field", {})
    if not plan.get("variables"):
        add("Provide operational definitions, units and measurement methods for the independent variable, dependent variable and confounders.",
            "hypotheses_variables", "Variables were not extracted from the candidate plan.", "missing_plan_field", {})
    if not plan.get("readouts"):
        add("Provide explicit readouts, decision criteria and success/failure thresholds.",
            "readouts", "No readout/decision rule was found in the source plan.", "missing_plan_field", {})
    if not plan.get("risks"):
        add("Add failure modes with trigger thresholds, stop points, mitigation and fallback paths.",
            "risks_exceptions", "No risk/failure-mode section was found in the source plan.", "missing_plan_field", {})
    if not plan.get("ethics_safety"):
        add("Add ethics, consent, biosafety and waste-disposal review items.",
            "ethics_safety", "No ethics/safety text was found in the source plan.", "missing_plan_field", {})
    for p in plan.get("parameter_basis", []) or []:
        if p.get("basis_status") != "provided":
            add(f"Confirm parameter basis for {p.get('name')}.",
                "parameter_range", "Organizer domain gives an interval but no documented device/preliminary/literature basis.", "needs_basis_confirmation",
                {"path": p.get("domain_path"), "value_status": p.get("value_status")})
        if p.get("value_status") in ("below_min", "above_max", "outside_allowed_set"):
            add(f"Resolve out-of-range parameter {p.get('name')}={p.get('plan_value')} against [{p.get('min')}, {p.get('max')}] before execution.",
                "parameter_range", "Value is outside the organizer finite domain; stop and revise or obtain a documented domain exception.", "blocking_until_resolved",
                {"path": p.get("plan_value_path") or p.get("domain_path")})
    if candidate:
        for cond in candidate.get("conditions", []) or []:
            add(str(cond), "constraint_condition", "Condition recorded by the feasibility audit for this candidate.", "condition", {})
        for f in candidate.get("findings", []) or []:
            msg = f.get("recommendation") or f.get("message") or f.get("title")
            if msg:
                add(str(msg), f.get("category", "general"), "Finding from the constraint/evidence audit.", "finding_action",
                    f.get("location") or {})
    for p in pending or []:
        reason = p.get("reason") if isinstance(p, dict) else str(p)
        cat = p.get("category", "general") if isinstance(p, dict) else "general"
        if reason and "output_contract field" not in reason:
            add(str(reason), cat, "Pending item carried from source/contract audit.", "pending_review", p.get("location") if isinstance(p, dict) else {})
    return items


def _plan_refinement_actions(plan: dict[str, Any], candidate: dict[str, Any] | None, confirmation_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    for adj in plan.get("proposed_parameter_adjustments", []) or []:
        actions.append({"action": f"Adjust {adj['parameter']} from {adj['current']} to {adj['proposed']} {adj.get('unit') or ''}".strip(),
                        "type": "parameter_adjustment", "basis": adj.get("basis"), "status": "proposed",
                        "confirmation_required": True})
    if candidate:
        for f in candidate.get("findings", []) or []:
            rec = f.get("recommendation") or f.get("message")
            if rec:
                actions.append({"action": rec, "type": "constraint_or_evidence_revision",
                                "basis": f.get("rule_id") or f.get("title"), "status": "proposed",
                                "severity": f.get("severity"), "finding_id": f.get("id")})
    for item in confirmation_items:
        if item.get("status") in ("missing_plan_field", "blocking_until_resolved", "needs_basis_confirmation"):
            actions.append({"action": f"Resolve confirmation: {item.get('item')}", "type": "confirmation",
                            "basis": item.get("why"), "status": "open", "category": item.get("category")})
    # Dedupe by action text.
    out = []
    seen = set()
    for a in actions:
        k = _norm(a.get("action"))
        if k and k not in seen:
            seen.add(k); out.append(a)
    return out


def _plan_status(plan: dict[str, Any], candidate: dict[str, Any] | None) -> str:
    if candidate and candidate.get("conclusion") in ("feasible", "conditionally_feasible"):
        if not plan.get("unresolved_fields") and not plan.get("proposed_parameter_adjustments"):
            return "ready_with_confirmations"
        return "ready_after_declared_conditions"
    if candidate:
        return "needs_revision"
    return "draft_pending_inputs"





def _constraint_resolution(candidate: dict[str, Any] | None, plan: dict[str, Any], contracts: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """Turn contract conflicts into explicit adjustment options and conclusion-scope impact."""
    if not candidate:
        return [], [], "No candidate plan is available; the conclusion scope is limited to a transparent draft pending inputs."
    calc = candidate.get("calculations", {}) or {}
    cost = calc.get("cost", {}) or {}
    timeline = calc.get("timeline", {}) or {}
    sample = calc.get("sample_size", {}) or {}
    adjustments: list[dict[str, Any]] = []
    rationale: list[dict[str, Any]] = []
    def add(change: str, reason: str, source: Any = None, **extra):
        item = {"change": change, "reason": reason, "source": source, "status": "proposed_revision",
                "confirmation_required": True}
        item.update(extra)
        adjustments.append(item)
        rationale.append({"change": change, "reason": reason, "source": source})
    # Cost.
    total_cost = cost.get("total_cost", cost.get("computed_from_items"))
    budget_limit = cost.get("budget_limit", contracts.get("budget_limit"))
    if isinstance(total_cost, (int, float)) and isinstance(budget_limit, (int, float)) and total_cost > budget_limit:
        gap = round(float(total_cost) - float(budget_limit), 4)
        add(f"Reduce planned cost by at least {gap:g} {contracts.get('currency', '')} or obtain a documented budget increase.",
            f"planned total cost {total_cost:g} exceeds budget cap {budget_limit:g} by {gap:g}",
            cost.get("budget_path") or "$.budget_contract.max_budget", gap=gap, category="time_cost",
            impact_on_conclusion_scope="full-cost design cannot be executed under the current cap; a reduced/revised plan or new budget is required")
    # Timeline.
    total_days = timeline.get("total_days_parallel_leads", timeline.get("total_days_sequential_leads"))
    deadline_obj = timeline.get("deadline", {}) or {}
    deadline = deadline_obj.get("days") if isinstance(deadline_obj, dict) else None
    if not isinstance(deadline, (int, float)):
        d = contracts.get("deadline", {}) or {}
        deadline = d.get("days") if isinstance(d, dict) else None
    if isinstance(total_days, (int, float)) and isinstance(deadline, (int, float)) and total_days > deadline:
        gap = round(float(total_days) - float(deadline), 4)
        add(f"Shorten lead/step dependencies by at least {gap:g} days, parallelize, or obtain a documented deadline extension.",
            f"parallel-lead timeline {total_days:g} days exceeds deadline {deadline:g} days by {gap:g}",
            deadline_obj.get("path") if isinstance(deadline_obj, dict) else "$.deadline", gap_days=gap, category="time_cost",
            impact_on_conclusion_scope="the full schedule is not executable before the deadline; conclusion scope is limited to a shortened/revised design until resolved")
    # Sample.
    planned = sample.get("planned", sample.get("direct", {}).get("value") if isinstance(sample.get("direct"), dict) else None)
    avail = sample.get("available_limit")
    req_min = sample.get("required_min")
    if isinstance(planned, (int, float)) and isinstance(avail, (int, float)) and planned > avail:
        proposed = avail
        add(f"Reduce planned sample size from {planned:g} to at most {avail:g}, or obtain more available samples.",
            f"planned sample {planned:g} exceeds available samples {avail:g}",
            (sample.get("sample_limit") or {}).get("path") if isinstance(sample.get("sample_limit"), dict) else None,
            proposed_sample_size=proposed, category="time_cost",
            impact_on_conclusion_scope="the available sample cannot support the full planned sample; power/precision and generalizability are limited until resolved")
    if isinstance(planned, (int, float)) and isinstance(req_min, (int, float)) and planned < req_min:
        proposed = req_min
        if isinstance(avail, (int, float)) and proposed > avail:
            proposed = None
        add(f"Increase planned sample size to at least {req_min:g}, or revise the minimum sample requirement with justification.",
            f"planned sample {planned:g} is below minimum {req_min:g}",
            (sample.get("sample_min") or {}).get("path") if isinstance(sample.get("sample_min"), dict) else None,
            proposed_sample_size=proposed, category="time_cost",
            impact_on_conclusion_scope="the planned sample is below the stated minimum; the conclusion scope/statistical support is limited until resolved")
    # Unavailable resources.
    for r in plan.get("resources", []) or []:
        if r.get("status") == "unavailable":
            add(f"Replace or omit unavailable resource {r.get('name')} after confirming an equivalent alternative; otherwise revise the design.",
                f"organizer resource contract marks {r.get('name')} as unavailable",
                r.get("contract_path"), category="equipment_materials",
                impact_on_conclusion_scope=f"without {r.get('name')}, the planned measurement/workflow cannot be claimed as executable")
    # Scope impact summary.
    blocking = [f.get("title") or f.get("category") for f in (candidate.get("findings", []) or []) if f.get("blocking")]
    if blocking or candidate.get("conclusion") not in ("feasible", "conditionally_feasible"):
        scope = ("Blocking constraints limit the executable scope: " + "; ".join(str(x) for x in blocking[:6]) +
                 ". Do not claim the full prespecified aim until these are resolved; record rationale and scope impact in any revised plan.")
    else:
        scope = "No blocking constraint reduces the planned scope; confirmation gates and conditions still apply before execution."
    return adjustments, rationale, scope


def _build_plan_bundle(case_data: Any, result: dict[str, Any]) -> dict[str, Any]:
    """Rebuild plan content from raw candidates and return generation bundle."""
    raw_candidates = extract_candidates(case_data) if isinstance(case_data, dict) else []
    raw_by_path = {x["path"]: x for x in raw_candidates}
    paths = [x["path"] for x in raw_candidates]
    contracts = extract_contracts(case_data, paths) if isinstance(case_data, dict) else {}
    candidates = result.get("candidate_assessments", []) or []
    selected_version = result.get("selected_version")
    selected_c = None
    for c in candidates:
        if selected_version is not None and c.get("version") == selected_version:
            selected_c = c; break
    if selected_c is None and result.get("selected_candidate"):
        sv = (result.get("selected_candidate") or {}).get("version")
        for c in candidates:
            if c.get("version") == sv:
                selected_c = c; break
    # Best-effort candidate if none selected.
    best_effort_c = None
    if selected_c is None and candidates:
        best_effort_c = sorted(candidates, key=lambda c: (
            -int(c.get("selection_score", {}).get("conclusion_rank", -1)),
            int(c.get("selection_score", {}).get("blocking_count", 99)),
            int(c.get("selection_score", {}).get("issue_count", 99)),
            -float(c.get("selection_score", {}).get("margin_score", 0.0) or 0.0),
            float(c.get("selection_score", {}).get("total_cost") or 0.0),
        ))[0]
    active_c = selected_c or best_effort_c
    generated = None
    if active_c:
        raw_item = raw_by_path.get(active_c.get("path"))
        if raw_item and isinstance(raw_item.get("data"), dict):
            generated = _plan_content(raw_item["data"], active_c, contracts, case_data, result.get("sources", []) or [])
            generated["status"] = _plan_status(generated, active_c)
            generated["selected"] = bool(selected_c)
            generated["selection_status"] = "selected" if selected_c else "best_effort_with_blocking_issues"
            generated["candidate_conclusion"] = active_c.get("conclusion")
            generated["candidate_conditions"] = active_c.get("conditions", [])
            generated["candidate_findings_count"] = len(active_c.get("findings", []) or [])
    # Fallback: no candidate plan found. Build a transparent draft from the objective/contracts only.
    if generated is None:
        objective = None
        if isinstance(case_data, dict):
            for k, v in case_data.items():
                if any(t in _norm(k) for t in ("objective", "researchgoal", "goal", "aim", "question", "研究目标", "目标")) and isinstance(v, (str, int, float)) and str(v).strip():
                    objective = str(v).strip(); break
        fallback_params, _adj = _parameter_table({}, {"calculations": {"parameters": {"plan_values": []}}}, contracts)
        generated = {
            "version": "generated-from-inputs", "base_candidate_version": None,
            "objective": objective, "hypothesis": None,
            "variables": None, "variable_items": [], "controls": None, "control_groups": [],
            "control_exclusion_notes": [], "control_design_status": "missing",
            "steps": [], "resources": [], "resource_basis": [], "parameters": None,
            "parameter_basis": fallback_params, "proposed_parameter_adjustments": [],
            "sample": {"direct": None, "groups": [], "group_sum": None},
            "schedule": {}, "budget": {}, "readouts": None, "risks": [],
            "ethics_safety": None, "assumptions": [], "source_map": {},
            "basis": [{"type": "parameter_domain", "name": d.get("name"), "source": "case.json", "location": d.get("path")} for d in contracts.get("domains", []) or []],
            "unresolved_fields": ["hypothesis", "variables", "controls", "steps", "resources", "readouts", "risks", "ethics_safety"] + ([] if objective else ["objective"]),
            "confirmation_items": [], "status": "draft_pending_inputs", "selected": False,
            "selection_status": "no_candidate_plan_found", "candidate_conclusion": None,
        }
    # Attach confirmation/refinement.
    confirmation = _plan_confirmation_items(generated, result.get("pending_review", []) or [], active_c)
    generated["confirmation_items"] = confirmation
    generated["refinement_actions"] = _plan_refinement_actions(generated, active_c, confirmation)
    constraint_adjustments, adjustment_rationale, scope_impact = _constraint_resolution(active_c, generated, contracts)
    generated["constraint_adjustments"] = constraint_adjustments
    generated["adjustment_rationale"] = adjustment_rationale
    generated["conclusion_scope_impact"] = scope_impact
    generated["ready_for_execution"] = bool(generated.get("status") == "ready_with_confirmations" and not generated.get("unresolved_fields"))
    # Optimized plan: same grounded values, plus proposed changes; never silently mutates source values.
    optimized = {k: v for k, v in generated.items() if k not in ("confirmation_items", "refinement_actions")}
    optimized.update({
        "base_version": generated.get("version"),
        "proposed_changes": generated.get("proposed_parameter_adjustments", []) + generated.get("constraint_adjustments", []),
        "constraint_adjustments": generated.get("constraint_adjustments", []),
        "adjustment_rationale": generated.get("adjustment_rationale", []),
        "conclusion_scope_impact": generated.get("conclusion_scope_impact"),
        "refinement_actions": generated.get("refinement_actions", []),
        "confirmation_items": generated.get("confirmation_items", []),
        "status": "proposed_revision" if generated.get("proposed_parameter_adjustments") or generated.get("constraint_adjustments") or not generated.get("selected") else "selected_with_confirmations",
        "note": "Values are inherited from the selected grounded candidate; proposed parameter changes are explicit and require confirmation, not silently applied.",
    })
    # Version comparison table enriched.
    comparison = []
    for c in candidates:
        sc = c.get("selection_score", {}) or {}
        row = {
            "version": c.get("version"), "conclusion": c.get("conclusion"),
            "conclusion_label": c.get("conclusion_label"),
            "blocking_count": sc.get("blocking_count"), "issue_count": sc.get("issue_count"),
            "insufficient_count": sc.get("insufficient_count"),
            "total_cost": sc.get("total_cost"), "total_days": sc.get("total_days"),
            "selected": bool(selected_c and c.get("version") == selected_c.get("version")),
            "best_effort": bool(best_effort_c and c.get("version") == best_effort_c.get("version")),
            "conditions": c.get("conditions", []),
            "findings_count": len(c.get("findings", []) or []),
            "selection_score": sc,
        }
        # Why not selected / main differentiator.
        if selected_c and c.get("version") != selected_c.get("version"):
            reasons = []
            if c.get("conclusion") != selected_c.get("conclusion"):
                reasons.append(f"conclusion={c.get('conclusion')} vs selected={selected_c.get('conclusion')}")
            if sc.get("blocking_count", 0) > (selected_c.get("selection_score", {}) or {}).get("blocking_count", 0):
                reasons.append("more blocking checks")
            if sc.get("issue_count", 0) > (selected_c.get("selection_score", {}) or {}).get("issue_count", 0):
                reasons.append("more issue checks")
            if not reasons:
                reasons.append("tie-break by margin/cost/order")
            row["why_not_selected"] = reasons
        else:
            row["why_not_selected"] = []
        comparison.append(row)
    # Rank by the same rule as the base audit.
    def _rank(c: dict[str, Any]):
        sc = c.get("selection_score", {}) or {}
        cost = sc.get("total_cost")
        return (-int(sc.get("conclusion_rank", -1)), int(sc.get("blocking_count", 99)),
                int(sc.get("issue_count", 99)), int(sc.get("insufficient_count", 99)),
                -float(sc.get("margin_score", 0.0) or 0.0), -float(cost) if isinstance(cost, (int, float)) else 0.0)
    order = sorted(candidates, key=_rank)
    rank_map = {c.get("version"): i + 1 for i, c in enumerate(order)}
    for row in comparison:
        row["rank"] = rank_map.get(row.get("version"))
    # Selection summary.
    if selected_c:
        selection_reasons = [
            f"Selected {selected_c.get('version')} (conclusion={selected_c.get('conclusion')}) under the stated selection rule.",
            f"Blocking checks={len(selected_c.get('blocking_checks', []) or [])}; issue checks={len(selected_c.get('issue_checks', []) or [])}; insufficient checks={len(selected_c.get('insufficient_checks', []) or [])}.",
            f"Estimated total cost={selected_c.get('calculations', {}).get('cost', {}).get('total_cost')}; timeline={selected_c.get('calculations', {}).get('timeline', {}).get('total_days_parallel_leads')} days (parallel lead-time estimate).",
        ]
        if selected_c.get("conditions"):
            selection_reasons.append("Conditions: " + "; ".join(str(x) for x in selected_c.get("conditions", [])[:8]))
    elif active_c:
        selection_reasons = [
            f"No candidate is executable without revision; best-effort draft is {active_c.get('version')} (conclusion={active_c.get('conclusion')}).",
            "Blocking issues are retained in the plan bundle and must be resolved before execution.",
        ]
    else:
        selection_reasons = ["No candidate plan was found; a transparent draft was generated from the research objective and contracts only."]
    selection = {
        "selected_version": selected_c.get("version") if selected_c else None,
        "best_effort_version": best_effort_c.get("version") if best_effort_c else None,
        "active_version": active_c.get("version") if active_c else None,
        "selection_status": "selected" if selected_c else ("best_effort_with_blocking_issues" if active_c else "no_candidate"),
        "reasons": selection_reasons,
        "rule": "Prefer feasible over conditionally feasible over infeasible; then fewer blocking checks, fewer issues, fewer insufficient checks, better budget/time margin, lower cost and original order.",
    }
    return {
        "raw_candidates": raw_candidates, "contracts": contracts, "candidates": candidates,
        "selected_candidate": selected_c, "best_effort_candidate": best_effort_c,
        "active_candidate": active_c, "generated_plan": generated, "optimized_plan": optimized,
        "version_comparison": comparison, "selection": selection,
        "confirmation_items": confirmation,
        "basis": generated.get("basis", []),
        "risks": generated.get("risks", []),
        "assumptions": generated.get("assumptions", []),
        "constraint_adjustments": generated.get("constraint_adjustments", []),
        "adjustment_rationale": generated.get("adjustment_rationale", []),
        "conclusion_scope_impact": generated.get("conclusion_scope_impact"),
    }


def _plan_resolve_contract_value(field: str, ctx: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    key = _norm(field)
    explicit = {
        "generatedplan": ctx["generated_plan"],
        "experimentalplan": ctx["generated_plan"],
        "plan": ctx["generated_plan"],
        "recommendedplan": ctx["generated_plan"],
        "selectedplan": ctx["generated_plan"],
        "finalplan": ctx["generated_plan"],
        "planbundle": ctx["generated_plan"],
        "optimizedplan": ctx["optimized_plan"],
        "refinedplan": ctx["optimized_plan"],
        "revisedplan": ctx["optimized_plan"],
        "planversion": ctx["generated_plan"].get("version"),
        "selectedversion": ctx["selection"].get("selected_version"),
        "bestversion": ctx["selection"].get("selected_version") or ctx["selection"].get("best_effort_version"),
        "versioncomparison": ctx["version_comparison"],
        "plancomparison": ctx["version_comparison"],
        "candidatecomparison": ctx["version_comparison"],
        "multiversioncomparison": ctx["version_comparison"],
        "comparison": ctx["version_comparison"],
        "versionranking": sorted(ctx["version_comparison"], key=lambda x: (x.get("rank") or 99)),
        "ranking": sorted(ctx["version_comparison"], key=lambda x: (x.get("rank") or 99)),
        "selection": ctx["selection"],
        "selectionrationale": ctx["selection"],
        "selectionreason": ctx["selection"].get("reasons", []),
        "selectionreasons": ctx["selection"].get("reasons", []),
        "whyselected": ctx["selection"].get("reasons", []),
        "rationale": ctx["selection"].get("reasons", []),
        "basis": ctx["basis"],
        "evidence": ctx["basis"],
        "evidencebasis": ctx["basis"],
        "sourcesbasis": ctx["basis"],
        "planbasis": ctx["basis"],
        "risks": ctx["risks"],
        "riskplan": ctx["risks"],
        "failuremodes": ctx["risks"],
        "risksandexceptions": ctx["risks"],
        "confirmationitems": ctx["confirmation_items"],
        "pendingconfirmation": ctx["confirmation_items"],
        "confirmations": ctx["confirmation_items"],
        "needsconfirmation": ctx["confirmation_items"],
        "confirmation": ctx["confirmation_items"],
        "assumptions": ctx["assumptions"],
        "scopeandassumptions": ctx["assumptions"],
        "parameterranges": ctx["generated_plan"].get("parameter_basis", []),
        "parameterbasis": ctx["generated_plan"].get("parameter_basis", []),
        "planparameters": ctx["generated_plan"].get("parameter_basis", []),
        "parameters": ctx["generated_plan"].get("parameter_basis", []),
        "planstatus": ctx["generated_plan"].get("status"),
        "generationstatus": ctx["generated_plan"].get("status"),
        "readiness": ctx["generated_plan"].get("status"),
        "readyforexecution": ctx["generated_plan"].get("ready_for_execution"),
        "objective": ctx["generated_plan"].get("objective"),
        "researchobjective": ctx["generated_plan"].get("objective"),
        "goal": ctx["generated_plan"].get("objective"),
        "hypothesis": ctx["generated_plan"].get("hypothesis"),
        "variables": ctx["generated_plan"].get("variable_items", ctx["generated_plan"].get("variables")),
        "controls": ctx["generated_plan"].get("control_groups", ctx["generated_plan"].get("controls")),
        "controlgroups": ctx["generated_plan"].get("control_groups", []),
        "controlsexclusions": ctx["generated_plan"].get("control_exclusion_notes", []),
        "steps": ctx["generated_plan"].get("steps", []),
        "resources": ctx["generated_plan"].get("resources", []),
        "resourcebasis": ctx["generated_plan"].get("resource_basis", []),
        "sample": ctx["generated_plan"].get("sample", {}),
        "samplesize": (ctx["generated_plan"].get("sample", {}) or {}).get("direct"),
        "schedule": ctx["generated_plan"].get("schedule", {}),
        "timeline": ctx["generated_plan"].get("schedule", {}),
        "budget": ctx["generated_plan"].get("budget", {}),
        "readouts": ctx["generated_plan"].get("readouts"),
        "decisioncriteria": ctx["generated_plan"].get("readouts"),
        "ethics": ctx["generated_plan"].get("ethics_safety"),
        "safety": ctx["generated_plan"].get("ethics_safety"),
        "refinementactions": ctx["generated_plan"].get("refinement_actions", []),
        "revisionactions": ctx["generated_plan"].get("refinement_actions", []),
        "proposedchanges": ctx["generated_plan"].get("proposed_parameter_adjustments", []),
        "parameteradjustments": ctx["generated_plan"].get("proposed_parameter_adjustments", []),
        "unresolvedfields": ctx["generated_plan"].get("unresolved_fields", []),
        "scopenote": ctx["generated_plan"].get("scope_note"),
        "evidenceandrisks": ctx["evidence_and_risks"],
        "basisandrisks": ctx["evidence_and_risks"],
        "riskassessment": ctx["risk_assessment"],
        "risksandmitigations": ctx["risks"],
        "comparisonsummary": ctx["comparison_summary"],
        "versionselection": ctx["selection"],
        "selectedplanversion": ctx["selection"].get("selected_version"),
        "bestplanversion": ctx["selection"].get("selected_version") or ctx["selection"].get("best_effort_version"),
        "activeversion": ctx["selection"].get("active_version"),
        "constraintadjustments": ctx["generated_plan"].get("constraint_adjustments", []),
        "adjustmentrationale": ctx["generated_plan"].get("adjustment_rationale", []),
        "conclusionscopeimpact": ctx["generated_plan"].get("conclusion_scope_impact"),
        "scopeimpact": ctx["generated_plan"].get("conclusion_scope_impact"),
        "recommendations": ctx["generated_plan"].get("refinement_actions", []),
        "revisionsuggestions": ctx["generated_plan"].get("refinement_actions", []),
        "revisionplan": ctx["generated_plan"].get("refinement_actions", []),
        "optimizationsuggestions": ctx["generated_plan"].get("refinement_actions", []),
        "proposedrevisions": ctx["generated_plan"].get("refinement_actions", []),
        "revisionnotes": ctx["generated_plan"].get("refinement_actions", []),
        "planversions": ctx["version_comparison"],
        "plancandidates": ctx["version_comparison"],
        "candidateplans": ctx["version_comparison"],
        "versionrecommendation": ctx["selection"],
        "planselection": ctx["selection"],
        "selectiondecision": ctx["selection"],
        "bestplan": ctx["generated_plan"],
        "experimentaldesign": ctx["generated_plan"],
        "design": ctx["generated_plan"],
        "risk": ctx["risks"],
        "confirmationslist": ctx["confirmation_items"],
    }
    if key in explicit:
        return True, explicit[key]
    return False, None


def _plan_known_contract_field(field: str) -> bool:
    key = _norm(field)
    names = {
        "generatedplan", "experimentalplan", "plan", "recommendedplan", "selectedplan", "finalplan",
        "planbundle", "optimizedplan", "refinedplan", "revisedplan", "planversion", "selectedversion",
        "bestversion", "versioncomparison", "plancomparison", "candidatecomparison", "multiversioncomparison",
        "comparison", "versionranking", "ranking", "selection", "selectionrationale", "selectionreason",
        "selectionreasons", "whyselected", "rationale", "basis", "evidence", "evidencebasis", "sourcesbasis",
        "planbasis", "risks", "riskplan", "failuremodes", "risksandexceptions", "confirmationitems",
        "pendingconfirmation", "confirmations", "needsconfirmation", "confirmation", "assumptions",
        "scopeandassumptions", "parameterranges", "parameterbasis", "planparameters", "parameters",
        "planstatus", "generationstatus", "readiness", "readyforexecution", "objective", "researchobjective",
        "goal", "hypothesis", "variables", "controls", "controlgroups", "controlsexclusions", "steps",
        "resources", "resourcebasis", "sample", "samplesize", "schedule", "timeline", "budget", "readouts",
        "decisioncriteria", "ethics", "safety", "refinementactions", "revisionactions", "proposedchanges",
        "parameteradjustments", "unresolvedfields", "scopenote", "evidenceandrisks", "basisandrisks",
        "riskassessment", "risksandmitigations", "comparisonsummary", "versionselection",
        "selectedplanversion", "bestplanversion", "activeversion", "constraintadjustments",
        "adjustmentrationale", "conclusionscopeimpact", "scopeimpact", "recommendations",
        "revisionsuggestions", "revisionplan", "optimizationsuggestions", "proposedrevisions",
        "revisionnotes", "planversions", "plancandidates", "candidateplans", "versionrecommendation",
        "planselection", "selectiondecision", "bestplan", "experimentaldesign", "design", "risk",
        "confirmationslist",
    }
    if key in names:
        return True
    if any(k in key or key in k for k in ("generatedplan", "optimizedplan", "refinedplan", "versioncomparison",
                                          "confirmationitems", "selectionrationale", "parameterbasis", "refinementactions")):
        return True
    return False


def run_audit(case_path: Path, task_path: Path, out_dir: Path) -> int:
    """Run base feasibility audit, then generate/refine/compare plan bundle."""
    rc = _run_audit_base(case_path, task_path, out_dir)
    result_path = out_dir / "result.json"
    if not result_path.exists():
        return rc
    try:
        result = _read_json(result_path)
    except Exception:
        return rc
    if not isinstance(result, dict):
        return rc
    base_status = result.get("status")
    base_unresolved_fields = list(result.get("checks", {}).get("contract_fields_unresolved", []) or [])
    try:
        case_data = _read_json(case_path)
    except Exception:
        case_data = {}
    try:
        bundle = _build_plan_bundle(case_data, result)
    except Exception as exc:
        # Never fabricate a bundle; keep base result and mark the generation layer unavailable.
        result.setdefault("pending_review", []).append({
            "candidate_version": None, "category": "general",
            "reason": f"plan generation layer error: {exc}", "detail": "base audit result preserved",
            "type": "generation_layer_error", "location": {}})
        result.setdefault("uncertainty", []).append(f"plan generation layer error: {exc}")
        if result.get("status") == "completed":
            result["status"] = "partial"
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return 0 if result.get("status") in ("completed", "partial") else 1
    generated = bundle["generated_plan"]
    optimized = bundle["optimized_plan"]
    comparison = bundle["version_comparison"]
    selection = bundle["selection"]
    confirmation = bundle["confirmation_items"]
    # Attach plan detail to each candidate assessment (grounded, no raw backrefs).
    for c in result.get("candidate_assessments", []) or []:
        rcand = next((x for x in bundle["raw_candidates"] if x.get("path") == c.get("path")), None)
        if rcand and isinstance(rcand.get("data"), dict):
            try:
                content = _plan_content(rcand["data"], c, bundle["contracts"], case_data, result.get("sources", []) or [])
                content["confirmation_items"] = _plan_confirmation_items(content, result.get("pending_review", []) or [], c)
                content["refinement_actions"] = _plan_refinement_actions(content, c, content["confirmation_items"])
                content["status"] = _plan_status(content, c)
                c["plan_content"] = content
                if comparison:
                    row = next((r for r in comparison if r.get("version") == c.get("version")), None)
                    if row:
                        row["plan_status"] = content.get("status")
            except Exception:
                pass
    # Top-level enriched fields.
    result["generated_plan"] = generated
    result["recommended_plan"] = generated
    result["selected_plan"] = generated
    result["experimental_plan"] = generated
    result["optimized_plan"] = optimized
    result["refined_plan"] = optimized
    result["revised_plan"] = optimized
    result["version_comparison"] = comparison
    result["multi_version_comparison"] = comparison
    result["selection"] = selection
    result["selection_rationale"] = selection
    result["selection_reason"] = selection.get("reasons", [])
    result["basis"] = bundle["basis"]
    result["evidence_basis"] = bundle["basis"]
    result["risks"] = bundle["risks"]
    result["risk_plan"] = bundle["risks"]
    result["failure_modes"] = bundle["risks"]
    result["confirmation_items"] = confirmation
    result["pending_confirmation"] = confirmation
    result["assumptions"] = bundle["assumptions"]
    result["scope_note"] = generated.get("scope_note")
    result["evidence_and_risks"] = {"basis": bundle["basis"], "risks": bundle["risks"],
                                    "confirmation_items": confirmation,
                                    "scope_note": generated.get("scope_note")}
    result["basis_and_risks"] = result["evidence_and_risks"]
    result["risk_assessment"] = {"risks": bundle["risks"],
                                 "failure_modes": [r.get("risk") for r in bundle["risks"]],
                                 "stop_points": [r.get("trigger") for r in bundle["risks"] if r.get("trigger")],
                                 "fallback_paths": [r.get("fallback") for r in bundle["risks"] if r.get("fallback")],
                                 "status": "provided" if bundle["risks"] else "pending_confirmation"}
    result["risks_and_mitigations"] = bundle["risks"]
    result["comparison_summary"] = {"versions": len(comparison), "selected_version": selection.get("selected_version"),
                                    "selection_status": selection.get("selection_status"),
                                    "ranking": [{"version": r.get("version"), "rank": r.get("rank"), "selected": r.get("selected")} for r in sorted(comparison, key=lambda x: (x.get("rank") or 99))]}
    result["parameter_basis"] = generated.get("parameter_basis", [])
    result["parameter_ranges"] = generated.get("parameter_basis", [])
    result["plan_status"] = generated.get("status")
    result["objective"] = generated.get("objective")
    result["hypothesis"] = generated.get("hypothesis")
    result["variables"] = generated.get("variable_items", generated.get("variables"))
    result["controls"] = generated.get("control_groups", generated.get("controls"))
    result["control_design"] = generated.get("control_exclusion_notes", [])
    result["steps"] = generated.get("steps", [])
    result["resources"] = generated.get("resources", [])
    result["sample"] = generated.get("sample", {})
    result["schedule"] = generated.get("schedule", {})
    result["budget"] = generated.get("budget", {})
    result["readouts"] = generated.get("readouts")
    result["ethics_safety"] = generated.get("ethics_safety")
    result["refinement_actions"] = generated.get("refinement_actions", [])
    result["proposed_changes"] = generated.get("proposed_parameter_adjustments", []) + generated.get("constraint_adjustments", [])
    result["constraint_adjustments"] = generated.get("constraint_adjustments", [])
    result["adjustment_rationale"] = generated.get("adjustment_rationale", [])
    result["conclusion_scope_impact"] = generated.get("conclusion_scope_impact")
    result["unresolved_fields"] = generated.get("unresolved_fields", [])
    # Summary extension.
    lang = result.get("language", "zh")
    if lang == "zh":
        ext = (f" 已生成并优化实验方案：以 {generated.get('version')} 为基底（status={generated.get('status')}），"
               f"比较 {len(comparison)} 个版本，推荐 {selection.get('selected_version') or '无（全部需修订）'}；"
               f"确认项 {len(confirmation)} 条，参数调整建议 {len(generated.get('proposed_parameter_adjustments', []))} 条。")
    else:
        ext = (f" Generated and refined a plan grounded in version {generated.get('version')} (status={generated.get('status')}); "
               f"compared {len(comparison)} version(s), selected {selection.get('selected_version') or 'none (all need revision)'}; "
               f"{len(confirmation)} confirmation item(s), {len(generated.get('proposed_parameter_adjustments', []))} proposed parameter adjustment(s).")
    result["review_summary"] = str(result.get("review_summary") or "") + ext
    result["summary"] = result["review_summary"]
    # Report enrichment.
    rr = result.setdefault("review_report", {})
    if isinstance(rr, dict):
        rr["summary"] = result["review_summary"]
        rr["generated_plan"] = generated
        rr["optimized_plan"] = optimized
        rr["version_comparison"] = comparison
        rr["selection"] = selection
        rr["basis"] = bundle["basis"]
        rr["confirmation_items"] = confirmation
        rr["risks"] = bundle["risks"]
    # Counts and checks.
    counts = result.setdefault("counts", {})
    counts.update({
        "versions": len(result.get("candidate_assessments", []) or []),
        "confirmation_items": len(confirmation),
        "basis_items": len(bundle["basis"]),
        "risks": len(bundle["risks"]),
        "parameter_rows": len(generated.get("parameter_basis", [])),
        "proposed_changes": len(generated.get("proposed_parameter_adjustments", [])),
        "plan_fields": len([k for k in ("hypothesis", "variables", "controls", "steps", "resources", "parameters", "risks", "ethics_safety", "readouts") if generated.get(k)]),
    })
    checks = result.setdefault("checks", {})
    checks.update({
        "plan_generated": bool(generated),
        "plan_status": generated.get("status"),
        "plan_ready_for_execution": bool(generated.get("ready_for_execution")),
        "version_comparison_present": bool(comparison),
        "selection_present": bool(selection.get("reasons")),
        "confirmation_items_present": bool(confirmation),
        "basis_present": bool(bundle["basis"]),
        "arithmetic_trace_present": bool(any(c.get("calculations") for c in result.get("candidate_assessments", []) or [])),
        "source_locations_present": all(bool(f.get("location")) for f in result.get("findings", []) or []),
        "output_contract_fields": result.get("contract_fields_applied", []),
    })
    # Change records.
    cr = result.setdefault("change_records", [])
    for step, desc in [
        ("generate_plan", "Built a structured plan from the selected/best grounded candidate (hypothesis, variables, controls, steps, resources, parameters, sample, schedule, budget, readouts, risks, ethics)."),
        ("compare_versions", "Ranked versions using feasibility conclusion, blocking/issue/insufficient counts, budget/time margin and cost; recorded why not selected."),
        ("refine_plan", "Added confirmation gates, parameter-basis checks, out-of-range parameter proposals and finding-based refinement actions without silently mutating source values."),
        ("finalize_result", "Mirrored all output_contract fields and wrote result.json."),
    ]:
        if not any(x.get("step") == step for x in cr if isinstance(x, dict)):
            cr.append({"step": step, "description": desc})
    # Contract mirroring with new aliases.
    contract = result.get("output_contract", {}) or {}
    fields = result.get("contract_fields_applied", []) or []
    unresolved = []
    ctx = {"generated_plan": generated, "optimized_plan": optimized, "version_comparison": comparison,
           "selection": selection, "confirmation_items": confirmation, "basis": bundle["basis"],
           "risks": bundle["risks"], "assumptions": bundle["assumptions"],
           "evidence_and_risks": result["evidence_and_risks"], "risk_assessment": result["risk_assessment"],
           "comparison_summary": result["comparison_summary"]}
    for field in fields:
        spec = contract_spec_for(contract, field) if contract else {}
        known, val = _plan_resolve_contract_value(field, ctx, spec)
        if known:
            result[field] = val
        # Re-evaluate nulls written by the base adapter.
        if field not in ("case_id", "status") and result.get(field) is None:
            if known:
                result[field] = val
            elif not is_known_contract_field(field) and not _plan_known_contract_field(field):
                unresolved.append(field)
    # Remove stale unresolved contract pending entries that now resolved.
    pending = result.setdefault("pending_review", [])
    stale = []
    for p in list(pending):
        if isinstance(p, dict) and p.get("type") == "contract_field_unresolved":
            fld = None
            m = re.search(r"output_contract field ['\"]([^'\"]+)", str(p.get("reason", "")))
            if m:
                fld = m.group(1)
            if fld and result.get(fld) is not None:
                stale.append(p)
    for p in stale:
        try:
            pending.remove(p)
        except ValueError:
            pass
    # Remove stale uncertainty strings for fields that now have a concrete value.
    resolved_stale = set()
    for fld in base_unresolved_fields:
        if result.get(fld) is not None:
            resolved_stale.add(fld)
    if resolved_stale:
        result["uncertainty"] = [u for u in result.get("uncertainty", []) or []
                                 if not any(f"output_contract field '{fld}'" in str(u) for fld in resolved_stale)]
    # Add plan confirmation summary items to pending_review? Keep full list as confirmation_items; add unresolved only.
    for fld in unresolved:
        if not any(isinstance(p, dict) and p.get("type") == "contract_field_unresolved" and fld in str(p.get("reason", "")) for p in pending):
            pending.append({"candidate_version": None, "category": "general",
                            "reason": f"output_contract field {fld!r} unresolved", "detail": "neutral/null value",
                            "type": "contract_field_unresolved", "location": {}})
            result.setdefault("uncertainty", []).append(f"output_contract field {fld!r} could not be mapped to a concrete plan value")
    result["checks"]["contract_fields_present"] = all(f in result for f in fields)
    result["checks"]["contract_fields_missing"] = [f for f in fields if f not in result]
    result["checks"]["contract_fields_unresolved"] = unresolved
    # Status: preserve base failure/partial; mark partial when plan cannot be executed and no candidate, or unresolved fields.
    if not result.get("candidate_assessments"):
        if result.get("status") == "completed":
            result["status"] = "partial"
    if unresolved and result.get("status") == "completed":
        result["status"] = "partial"
    if result.get("status") == "completed" and generated.get("status") == "draft_pending_inputs":
        result["status"] = "partial"
    # If the base audit was partial solely because new plan-contract fields were temporarily unresolved,
    # and every one now resolves without other pending items, restore completed.
    if (result.get("status") == "partial" and base_status == "partial" and base_unresolved_fields
            and all(result.get(f) is not None for f in base_unresolved_fields)
            and not pending and not unresolved
            and result.get("contract_fields_applied")
            and result.get("candidate_assessments")
            and generated.get("status") != "draft_pending_inputs"
            and not any(s.get("status") == "unreadable" for s in result.get("sources", []) or [])):
        result["status"] = "completed"
    # Update summary status mention only if changed; no fabricated score.
    result["review_report"]["summary"] = result["review_summary"]
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if result.get("status") in ("completed", "partial") else 1

if __name__ == "__main__":
    raise SystemExit(main())
