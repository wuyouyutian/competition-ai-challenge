#!/usr/bin/env python3
"""Source-trace, strict line+quote, route, apparatus and fault-diagnosis checks."""
from __future__ import annotations

import re

from source_contract import strict_line_quote, sha256_text


def _add(out: list[dict], cid: str, group: str, ok: bool, detail: str) -> None:
    out.append({"id": cid, "group": group, "status": "pass" if ok else "fail", "detail": detail})


def check_process_plus(spec: dict, source: str) -> list[dict]:
    out: list[dict] = []
    lines = source.splitlines()
    bad = []
    for e in spec.get("edges", []):
        ok, why = strict_line_quote(e, lines)
        span = e.get("source_span") or e.get("evidence") or {}
        q = (e.get("relation_quote") or "").strip()
        if not ok:
            bad.append(f'{e.get("from", "?")}→{e.get("to", "?")}: {why}')
        elif not q or q not in lines[int(span.get("line")) - 1] or q != span.get("quote"):
            bad.append(f'{e.get("from", "?")}→{e.get("to", "?")}: full relation_quote not bound to source line')
    _add(out, "edge_relation_evidence", "证据", not bad,
         "每条边通过严格 line+quote+source_hash" if not bad else f"缺证据 {bad}")
    unmarked = [e.get("id", f'{e.get("from")}->{e.get("to")}')
                for e in spec.get("edges", []) if "explicit" not in e or not isinstance(e.get("explicit"), bool)]
    _add(out, "edge_explicit_marked", "证据", not unmarked,
         "explicit/inferred 均已标注" if not unmarked else f"未标注 {unmarked}")
    return out


def check_process_render(spec: dict, svg_text: str) -> list[dict]:
    """Check the rendered SVG, not a constant: inferred edges must be dashed."""
    out: list[dict] = []
    paths = re.findall(r"<path\b[^>]*>", svg_text or "")
    edge_paths = [p for p in paths if 'data-role="edge"' in p]
    bad = []
    for e in spec.get("edges", []):
        key = f'{e.get("from")}→{e.get("to")}'
        hits = [p for p in edge_paths if f'data-edge-id="{key}"' in p]
        if not e.get("explicit", True):
            if not hits or not any(("stroke-dasharray" in p and 'data-explicit="false"' in p) for p in hits):
                bad.append(f"inferred edge {key} not dashed in SVG")
        if not hits:
            # same-row next edges may be intentionally suppressed by v2 layout;
            # only inferred edges are required to be visible.
            if not e.get("explicit", True):
                bad.append(f"edge {key} missing from SVG")
    _add(out, "edge_inferred_visible", "证据", not bad,
         "推断边在 SVG 中以虚线可见" if not bad else f"渲染缺口 {bad}")
    return out


def check_stages(stages: list[dict], source: str) -> list[dict]:
    out: list[dict] = []
    if not stages:
        return out
    lines = source.splitlines()
    bad = []
    for s in stages:
        ok, why = strict_line_quote(s, lines)
        full = s.get("evidence", {}).get("quote", "")
        if not ok:
            bad.append(f"{s.get('id', '?')}: {why}")
        elif not full or full not in source:
            bad.append(f"{s.get('id', '?')}: evidence.quote full block missing")
    _add(out, "stage_evidence", "路线", not bad,
         "每个阶段通过严格 line+quote+source_hash，且保留完整阶段原文块" if not bad else f"阶段证据问题 {bad}")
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


def check_apparatus(entities: list[dict], connections: list[dict], source: str = "") -> list[dict]:
    out: list[dict] = []
    if not entities and not connections:
        return out
    lines = (source or "").splitlines()
    bad_strict = []
    for e in entities:
        if lines:
            ok, why = strict_line_quote(e, lines)
            if not ok:
                bad_strict.append(f'{e.get("id", "?")}: {why}')
    for c in connections:
        if lines:
            ok, why = strict_line_quote(c, lines)
            if not ok:
                bad_strict.append(f'{c.get("id", "?")}: {why}')
    if lines:
        _add(out, "apparatus_source_line_quote", "装置", not bad_strict,
             "实体/连接通过严格 line+quote+source_hash" if not bad_strict else f"来源问题 {bad_strict}")
    covered = [e for e in entities if e.get("source_span", {}).get("quote")]
    _add(out, "entity_source_coverage", "装置", len(covered) == len(entities) and bool(entities),
         f"{len(covered)}/{len(entities)} 个实体有原文片段")
    by = {e["id"]: e for e in entities}
    bad = [c.get("id", "?") for c in connections
           if c.get("from") not in by or c.get("to") not in by]
    _add(out, "connection_endpoints", "装置", not bad,
         "连接端点均在实体表" if not bad else f"悬空端点 {bad}")
    # port existence is checked against declared entity ports, not just entity ids.
    bad_port = []
    for c in connections:
        a, b = by.get(c.get("from")), by.get(c.get("to"))
        if a and c.get("from_port") not in [str(p) for p in (a.get("ports") or [])]:
            bad_port.append(f'{c.get("id")} from_port={c.get("from_port")}')
        if b and c.get("to_port") not in [str(p) for p in (b.get("ports") or [])]:
            bad_port.append(f'{c.get("id")} to_port={c.get("to_port")}')
    _add(out, "connection_ports_exist", "装置", not bad_port,
         "连接端口均在实体端口表" if not bad_port else f"不存在的端口 {bad_port}")
    unmarked = [c.get("id", "?") for c in connections if "explicit" not in c]
    _add(out, "connection_explicit_marked", "装置", not unmarked,
         "explicit/inferred 均已标注" if not unmarked else f"未标注 {unmarked}")
    no_span = [c.get("id", "?") for c in connections
               if not c.get("source_span", {}).get("quote")]
    _add(out, "connection_source_coverage", "装置", not no_span,
         "每条连接有原文片段" if not no_span else f"缺来源 {no_span}")
    return out


