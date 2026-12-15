#!/usr/bin/env python3
"""Parse a minimal, source-bound apparatus layer.

This is deliberately not a spatial drawing parser.  It extracts:

    entities[]     component label, kind, ports, source span
    connections[]  from/to, medium, direction, explicit/inferred, source span

Sources may be structured case JSON or a simple apparatus list with arrows:

    装置清单：
    - 进料泵
    - 反应器
    - 收集瓶
    管路 A 进：进料泵 -> 反应器；介质：料液
    管路 B 出：反应器 -> 收集瓶；介质：产物

An arrow/管路 line is evidence for a connection.  Merely placing two
components next to each other never creates a connection.
"""
from __future__ import annotations

import re
from typing import Any

from source_contract import attach_source_hash

ARROW = re.compile(r"\s*(?:->|→|—>|=>|到|进入|流入|送至)\s*")
MEDIUM = re.compile(r"(?:介质|物料|流体|气体|液体)\s*[:：]\s*([^;；,，。]+)")
CONN_LABEL = re.compile(r"^\s*(?:管路|管线|连接|流路)?\s*([A-Za-z0-9一二三四五六七八九十]+)?\s*"
                        r"(?:进|出|进口|出口)?\s*[:：]\s*(.+)$")
COMPONENT_HEAD = re.compile(r"(装置清单|设备清单|部件清单|仪器清单|系统组成|装配说明|管路|装置结构)")
LIST_ITEM = re.compile(r"^\s*(?:[-*•]|\(?\d+[.)、]|[①-⑳])\s*(.+)$")
KIND_RULES = (
    ("pump", ("泵", "pump")),
    ("reactor", ("反应器", "反应釜", "反应柱", "reactor")),
    ("collector", ("收集", "瓶", "罐", "collector", "flask")),
    ("valve", ("阀", "valve")),
    ("sensor", ("传感", "检测", "sensor", "probe")),
    ("separator", ("分离", "离心", "萃取", "separator")),
)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(" \t;；。")


def _kind(label: str) -> str:
    low = label.lower()
    for kind, words in KIND_RULES:
        if any(w in low for w in words):
            return kind
    return "component"


def _norm_entity(raw: dict[str, Any], idx: int, line: int = 0, quote: str = "") -> dict[str, Any]:
    label = _clean(str(raw.get("label") or raw.get("name") or f"部件{idx}"))
    eid = str(raw.get("id") or f"E{idx}")
    ports = raw.get("ports")
    if not isinstance(ports, list) or not ports:
        ports = ["in", "out"]
    span = raw.get("source_span") or raw.get("evidence") or {}
    if not isinstance(span, dict):
        span = {"line": line, "quote": quote}
    else:
        span = dict(span)
        span.setdefault("line", line)
        span.setdefault("quote", quote)
    return {"id": eid, "label": label, "kind": str(raw.get("kind") or _kind(label)),
            "ports": [str(p) for p in ports], "source_span": span}


def _norm_conn(raw: dict[str, Any], idx: int, entities: dict[str, dict], line: int = 0,
               quote: str = "") -> dict[str, Any]:
    frm = str(raw.get("from") or raw.get("source") or "")
    to = str(raw.get("to") or raw.get("target") or "")

    def lookup(value: str) -> tuple[str, str]:
        for e in entities.values():
            if value in (e.get("id"), e.get("label")):
                return e["id"], e["label"]
        return "", value

    frm_id, frm_label = lookup(frm)
    to_id, to_label = lookup(to)
    span = raw.get("source_span") or raw.get("evidence") or {}
    if not isinstance(span, dict):
        span = {"line": line, "quote": quote}
    else:
        span = dict(span)
        span.setdefault("line", line)
        span.setdefault("quote", quote)
    return {
        "id": str(raw.get("id") or f"C{idx}"),
        "from": frm_id, "to": to_id,
        "from_label": frm_label, "to_label": to_label,
        "from_port": str(raw.get("from_port") or "out"),
        "to_port": str(raw.get("to_port") or "in"),
        "medium": _clean(str(raw.get("medium") or "")),
        "direction": str(raw.get("direction") or "forward"),
        "explicit": bool(raw.get("explicit", True)),
        "source_span": span,
    }


