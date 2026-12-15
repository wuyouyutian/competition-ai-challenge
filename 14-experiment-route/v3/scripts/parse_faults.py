#!/usr/bin/env python3
"""Source-bound fault diagnosis layer.

Parses structured case fields (`faults`, `symptoms`, `causes`, `checks`,
`actions`) or a text/Markdown diagnosis section.  Every record carries a
source_span (line + full quote), explicit/inferred mode, uncertainty, and a
target entity/port whenever the source or an explicit context supports one.
"""
from __future__ import annotations

import re
from typing import Any

from source_contract import attach_source_hash, sha256_text

CATEGORY_PATTERNS = (
    ("fault", re.compile(
        r"^\s*(?:故障模式|故障名称|故障点|故障单元|故障|fault(?:\s+mode)?)\s*(?:\d+)?\s*[:：]\s*(.*)$",
        re.IGNORECASE)),
    ("symptom", re.compile(
        r"^\s*(?:故障现象|异常现象|症状|表现|symptoms?)\s*[:：]\s*(.*)$",
        re.IGNORECASE)),
    ("cause", re.compile(
        r"^\s*(?:可能原因|故障原因|原因|根因|causes?|root\s*cause)\s*[:：]\s*(.*)$",
        re.IGNORECASE)),
    ("check", re.compile(
        r"^\s*(?:检查方法|检查|排查|检测|验证|判据|checks?|inspection|test)\s*[:：]\s*(.*)$",
        re.IGNORECASE)),
    ("action", re.compile(
        r"^\s*(?:处理措施|处置措施|处理|处置|修复|维护|对策|actions?|remedy|mitigation)\s*[:：]\s*(.*)$",
        re.IGNORECASE)),
)
SECTION_ONLY = re.compile(
    r"^\s*(?:故障诊断|故障分析|诊断|fault\s+diagnosis)\s*[:：]?\s*$", re.IGNORECASE)
BULLET = re.compile(r"^\s*(?:[-*•]|\(?\d+[.)、]|[①-⑳])\s*(.+)$")
META_ENTITY = re.compile(
    r"(?:实体|部件|组件|设备|Entity|entity|component)\s*[:：]\s*([^；;，,（）()]+)")
META_PORT = re.compile(
    r"(?:端口|接口|Port|port)\s*[:：]\s*([^；;，,（）()]+)")
TARGET_META = re.compile(
    r"[（(]\s*(?:实体|部件|组件|设备|Entity|entity|component|端口|接口|Port|port)[^）)]*[）)]")
PREFIX = {"fault": "F", "symptom": "S", "cause": "C", "check": "K", "action": "A",
          "faults": "F", "symptoms": "S", "causes": "C", "checks": "K", "actions": "A"}