def check_apparatus_render(spec: dict, svg_text: str) -> list[dict]:
    """Check actual rendered apparatus paths for direction and reverse handling."""
    out: list[dict] = []
    conns = spec.get("connections", [])
    if not conns:
        _add(out, "direction_visible", "装置", True, "无连接需要绘制")
        return out
    paths = re.findall(r"<path\b[^>]*>", svg_text or "")
    path_by_id = {}
    for p in paths:
        m = re.search(r'data-connection="([^"]+)"', p)
        if m:
            path_by_id[m.group(1)] = p
    bad = []
    reverse_count = 0
    for c in conns:
        cid = c.get("id", "")
        p = path_by_id.get(cid)
        if not p:
            bad.append(f"{cid}: missing SVG path")
            continue
        direction = c.get("direction", "forward")
        if direction == "reverse":
            reverse_count += 1
        if f'data-direction="{direction}"' not in p:
            bad.append(f"{cid}: data-direction not {direction}")
        if 'marker-end="url(#arrow)"' not in p:
            bad.append(f"{cid}: missing arrow marker")
        # For reverse, the renderer swaps start/end rows; data-direction is the
        # explicit renderer contract checked above.
    _add(out, "direction_visible", "装置", not bad,
         f"连接路径逐条核对方向；reverse={reverse_count}，全部带 marker" if not bad else f"方向渲染问题 {bad}")
    return out


def _fault_items(diag: dict):
    for kind in ("faults", "symptoms", "causes", "checks", "actions"):
        for item in diag.get(kind, []) or []:
            yield kind, item


def check_faults(diag: dict, entities: list[dict], source: str) -> list[dict]:
    out: list[dict] = []
    if not diag.get("detected"):
        return out
    lines = source.splitlines()
    items = list(_fault_items(diag))
    strict_bad, mode_bad, unc_bad, target_bad, link_bad = [], [], [], [], []
    by_entity = {e.get("id"): e for e in entities or []}
    for kind, item in items:
        ok, why = strict_line_quote(item, lines)
        if not ok:
            strict_bad.append(f'{kind}:{item.get("id")}: {why}')
        if "explicit" not in item or not isinstance(item.get("explicit"), bool) \
                or "inferred" not in item or item.get("inferred") != (not item.get("explicit")):
            mode_bad.append(f'{kind}:{item.get("id")}')
        if not isinstance(item.get("uncertainty"), str) or not item.get("uncertainty").strip():
            unc_bad.append(f'{kind}:{item.get("id")}')
        ent = by_entity.get(item.get("entity"))
        ports = [str(p) for p in (ent.get("ports") or [])] if ent else []
        if not ent or not item.get("port") or item.get("port") not in ports:
            target_bad.append(f'{kind}:{item.get("id")}->{item.get("entity")}:{item.get("port")}')
        if item.get("target") != f'{item.get("entity")}:{item.get("port")}':
            target_bad.append(f'{kind}:{item.get("id")} target mismatch')
    # every fault must link its chain where the categories exist
    for f in diag.get("faults", []):
        for field, kind in (("symptom_ids", "symptoms"), ("cause_ids", "causes"),
                            ("check_ids", "checks"), ("action_ids", "actions")):
            linked = f.get(field, []) or []
            ids = {x.get("id") for x in diag.get(kind, [])}
            if any(x not in ids for x in linked):
                link_bad.append(f'{f.get("id")}->{kind} dangling')
            if diag.get(kind) and not linked:
                link_bad.append(f'{f.get("id")}->{kind} unlinked')
    counts = diag.get("diagnosis", {}).get("counts", {})
    _add(out, "fault_source_line_quote", "诊断", not strict_bad,
         f"五类 {len(items)} 条全部通过严格 line+quote+source_hash" if not strict_bad else f"来源问题 {strict_bad}")
    _add(out, "fault_explicit_inferred", "诊断", not mode_bad,
         "每条都有 explicit/inferred 标记" if not mode_bad else f"缺少标记 {mode_bad}")
    _add(out, "fault_uncertainty", "诊断", not unc_bad,
         "每条都有不确定性说明" if not unc_bad else f"缺少不确定性 {unc_bad}")
    _add(out, "fault_target_port", "诊断", not target_bad,
         f"五类 {len(items)} 条均定位到实体和已声明端口" if not target_bad else f"定位问题 {target_bad}")
    _add(out, "fault_chain_complete", "诊断", not link_bad and all(counts.get(k, 0) > 0 for k in ("faults", "symptoms", "causes", "checks", "actions")),
         f'chain={counts}' if not link_bad else f"链问题 {link_bad}")
    return out