def _text_entities(text: str) -> tuple[list[dict], list[dict], list[dict]]:
    lines = text.splitlines()
    entities: dict[str, dict] = {}
    connections: list[dict] = []
    missing: list[dict] = []
    in_component_block = False
    for i, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line:
            continue
        # Stop apparatus parsing once the diagnosis section starts; its bullets
        # mention component labels and pipe names but are not new components.
        if re.match(r"^\s*(?:故障诊断|故障分析|故障模式|故障现象|可能原因|检查方法|处理措施|症状|诊断)\b", line) or \
                re.match(r"^\s*(?:故障诊断|故障分析|故障模式|故障现象|可能原因|检查方法|处理措施|症状|诊断)\s*[:：]", line):
            break
        if COMPONENT_HEAD.search(line) and not ARROW.search(line) and "->" not in line and "→" not in line:
            in_component_block = True
            # A line such as "装置清单：泵、反应器" is also a list.
            m = re.match(r"^[^:：]+[:：]\s*(.+)$", line)
            if m:
                for part in re.split(r"[、,，;；]", m.group(1)):
                    part = _clean(part)
                    if part:
                        e = _norm_entity({"label": part}, len(entities) + 1, i, raw)
                        entities.setdefault(e["label"], e)
            continue
        if "管路" in line or "->" in line or "→" in line or "介质" in line:
            in_component_block = False
            body = line
            label = ""
            # "管路 A 进：..." / "A 进：..."
            m = re.match(r"^\s*(?:管路|管线|连接|流路)?\s*([A-Za-z0-9一二三四五六七八九十]+)?\s*"
                         r"(?:进|出|进口|出口|回流|逆流)?\s*[:：]\s*(.+)$", line)
            if m:
                label, body = m.group(1) or "", m.group(2)
            parts = ARROW.split(body)
            if len(parts) >= 2:
                left = _clean(parts[0])
                right = _clean(parts[1])
                left = re.sub(r"^(?:介质|物料)\s*[:：].*?[;；]\s*", "", left)
                # remove a preceding medium/notes from endpoint
                left = re.split(r"[;；]", left)[-1].strip()
                right = re.split(r"[;；]", right)[0].strip()
                # If line is "A 进：泵 -> 反应器；介质：料液", keep only endpoint.
                for label_text in (left, right):
                    if label_text:
                        e = _norm_entity({"label": label_text}, len(entities) + 1, i, raw)
                        entities.setdefault(e["label"], e)
                med = MEDIUM.search(line)
                c = _norm_conn({
                    "from": left, "to": right,
                    "medium": med.group(1) if med else "",
                    "direction": "reverse" if ("反向" in line or "回流" in line) else "forward",
                    "explicit": True,
                }, len(connections) + 1, entities, i, raw)
                c["label"] = label
                connections.append(c)
            continue
        m = LIST_ITEM.match(line)
        if m and in_component_block:
            label = _clean(m.group(1))
            if label:
                e = _norm_entity({"label": label}, len(entities) + 1, i, raw)
                entities.setdefault(e["label"], e)
    for c in connections:
        if not c["from"] or not c["to"]:
            missing.append({"field": f"connection_endpoint:{c['id']}",
                            "reason": "连接缺少可识别的起点或终点"})
        if c["explicit"] and not c["source_span"].get("quote"):
            missing.append({"field": f"connection_source:{c['id']}",
                            "reason": "显式连接没有原文证据"})
    return list(entities.values()), connections, missing


def parse_apparatus(case: dict[str, Any], text: str) -> dict[str, Any]:
    raw_entities = case.get("entities") if isinstance(case.get("entities"), list) else []
    raw_conns = case.get("connections") if isinstance(case.get("connections"), list) else []
    entities: list[dict] = []
    connections: list[dict] = []
    missing: list[dict] = []
    if raw_entities:
        entities = [_norm_entity(e, i + 1) for i, e in enumerate(raw_entities) if isinstance(e, dict)]
        by = {e["id"]: e for e in entities}
        for i, c in enumerate(raw_conns):
            if isinstance(c, dict):
                connections.append(_norm_conn(c, i + 1, by))
    else:
        entities, connections, missing = _text_entities(text)
        by = {e["id"]: e for e in entities}

    # Fill labels/ids for structured connections whose endpoints were labels.
    for e in entities:
        attach_source_hash(e)
    for c in connections:
        if c["from"] and not c["to"] and c.get("to_label"):
            hit = next((e for e in entities if e["label"] == c["to_label"]), None)
            if hit:
                c["to"] = hit["id"]
        if c["to"] and not c["from"] and c.get("from_label"):
            hit = next((e for e in entities if e["label"] == c["from_label"]), None)
            if hit:
                c["from"] = hit["id"]
        if not c["from"] or not c["to"]:
            missing.append({"field": f"connection_endpoint:{c['id']}",
                            "reason": "连接端点不在实体表中"})
        attach_source_hash(c)

    covered = sum(1 for e in entities if e.get("source_span", {}).get("quote"))
    if entities and covered < len(entities):
        missing.append({"field": "entity_source_coverage",
                        "reason": f"{covered}/{len(entities)} 个实体有原文片段"})
    return {
        "entities": entities, "connections": connections, "missing": missing,
        "detected": bool(entities),
        "entity_source_coverage": (covered / len(entities)) if entities else 0.0,
    }


def main() -> int:
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("case")
    a = ap.parse_args()
    case = json.load(open(a.case, encoding="utf-8"))
    text = case.get("content") or case.get("text") or ""
    print(json.dumps(parse_apparatus(case, text), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