def _clean(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip(" \t;；。")


def _entity_map(entities: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for e in entities or []:
        if isinstance(e, dict) and e.get("id"):
            out[str(e["id"])] = e
    return out


def _find_entity(value: str, entities: list[dict]) -> dict | None:
    value = _clean(value)
    if not value:
        return None
    for e in entities or []:
        if value == _clean(e.get("id")) or value == _clean(e.get("label")):
            return e
    # longest label/id contained in the explicit value or vice versa
    hits = []
    for e in entities or []:
        for v in (_clean(e.get("id")), _clean(e.get("label"))):
            if v and (v in value or value in v):
                hits.append((len(v), e))
    return max(hits, key=lambda x: x[0])[1] if hits else None


def _port_match(text: str, ports: list[str]) -> str:
    text = _clean(text).lower()
    if not text:
        return ""
    for p in ports:
        if text == str(p).lower() or str(p).lower() in text:
            return str(p)
    mapping = {
        "出口": "out", "出口端": "out", "outlet": "out", "out": "out",
        "进口": "in", "入口": "in", "入口端": "in", "inlet": "in", "in": "in",
        "回流": "return", "return": "return", "顶部": "top", "底部": "bottom",
    }
    for key, val in mapping.items():
        if key in text:
            if val in ports:
                return val
            if key in ("出口", "outlet") and "out" in ports:
                return "out"
            if key in ("进口", "入口", "inlet") and "in" in ports:
                return "in"
    return ""


def _target(raw: dict, line_text: str, label: str, entities: list[dict],
            fallback_entity: str = "", fallback_port: str = "") -> tuple[str, str, str, bool]:
    """Return (entity_id, entity_label, port, target_inferred)."""
    emap = {str(e.get("id")): e for e in entities}
    explicit_entity = _clean(raw.get("entity") or raw.get("entity_id") or raw.get("component") or "")
    explicit_port = _clean(raw.get("port") or raw.get("port_id") or raw.get("interface") or "")
    if not explicit_entity:
        m = META_ENTITY.search(line_text or "")
        if m:
            explicit_entity = _clean(m.group(1))
    if not explicit_port:
        m = META_PORT.search(line_text or "")
        if m:
            explicit_port = _clean(m.group(1))
    # "entity:port" shorthand in target field
    if explicit_entity and ":" in explicit_entity and not explicit_port:
        a, b = explicit_entity.split(":", 1)
        if _find_entity(a, entities) or a in emap:
            explicit_entity, explicit_port = _clean(a), _clean(b)
    ent = None
    if explicit_entity:
        ent = emap.get(explicit_entity) or _find_entity(explicit_entity, entities)
    inferred = False
    if ent is None:
        # find a mentioned entity in the item line, then label, then fallback
        candidates = []
        for e in entities or []:
            for token in (_clean(e.get("id")), _clean(e.get("label"))):
                if token and token in (line_text + " " + label):
                    candidates.append((len(token), e))
        if candidates:
            ent = max(candidates, key=lambda x: x[0])[1]
            inferred = True
    if ent is None and fallback_entity:
        ent = emap.get(fallback_entity) or _find_entity(fallback_entity, entities)
        inferred = inferred or ent is not None
    if ent is None and len(entities or []) == 1:
        ent = entities[0]
        inferred = True
    if ent is None:
        return "", "", _clean(explicit_port), inferred
    ports = [str(p) for p in (ent.get("ports") or [])]
    port = ""
    if explicit_port:
        port = _port_match(explicit_port, ports)
        if not port and explicit_port in ports:
            port = explicit_port
        elif not port:
            # keep the source token but mark target unresolved; verifier will fail it
            port = explicit_port
    if not port:
        # scan the line, label, then fallback; only use a port that exists.
        for txt in (line_text, label):
            candidate = _port_match(txt, ports)
            if candidate:
                port = candidate
                inferred = True
                break
    if not port and fallback_port and fallback_port in ports:
        port = fallback_port
        inferred = True
    if not port and len(ports) == 1:
        port = ports[0]
        inferred = True
    if not port and "out" in ports and ("出口" in (line_text + label) or "out" in (line_text + label).lower()):
        port = "out"
        inferred = True
    if not port and "in" in ports and ("进口" in (line_text + label) or "入口" in (line_text + label) or "in" in (line_text + label).lower()):
        port = "in"
        inferred = True
    return str(ent.get("id") or ""), _clean(ent.get("label")), port, inferred


def _default_uncertainty(label: str, quote: str, explicit: bool, inferred_target: bool) -> str:
    text = label + " " + quote
    if not explicit:
        return "原文未直接给出该关系，按上下文/结构推断，需人工确认"
    if inferred_target:
        return "实体或端口由上下文/默认端口推断，需人工确认"
    if any(w in text for w in ("可能", "疑似", "推断", "待确认", "待验证", "maybe", "possible")):
        return "原文为可能性/待确认描述，需进一步验证"
    return "原文直接给出；未提供阈值或确认记录"


def _normalize_item(raw: Any, kind: str, idx: int, entities: list[dict],
                    lines: list[str], text: str, fault_id: str,
                    fallback_entity: str = "", fallback_port: str = "") -> dict:
    if not isinstance(raw, dict):
        raw = {"label": str(raw)}
    span = raw.get("source_span") or raw.get("evidence") or {}
    if not isinstance(span, dict):
        span = {}
    line = span.get("line")
    quote = span.get("quote")
    if not quote:
        if isinstance(raw.get("quote"), str):
            quote = raw["quote"]
        elif isinstance(raw.get("label"), str) and raw["label"] in text:
            quote = raw["label"]
    if (line is None or str(line).strip() == "") and quote:
        for i, ln in enumerate(lines, 1):
            if quote in ln:
                line = i
                break
    if line is not None and not quote:
        try:
            quote = lines[int(line) - 1]
        except (TypeError, ValueError, IndexError):
            quote = ""
    if quote and line is None:
        line = 0
    span = {"line": line if line is not None else 0, "quote": quote or ""}
    if "end_line" in (raw.get("source_span") or {}):
        span["end_line"] = (raw.get("source_span") or {}).get("end_line")
    label = _clean(raw.get("label") or raw.get("name") or raw.get("text") or raw.get("title") or "")
    line_text = str(quote or "")
    if not label:
        label = _clean(TARGET_META.sub("", line_text)) or f"{kind}{idx}"
    else:
        label = _clean(TARGET_META.sub("", label))
    explicit_raw = raw.get("explicit")
    if explicit_raw is None and "inferred" in raw:
        explicit = not bool(raw.get("inferred"))
    elif isinstance(explicit_raw, str):
        explicit = explicit_raw.lower() in ("true", "1", "yes", "explicit", "显式")
    elif explicit_raw is None:
        explicit = True
    else:
        explicit = bool(explicit_raw)
    if any(w in (line_text + " " + label) for w in ("推断", "疑似", "推测", "inferred")):
        if "inferred" not in raw and explicit_raw is None:
            explicit = False
    ent_id, ent_label, port, target_inferred = _target(
        raw, line_text, label, entities, fallback_entity, fallback_port)
    if raw.get("inferred_target") is True:
        target_inferred = True
    uncertainty = _clean(raw.get("uncertainty") or raw.get("uncertainty_note")
                         or raw.get("note") or "")
    if not uncertainty:
        uncertainty = _default_uncertainty(label, line_text, explicit, target_inferred)
    item = {
        "id": _clean(raw.get("id") or f"{PREFIX[kind]}{idx}"),
        "label": label,
        "fault_id": _clean(raw.get("fault_id") or fault_id),
        "entity": ent_id,
        "entity_label": ent_label,
        "port": port,
        "target": f"{ent_id}:{port}" if ent_id and port else "",
        "explicit": bool(explicit),
        "inferred": not bool(explicit),
        "relation_mode": "explicit" if explicit else "inferred",
        "target_inferred": bool(target_inferred),
        "uncertainty": uncertainty,
        "source_span": span,
    }
    return attach_source_hash(item)


def _structured(case: dict, entities: list[dict], lines: list[str], text: str) -> dict | None:
    diag = case.get("diagnosis") if isinstance(case.get("diagnosis"), dict) else case
    keys = ("faults", "symptoms", "causes", "checks", "actions")
    if not any(isinstance(diag.get(k), list) and diag.get(k) for k in keys):
        return None
    raw_lists = {k: [x for x in (diag.get(k) or []) if isinstance(x, dict)] for k in keys}
    # create a default fault only if the input omitted fault records but provided links
    if not raw_lists["faults"]:
        first = next((x for k in ("symptoms", "causes", "checks", "actions") for x in raw_lists[k]), {})
        span = first.get("source_span") or first.get("evidence") or {"line": 0, "quote": ""}
        raw_lists["faults"] = [{
            "id": "F1", "label": case.get("title") or "未命名故障",
            "source_span": span, "explicit": False, "inferred": True,
            "uncertainty": "输入未显式给出故障条目，由诊断链上下文建立故障节点",
        }]
    faults = []
    for i, r in enumerate(raw_lists["faults"], 1):
        r = dict(r)
        r.setdefault("id", f"F{i}")
        faults.append(_normalize_item(r, "fault", i, entities, lines, text, str(r["id"])))
    fault_id = faults[0]["id"] if faults else "F1"
    out: dict[str, list] = {"faults": faults}
    for kind in ("symptoms", "causes", "checks", "actions"):
        out[kind] = [
            _normalize_item(r, kind, i, entities, lines, text,
                            _clean(r.get("fault_id") or fault_id))
            for i, r in enumerate(raw_lists[kind], 1)
        ]
    return out


def _text_parse(text: str, entities: list[dict]) -> dict:
    lines = text.splitlines()
    raw: dict[str, list] = {k: [] for k in ("faults", "symptoms", "causes", "checks", "actions")}
    # maps for reusing ids of fault headings
    current_cat = ""
    current_fault_meta: dict | None = None
    pending_fault_label = ""

    def add_item(kind: str, label: str, line_no: int, raw_line: str) -> None:
        nonlocal current_fault_meta
        key = {"fault": "faults", "symptom": "symptoms", "cause": "causes",
               "check": "checks", "action": "actions"}[kind]
        raw[key].append({"label": label, "source_span": {"line": line_no, "quote": raw_line.strip()}})
        if kind == "fault":
            current_fault_meta = raw[key][-1]

    for i, raw_line in enumerate(lines, 1):
        line = raw_line.strip()
        if not line:
            continue
        if SECTION_ONLY.match(line):
            current_cat = ""
            continue
        # only inspect category headings before a bullet prefix
        core = BULLET.sub(r"\1", line) if BULLET.match(line) else line
        matched = None
        for cat, pat in CATEGORY_PATTERNS:
            m = pat.match(core)
            if m:
                matched = (cat, _clean(m.group(1)))
                break
        if matched:
            cat, inline = matched
            current_cat = cat
            if cat == "fault":
                if inline:
                    add_item("fault", inline, i, raw_line)
                else:
                    pending_fault_label = ""
                    current_fault_meta = None
            else:
                if inline:
                    add_item(cat, inline, i, raw_line)
            continue
        if current_cat:
            m = BULLET.match(line)
            content = _clean(m.group(1) if m else line)
            if content:
                add_item(current_cat, content, i, raw_line)

    # Normalize into the same record form as structured input, resolving targets.
    faults_raw = raw["faults"]
    if not faults_raw and any(raw[k] for k in ("symptoms", "causes", "checks", "actions")):
        first = next(x for k in ("symptoms", "causes", "checks", "actions") for x in raw[k])
        faults_raw = [{"label": "未命名故障", "source_span": first["source_span"],
                       "explicit": False, "inferred": True,
                       "uncertainty": "材料未给故障名称，由诊断条目建立故障节点"}]
    faults = []
    for i, r in enumerate(faults_raw, 1):
        r = dict(r)
        r.setdefault("id", f"F{i}")
        faults.append(_normalize_item(r, "fault", i, entities, lines, text, str(r["id"])))
    fault_id = faults[0]["id"] if faults else "F1"
    out: dict[str, list] = {"faults": faults}
    # text parser currently assigns all items to the last/only fault; if multiple
    # fault blocks are needed, structured case input should carry explicit ids.
    for kind in ("symptoms", "causes", "checks", "actions"):
        out[kind] = [
            _normalize_item(r, kind, i, entities, lines, text, fault_id)
            for i, r in enumerate(raw[kind], 1)
        ]
    return out


def _finalize(diag: dict, entities: list[dict], lines: list[str], text: str) -> dict:
    entities = entities or []
    emap = _entity_map(entities)
    all_items = []
    for key in ("faults", "symptoms", "causes", "checks", "actions"):
        for item in diag.get(key, []):
            all_items.append(item)
    faults = diag.get("faults", [])
    if faults:
        first_fault = faults[0]
        default_entity = first_fault.get("entity", "")
        default_port = first_fault.get("port", "")
        for key in ("symptoms", "causes", "checks", "actions"):
            for item in diag.get(key, []):
                if not item.get("entity") or not item.get("port"):
                    # inherit only when the fault target exists; mark as inferred target
                    ent_id, ent_label, port, inferred = _target(
                        {"entity": item.get("entity") or "", "port": item.get("port") or ""},
                        item.get("source_span", {}).get("quote", ""), item.get("label", ""),
                        entities, default_entity, default_port)
                    if ent_id and port:
                        item["entity"], item["entity_label"], item["port"] = ent_id, ent_label, port
                        item["target"] = f"{ent_id}:{port}"
                        item["target_inferred"] = True
                        if "推断" not in item.get("uncertainty", ""):
                            item["uncertainty"] = (item.get("uncertainty", "") +
                                                   "；目标由故障上下文推断").strip("；")
                        attach_source_hash(item)
        # fault target can inherit from its linked children
        for fault in faults:
            if not fault.get("entity") or not fault.get("port"):
                children = [x for k in ("symptoms", "causes", "checks", "actions")
                            for x in diag.get(k, []) if x.get("fault_id") == fault.get("id")]
                for child in children:
                    if child.get("entity") and child.get("port"):
                        fault["entity"], fault["entity_label"], fault["port"] = (
                            child["entity"], child.get("entity_label", ""), child["port"])
                        fault["target"] = f"{fault['entity']}:{fault['port']}"
                        fault["target_inferred"] = True
                        if "推断" not in fault.get("uncertainty", ""):
                            fault["uncertainty"] = (fault.get("uncertainty", "") +
                                                    "；定位由诊断链首个条目推断").strip("；")
                        attach_source_hash(fault)
                        break
    # fill fault's relation lists
    fmap = {f.get("id"): f for f in faults}
    for f in faults:
        for k in ("symptom_ids", "cause_ids", "check_ids", "action_ids"):
            f.setdefault(k, [])
    rel = {"symptoms": "symptom_ids", "causes": "cause_ids", "checks": "check_ids", "actions": "action_ids"}
    for kind, field in rel.items():
        for item in diag.get(kind, []):
            fid = item.get("fault_id")
            if fid in fmap:
                fmap[fid][field].append(item["id"])
    # diagnostics summary and explicit missing list
    missing: list[dict] = []
    detected = bool(any(diag.get(k) for k in ("faults", "symptoms", "causes", "checks", "actions")))
    if detected:
        for k in ("faults", "symptoms", "causes", "checks", "actions"):
            if not diag.get(k):
                missing.append({"field": f"fault_{k}", "reason": f"识别到故障诊断材料但缺少 {k}"})
    for kind in ("faults", "symptoms", "causes", "checks", "actions"):
        for item in diag.get(kind, []):
            if not item.get("source_span", {}).get("quote"):
                missing.append({"field": f"fault_source:{item.get('id')}",
                                "reason": f"{kind} 缺少原文片段"})
            if not item.get("entity") or not item.get("port"):
                missing.append({"field": f"fault_target:{item.get('id')}",
                                "reason": f"{kind} 无法定位到实体/端口"})
            elif item.get("entity") not in emap:
                missing.append({"field": f"fault_entity:{item.get('id')}",
                                "reason": f"{kind} 指向不存在的实体 {item.get('entity')}"})
            elif item.get("port") not in [str(p) for p in (emap[item["entity"]].get("ports") or [])]:
                missing.append({"field": f"fault_port:{item.get('id')}",
                                "reason": f"{kind} 指向 {item.get('entity')} 不存在的端口 {item.get('port')}"})
    for f in faults:
        for field, kind in (("symptom_ids", "symptoms"), ("cause_ids", "causes"),
                            ("check_ids", "checks"), ("action_ids", "actions")):
            ids = {x.get("id") for x in diag.get(kind, [])}
            for x in f.get(field, []):
                if x not in ids:
                    missing.append({"field": f"fault_link:{f.get('id')}->{x}",
                                    "reason": f"故障链引用不存在的 {kind} 条目 {x}"})
    targeted = sum(1 for x in all_items
                   if x.get("entity") in emap and x.get("port") in
                   [str(p) for p in (emap.get(x.get("entity"), {}).get("ports") or [])])
    return {
        "faults": diag.get("faults", []),
        "symptoms": diag.get("symptoms", []),
        "causes": diag.get("causes", []),
        "checks": diag.get("checks", []),
        "actions": diag.get("actions", []),
        "diagnosis": {
            "detected": detected,
            "counts": {k: len(diag.get(k, [])) for k in ("faults", "symptoms", "causes", "checks", "actions")},
            "targeted": targeted,
            "total": len(all_items),
        },
        "missing": missing,
        "detected": detected,
    }


def parse_faults(case: dict[str, Any], text: str, entities: list[dict] | None = None) -> dict[str, Any]:
    entities = entities or []
    lines = (text or "").splitlines()
    diag = _structured(case, entities, lines, text or "")
    if diag is None:
        diag = _text_parse(text or "", entities)
    result = _finalize(diag, entities, lines, text or "")
    # ensure all records have source hashes (including inherited target updates)
    for k in ("faults", "symptoms", "causes", "checks", "actions"):
        for item in result.get(k, []):
            attach_source_hash(item)
    return result


def main() -> int:
    import argparse
    import json
    from load_case import load_case
    from parse_apparatus import parse_apparatus

    ap = argparse.ArgumentParser()
    ap.add_argument("case")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    case = load_case(a.case)
    norm = case["_normalized"]
    apparatus = parse_apparatus(case, norm["text"])
    result = parse_faults(case, norm["text"], apparatus["entities"])
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
