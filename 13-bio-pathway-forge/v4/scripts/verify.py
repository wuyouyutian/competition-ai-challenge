#!/usr/bin/env python3
"""Strict checks for bio-pathway-forge v3.

Every check is tied to a source line+quote, an actual SVG attribute/geometry,
or a real export tool.  Unavailable tools are skipped, never reported as PASS.
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess

from PIL import Image

from parse_case import is_substantive_line
from render_svg import (EDGE_COLOR, EVIDENCE_WIDTH, SIZE_MAX, SIZE_MIN,
                        build_legend, entity_size_scale, lerp, tw)


def _add(chk: list[dict], cid: str, group: str, ok: bool | None, detail: str) -> None:
    status = "pass" if ok is True else "fail" if ok is False else "skipped"
    chk.append({"id": cid, "group": group, "status": status, "detail": detail})


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def _run(cmd: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def _attrs(tag: str) -> dict[str, str]:
    return {k: html.unescape(v) for k, v in re.findall(r'([:\w-]+)="([^"]*)"', tag)}


def _tags(svg: str, tag: str) -> list[dict[str, str]]:
    """Opening tags plus their parsed attributes (SVG text content is handled separately)."""
    return [_attrs(t) for t in re.findall(rf"<{tag}\b[^>]*>", svg)]


def _source_ok(source_text: str, obj: dict) -> tuple[bool, str]:
    """Strictly require line and quote, and the quote must occur on that exact line."""
    src = obj.get("source") or {}
    line, quote = src.get("line"), src.get("quote", "")
    if not line or not quote:
        return False, "缺 source.line/quote"
    try:
        ln = int(line)
    except (TypeError, ValueError):
        return False, f"行号非法 {line!r}"
    lines = source_text.splitlines()
    if not (1 <= ln <= len(lines)):
        return False, f"行号越界 {ln}"
    if quote not in lines[ln - 1]:
        return False, f"quote 不在 L{ln}"
    return True, f"L{ln}"


def _src_ref_expected(src: dict) -> str | None:
    """data-source value a rendered item must carry: L<line>, else provenance."""
    if not isinstance(src, dict):
        return None
    if src.get("line"):
        try:
            return f"L{int(src['line'])}"
        except (TypeError, ValueError):
            return None
    if src.get("provenance"):
        return str(src["provenance"])
    return None


def _source_checkable(src: dict) -> bool:
    """Only line+quote items are verbatim-checkable; edit/inherited are not."""
    if not isinstance(src, dict):
        return False
    prov = src.get("provenance")
    if prov in ("edit", "inherited", "structured"):
        return False
    if prov == "starting_svg" and not src.get("quote"):
        return False
    return True


def _entity_tags(svg: str) -> dict[str, dict[str, str]]:
    return {t.get("data-entity", ""): t for t in _tags(svg, "rect")
            if t.get("data-role") == "entity"}


def _edge_tags(svg: str) -> dict[str, dict[str, str]]:
    return {t.get("data-rel", ""): t for t in _tags(svg, "path")
            if t.get("data-role") == "relation"}


def _legend_group(svg: str) -> str:
    m = re.search(r'<g id="layer-legend"[^>]*>(.*?)</g>', svg, re.S)
    return m.group(1) if m else ""


def _recompute_legend_bbox(svg: str) -> tuple[float, float, float, float] | None:
    """Recompute the legend bbox from actual SVG geometry, never from data-legend-bbox."""
    group = _legend_group(svg)
    if not group:
        return None
    roles = {"legend-title", "legend-mark", "legend-swatch", "width-sample",
             "size-sample", "legend-text"}
    xs, ys = [], []
    for tag in re.findall(r"<(?:rect|line|circle)\b[^>]*>", group):
        a = _attrs(tag)
        if a.get("data-role") not in roles:
            continue
        if tag.startswith("<rect"):
            x, y = float(a.get("x", 0)), float(a.get("y", 0))
            w, h = float(a.get("width", 0)), float(a.get("height", 0))
            xs += [x, x + w]; ys += [y, y + h]
        elif tag.startswith("<line"):
            x1, x2 = float(a.get("x1", 0)), float(a.get("x2", 0))
            y1, y2 = float(a.get("y1", 0)), float(a.get("y2", 0))
            sw = float(a.get("stroke-width", 1) or 1) / 2
            xs += [min(x1, x2), max(x1, x2)]; ys += [min(y1, y2) - sw, max(y1, y2) + sw]
        else:
            cx, cy, r = float(a.get("cx", 0)), float(a.get("cy", 0)), float(a.get("r", 0))
            xs += [cx - r, cx + r]; ys += [cy - r, cy + r]
    for m in re.finditer(r"<text\b([^>]*)>(.*?)</text>", group, re.S):
        a = _attrs(m.group(1))
        if a.get("data-role") not in roles:
            continue
        label = html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))
        x, y = float(a.get("x", 0)), float(a.get("y", 0))
        fs = float(a.get("font-size", 13))
        width = tw(label, fs)
        anchor = a.get("text-anchor", "start")
        if anchor == "middle":
            x -= width / 2
        elif anchor == "end":
            x -= width
        xs += [x, x + width]; ys += [y - fs, y + fs * 0.25]
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _source_line_of_item(item: dict) -> int:
    try:
        return int(item.get("source_line", 1) or 1)
    except (TypeError, ValueError):
        return 1


def check_spec(spec: dict, svg: str, exports: dict, source_text: str = "",
               input_mode: str = "source_generate") -> list[dict]:
    chk: list[dict] = []

    # 1. Structure and exact SVG/spec entity and edge coverage.
    layers = re.findall(r'<g id="layer-([a-z]+)"', svg)
    _add(chk, "layers", "结构", len(set(layers)) >= 6,
         f"{len(set(layers))} 层：{sorted(set(layers))}")
    entity_ids = {e["id"] for e in spec["entities"]}
    edge_ids = {e["id"] for e in spec["edges"]}
    ent_tags = _entity_tags(svg)
    rel_tags = _edge_tags(svg)
    _add(chk, "svg_entity_provenance", "结构", entity_ids == set(ent_tags),
         f"实体 {len(entity_ids)}，SVG 覆盖 {len(entity_ids & set(ent_tags))}，多出 {sorted(set(ent_tags) - entity_ids)[:4]}")
    _add(chk, "svg_edge_provenance", "结构", edge_ids == set(rel_tags),
         f"边 {len(edge_ids)}，SVG 覆盖 {len(edge_ids & set(rel_tags))}，多出 {sorted(set(rel_tags) - edge_ids)[:4]}")

    # 2. Strict verbatim source closure: line AND quote must match on that line.
    if source_text:
        bad = []
        skipped_prov = 0
        for e in spec["entities"]:
            if not _source_checkable(e.get("source") or {}):
                skipped_prov += 1
                continue
            ok, why = _source_ok(source_text, e)
            if not ok:
                bad.append(f'{e["id"]}:{why}')
        for e in spec["edges"]:
            if not _source_checkable(e.get("source") or {}):
                skipped_prov += 1
                continue
            ok, why = _source_ok(source_text, e)
            if not ok:
                bad.append(f'{e["id"]}:{why}')
        for label, metrics in (spec.get("metrics") or {}).items():
            for metric in metrics:
                src = (spec.get("metric_sources") or {}).get(label, {}).get(metric)
                if not src:
                    bad.append(f"metric:{label}:{metric}:缺 source")
                    continue
                if not _source_checkable(src):
                    skipped_prov += 1
                    continue
                ok, why = _source_ok(source_text, {"source": src})
                if not ok:
                    bad.append(f"metric:{label}:{metric}:{why}")
        for key, src in (spec.get("encoding_source") or {}).items():
            if not _source_checkable(src):
                skipped_prov += 1
                continue
            ok, why = _source_ok(source_text, {"source": src})
            if not ok:
                bad.append(f"encoding:{key}:{why}")
        for alias, src in (spec.get("alias_sources") or {}).items():
            if not _source_checkable(src):
                skipped_prov += 1
                continue
            ok, why = _source_ok(source_text, {"source": src})
            if not ok:
                bad.append(f"alias:{alias}:{why}")
        for e in spec["entities"]:
            cs = e.get("compartment_source") or {}
            if cs and not (cs.get("line") == 0 and cs.get("quote") == "默认 intracellular"):
                if not _source_checkable(cs):
                    skipped_prov += 1
                    continue
                ok, why = _source_ok(source_text, {"source": cs})
                if not ok:
                    bad.append(f'{e["id"]}:compartment:{why}')
        _add(chk, "source_verbatim", "证据", not bad,
             ("实体/边/数值/编码的 line+quote 均在本行逐字命中" if not skipped_prov
              else "实体/边/数值/编码的 line+quote 均在本行逐字命中"
                   f"（{skipped_prov} 项 provenance 非 line+quote，未计入逐字校验）")
             if not bad else f"未命中 {bad[:6]}")
    else:
        _add(chk, "source_verbatim", "证据", None, "未提供源文本，无法做逐字校验")

    # 2b. Reverse audit: every substantive material line must be cited by spec.
    cov = spec.get("coverage")
    if cov is None:
        _add(chk, "material_coverage", "证据", None, "无覆盖审计字段")
    else:
        unc = []
        if source_text and source_text.strip():
            claimed = set()
            for e in spec["entities"]:
                if (e.get("source") or {}).get("line"):
                    claimed.add(int(e["source"]["line"]))
                cs = e.get("compartment_source") or {}
                if cs.get("line"):
                    claimed.add(int(cs["line"]))
            for ed in spec["edges"]:
                if (ed.get("source") or {}).get("line"):
                    claimed.add(int(ed["source"]["line"]))
            for _, ms in (spec.get("metric_sources") or {}).items():
                for _, src in ms.items():
                    if src.get("line"):
                        claimed.add(int(src["line"]))
            for _, src in (spec.get("encoding_source") or {}).items():
                if src.get("line"):
                    claimed.add(int(src["line"]))
            for _, src in (spec.get("alias_sources") or {}).items():
                if src.get("line"):
                    claimed.add(int(src["line"]))
            if cov.get("title_line"):
                claimed.add(int(cov["title_line"]))
            all_lines = source_text.splitlines()
            for i, ln in enumerate(all_lines, 1):
                if ln.strip() and i not in claimed and is_substantive_line(ln):
                    unc.append({"line": i, "text": ln.strip()[:80]})
            detail_ok = f"材料 {len(all_lines)} 行全部有来源（含标题/编码/数值行）"
        else:
            unc = cov.get("uncovered") or []
            detail_ok = "覆盖审计字段无未覆盖行"
        _add(chk, "material_coverage", "证据", not unc,
             detail_ok if not unc else
             f"未被引用的材料行 {[(u['line'], u['text'][:40]) for u in unc[:4]]}")

    # 3. SVG data-source attributes must match the spec's cited line.
    source_bad = []
    for e in spec["entities"]:
        tag = ent_tags.get(e["id"])
        expected_src = _src_ref_expected(e.get("source") or {})
        if not tag or not expected_src or tag.get("data-source") != expected_src:
            source_bad.append(e["id"])
    for e in spec["edges"]:
        tag = rel_tags.get(e["id"])
        expected_src = _src_ref_expected(e.get("source") or {})
        if not tag or not expected_src or tag.get("data-source") != expected_src:
            source_bad.append(e["id"])
    items = spec.get("legend_items") or build_legend(spec)
    legend_tags = {}
    for tag in re.findall(r"<(?:line|rect|text)\b[^>]*>", _legend_group(svg)):
        a = _attrs(tag)
        k = a.get("data-legend-key")
        if k:
            legend_tags.setdefault(k, []).append(a)
    for item in items:
        want = item.get("source_ref") or f"L{_source_line_of_item(item)}"
        tags = legend_tags.get(item["key"], [])
        if not tags or any(a.get("data-source") != want for a in tags):
            source_bad.append(f'legend:{item["key"]}')
    _add(chk, "svg_source_match", "证据", not source_bad,
         "SVG 实体/边/图例 data-source 与 spec 行号一致" if not source_bad else f"不一致 {source_bad[:6]}")

    # 4. Compartment: known, present in SVG (missing attribute is a FAIL), no conflict.
    valid_zones = {"extracellular", "membrane", "intracellular", "nucleus"}
    bad_zone = [e["id"] for e in spec["entities"] if e.get("compartment") not in valid_zones]
    _add(chk, "compartment_known", "拓扑", not bad_zone, f"非法区室 {bad_zone}")
    mism = [e["id"] for e in spec["entities"]
            if ent_tags.get(e["id"], {}).get("data-compartment") != e.get("compartment")]
    _add(chk, "compartment_render_match", "拓扑", not mism,
         "SVG 区室属性存在且与 spec 一致" if not mism else f"缺失或不一致 {mism[:8]}")
    conflicts = spec.get("compartment_conflicts") or []
    _add(chk, "compartment_conflict_free", "拓扑", not conflicts,
         "无区室冲突" if not conflicts else f"冲突 {[c.get('label') for c in conflicts]}")

    # 5. SCC / feedback: skipped when acyclic; component set must cover entities.
    cyc = [c for c in spec["layout"]["components"] if len(c) > 1]
    flat = [v for c in spec["layout"]["components"] for v in c]
    _add(chk, "scc_components_valid", "拓扑",
         len(flat) == len(entity_ids) and set(flat) == entity_ids,
         f"强连通分量覆盖 {len(set(flat))}/{len(entity_ids)}")
    if cyc:
        _add(chk, "scc_detected", "拓扑", True,
             f"检测到 {len(cyc)} 个强连通分量，最大 {max(len(c) for c in cyc)} 节点")
        _add(chk, "feedback_routed", "拓扑", bool(spec["layout"]["feedback_edges"]),
             f"回边 {spec['layout']['feedback_edges']}")
    else:
        _add(chk, "scc_detected", "拓扑", None, "无环，SCC 不适用")
        _add(chk, "feedback_routed", "拓扑", None, "无环，回边不适用")
    n_lev = spec["layout"]["n_levels"]
    col_w = min(210.0, 1000.0 / max(n_lev, 1))
    _add(chk, "level_compact", "拓扑", n_lev <= 16,
         f"层级 {n_lev}（列宽 {col_w:.0f}px；>8 只报告，不 FAIL）")
    # 5b. Entity rectangles must not intersect each other.
    rects = []
    for e in spec["entities"]:
        tag = ent_tags.get(e["id"])
        if not tag:
            continue
        try:
            rects.append((e["id"], float(tag["x"]), float(tag["y"]),
                          float(tag["width"]), float(tag["height"])))
        except (KeyError, TypeError, ValueError):
            continue
    over = []
    for i in range(len(rects)):
        a = rects[i]
        for j in range(i + 1, len(rects)):
            b = rects[j]
            if (a[1] < b[1] + b[3] - 1e-6 and b[1] < a[1] + a[3] - 1e-6
                    and a[2] < b[2] + b[4] - 1e-6 and b[2] < a[2] + a[4] - 1e-6):
                over.append((a[0], b[0]))
    _add(chk, "layout_no_overlap", "拓扑", not over,
         f"{len(rects)} 个实体矩形两两不相交" if not over
         else f"相交 {len(over)} 对 {over[:5]}")

    # 6. Edge semantics and verb/source consistency.
    allowed = {"activation", "inhibition", "phosphorylation", "ubiquitination",
               "binding", "recruitment", "transport", "containment"}
    types = {e["type"] for e in spec["edges"]}
    if spec["edges"]:
        _add(chk, "edge_semantics", "语义", len(types) >= 1 and types <= allowed,
             f"关系类型 {sorted(types)}")
    else:
        _add(chk, "edge_semantics", "语义", None, "无关系边，语义检查不适用")
    bad_verb = [e["id"] for e in spec["edges"]
                if e.get("verb") and (e.get("source") or {}).get("quote")
                and e["verb"] not in e["source"]["quote"]]
    _add(chk, "edge_verb_in_source", "语义", not bad_verb,
         "关系动词可在来源行找到" if not bad_verb else f"缺失 {bad_verb}")
    _add(chk, "evidence", "语义",
         all(e.get("evidence") in {"inferred", "direct", "strong"} for e in spec["edges"]),
         f"证据档 {sorted({e['evidence'] for e in spec['edges']})}")

    # 7. Encoding source and rendered encoding consistency.
    enc_sources = spec.get("encoding_source") or {}
    missing_enc = [k for k in (spec.get("encodings") or {}) if k not in enc_sources]
    _add(chk, "encoding_source", "编码", not missing_enc,
         "每个编码声明有来源" if not missing_enc else f"缺来源 {missing_enc}")
    color_map = ((spec.get("encodings") or {}).get("color") or {}).get("map") or {}
    color_bad = []
    for e in spec["entities"]:
        key = e.get("core") or e["label"]
        if key not in color_map:
            continue
        tag = ent_tags.get(e["id"], {})
        want = lerp("#DCE9F7", "#1F4E79", float(color_map[key]))
        if tag.get("fill") != want:
            color_bad.append(f"{e['id']}:{tag.get('fill')}!={want}")
    _add(chk, "encoding_color_match", "编码", not color_bad,
         "实体 fill 与 color map 一致" if not color_bad else f"不一致 {color_bad[:6]}")
    size_enc = (spec.get("encodings") or {}).get("size")
    size_bad = []
    if size_enc:
        for e in spec["entities"]:
            tag = ent_tags.get(e["id"], {})
            want = entity_size_scale(spec, e)
            raw = tag.get("data-node-scale")
            if raw is None:
                size_bad.append(f"{e['id']}:missing")
                continue
            try:
                got = float(raw)
            except ValueError:
                got = float("nan")
            if abs(got - want) > 0.002:
                size_bad.append(f"{e['id']}:{raw}!={want:.3f}")
    else:
        size_bad = []
    _add(chk, "encoding_size_match", "编码", not size_bad,
         "size=表达量 的实体缩放与尺寸图例已渲染" if not size_bad else f"不一致 {size_bad[:6]}")

    # 8. Legend geometry (recomputed independently), items, actual styles and size legend.
    m = re.search(r'data-legend-bbox="([\d.]+),([\d.]+),([\d.]+),([\d.]+)"', svg)
    wm = re.search(r'width="(\d+)" height="(\d+)"', svg)
    W, H = (float(wm.group(1)), float(wm.group(2))) if wm else (1200, 840)
    rep = tuple(map(float, m.groups())) if m else None
    rec = _recompute_legend_bbox(svg)
    if rec:
        x0, y0, x1, y1 = rec
        inside = x0 >= 0 and y0 >= 0 and x1 <= W and y1 <= H
        reported_ok = bool(rep and rep[0] <= x0 + 4 and rep[1] <= y0 + 4
                           and rep[2] >= x1 - 4 and rep[3] >= y1 - 4)
        _add(chk, "legend_in_canvas", "图例", inside,
             f"recomputed=({x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f}) canvas={W:g}x{H:g} reported={rep}")
        _add(chk, "legend_bbox_match", "图例", reported_ok,
             "自报 bbox 未小于实际重算几何" if reported_ok else f"自报 {rep} 未覆盖重算 {tuple(round(v, 1) for v in rec)}")
    else:
        _add(chk, "legend_in_canvas", "图例", False, "找不到图例几何")
        _add(chk, "legend_bbox_match", "图例", False, "找不到图例几何")

    svg_legend_tags = {}
    for tag in re.findall(r"<(?:line|rect|text)\b[^>]*>", _legend_group(svg)):
        a = _attrs(tag)
        k = a.get("data-legend-key")
        if k:
            svg_legend_tags.setdefault(k, []).append(a)
    missing_items = [it["key"] for it in items if it["key"] not in svg_legend_tags]
    _add(chk, "legend_items_present", "图例", not missing_items,
         "图例项齐全" if not missing_items else f"缺 {missing_items}")
    style_bad = []
    for it in items:
        tags = svg_legend_tags.get(it["key"], [])
        tag = tags[0] if tags else {}
        kind = it["kind"]
        if kind == "edge":
            if tag.get("stroke") != it["color"]:
                style_bad.append(f"{it['key']}:stroke")
            if "stroke-width" not in tag:
                style_bad.append(f"{it['key']}:width-missing")
            else:
                try:
                    if abs(float(tag["stroke-width"]) - float(it["line_width"])) > 0.01:
                        style_bad.append(f"{it['key']}:width")
                except (TypeError, ValueError):
                    style_bad.append(f"{it['key']}:width-missing")
        elif kind == "color":
            if tag.get("fill") != it["color"]:
                style_bad.append(f"{it['key']}:fill")
        elif kind == "width":
            if "stroke-width" not in tag:
                style_bad.append(f"{it['key']}:width-missing")
            else:
                try:
                    if abs(float(tag["stroke-width"]) - float(it["line_width"])) > 0.01:
                        style_bad.append(f"{it['key']}:width")
                except (TypeError, ValueError):
                    style_bad.append(f"{it['key']}:width-missing")
        elif kind == "size":
            if "data-node-scale" not in tag:
                style_bad.append(f"{it['key']}:node-scale-missing")
            else:
                try:
                    if abs(float(tag["data-node-scale"]) - float(it["node_scale"])) > 0.002:
                        style_bad.append(f"{it['key']}:node-scale")
                except (TypeError, ValueError):
                    style_bad.append(f"{it['key']}:node-scale-missing")
            if "width" not in tag:
                style_bad.append(f"{it['key']}:size-missing")
            else:
                try:
                    side = 8 + 8 * float(it["node_scale"])
                    if abs(float(tag["width"]) - side) > 0.11:
                        style_bad.append(f"{it['key']}:size")
                except (TypeError, ValueError):
                    style_bad.append(f"{it['key']}:size-missing")
    _add(chk, "legend_color_width_match", "图例", not style_bad,
         "图例实际 fill/stroke/width/尺寸与声明一致" if not style_bad else f"不一致 {style_bad[:8]}")

    # 9. Edges: every edge path must carry type, colour and width; missing attrs FAIL.
    style_bad = []
    for ed in spec["edges"]:
        tag = rel_tags.get(ed["id"], {})
        if tag.get("data-rel-type") != ed["type"]:
            style_bad.append(f"{ed['id']}:rel-type")
        if tag.get("stroke") != EDGE_COLOR.get(ed["type"]):
            style_bad.append(f"{ed['id']}:color")
        if "stroke-width" not in tag:
            style_bad.append(f"{ed['id']}:width-missing")
        else:
            try:
                if abs(float(tag["stroke-width"]) - EVIDENCE_WIDTH.get(ed["evidence"], 2.2)) > 0.01:
                    style_bad.append(f"{ed['id']}:width")
            except (TypeError, ValueError):
                style_bad.append(f"{ed['id']}:width-missing")
        if "data-evidence" not in tag:
            style_bad.append(f"{ed['id']}:evidence")
    _add(chk, "edge_style_match", "编码", not style_bad,
         "每条边的类型/颜色/线宽/证据属性齐全且与声明一致" if not style_bad else f"缺失或不一致 {style_bad[:8]}")

    # 10. Editable source: actual text labels, not paths/bitmap.
    labels = [t for t in _tags(svg, "text") if t.get("data-role") == "entity-label"]
    actual_labels = {t.get("data-entity", "") for t in labels}
    editable_ok = (len(actual_labels) == len(entity_ids) and set(actual_labels) == entity_ids
                   and "<image" not in svg.lower())
    _add(chk, "editable_text_labels", "可编辑", editable_ok,
         f"实体标签 <text> {len(actual_labels)}/{len(entity_ids)}，无嵌入位图" if editable_ok
         else f"标签缺失或出现位图 {sorted(entity_ids - actual_labels)[:4]}")

    # 11. Export checks: real tools, skipped is not pass. (missing PNG/PDF always FAIL)
    png, pdf = exports.get("png", ""), exports.get("pdf", "")
    if png and os.path.exists(png):
        try:
            with Image.open(png) as im:
                w, h = im.size
                dpi = float((im.info.get("dpi") or (0, 0))[0] or 0)
                _add(chk, "png_pixels", "导出", w >= 800 and h >= 300, f"{w}x{h}")
                _add(chk, "png_dpi", "导出", dpi >= 298, f"dpi={dpi:g}")
        except Exception as exc:  # noqa: BLE001
            _add(chk, "png_pixels", "导出", False, f"{type(exc).__name__}: {exc}")
            _add(chk, "png_dpi", "导出", False, f"{type(exc).__name__}: {exc}")
    else:
        _add(chk, "png_pixels", "导出", False, "PNG 不存在")
        _add(chk, "png_dpi", "导出", False, "PNG 不存在")

    if pdf and os.path.exists(pdf):
        pdfinfo = shutil.which("pdfinfo")
        if pdfinfo:
            cp = _run([pdfinfo, pdf])
            pages = re.search(r"^Pages:\s+(\d+)", cp.stdout, re.M)
            _add(chk, "pdf_opens", "导出", cp.returncode == 0,
                 cp.stdout.splitlines()[0] if cp.stdout else cp.stderr[:120])
            _add(chk, "pdf_pages", "导出", bool(pages and int(pages.group(1)) >= 1),
                 f"pages={pages.group(1) if pages else '?'}")
        else:
            _add(chk, "pdf_opens", "导出", None, "pdfinfo 未安装")
            _add(chk, "pdf_pages", "导出", None, "pdfinfo 未安装")
        pdffonts = shutil.which("pdffonts")
        if pdffonts:
            cp = _run([pdffonts, pdf])
            rows = [ln for ln in cp.stdout.splitlines()[2:] if ln.strip()]
            states = []
            for ln in rows:
                states.append(next((t for t in ln.split() if t in ("yes", "no")), ""))
            _add(chk, "pdf_fonts_embedded", "导出", bool(rows) and all(s == "yes" for s in states),
                 f"{len(rows)} fonts; emb={states}")
        else:
            _add(chk, "pdf_fonts_embedded", "导出", None, "pdffonts 未安装")
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            cp = _run([pdftotext, "-layout", pdf, "-"])
            text = cp.stdout if cp.returncode == 0 else ""
            expected = [e["label"] for e in spec["entities"]]
            expected += [it["label"] for it in items if it.get("label")]
            miss = [t for t in expected if _norm(t) and _norm(t) not in _norm(text)]
            _add(chk, "pdf_text_complete", "导出", not miss,
                 "实体与图例文本均在 PDF 文本层" if not miss else f"缺 {miss[:6]}")
        else:
            _add(chk, "pdf_text_complete", "导出", None, "pdftotext 未安装")
    else:
        _add(chk, "pdf_opens", "导出", False, "PDF 不存在")
        _add(chk, "pdf_pages", "导出", False, "PDF 不存在")
        _add(chk, "pdf_fonts_embedded", "导出", False, "PDF 不存在")
        _add(chk, "pdf_text_complete", "导出", False, "PDF 不存在")

    # 12. Starting-figure edit: untouched entities keep box geometry and data-source.
    if input_mode == "starting_figure":
        ed = spec.get("edit") or {}
        boxes = ed.get("starting_boxes") or {}
        edited = set(ed.get("edited_entities") or [])
        if boxes:
            kept, bad_keep = 0, []
            for eid, b in boxes.items():
                if eid in edited:
                    continue
                tag = ent_tags.get(eid)
                if not tag:
                    bad_keep.append(f"{eid}:missing")
                    continue
                try:
                    geom_ok = (abs(float(tag.get("x", "nan")) - float(b["x"])) <= 0.05
                               and abs(float(tag.get("y", "nan")) - float(b["y"])) <= 0.05
                               and abs(float(tag.get("width", "nan")) - float(b["w"])) <= 0.05
                               and abs(float(tag.get("height", "nan")) - float(b["h"])) <= 0.05)
                except (TypeError, ValueError):
                    geom_ok = False
                src_ok = tag.get("data-source") == b.get("data_source")
                if not geom_ok or not src_ok:
                    bad_keep.append(eid)
                else:
                    kept += 1
            expected = sum(1 for k in boxes if k not in edited)
            _add(chk, "edit_preserved", "编辑", not bad_keep,
                 f"未编辑实体 {kept}/{expected} 的 x/y/w/h 与 data-source 原样"
                 if not bad_keep else f"被改动 {bad_keep[:6]}")
        else:
            _add(chk, "edit_preserved", "编辑", None, "起始图无 data-*，无几何可比")

    return chk


def report(spec: dict, chk: list[dict], meta: dict) -> str:
    n = {s: sum(1 for c in chk if c["status"] == s) for s in ("pass", "fail", "skipped")}
    lines = [f"# 校验报告：{spec.get('title', '')}", "",
             f"- 结论：**pass {n['pass']} / fail {n['fail']} / skipped {n['skipped']}**",
             f"- 实体 {len(spec['entities'])}，关系 {len(spec['edges'])}，区室 {len(spec['compartments'])}，"
             f"层级 {spec['layout']['n_levels']}", "",
             "## 1. 逐项检查", "", "| 检查 | 分组 | 结果 | 说明 |", "|---|---|---|---|"]
    for c in chk:
        lines.append(f"| {c['id']} | {c['group']} | {c['status'].upper()} | {c['detail']} |")

    lines += ["", "## 2. 实体来源表", "",
              "| ID | 名称 | 类型 | 区室 | 实体 material 行 | 实体 quote | 区室证据 |",
              "|---|---|---|---|---|---|---|"]
    for e in spec["entities"]:
        src = e.get("source", {})
        q = src.get("quote", "").replace("|", "\\|")
        cs = e.get("compartment_source") or {}
        cq = (cs.get("quote") or "").replace("|", "\\|")
        ctag = "继承" if cs.get("inherited") else "明确"
        lines.append(f'| {e["id"]} | {e["label"]} | {e["type"]} | {e["compartment"]} | '
                     f'L{src.get("line", "?")} | {q[:60]} | {ctag} L{cs.get("line", "?")}: {cq[:40]} |')
    lines += ["", "## 3. 边来源表", "", "| ID | from → to | 类型 | material 行 | 逐字 quote |",
              "|---|---|---|---|---|"]
    for e in spec["edges"]:
        src = e.get("source", {})
        q = src.get("quote", "").replace("|", "\\|")
        lines.append(f'| {e["id"]} | {e["from"]} → {e["to"]} | {e["type"]} | '
                     f'L{src.get("line", "?")} | {q[:80]} |')
    lines += ["", "## 4. 数值与编码来源表", "", "| 名称 | 指标/编码 | material 行 | 逐字 quote |",
              "|---|---|---|---|"]
    for label, metrics in (spec.get("metric_sources") or {}).items():
        for metric, src in metrics.items():
            q = (src.get("quote") or "").replace("|", "\\|")
            lines.append(f"| {label} | {metric} | L{src.get('line', '?')} | {q[:80]} |")
    for key, src in (spec.get("encoding_source") or {}).items():
        q = (src.get("quote") or "").replace("|", "\\|")
        lines.append(f"| 编码 | {key} | L{src.get('line', '?')} | {q[:80]} |")

    lines += ["", "## 5. 布局与 SCC", "",
              f"- 强连通分量：{spec['layout']['components']}",
              f"- 反馈边：{spec['layout']['feedback_edges']}",
              f"- 区室冲突：{spec.get('compartment_conflicts', [])}",
              f"- 导出：{json.dumps(meta.get('exports', {}), ensure_ascii=False)}", ""]
    return "\n".join(lines)
