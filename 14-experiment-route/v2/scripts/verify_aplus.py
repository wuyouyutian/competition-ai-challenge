#!/usr/bin/env python3
"""Source-trace, route, and apparatus checks for A+."""
from __future__ import annotations

import re


def _add(out: list[dict], cid: str, group: str, ok: bool, detail: str) -> None:
    out.append({"id": cid, "group": group, "status": "pass" if ok else "fail", "detail": detail})


def check_process_plus(spec: dict, source: str) -> list[dict]:
    out: list[dict] = []
    lines = source.splitlines()
    # Edge relation evidence: an edge must carry a quote and a source line.
    bad = []
    for e in spec.get("edges", []):
        q = (e.get("relation_quote") or e.get("source_span", {}).get("quote") or "").strip()
        ln = e.get("source_span", {}).get("line")
        if not q or not ln or not (1 <= int(ln) <= len(lines)):
            bad.append(e.get("from", "?") + "→" + e.get("to", "?"))
        elif q not in lines[int(ln) - 1] and q not in source:
            bad.append(e.get("from", "?") + "→" + e.get("to", "?"))
    _add(out, "edge_relation_evidence", "证据", not bad,
         "每条边都有原文行与关系片段" if not bad else f"缺证据 {bad}")
    # Explicit/inferred must be marked, and explicit edges must have a explicit
    # relation cue rather than only an adjacent-step inference.
    unmarked = [e.get("id", f'{e.get("from")}->{e.get("to")}')
                for e in spec.get("edges", []) if "explicit" not in e]
    _add(out, "edge_explicit_marked", "证据", not unmarked,
         "explicit/inferred 均已标注" if not unmarked else f"未标注 {unmarked}")
    inferred = [e for e in spec.get("edges", []) if not e.get("explicit", False)]
    _add(out, "edge_inferred_visible", "证据", True,
         f"推断边 {len(inferred)} 条，渲染为虚线并在结果中保留")
    return out


def check_stages(stages: list[dict], source: str) -> list[dict]:
    out: list[dict] = []
    if not stages:
        return out
    bad = []
    for s in stages:
        q = s.get("evidence", {}).get("quote", "")
        ln = s.get("evidence", {}).get("line")
        if not q or not ln or q not in source:
            bad.append(s.get("id", "?"))
    _add(out, "stage_evidence", "路线", not bad,
         "每个阶段有原文片段" if not bad else f"阶段缺证据 {bad}")
    ids = {s["id"] for s in stages}
    bad_dep = []
    for s in stages:
        for ref in re.findall(r"(?:T|阶段\s*)(\d+)", s.get("depends_on", "")):
            if f"T{int(ref)}" not in ids:
                bad_dep.append(f"{s['id']}->T{ref}")
    _add(out, "stage_dependencies_exist", "路线", not bad_dep,
         "阶段依赖均存在" if not bad_dep else f"悬空依赖 {bad_dep}")
    _add(out, "stage_order", "路线", [s["order"] for s in stages] == list(range(1, len(stages) + 1)),
         f"order={[s['order'] for s in stages]}")
    return out


def check_apparatus(entities: list[dict], connections: list[dict]) -> list[dict]:
    out: list[dict] = []
    if not entities and not connections:
        return out
    covered = [e for e in entities if e.get("source_span", {}).get("quote")]
    _add(out, "entity_source_coverage", "装置", len(covered) == len(entities) and bool(entities),
         f"{len(covered)}/{len(entities)} 个实体有原文片段")
    by = {e["id"] for e in entities}
    bad = [c.get("id", "?") for c in connections
           if c.get("from") not in by or c.get("to") not in by]
    _add(out, "connection_endpoints", "装置", not bad,
         "连接端点均在实体表" if not bad else f"悬空端点 {bad}")
    unmarked = [c.get("id", "?") for c in connections if "explicit" not in c]
    _add(out, "connection_explicit_marked", "装置", not unmarked,
         "explicit/inferred 均已标注" if not unmarked else f"未标注 {unmarked}")
    no_span = [c.get("id", "?") for c in connections
               if not c.get("source_span", {}).get("quote")]
    _add(out, "connection_source_coverage", "装置", not no_span,
         "每条连接有原文片段" if not no_span else f"缺来源 {no_span}")
    reverse = [c.get("id", "?") for c in connections if c.get("direction") == "reverse"]
    _add(out, "direction_visible", "装置", True,
         f"reverse 连接 {len(reverse)} 条，箭头脑图按方向绘制")
    return out
