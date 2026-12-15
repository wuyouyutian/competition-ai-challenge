#!/usr/bin/env python3
"""红线校验 -> verify_report.md。

检查项固定为五组：实体、关系、数值与单位、图例映射、排版。
每条检查返回 pass / fail / warn，报告逐项列出证据行号与原文。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from lxml import etree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bbox_audit import audit_svg  # noqa: E402
from text_metrics import text_bbox, text_width  # noqa: E402

ACT_WORDS = ["促进", "激活", "上调", "诱导", "增强", "活化", "加速", "提高",
             "activate", "promote", "induce", "upregulate", "enhance", "stimulate"]
INH_WORDS = ["抑制", "下调", "阻断", "降低", "减弱", "减少", "削弱",
             "inhibit", "suppress", "repress", "downregulate", "block", "attenuate"]
CON_WORDS = ["包含", "包括", "属于", "组成", "构成", "contain", "include", "comprise", "consist"]
NUM_RE = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


def norm(s: str) -> str:
    return re.sub(r"[\s\-–_/（）()]", "", str(s)).casefold()


def numbers_in(s: str) -> list[float]:
    return [float(x) for x in NUM_RE.findall(s)]


class Checks:
    def __init__(self) -> None:
        self.items: list[dict] = []

    def add(self, cid: str, status: str, detail: str, group: str = "general") -> None:
        self.items.append({"id": cid, "status": status, "detail": detail, "group": group})

    def ok(self, cid, detail, group="general"):
        self.add(cid, "pass", detail, group)

    def fail(self, cid, detail, group="general"):
        self.add(cid, "fail", detail, group)

    def warn(self, cid, detail, group="general"):
        self.add(cid, "warn", detail, group)

    @property
    def summary(self) -> dict:
        return {
            "pass": sum(1 for i in self.items if i["status"] == "pass"),
            "warn": sum(1 for i in self.items if i["status"] == "warn"),
            "fail": sum(1 for i in self.items if i["status"] == "fail"),
        }


def svg_layers(root) -> dict:
    out = {}
    for g in root.iter():
        if etree.QName(g).localname != "g":
            continue
        gid = g.get("id") or ""
        if gid.startswith("layer-"):
            out[gid] = g
    return out


CANVAS_ROLES = {"canvas", "grid", "axis", "tick", "zone", "colorbar"}


def check_structure(ck: Checks, spec: dict, svg_text: str) -> None:
    try:
        root = etree.fromstring(svg_text.encode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        ck.fail("svg_parse", f"SVG 无法解析: {exc}", "排版")
        return
    layers = svg_layers(root)
    need = ["layer-background", "layer-entities", "layer-relations", "layer-labels", "layer-legend"]
    missing = [n for n in need if n not in layers]
    if missing:
        ck.fail("layer_presence", f"缺少图层: {', '.join(missing)}", "排版")
    else:
        ck.ok("layer_presence", f"五层齐全: {', '.join(need)}", "排版")

    n_lines = int(spec["material"].get("lines") or 0)
    bad_src, bad_canvas, n_el = [], [], 0
    for gid, g in layers.items():
        for el in g.iter():
            if el is g:
                continue
            if etree.QName(el).localname in ("g",):
                continue
            n_el += 1
            role = el.get("data-role") or ""
            src = el.get("data-source")
            if not src:
                bad_src.append(f"{etree.QName(el).localname}(无)")
                continue
            if src == "canvas":
                if role not in CANVAS_ROLES:
                    bad_canvas.append(role or etree.QName(el).localname)
                continue
            m = re.fullmatch(r"L(\d+)", src)
            if not m:
                bad_src.append(f"{src}(格式)")
            elif n_lines and int(m.group(1)) > n_lines:
                bad_src.append(f"{src}(越界>{n_lines})")
            elif not n_lines:
                bad_src.append(f"{src}(材料行数不可用)")
    if bad_src:
        ck.fail("data_source", f"{len(bad_src)} 个图元 data-source 不合法: {', '.join(bad_src[:6])}", "排版")
    else:
        ck.ok("data_source", f"{n_el} 个图元全部带可解析的 data-source", "排版")
    if bad_canvas:
        ck.fail("canvas_forbidden", "语义/标注图元使用 data-source=canvas: " +
                ", ".join(sorted(set(bad_canvas))[:8]), "排版")
    else:
        ck.ok("canvas_forbidden", "canvas 仅用于背景、画布、坐标轴等允许角色", "排版")

    texts = root.findall(".//{http://www.w3.org/2000/svg}text")
    bad_text_path = [p for p in root.iter() if etree.QName(p).localname == "path"
                     and (p.get("data-role") or "").startswith("text")]
    if not texts:
        ck.fail("text_editable", "SVG 中没有 <text> 元素", "排版")
    elif bad_text_path:
        ck.fail("text_editable", f"{len(bad_text_path)} 个 path 承载文字（应改为 <text>）", "排版")
    else:
        ck.ok("text_editable", f"{len(texts)} 个 <text>，无 path 字形", "排版")

    small = []
    for t in texts:
        size = float(t.get("font-size") or 16)
        if size < 12:
            small.append(f"{size:g}pt:{''.join(t.itertext())[:12]}")
    if small:
        ck.fail("min_font", f"字号小于 12: {', '.join(small[:5])}", "排版")
    else:
        ck.ok("min_font", "全部文字字号 >= 12", "排版")


def check_entities(ck: Checks, spec: dict, material: str) -> None:
    lines = material.splitlines()
    bad = []
    for e in spec.get("entities", []):
        src = e.get("source") or {}
        ln = int(src.get("line") or 0)
        quote = src.get("quote") or ""
        line_text = lines[ln - 1] if 0 < ln <= len(lines) else ""
        if not quote or norm(quote) not in norm(line_text):
            bad.append(f"{e['label']}(引文不在 L{ln})")
            continue
        if norm(e["label"]) not in norm(line_text):
            bad.append(f"{e['label']}(材料 L{ln} 中无此实体)")
    if not spec.get("entities"):
        if spec.get("material_type") == "data_table":
            ck.ok("entity_trace", "数据表案例无实体，跳过", "实体")
        else:
            ck.fail("entity_trace", "没有抽到任何实体", "实体")
    elif bad:
        ck.fail("entity_trace", f"{len(bad)} 个实体不可溯源: {', '.join(bad[:8])}", "实体")
    else:
        ck.ok("entity_trace", f"{len(spec['entities'])} 个实体均可在来源行找到", "实体")


def _source_ok(source: dict | None, material: str) -> bool:
    source = source or {}
    if not source.get("span_valid") or not source.get("span_id"):
        return False
    lines = material.splitlines()
    line = int(source.get("line") or 0)
    start, end = source.get("char_start"), source.get("char_end")
    quote = source.get("quote") or ""
    if not (0 < line <= len(lines)) or start is None or end is None:
        return False
    return lines[line - 1][start:end] == quote


def check_semantic_spans(ck: Checks, spec: dict, material: str) -> None:
    bad = []
    for kind, items in (("entity", spec.get("entities") or []),
                        ("relation", spec.get("relations") or [])):
        for item in items:
            if not _source_ok(item.get("source"), material):
                bad.append(f"{kind}:{item.get('id')}")
    if bad:
        ck.fail("semantic_spans", f"{len(bad)} 个实体/关系缺少可回查的精确 span: {', '.join(bad[:8])}", "实体")
    else:
        ck.ok("semantic_spans", "实体与关系的 span_id/字符区间均可回查", "实体")


def _svg_root(svg_text: str):
    return etree.fromstring(svg_text.encode("utf-8"))


def _legend_sig(items: list[dict]) -> list[tuple]:
    return [(str(i.get("key")), str(i.get("label")), str(i.get("color")),
             int(i.get("count", 0) or 0)) for i in (items or [])]


def check_render_closure(ck: Checks, spec: dict, svg_text: str) -> None:
    """P1.1: spec 中的语义对象必须与 SVG 中稳定 ID 的渲染对象集合闭合。"""
    try:
        root = _svg_root(svg_text)
    except Exception as exc:  # noqa: BLE001
        ck.fail("render_closure", f"SVG 无法解析: {exc}", "实体")
        return

    def els(role: str, attr: str | None = None) -> list:
        out = []
        for el in root.iter():
            if (el.get("data-role") or "") != role:
                continue
            if attr is not None and not el.get(attr):
                continue
            out.append(el)
        return out

    # entity render IDs
    ent_ids = {e["id"] for e in spec.get("entities") or []}
    ent_main = els("entity", "data-entity")
    ent_main += [el for el in els("group-label", "data-entity")]
    got_ent = [el.get("data-entity") for el in ent_main]
    extra_e = sorted(set(got_ent) - ent_ids)
    miss_e = sorted(ent_ids - set(got_ent))
    bad_e = [i for i in set(got_ent) if got_ent.count(i) != 1]
    if miss_e or extra_e or bad_e:
        ck.fail("entity_render",
                f"实体渲染闭合失败: 缺={miss_e[:8]} 多={extra_e[:8]} 重复={bad_e[:8]}",
                "实体")
    else:
        ck.ok("entity_render", f"{len(ent_ids)} 个实体均有唯一 data-role=entity/data-entity 图元", "实体")
    # each entity must have a rendered label
    label_ids = {el.get("data-entity") for el in els("entity-label", "data-entity")}
    label_ids |= {el.get("data-entity") for el in els("group-label", "data-entity")}
    miss_lbl = sorted(ent_ids - label_ids)
    if miss_lbl:
        ck.fail("entity_label_render", f"实体标签缺失: {miss_lbl[:8]}", "实体")
    else:
        ck.ok("entity_label_render", f"{len(ent_ids)} 个实体均有 data-entity 标签", "实体")
    if spec.get("entities"):
        box_ids = {el.get("data-entity") for el in els("entity", "data-entity")}
        for e in spec["entities"]:
            if e.get("type") != "unknown" and e.get("type_evidence") and e["id"] in box_ids:
                if e["id"] not in {el.get("data-entity") for el in els("entity-type", "data-entity")}:
                    ck.fail("entity_type_render", f"实体 {e['id']} 有类型但未渲染类型标签", "实体")
                    break
        else:
            ck.ok("entity_type_render", "有类型证据的实体框均渲染类型标签", "实体")

    # relations: arrow relations via data-rel path; containment/membership via group relation_ids
    rel_ids = {r["id"] for r in spec.get("relations") or []}
    rel_path_ids = {el.get("data-rel") for el in els("relation", "data-rel")}
    group_rids = set()
    for el in root.iter():
        if (el.get("data-role") or "") == "group":
            for rid in (el.get("data-relation-ids") or "").split(","):
                if rid.strip():
                    group_rids.add(rid.strip())
    represented = rel_path_ids | group_rids
    miss_r = sorted(rel_ids - represented)
    extra_r = sorted(rel_path_ids - rel_ids)
    if miss_r or extra_r:
        ck.fail("relation_render",
                f"关系渲染闭合失败: 缺={miss_r[:8]} 多={extra_r[:8]}", "关系")
    else:
        ck.ok("relation_render", f"{len(rel_ids)} 条关系均由 data-rel 路径或 data-group 组渲染对象表示", "关系")

    # groups
    grp_ids = {g["id"] for g in spec.get("groups") or []}
    g_main = els("group", "data-group")
    got_g = [el.get("data-group") for el in g_main]
    miss_g = sorted(grp_ids - set(got_g))
    extra_g = sorted(set(got_g) - grp_ids)
    dup_g = [i for i in set(got_g) if got_g.count(i) != 1]
    if miss_g or extra_g or dup_g:
        ck.fail("group_render",
                f"组渲染闭合失败: 缺={miss_g[:8]} 多={extra_g[:8]} 重复={dup_g[:8]}", "实体")
    else:
        ck.ok("group_render", f"{len(grp_ids)} 个组均有唯一 data-role=group/data-group 图元", "实体")

    # legend items
    leg_keys = {str(i.get("key")) for i in spec.get("legend") or []}
    leg_marks = {str(el.get("data-key")) for el in els("legend-mark", "data-key")}
    leg_labels = {str(el.get("data-key")) for el in els("legend-label", "data-key")}
    miss_l = sorted(leg_keys - leg_marks)
    extra_l = sorted(leg_marks - leg_keys)
    if miss_l or extra_l:
        ck.fail("legend_render",
                f"图例标记闭合失败: 缺={miss_l[:8]} 多={extra_l[:8]}", "图例")
    else:
        ck.ok("legend_render", f"{len(leg_keys)} 个图例项均有 data-key 图例标记", "图例")
    miss_ll = sorted(leg_keys - leg_labels)
    if miss_ll:
        ck.fail("legend_label_render", f"图例标签缺 data-key: {miss_ll[:8]}", "图例")
    else:
        ck.ok("legend_label_render", f"{len(leg_keys)} 个图例项均有 data-key 图例标签", "图例")

    # mandatory semantic attrs
    required = {
        "entity": "data-entity", "entity-label": "data-entity", "entity-type": "data-entity",
        "relation": "data-rel", "group": "data-group", "group-label": "data-group",
        "legend-mark": "data-key", "legend-label": "data-key",
        "bar": "data-category", "point": "data-category",
        "cell": "data-x",
    }
    bad_attrs = []
    for role, attr in required.items():
        for el in els(role):
            if not el.get(attr):
                bad_attrs.append(f"{role}:{attr}")
                break
    # cell also needs data-series
    for el in els("cell"):
        if not el.get("data-series"):
            bad_attrs.append("cell:data-series")
            break
    if bad_attrs:
        ck.fail("semantic_attrs", f"语义元素缺少必需属性: {sorted(set(bad_attrs))}", "实体")
    else:
        ck.ok("semantic_attrs", "语义元素均带 role 对应的稳定 ID/分类属性", "实体")

    # dual-legend claims: v5 accepts only aliases identical to drawn legend;
    # grouped charts omit them. Any differing/unrendered dual claim fails.
    dual_present = [k for k in ("legend_by_category", "legend_by_series") if spec.get(k)]
    if dual_present:
        if len(dual_present) != 2:
            ck.fail("legend_dual_claim", f"只声明了一套双图例字段: {dual_present}", "图例")
        elif not all(_legend_sig(spec.get(k)) == _legend_sig(spec.get("legend")) for k in dual_present):
            ck.fail("legend_dual_claim", "legend_by_category/legend_by_series 与已渲染 legend 不一致；v5 不保留未渲染双图例声明", "图例")
        else:
            ck.ok("legend_dual_claim", "双图例字段仅作为已渲染单一图例的逐项别名，无独立未渲染声明", "图例")
    else:
        ck.ok("legend_dual_claim", "无未渲染的 legend_by_category/legend_by_series 声明", "图例")


def _line_of_source(source: dict | None) -> int:
    source = source or {}
    return int(source.get("line") or source.get("line_start") or 0)


def _attr_source_ok(el, source: dict | None, material: str) -> bool:
    source = source or {}
    if not source:
        return False
    line = _line_of_source(source)
    if not line or el.get("data-source") != f"L{line}":
        return False
    span_id = source.get("span_id")
    if span_id:
        if el.get("data-span") != span_id:
            return False
        return _source_ok(source, material)
    # 只有行范围而没有 span 的来源（如生成式 caption）不能用于语义对象
    return False


def _joined_text(root, role: str, attr: str, value: str) -> str:
    parts = []
    for el in root.iter():
        if (el.get("data-role") or "") == role and el.get(attr) == value:
            parts.append("".join(el.itertext()))
    return "".join(parts)


def check_source_binding(ck: Checks, spec: dict, svg_text: str, material: str) -> None:
    """P1.2: SVG 图元 -> spec 对象的来源精确绑定，以及 cell.value == quote。"""
    try:
        root = _svg_root(svg_text)
    except Exception as exc:  # noqa: BLE001
        ck.fail("source_binding", f"SVG 无法解析: {exc}", "实体")
        return
    bad = []
    # entity main + label + type label exact source
    for e in spec.get("entities") or []:
        src = e.get("source")
        mains = [el for el in root.iter() if (el.get("data-role") or "") == "entity"
                 and el.get("data-entity") == e["id"]]
        glabels = [el for el in root.iter() if (el.get("data-role") or "") == "group-label"
                   and el.get("data-entity") == e["id"]]
        if not mains and not glabels:
            bad.append(f"{e['id']}:entity_source")
        elif mains and not all(_attr_source_ok(el, src, material) for el in mains):
            bad.append(f"{e['id']}:entity_source")
        elif glabels and not all(_attr_source_ok(el, src, material) for el in glabels):
            bad.append(f"{e['id']}:group_label_source")
        labels = [el for el in root.iter() if (el.get("data-role") or "") in ("entity-label", "group-label")
                  and el.get("data-entity") == e["id"]]
        if not labels:
            bad.append(f"{e['id']}:entity_label")
        else:
            txt = "".join("".join(el.itertext()) for el in labels)
            if norm(e.get("label", "")) not in norm(txt):
                bad.append(f"{e['id']}:label_text")
            if not all(_attr_source_ok(el, src, material) for el in labels):
                bad.append(f"{e['id']}:label_source")
        ev = e.get("type_evidence") or {}
        if e.get("type") != "unknown" and ev:
            esrc = ev.get("source") or {}
            word = ev.get("word") or ""
            if not _source_ok(esrc, material) or esrc.get("quote") != word:
                bad.append(f"{e['id']}:type_span")
            tlabels = [el for el in root.iter() if (el.get("data-role") or "") == "entity-type"
                       and el.get("data-entity") == e["id"]]
            if tlabels and not all(_attr_source_ok(el, esrc, material) for el in tlabels):
                bad.append(f"{e['id']}:type_source")
    if bad:
        ck.fail("source_binding", f"实体来源绑定失败: {', '.join(bad[:8])}", "实体")
    else:
        ck.ok("source_binding", f"{len(spec.get('entities') or [])} 个实体框/标签/类型均绑定精确来源 span", "实体")

    rbad = []
    # relation path source + label source/text
    group_rids = {}
    for g in spec.get("groups") or []:
        for rid in g.get("relation_ids") or []:
            group_rids.setdefault(rid, g["id"])
    for r in spec.get("relations") or []:
        paths = [el for el in root.iter() if (el.get("data-role") or "") == "relation"
                 and el.get("data-rel") == r["id"]]
        if paths:
            if not all(_attr_source_ok(el, r.get("source"), material) for el in paths):
                rbad.append(f"{r['id']}:path_source")
            for el in paths:
                if el.get("data-type") != r.get("type"):
                    rbad.append(f"{r['id']}:type_attr")
        else:
            # containment/membership 由 group 表示；group 必须包含该 relation id
            gid = group_rids.get(r["id"])
            gel = next((el for el in root.iter() if (el.get("data-role") or "") == "group"
                        and el.get("data-group") == gid), None)
            if gel is None or r["id"] not in (gel.get("data-relation-ids") or "").split(","):
                rbad.append(f"{r['id']}:missing_render")
        labels = [el for el in root.iter() if (el.get("data-role") or "") == "relation-label"
                  and el.get("data-rel") == r["id"]]
        if r.get("verb") and paths:
            if not labels:
                rbad.append(f"{r['id']}:label_missing")
            else:
                txt = "".join("".join(el.itertext()) for el in labels)
                if norm(r["verb"]) not in norm(txt):
                    rbad.append(f"{r['id']}:label_text")
                if not all(_attr_source_ok(el, r.get("source"), material) for el in labels):
                    rbad.append(f"{r['id']}:label_source")
    if rbad:
        ck.fail("relation_source_binding", f"关系来源绑定失败: {', '.join(rbad[:8])}", "关系")
    else:
        ck.ok("relation_source_binding", f"{len(spec.get('relations') or [])} 条关系路径/标签绑定精确来源 span", "关系")

    gbad = []
    for g in spec.get("groups") or []:
        gel = [el for el in root.iter() if (el.get("data-role") or "") == "group"
               and el.get("data-group") == g["id"]]
        if not gel or not all(_attr_source_ok(el, g.get("source"), material) for el in gel):
            gbad.append(f"{g['id']}:group_source")
    if gbad:
        ck.fail("group_source_binding", f"组来源绑定失败: {', '.join(gbad[:6])}", "实体")
    else:
        ck.ok("group_source_binding", f"{len(spec.get('groups') or [])} 个组边界绑定精确来源 span", "实体")

    # cell.value == source.quote (independent hard assertion)
    cells = (spec.get("data") or {}).get("cells") or []
    if cells:
        cbad = []
        for c in cells:
            src = c.get("source") or {}
            quote = src.get("quote")
            if quote is None or str(c.get("value")) != str(quote):
                cbad.append(f"R{c.get('row')}C{c.get('column')}:value!=quote")
            elif not _source_ok(src, material):
                cbad.append(f"R{c.get('row')}C{c.get('column')}:span")
        if cbad:
            ck.fail("cell_quote_binding", f"{len(cbad)} 个单元格 value 与来源 quote 不闭合: {', '.join(cbad[:8])}", "数值")
        else:
            ck.ok("cell_quote_binding", f"{len(cells)} 个单元格均满足 cell.value == source.quote 且 span 精确", "数值")

    # chart data marks -> cell source; map by data row/column if present, else category/value.
    table = (spec.get("data") or {}).get("table") or {}
    rows = table.get("rows") or []
    cols = table.get("columns") or []
    cell_map = {(c.get("row"), c.get("column")): c for c in cells}
    vbad = []
    if cols and rows and cells:
        # bars
        for el in root.iter():
            role = el.get("data-role") or ""
            if role not in ("bar", "point", "cell", "value-label"):
                continue
            ri = el.get("data-row")
            col = el.get("data-column")
            cell = cell_map.get((int(ri), col)) if (ri is not None and col) else None
            if cell is None:
                # fallback: locate by category/series and value
                cat = el.get("data-category") or el.get("data-x")
                ser = el.get("data-series")
                for r_i, row in enumerate(rows):
                    if cat is not None and str(cat) not in [str(x) for x in row]:
                        continue
                    if ser is not None and ser not in [str(x) for x in row]:
                        continue
                    for cname in cols:
                        cc = cell_map.get((r_i, cname))
                        if cc and el.get("data-value") is not None and str(cc.get("value")) == str(el.get("data-value")):
                            cell = cc
                            break
                    if cell:
                        break
            if cell is None:
                vbad.append(f"{role}:no_cell")
                continue
            src = cell.get("source") or {}
            if not _attr_source_ok(el, src, material):
                vbad.append(f"{role}:source")
            if el.get("data-value") is not None:
                try:
                    if not math.isclose(float(el.get("data-value")), float(cell.get("value")), rel_tol=1e-9, abs_tol=1e-9):
                        vbad.append(f"{role}:value")
                except (TypeError, ValueError):
                    vbad.append(f"{role}:value_parse")
            if role == "value-label":
                txt = "".join(el.itertext())
                if f"{float(cell.get('value')):g}" not in txt:
                    vbad.append("value-label:text")
        if vbad:
            ck.fail("value_source_binding", f"图表数值图元来源绑定失败: {', '.join(vbad[:8])}", "数值")
        else:
            ck.ok("value_source_binding", "图表数值图元/标签均绑定到 row/column 单元格精确 span，且 value 一致", "数值")

    # legend items -> exact spec source span (and actual mark/label attrs)
    lbad = []
    for item in spec.get("legend") or []:
        key = str(item.get("key"))
        src = item.get("source") or {}
        marks = [el for el in root.iter() if (el.get("data-role") or "") == "legend-mark"
                 and str(el.get("data-key")) == key]
        labels = [el for el in root.iter() if (el.get("data-role") or "") == "legend-label"
                  and str(el.get("data-key")) == key]
        if not marks or not labels:
            lbad.append(f"{key}:missing")
            continue
        if not all(_attr_source_ok(el, src, material) for el in marks + labels):
            lbad.append(f"{key}:source")
            continue
        ltxt = "".join("".join(el.itertext()) for el in labels)
        if norm(item.get("label", "")) not in norm(ltxt):
            lbad.append(f"{key}:text")
    if lbad:
        ck.fail("legend_source_binding", f"图例来源绑定失败: {', '.join(lbad[:8])}", "图例")
    else:
        ck.ok("legend_source_binding", f"{len(spec.get('legend') or [])} 个图例标记/标签绑定精确来源 span", "图例")

    # axis labels -> header source / text
    abad = []
    for axis, col in (("y", (spec.get("data") or {}).get("chart", {}).get("y")),
                      ("x", (spec.get("data") or {}).get("chart", {}).get("x"))):
        if not col:
            continue
        els = [el for el in root.iter() if (el.get("data-role") or "") == "axis-label"
               and el.get("data-axis") == axis]
        if not els:
            abad.append(f"{axis}:missing")
            continue
        chart = (spec.get("data") or {}).get("chart") or {}
        unit = chart.get("y_unit" if axis == "y" else "x_unit") or ""
        label = chart.get("y_label" if axis == "y" else "x_label") or col
        txt = "".join("".join(el.itertext()) for el in els)
        if norm(label) not in norm(txt) or (unit and norm(unit) not in norm(txt)):
            abad.append(f"{axis}:text")
        for el in els:
            src = (spec.get("data").get("axis_sources") or {}).get("columns", {}).get(col) or {}
            if not _attr_source_ok(el, src, material):
                abad.append(f"{axis}:source")
                break
    if abad:
        ck.fail("axis_source_binding", f"轴标题/单位来源绑定失败: {', '.join(sorted(set(abad)))}", "标注")
    else:
        ck.ok("axis_source_binding", "轴标题/单位文本与表头来源 span 逐项一致", "标注")


def check_type_evidence(ck: Checks, spec: dict, material: str) -> None:
    bad = []
    lines = material.splitlines()
    for e in spec.get("entities") or []:
        typ = e.get("type", "unknown")
        if typ == "unknown":
            continue
        ev = e.get("type_evidence") or {}
        word = ev.get("word") or ""
        src = ev.get("source") or {}
        line = _line_of_source(src) or int((e.get("source") or {}).get("line") or 0)
        line_text = lines[line - 1] if 0 < line <= len(lines) else ""
        if not word or word.lower() not in line_text.lower() or not ev.get("source"):
            bad.append(f"{e.get('label')}:{typ}")
            continue
        if not _source_ok(src, material):
            bad.append(f"{e.get('label')}:{typ}:span")
        elif str(src.get("quote")) != word:
            bad.append(f"{e.get('label')}:{typ}:quote")
    if bad:
        ck.fail("type_evidence", f"{len(bad)} 个类型缺少可回查的原文类型词 span: {', '.join(bad[:6])}", "实体")
    else:
        ck.ok("type_evidence", "非 unknown 类型均有原文类型词，且 type_evidence span 精确可回查", "实体")


def check_cell_trace(ck: Checks, spec: dict, material: str) -> None:
    if spec.get("material_type") != "data_table":
        return
    table = (spec.get("data") or {}).get("table") or {}
    cells = (spec.get("data") or {}).get("cells") or []
    by_key = {(c.get("row"), c.get("column")): c for c in cells}
    bad = []
    for ri, row in enumerate(table.get("rows") or []):
        for ci, value in enumerate(row):
            col = (table.get("columns") or [])[ci] if ci < len(table.get("columns") or []) else ""
            cell = by_key.get((ri, col))
            if cell is None:
                bad.append(f"R{ri + 1}C{ci + 1}(无 cell)")
                continue
            if str(cell.get("value")) != str(value):
                bad.append(f"R{ri + 1}C{col}: cell={cell.get('value')} table={value}")
            src = cell.get("source") or {}
            if str(src.get("quote")) != str(cell.get("value")):
                bad.append(f"R{ri + 1}C{col}(value!=quote:{cell.get('value')}!={src.get('quote')})")
            if not _source_ok(src, material):
                bad.append(f"R{ri + 1}C{col}(span)")
    if bad:
        ck.fail("cell_trace", f"{len(bad)} 个单元格与行列表/来源不一致: {', '.join(bad[:6])}", "数值")
    else:
        ck.ok("cell_trace", "每个单元格按 row/column 绑定到原表与精确 span", "数值")


def check_bbox_canvas(ck: Checks, svg_text: str) -> None:
    audit = audit_svg(svg_text)
    outside = audit.get("outside") or []
    if outside:
        detail = ", ".join(f"{i.get('role') or i.get('tag')}#{i.get('id')}:{i.get('bbox')}"
                           for i in outside[:6])
        ck.fail("bbox_canvas", f"{len(outside)} 个图元 bbox 越出画布: {detail}", "排版")
    else:
        ck.ok("bbox_canvas", f"{len(audit.get('items') or [])} 个图元 bbox 均在 {audit.get('viewBox')} 内", "排版")


def _label_pos(quote: str, label: str) -> int:
    if not label:
        return -1
    q, l = quote.casefold(), label.casefold()
    if re.fullmatch(r"[a-z0-9_.+-]+", l):
        m = re.search(r"(?<![a-z0-9])" + re.escape(l) + r"(?![a-z0-9])", q)
        return m.start() if m else -1
    return q.find(l)


def _direction_ok(quote: str, from_label: str, to_label: str) -> tuple[bool, str]:
    """独立从原句语序判断方向；不读取 spec.direction。"""
    fp, tp = _label_pos(quote, from_label), _label_pos(quote, to_label)
    if fp < 0 or tp < 0:
        return False, "原句找不到 from/to 标签"
    if fp == tp:
        return False, "from/to 标签同位，无法区分"
    passive = bool(re.search(r"\bby\b", quote, re.I)) or ("被" in quote) or ("由" in quote)
    if passive:
        return (fp > tp, "被动语序：from 应在 to 之后")
    return (fp < tp, "主动语序：from 应在 to 之前")


def check_relations(ck: Checks, spec: dict) -> None:
    ids = {e["id"] for e in spec.get("entities", [])}
    bad, n = [], 0
    for r in spec.get("relations", []):
        n += 1
        if r["from"] not in ids or r["to"] not in ids:
            bad.append(f"{r['id']}(端点不存在)")
            continue
        q = (r.get("source") or {}).get("quote") or ""
        verb = r.get("verb") or ""
        if not verb or norm(verb) not in norm(q):
            bad.append(f"{r['id']}(引文不含动词 {verb})")
            continue
        t = r["type"]
        ql = q.lower()
        if t == "inhibition" and not any(w in ql for w in INH_WORDS):
            bad.append(f"{r['id']}(类型=抑制但引文无抑制词)")
        if t == "activation" and not any(w in ql for w in ACT_WORDS):
            bad.append(f"{r['id']}(类型=促进但引文无促进词)")
        if t == "containment" and not any(w in ql for w in CON_WORDS):
            bad.append(f"{r['id']}(类型=包含但引文无包含词)")
        labels = {e["id"]: e.get("label", "") for e in spec.get("entities", [])}
        ok_dir, why = _direction_ok(q, labels.get(r["from"], ""), labels.get(r["to"], ""))
        if not ok_dir:
            bad.append(f"{r['id']}(方向与原文不符：{why})")
    if spec.get("material_type") == "data_table":
        ck.ok("relation_trace", "数据表案例无关系，跳过", "关系")
    elif n == 0:
        ck.warn("relation_trace", "未识别出关系，图为纯实体图", "关系")
    elif bad:
        ck.fail("relation_trace", f"{len(bad)} 条关系与原文不符: {', '.join(bad[:8])}", "关系")
    else:
        ck.ok("relation_trace", f"{n} 条关系方向与动词均可在原文核对", "关系")


def check_values(ck: Checks, spec: dict, material: str) -> None:
    if spec.get("material_type") != "data_table":
        ck.ok("value_trace", "非数据表案例，跳过", "数值")
        return
    cells = (spec.get("data") or {}).get("cells") or []
    if not cells:
        ck.warn("value_trace", "未提供 data.cells，无法逐格核对（旧格式/手工 fixture）", "数值")
        return
    by_key = {(c.get("row"), c.get("column")): c for c in cells}
    table = (spec.get("data") or {}).get("table") or {}
    bad, n = [], 0
    # table row and cell must agree, and cell must equal source.quote
    for ri, row in enumerate(table.get("rows") or []):
        for ci, val in enumerate(row):
            col = (table.get("columns") or [])[ci] if ci < len(table.get("columns") or []) else ""
            c = by_key.get((ri, col))
            if c is None:
                bad.append(f"R{ri}C{col}:missing_cell")
                continue
            if not c.get("numeric"):
                continue
            n += 1
            src = c.get("source") or {}
            if str(val) != str(c.get("value")):
                bad.append(f"R{ri}C{col}:table={val}!=cell={c.get('value')}")
            if str(c.get("value")) != str(src.get("quote")):
                bad.append(f"R{ri}C{col}:{c.get('value')}!={src.get('quote')}")
            elif not _source_ok(src, material):
                bad.append(f"R{ri}C{col}:span")
    if bad:
        ck.fail("value_trace", f"{len(bad)} 个数值单元格与表/来源 quote/span 不一致: {', '.join(bad[:6])}", "数值")
    elif n == 0:
        ck.warn("value_trace", "表中没有可解析的数值", "数值")
    else:
        ck.ok("value_trace", f"{n} 个数值单元格逐格等于表值与 source.quote，且 span 精确", "数值")


def check_legend(ck: Checks, spec: dict, svg_text: str = "") -> None:
    legend = spec.get("legend") or []
    colors = [i.get("color") for i in legend]
    if not legend:
        ck.fail("legend_present", "没有图例", "图例")
        return
    ck.ok("legend_present", f"图例 {len(legend)} 项", "图例")
    if len(set(colors)) != len(colors):
        ck.fail("legend_unique_color", f"图例颜色重复: {colors}", "图例")
    else:
        ck.ok("legend_unique_color", "图例颜色两两不同", "图例")

    root = _svg_root(svg_text) if svg_text else None
    if root is None:
        return
    # legend marks themselves must exist and match item colors
    marks_by_key: dict[str, list] = {}
    for el in root.iter():
        if (el.get("data-role") or "") == "legend-mark":
            key = el.get("data-key")
            if key is not None:
                marks_by_key.setdefault(str(key), []).append(el)
    bad_mark = []
    for i in legend:
        k = str(i.get("key"))
        mels = marks_by_key.get(k) or []
        if not mels:
            bad_mark.append(f"{k}:missing")
            continue
        cols = {((el.get("stroke") or el.get("fill") or "").upper()) for el in mels}
        if not cols or any(c != str(i.get("color", "")).upper() for c in cols):
            bad_mark.append(f"{k}:{sorted(cols)}!={i.get('color')}")
    chart = (spec.get("data") or {}).get("chart") or {}
    ctype = chart.get("type")
    # actual semantic object colors must match legend keys
    mismatch = []
    if spec.get("material_type") == "data_table":
        if ctype == "bar":
            mode = "series" if chart.get("legend_keys") else "category"
            actual: dict[str, set[str]] = {}
            for el in root.iter():
                if (el.get("data-role") or "") != "bar":
                    continue
                key = el.get("data-series") if mode == "series" else el.get("data-category")
                if key is None:
                    continue
                actual.setdefault(str(key), set()).add((el.get("fill") or "").upper())
            for i in legend:
                k = str(i.get("key"))
                if k not in actual or actual[k] != {str(i.get("color", "")).upper()}:
                    mismatch.append(f"{k}:actual={sorted(actual.get(k, []))} legend={i.get('color')}")
        elif ctype == "line":
            # v5 generated line legend: single y-series matching polyline/point color.
            series_el = next((el for el in root.iter() if (el.get("data-role") or "") == "series"), None)
            if series_el is not None:
                actual = (series_el.get("stroke") or "").upper()
                for i in legend:
                    if str(i.get("key")) != str(chart.get("y")) or str(i.get("color", "")).upper() != actual:
                        mismatch.append(f"{i.get('key')}:actual={actual}")
        elif ctype == "heatmap":
            # heatmap legend is the colorbar endpoints; check first/last colorbar cells.
            bars = [el for el in root.iter() if (el.get("data-role") or "") == "colorbar"]
            if bars:
                first = (bars[0].get("fill") or "").upper()
                last = (bars[-1].get("fill") or "").upper()
                for i in legend:
                    k = str(i.get("key"))
                    want = first if k == "low" else last if k == "high" else None
                    if want is None or str(i.get("color", "")).upper() != want:
                        mismatch.append(f"{k}:colorbar={want}")
        for i in legend:
            k = str(i.get("key"))
            count = int(i.get("count", 0) or 0)
            if ctype == "bar" and chart.get("legend_keys"):
                expected = sum(1 for row in (spec.get("data", {}).get("table", {}).get("rows") or [])
                               if chart.get("series") and row[(spec["data"]["table"]["columns"]).index(chart["series"])] == k)
            elif ctype in ("bar", "line") and not chart.get("legend_keys"):
                expected = len(spec.get("data", {}).get("table", {}).get("rows") or []) if ctype == "line" else sum(
                    1 for row in (spec.get("data", {}).get("table", {}).get("rows") or [])
                    if chart.get("x") and row[(spec["data"]["table"]["columns"]).index(chart["x"])] == k)
            else:
                expected = count
            if count != expected:
                mismatch.append(f"{k}:count={count}!={expected}")
    else:
        rel_type = {r.get("id"): r.get("type") for r in spec.get("relations") or []}
        group_kind = {g.get("id"): g.get("kind") for g in spec.get("groups") or []}
        actual_rel: dict[str, set[str]] = {}
        actual_grp: dict[str, set[str]] = {}
        for el in root.iter():
            role = el.get("data-role") or ""
            color = (el.get("stroke") or el.get("fill") or "").upper()
            if not re.fullmatch(r"#[0-9A-F]{6}", color):
                continue
            if role == "relation":
                key = rel_type.get(el.get("data-rel"))
                if key:
                    actual_rel.setdefault(str(key), set()).add(color)
            elif role == "group":
                key = group_kind.get(el.get("data-group"))
                if key == "parallel":
                    key = "membership"
                if key:
                    actual_grp.setdefault(str(key), set()).add(color)
        for i in legend:
            k = str(i.get("key"))
            want = str(i.get("color", "")).upper()
            if i.get("marker") == "arrow":
                if actual_rel.get(k) != {want}:
                    mismatch.append(f"{k}:relation={sorted(actual_rel.get(k, []))} legend={want}")
            else:
                if actual_grp.get(k) != {want}:
                    mismatch.append(f"{k}:group={sorted(actual_grp.get(k, []))} legend={want}")
        for i in legend:
            k = str(i.get("key"))
            expected = sum(1 for r in spec.get("relations") or [] if r.get("type") == k)
            if int(i.get("count", 0) or 0) != expected:
                mismatch.append(f"{k}:count={i.get('count')}!={expected}")
    color_m = [m for m in mismatch if "legend=" in m or "colorbar=" in m or "actual=" in m]
    if mismatch:
        ck.fail("legend_data_mapping", "图例与实际图元/数据计数不一致: " + "; ".join(mismatch[:8]), "图例")
    else:
        ck.ok("legend_data_mapping", "图例颜色、图例计数与图形/数据逐项一致", "图例")
    # One concrete color/usage verdict; includes mark existence and actual semantic/bar colors.
    if bad_mark or color_m:
        detail = "; ".join((bad_mark + color_m)[:8])
        ck.fail("legend_color_used", "图例标记/实际图元颜色与声明不一致: " + detail, "图例")
    else:
        ck.ok("legend_color_used", f"图例 {len(legend)} 项均有 data-key 标记，颜色与实际图元逐项一致", "图例")

    # marker shape / line style / arrow consistency
    mbad = []
    if spec.get("material_type") == "data_table":
        for i in legend:
            mels = marks_by_key.get(str(i.get("key"))) or []
            if not mels or any(el.get("data-marker") != "swatch" for el in mels):
                mbad.append(f"{i.get('key')}:swatch")
    else:
        group_kind = {g.get("id"): g.get("kind") for g in spec.get("groups") or []}
        for i in legend:
            k = str(i.get("key"))
            mels = marks_by_key.get(k) or []
            if i.get("marker") == "arrow":
                expected = "inhibition" if k == "inhibition" else "arrow"
                if not mels:
                    mbad.append(f"{k}:legend_empty")
                elif not any(el.get("data-marker") == "arrow" for el in mels):
                    mbad.append(f"{k}:legend_arrow")
                rel_type_all = {r.get("id"): r.get("type") for r in spec.get("relations") or []}
                rel_paths = [el for el in root.iter() if (el.get("data-role") or "") == "relation"
                             and rel_type_all.get(el.get("data-rel")) == k]
                if not rel_paths or any(el.get("data-marker") != expected for el in rel_paths):
                    mbad.append(f"{k}:relation_marker")
                if any(el.get("data-line-style") != "solid" for el in rel_paths):
                    mbad.append(f"{k}:line_style")
            else:
                if not mels or any(el.get("data-marker") != "swatch" for el in mels):
                    mbad.append(f"{k}:swatch")
                target_kind = "parallel" if k == "membership" else k
                gels = [el for el in root.iter() if (el.get("data-role") or "") == "group"
                        and group_kind.get(el.get("data-group")) == target_kind]
                if not gels:
                    mbad.append(f"{k}:group_marker")
    if mbad:
        ck.fail("legend_marker_match", "图例标记形状/线型/箭头与实际图形不一致: " + "; ".join(sorted(set(mbad))[:8]), "图例")
    else:
        ck.ok("legend_marker_match", "图例标记形状、线型、箭头与实际图形一致", "图例")

    if spec.get("material_type") != "data_table":
        return
    if ctype == "line":
        expected_keys = [str(chart.get("y"))]
    elif ctype == "heatmap":
        expected_keys = ["low", "high"]
    else:
        expected_keys = [str(c) for c in (chart.get("legend_keys") or chart.get("categories") or [])]
    keys = [str(i.get("key")) for i in legend]
    if set(expected_keys) != set(keys):
        ck.fail("legend_category_match",
                f"图例类别与数据类别不一致；缺 {[c for c in expected_keys if c not in keys][:4]}，多 {[c for c in keys if c not in expected_keys][:4]}", "图例")
    else:
        ck.ok("legend_category_match", f"图例 {len(keys)} 类与数据类别逐项对应", "图例")


def _heat_color(v: float, lo: float, hi: float) -> str:
    t = 0.5 if hi <= lo else max(0.0, min(1.0, (v - lo) / (hi - lo)))
    a, b = (244, 248, 252), (47, 109, 179)
    return "#%02X%02X%02X" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _axis_bounds(root) -> dict:
    out = {}
    for el in root.iter():
        if (el.get("data-role") or "") != "axis":
            continue
        x1, y1, x2, y2 = (_num(el, "x1"), _num(el, "y1"), _num(el, "x2"), _num(el, "y2"))
        if abs(y1 - y2) < 1e-6:
            out.update({"ml": min(x1, x2), "x2": max(x1, x2), "bottom": y1,
                        "plot_w": abs(x2 - x1)})
        elif abs(x1 - x2) < 1e-6:
            out.update({"mt": min(y1, y2), "y2": max(y1, y2), "left": x1,
                        "plot_h": abs(y2 - y1)})
    return out


def _y_model(root) -> tuple[float, float, list[tuple[float, float]]]:
    """From SVG y-tick labels + grid lines independently fit y = a*value + b."""
    grids = []
    for el in root.iter():
        if (el.get("data-role") or "") == "grid":
            grids.append(((_num(el, "y1") + _num(el, "y2")) / 2.0))
    tick_pairs = []
    for el in root.iter():
        if (el.get("data-role") or "") == "tick" and el.get("data-axis") == "y-tick":
            raw = el.get("data-tick")
            if raw is None:
                raw = "".join(el.itertext()).strip()
            try:
                val = float(raw)
            except (TypeError, ValueError):
                continue
            ytxt = _num(el, "y")
            # label baseline sits 5px below grid line in renderer; choose nearest grid
            if grids:
                y = min(grids, key=lambda yy: abs(yy - (ytxt - 5.0)))
            else:
                y = ytxt - 5.0
            tick_pairs.append((val, y))
    tick_pairs.sort()
    if len(tick_pairs) < 2:
        return 0.0, 0.0, []
    # least squares y = a*v + b
    n = len(tick_pairs)
    sx = sum(v for v, _ in tick_pairs)
    sy = sum(y for _, y in tick_pairs)
    sxx = sum(v * v for v, _ in tick_pairs)
    sxy = sum(v * y for v, y in tick_pairs)
    den = n * sxx - sx * sx
    if abs(den) < 1e-12:
        return 0.0, 0.0, tick_pairs
    a = (n * sxy - sx * sy) / den
    b = (sy - a * sx) / n
    return a, b, tick_pairs


def check_data_geometry(ck: Checks, spec: dict, svg_text: str) -> None:
    """P1.3: 独立从坐标轴刻度/domain 推比例，核算柱高、折线点、热图格与色条。"""
    if spec.get("material_type") != "data_table":
        return
    table = (spec.get("data") or {}).get("table") or {}
    chart = (spec.get("data") or {}).get("chart") or {}
    cols = table.get("columns") or []
    rows = table.get("rows") or []
    if not cols or not rows or not chart.get("type"):
        return
    root = _svg_root(svg_text)
    ctype = chart.get("type")
    ycol = chart.get("y")
    if ycol not in cols:
        ck.fail("data_geometry", f"图表 y 列 {ycol!r} 不在表头", "数值")
        return
    yi = cols.index(ycol)
    expected = []
    for r in rows:
        try:
            expected.append(float(r[yi]))
        except (TypeError, ValueError, IndexError):
            pass
    if not expected:
        ck.fail("data_geometry", "没有可解析的 y 数值", "数值")
        return
    dom = chart.get("domain") or {}
    a, b, tick_pairs = _y_model(root)
    bounds = _axis_bounds(root)
    if len(tick_pairs) < 2 or abs(a) < 1e-12:
        ck.fail("data_geometry", "无法从 SVG 刻度/网格独立建立 y 比例", "数值")
        return
    # fit quality (allow 1.5 user-unit rounding)
    max_resid = max(abs(y - (a * v + b)) for v, y in tick_pairs)
    if max_resid > 2.0:
        ck.fail("data_geometry", f"y 刻度与线性比例不一致，残差 {max_resid:.2f}px", "数值")
        return
    y_of = lambda v: a * v + b
    for k in ("ml", "plot_w", "mt", "plot_h", "bottom"):
        if k not in bounds:
            ck.fail("data_geometry", f"缺少扫描轴几何 {k}（axis 线）", "数值")
            return
    try:
        if ctype == "bar":
            bars = []
            for el in root.iter():
                if (el.get("data-role") or "") != "bar":
                    continue
                bars.append({"v": _num(el, "data-value"), "y": _num(el, "y"),
                             "h": _num(el, "height"), "x": _num(el, "x"),
                             "w": _num(el, "width"), "cat": el.get("data-category"),
                             "ser": el.get("data-series")})
            if len(bars) != len(expected):
                ck.fail("data_geometry", f"柱数/{len(bars)} 与表值/{len(expected)} 不一致", "数值")
                return
            y0 = y_of(0.0)
            for br in bars:
                v = br["v"]
                ey = y_of(max(v, 0.0))
                eh = abs(y_of(v) - y0)
                if abs(br["y"] - ey) > 2.0 or abs(br["h"] - eh) > 2.0:
                    ck.fail("data_geometry",
                            f"柱 {br['cat']} 几何与数据比例不符: y={br['y']:.1f}/{ey:.1f}, h={br['h']:.1f}/{eh:.1f}", "数值")
                    return
                if br["w"] <= 0 or br["h"] < -1e-6:
                    ck.fail("data_geometry", "柱宽/柱高非法", "数值")
                    return
            ck.ok("data_geometry", f"{len(bars)} 根柱的 data-value、y、height 与刻度比例逐项一致", "数值")
        elif ctype == "line":
            pts = []
            for el in root.iter():
                if (el.get("data-role") or "") != "point":
                    continue
                pts.append({"v": _num(el, "data-value"), "x": _num(el, "data-x"),
                            "cx": _num(el, "cx"), "cy": _num(el, "cy")})
            if len(pts) != len(expected):
                ck.fail("data_geometry", f"折线点数/{len(pts)} 与表值/{len(expected)} 不一致", "数值")
                return
            xs = [p["x"] for p in pts]
            if max(xs) == min(xs):
                xmin, xmax = min(xs), max(xs) + 1.0
            else:
                xmin, xmax = min(xs), max(xs)
            for p in pts:
                ecx = bounds["ml"] + (p["x"] - xmin) / (xmax - xmin) * bounds["plot_w"]
                ecy = y_of(p["v"])
                if abs(p["cx"] - ecx) > 2.0 or abs(p["cy"] - ecy) > 2.0:
                    ck.fail("data_geometry",
                            f"折线点 x={p['x']:g},v={p['v']:g} 坐标不符: ({p['cx']:.1f},{p['cy']:.1f}) != ({ecx:.1f},{ecy:.1f})", "数值")
                    return
            ck.ok("data_geometry", f"{len(pts)} 个折线点的 x、y 与数据域/比例逐项一致", "数值")
        elif ctype == "heatmap":
            cells = []
            for el in root.iter():
                if (el.get("data-role") or "") != "cell":
                    continue
                cells.append({"v": _num(el, "data-value"), "x": el.get("data-x"),
                              "s": el.get("data-series"), "fill": (el.get("fill") or "").upper(),
                              "rx": _num(el, "x"), "ry": _num(el, "y"),
                              "w": _num(el, "width"), "h": _num(el, "height")})
            if len(cells) != len(expected):
                ck.fail("data_geometry", f"热图格数/{len(cells)} 与表值/{len(expected)} 不一致", "数值")
                return
            xcat, sser = chart.get("x"), chart.get("series")
            xis = cols.index(xcat) if xcat in cols else None
            sis = cols.index(sser) if sser in cols else None
            if xis is None or sis is None:
                ck.fail("data_geometry", "热图 x/series 列缺失", "数值")
                return
            xs = []
            ys = []
            for row in rows:
                if row[xis] not in xs:
                    xs.append(row[xis])
                if row[sis] not in ys:
                    ys.append(row[sis])
            cw = bounds["plot_w"] / max(len(xs), 1)
            chh = bounds["plot_h"] / max(len(ys), 1)
            vmin = float(dom.get("y_min", min(expected)))
            vmax = float(dom.get("y_max", max(expected)))
            for cell in cells:
                if cell["x"] not in xs or cell["s"] not in ys:
                    ck.fail("data_geometry", f"热图未知类别 {cell['x']}/{cell['s']}", "数值")
                    return
                ex = bounds["ml"] + xs.index(cell["x"]) * cw + 1
                ey = bounds["mt"] + ys.index(cell["s"]) * chh + 1
                if (abs(cell["rx"] - ex) > 2.0 or abs(cell["ry"] - ey) > 2.0
                        or abs(cell["w"] - (cw - 2)) > 2.0 or abs(cell["h"] - (chh - 2)) > 2.0):
                    ck.fail("data_geometry",
                            f"热图格几何不符: {cell['x']}/{cell['s']} ({cell['rx']:.1f},{cell['ry']:.1f},{cell['w']:.1f},{cell['h']:.1f})", "数值")
                    return
                if cell["fill"] != _heat_color(cell["v"], vmin, vmax):
                    ck.fail("data_geometry", f"热图颜色不符: {cell['v']} {cell['fill']} != {_heat_color(cell['v'], vmin, vmax)}", "数值")
                    return
            ck.ok("data_geometry", f"{len(cells)} 个热图格的坐标、数值、填充色均与表/色阶一致", "数值")
            # colorbar endpoints and labels
            cbs = [el for el in root.iter() if (el.get("data-role") or "") == "colorbar"]
            minlab = "".join(el.itertext()).strip() if (el := next((e for e in root.iter() if (e.get("data-role") or "") == "tick" and e.get("data-axis") == "colorbar-min"), None)) is not None else ""
            maxlab = "".join(el.itertext()).strip() if (el := next((e for e in root.iter() if (e.get("data-role") or "") == "tick" and e.get("data-axis") == "colorbar-max"), None)) is not None else ""
            cb_ok = bool(cbs)
            if cbs:
                if (cbs[0].get("fill") or "").upper() != _heat_color(vmin, vmin, vmax):
                    cb_ok = False
                if (cbs[-1].get("fill") or "").upper() != _heat_color(vmax, vmin, vmax):
                    cb_ok = False
            if not cb_ok or norm(minlab) != norm(f"{vmin:g}") or norm(maxlab) != norm(f"{vmax:g}"):
                ck.fail("colorbar_domain", f"色条端点/标签与 domain 不一致: [{minlab},{maxlab}] domain=[{vmin:g},{vmax:g}]", "数值")
            else:
                ck.ok("colorbar_domain", f"色条两端颜色与标签对应 domain [{vmin:g}, {vmax:g}]", "数值")
        else:
            ck.warn("data_geometry", f"未知图表类型 {ctype!r}，未做几何核对", "数值")
        # axis tick and titles independent summary
        yticks = sorted(v for v, _ in tick_pairs)
        if len(yticks) >= 3 and all(abs(y - (a * v + b)) <= 2.0 for v, y in tick_pairs):
            ck.ok("axis_ticks", f"y 轴 {len(yticks)} 个刻度按线性比例落在网格上", "数值")
        else:
            ck.fail("axis_ticks", "y 轴刻度数量/比例不成立", "数值")
        # x category ticks -> verify actual text positions against scale/categories
        xbad = []
        xels = [el for el in root.iter() if (el.get("data-role") or "") == "tick"
                and el.get("data-axis") == "x-category"]
        if ctype == "bar":
            cats = [str(c) for c in chart.get("categories") or []]
            slot = bounds["plot_w"] / max(len(cats), 1)
            exp = {c: bounds["ml"] + slot * i + slot / 2 for i, c in enumerate(cats)}
            got = {str(el.get("data-category")): _num(el, "x") for el in xels}
            for c in cats:
                if c not in got or abs(got[c] - exp[c]) > 2.0:
                    xbad.append(f"{c}:{got.get(c)}!={exp[c]:.1f}")
        elif ctype == "line":
            xs = sorted({float(r[cols.index(chart["x"])]) for r in rows
                         if chart["x"] in cols and NUM_RE.fullmatch(str(r[cols.index(chart["x"])]).strip())})
            if xs:
                xmin, xmax = (min(xs), max(xs) + 1.0) if max(xs) == min(xs) else (min(xs), max(xs))
                exp = {f"{x:g}": bounds["ml"] + (x - xmin) / (xmax - xmin) * bounds["plot_w"] for x in xs}
                got = {str(el.get("data-category")): _num(el, "x") for el in xels}
                for c, ex in exp.items():
                    if c not in got or abs(got[c] - ex) > 2.0:
                        xbad.append(f"{c}:{got.get(c)}!={ex:.1f}")
        elif ctype == "heatmap":
            xcat = chart.get("x")
            xis = cols.index(xcat) if xcat in cols else None
            if xis is not None:
                xs = []
                for row in rows:
                    if row[xis] not in xs:
                        xs.append(row[xis])
                cw = bounds["plot_w"] / max(len(xs), 1)
                got = {str(el.get("data-category")): _num(el, "x") for el in xels}
                for i, c in enumerate(xs):
                    ex = bounds["ml"] + i * cw + cw / 2
                    if str(c) not in got or abs(got[str(c)] - ex) > 2.0:
                        xbad.append(f"{c}:{got.get(str(c))}!={ex:.1f}")
        if xbad:
            ck.fail("x_axis_ticks", f"x 轴刻度位置与类别/坐标不一致: {', '.join(xbad[:6])}", "数值")
        else:
            ck.ok("x_axis_ticks", f"x 轴 {len(xels)} 个类别刻度位置与坐标一致", "数值")
    except Exception as exc:  # noqa: BLE001
        ck.fail("data_geometry", f"几何核对异常: {exc}", "数值")


def check_annotations(ck: Checks, spec: dict, svg_text: str) -> None:
    """题面要求的图面要素：轴标题、单位、图注、子图编号（同时核对实际 SVG 文字）。"""
    root = _svg_root(svg_text)
    if spec.get("material_type") == "data_table":
        ch = (spec.get("data") or {}).get("chart") or {}
        ylab = (ch.get("y_label") or "").strip()
        xlab = (ch.get("x_label") or "").strip()
        if ylab and xlab:
            ck.ok("axis_titles", f"轴标题齐全：Y「{ylab}」，X「{xlab}」", "标注")
        else:
            ck.warn("axis_titles", f"轴标题缺失：Y「{ylab}」X「{xlab}」", "标注")
        unit = (ch.get("y_unit") or "").strip()
        if unit:
            ck.ok("axis_unit", f"Y 轴单位「{unit}」来自表头，未编造", "标注")
        else:
            ck.warn("axis_unit", "表头未给出单位，未编造；轴标题只保留量名", "标注")
        actual_bad = []
        for axis in ("y", "x"):
            els = [el for el in root.iter() if (el.get("data-role") or "") == "axis-label"
                   and el.get("data-axis") == axis]
            if not els:
                actual_bad.append(f"{axis}:missing")
                continue
            txt = "".join("".join(el.itertext()) for el in els)
            label = ch.get("y_label" if axis == "y" else "x_label") or ""
            u = ch.get("y_unit" if axis == "y" else "x_unit") or ""
            if label and norm(label) not in norm(txt):
                actual_bad.append(f"{axis}:label")
            if u and norm(u) not in norm(txt):
                actual_bad.append(f"{axis}:unit")
        if actual_bad:
            ck.fail("axis_render", "SVG 轴标题/单位与 spec 不一致: " + ", ".join(actual_bad), "标注")
        else:
            ck.ok("axis_render", "SVG 的 x/y 轴标题与单位逐项匹配 spec", "标注")
    import re as _re
    pos = f'{spec["material"].get("path") or ""} L'
    cap_els = [el for el in root.iter() if (el.get("data-role") or "") == "caption"]
    if cap_els:
        cap_txt = "".join("".join(el.itertext()) for el in cap_els)
        cap = (spec.get("caption") or "").strip()
        if cap and norm(cap) not in norm(cap_txt) and norm(cap_txt)[:20] not in norm(cap):
            ck.fail("caption_render", "SVG 图注文本与 spec.caption 不一致", "标注")
        else:
            ck.ok("caption_present", f"图注已渲染：{cap[:60]}", "标注")
    else:
        ck.warn("caption_present", "图中没有图注（caption）", "标注")
    panels = int(spec.get("figure", {}).get("panels") or 1)
    if panels > 1:
        letters = _re.findall(r'data-role="panel-label"[^>]*>([^<]+)<', svg_text)
        if len(letters) >= panels:
            ck.ok("panel_labels", f"{panels} 个面板均带子图编号 {letters}", "标注")
        else:
            ck.warn("panel_labels", f"多面板（{panels}）但子图编号不足：{letters}", "标注")
    else:
        ck.ok("panel_labels", "单面板，按规范不加子图编号", "标注")


def _num(el, key: str, default: float = 0.0) -> float:
    try:
        return float(el.get(key) or default)
    except (TypeError, ValueError):
        return default


def _element_bbox(el) -> tuple[float, float, float, float] | None:
    tag = etree.QName(el).localname
    if tag == "rect":
        x, y = _num(el, "x"), _num(el, "y")
        return (x, y, x + _num(el, "width"), y + _num(el, "height"))
    if tag == "text":
        b = text_bbox(_num(el, "x"), _num(el, "y"), "".join(el.itertext()),
                      int(round(_num(el, "font-size", 16))),
                      el.get("text-anchor") or "start",
                      (el.get("font-weight") or "").lower() == "bold")
        mt = re.search(r"rotate\(\s*(-?[\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\)", el.get("transform") or "")
        if mt:
            ang = math.radians(float(mt.group(1)))
            cx, cy = float(mt.group(2)), float(mt.group(3))
            ca, sa = math.cos(ang), math.sin(ang)
            corners = [(b[0], b[1]), (b[0], b[3]), (b[2], b[1]), (b[2], b[3])]
            xs, ys = [], []
            for x, y in corners:
                xs.append(cx + (x - cx) * ca - (y - cy) * sa)
                ys.append(cy + (x - cx) * sa + (y - cy) * ca)
            return (min(xs), min(ys), max(xs), max(ys))
        return b
    if tag == "line":
        x1, y1, x2, y2 = (_num(el, "x1"), _num(el, "y1"), _num(el, "x2"), _num(el, "y2"))
        return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
    return None


def _overlap(a, b, gap: float = 0.0) -> bool:
    return not (a[2] + gap <= b[0] or b[2] + gap <= a[0]
                or a[3] + gap <= b[1] or b[3] + gap <= a[1])


def _re_find_viewbox(svg_text: str) -> list[float]:
    m = re.search(r'viewBox="([^"]+)"', svg_text)
    if not m:
        return []
    try:
        return [float(x) for x in re.findall(r"[-\d.]+", m.group(1))[:4]]
    except ValueError:
        return []


def check_layout(ck: Checks, spec: dict, svg_text: str) -> None:
    """只读最终 SVG 的几何，不再调用生成器的 layout_mechanism。"""
    root = etree.fromstring(svg_text.encode("utf-8"))
    if spec.get("material_type") == "data_table":
        # v5: no skip. Check actual text collisions and bounds for chart too.
        tboxes = []
        for el in root.iter():
            if etree.QName(el).localname != "text":
                continue
            tb = _element_bbox(el)
            if tb:
                tboxes.append((f"{el.get('data-role') or 'text'}:{''.join(el.itertext())[:12]}", tb))
        overlaps = []
        for i in range(len(tboxes)):
            for j in range(i + 1, len(tboxes)):
                if _overlap(tboxes[i][1], tboxes[j][1], gap=0.5):
                    overlaps.append(f"{tboxes[i][0]}×{tboxes[j][0]}")
        if overlaps:
            ck.fail("overlap", f"图表文字重叠: {', '.join(overlaps[:5])}", "排版")
        else:
            ck.ok("overlap", f"{len(tboxes)} 个图表文字元素无重叠（SVG 实测）", "排版")
        # overflow relative to canvas viewBox
        vb = [float(x) for x in (_re_find_viewbox(svg_text) or [0, 0, 0, 0])]
        over = []
        if len(vb) >= 4:
            W, H = vb[2], vb[3]
            for name, b in tboxes:
                if b[0] < -0.5 or b[1] < -0.5 or b[2] > W + 0.5 or b[3] > H + 0.5:
                    over.append(name)
        if over:
            ck.fail("text_overflow", f"图表文字越出画布: {', '.join(over[:6])}", "排版")
        else:
            ck.ok("text_overflow", f"{len(tboxes)} 个图表文字 bbox 均在画布内", "排版")
    else:
        boxes: dict[str, tuple[float, float, float, float]] = {}
        for el in root.iter():
            if el.get("data-role") == "entity":
                b = _element_bbox(el)
                if b:
                    boxes[el.get("data-entity") or f"entity-{len(boxes)}"] = b
        overlaps = []
        ids = list(boxes)
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                if _overlap(boxes[ids[i]], boxes[ids[j]], gap=1):
                    overlaps.append(f"{ids[i]}×{ids[j]}")
        if overlaps:
            ck.fail("overlap", f"实体框重叠: {', '.join(overlaps[:5])}", "排版")
        else:
            ck.ok("overlap", f"{len(boxes)} 个实体框两两不重叠（SVG 实测）", "排版")

        over = []
        text_nodes = []
        for el in root.iter():
            role = el.get("data-role") or ""
            if role not in ("entity-label", "entity-type"):
                continue
            eid = el.get("data-entity")
            if not eid or eid not in boxes:
                continue
            tb = _element_bbox(el)
            if tb and not (tb[0] >= boxes[eid][0] - 0.5 and tb[1] >= boxes[eid][1] - 0.5
                           and tb[2] <= boxes[eid][2] + 0.5 and tb[3] <= boxes[eid][3] + 0.5):
                over.append(f"{eid}:{''.join(el.itertext())}")
            if tb:
                text_nodes.append((eid, tb, role))
        if over:
            ck.fail("text_overflow", f"文字越出实体框（SVG 实测）: {', '.join(over[:6])}", "排版")
        else:
            ck.ok("text_overflow", f"{len(text_nodes)} 个实体文字 bbox 均在各自框内（SVG 实测）", "排版")

    strokes = []
    root = etree.fromstring(svg_text.encode("utf-8"))
    for el in root.iter():
        sw = el.get("stroke-width")
        if sw and el.get("stroke") not in (None, "none"):
            try:
                v = float(sw)
                if 0 < v < 0.75:
                    strokes.append(v)
            except ValueError:
                pass
    if strokes:
        ck.warn("line_width", f"存在 {len(strokes)} 条线宽 < 0.75 的线", "排版")
    else:
        ck.ok("line_width", "线宽均 >= 0.75", "排版")


def check_color_and_stroke(ck: Checks, svg_text: str, pdf_path: str) -> None:
    root = etree.fromstring(svg_text.encode("utf-8"))
    colors = []
    for el in root.iter():
        for attr in ("fill", "stroke"):
            c = el.get(attr)
            if c and c not in ("none", "transparent"):
                if not re.fullmatch(r"#[0-9A-Fa-f]{6}", c):
                    ck.fail("color_format", f"SVG {attr} 不是 6 位十六进制: {c!r}", "排版")
                    return
                colors.append(c.upper())
    if not colors:
        ck.fail("color_format", "SVG 没有任何 fill/stroke 颜色", "排版")
        return
    ck.ok("color_format", f"{len(set(colors))} 种 RGB 十六进制颜色", "排版")
    if os.path.exists(pdf_path):
        data = open(pdf_path, "rb").read()
        if b"/DeviceCMYK" in data:
            ck.fail("color_space", "PDF 使用 DeviceCMYK；本图要求 RGB", "导出")
        else:
            ck.ok("color_space", "PDF 未声明 DeviceCMYK，按 RGB 图元导出", "导出")


def _pdfinfo(pdf_path: str) -> dict:
    try:
        out = subprocess.check_output(["pdfinfo", pdf_path], stderr=subprocess.DEVNULL,
                                      text=True, timeout=10)
    except Exception:  # noqa: BLE001
        return {}
    info = {}
    for line in out.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            info[k.strip()] = v.strip()
    return info


def _pdffonts(pdf_path: str) -> tuple[list[list[str]], str]:
    try:
        out = subprocess.check_output(["pdffonts", pdf_path], stderr=subprocess.DEVNULL,
                                      text=True, timeout=10)
    except Exception as exc:  # noqa: BLE001
        return [], str(exc)
    rows = []
    for line in out.splitlines():
        if not line.strip() or line.startswith("name") or line.startswith("---"):
            continue
        rows.append(line.split())
    return rows, ""


def _pdftotext(pdf_path: str) -> tuple[str, str]:
    try:
        out = subprocess.check_output(["pdftotext", pdf_path, "-"], stderr=subprocess.DEVNULL,
                                      text=True, timeout=10)
        return out, ""
    except Exception as exc:  # noqa: BLE001
        return "", str(exc)


def check_export(ck: Checks, spec: dict, png_path: str, pdf_path: str, meta: dict) -> None:
    from PIL import Image
    if not os.path.exists(png_path):
        ck.fail("png_exists", "PNG 未生成", "导出")
        return
    with Image.open(png_path) as im:
        px = list(im.size)
    exp = meta.get("expected_px")
    if exp and px != exp:
        ck.fail("png_size", f"PNG {px} ≠ 期望 {exp}（viewBox {meta.get('viewBox')} × {meta.get('dpi')}dpi）", "导出")
    else:
        ck.ok("png_size", f"PNG {px}px，与 viewBox/DPI 换算一致", "导出")
    dpi_meta = None
    try:
        with Image.open(png_path) as im2:
            dpi_meta = im2.info.get("dpi")
    except Exception:  # noqa: BLE001
        dpi_meta = None
    want = float(meta.get("dpi") or 300)
    if dpi_meta:
        got = float(dpi_meta[0])
        if got + 0.5 < want:
            ck.fail("png_dpi", f"PNG 元数据 {got:.0f} dpi < 要求的 {want:.0f} dpi", "导出")
        else:
            ck.ok("png_dpi", f"PNG 元数据 {got:.0f} dpi", "导出")
    else:
        ck.warn("png_dpi", "PNG 无 dpi 元数据，仅像素尺寸满足换算", "导出")

    # PNG 物理尺寸：像素 / DPI 应回到声明的物理宽高。
    width_mm = float(meta.get("width_mm") or 180.0)
    dpi_eff = float(dpi_meta[0]) if dpi_meta else want
    actual_w_mm = px[0] / dpi_eff * 25.4 if dpi_eff else 0
    view = re.findall(r"[-\d.]+", str(meta.get("viewBox") or ""))
    aspect = (float(view[3]) / float(view[2])) if len(view) >= 4 and float(view[2]) else px[1] / px[0]
    actual_h_mm = px[1] / dpi_eff * 25.4 if dpi_eff else 0
    expected_h_mm = width_mm * aspect
    if dpi_meta and (abs(actual_w_mm - width_mm) > 0.6 or abs(actual_h_mm - expected_h_mm) > 0.6):
        ck.fail("png_physical", f"PNG 物理尺寸 {actual_w_mm:.2f}×{actual_h_mm:.2f} mm ≠ 期望 {width_mm:.2f}×{expected_h_mm:.2f} mm", "导出")
    else:
        ck.ok("png_physical", f"PNG 物理尺寸 {actual_w_mm:.2f}×{actual_h_mm:.2f} mm（{width_mm:.0f} mm 宽）", "导出")

    if not os.path.exists(pdf_path) or os.path.getsize(pdf_path) == 0:
        ck.fail("pdf_exists", "PDF 未生成或为空", "导出")
        ck.fail("pdf_valid", "PDF 不存在，无法检查文件结构", "导出")
    else:
        size = os.path.getsize(pdf_path)
        ck.ok("pdf_exists", f"PDF {size} B，渲染器 {meta.get('renderer')}，模式 {meta.get('pdf_mode')}", "导出")
        with open(pdf_path, "rb") as fh:
            data = fh.read()
        head, tail = data[:1024], data[-2048:]
        pages = len(re.findall(rb"/Type\s*/Page\b", data))
        if size < 1000 or not head.startswith(b"%PDF-") or b"%%EOF" not in tail or pages < 1:
            ck.fail("pdf_valid", f"PDF 结构不合法：{size} B，header={head[:8]!r}，pages={pages}", "导出")
        else:
            ck.ok("pdf_valid", f"PDF 头/尾合法，至少 {pages} 页，{size} B", "导出")

        info = _pdfinfo(pdf_path)
        page = info.get("Page size") or ""
        m = re.search(r"([\d.]+)\s*x\s*([\d.]+)\s*pts", page)
        if not m:
            ck.fail("pdf_page_size", f"pdfinfo 无法解析页面尺寸: {page!r}", "导出")
        else:
            pw, ph = float(m.group(1)) / 72 * 25.4, float(m.group(2)) / 72 * 25.4
            expected_h_mm = width_mm * aspect
            if abs(pw - width_mm) > 0.8 or abs(ph - expected_h_mm) > 0.8:
                ck.fail("pdf_page_size", f"PDF 页面 {pw:.2f}×{ph:.2f} mm ≠ 期望 {width_mm:.2f}×{expected_h_mm:.2f} mm", "导出")
            else:
                ck.ok("pdf_page_size", f"PDF 页面 {pw:.2f}×{ph:.2f} mm，与画布/物理宽一致", "导出")

        fonts, ferr = _pdffonts(pdf_path)
        if ferr:
            ck.warn("pdf_fonts", f"pdffonts 不可用/失败: {ferr}", "导出")
        elif not fonts:
            ck.fail("pdf_fonts", "PDF 没有字体对象，文本层可能缺失", "导出")
        else:
            not_emb = []
            for r in fonts:
                emb = next((t for t in r if t in ("yes", "no")), "")
                if emb != "yes":
                    not_emb.append(r[0])
            if not_emb:
                ck.fail("pdf_fonts", f"字体未嵌入: {', '.join(not_emb[:5])}", "导出")
            else:
                ck.ok("pdf_fonts", f"{len(fonts)} 个字体均嵌入", "导出")

        text, terr = _pdftotext(pdf_path)
        if terr:
            ck.warn("pdf_text", f"pdftotext 不可用/失败: {terr}", "导出")
        elif not text.strip():
            ck.fail("pdf_text", "PDF 没有可提取文字层", "导出")
        else:
            probe = (spec.get("figure") or {}).get("title") or spec.get("caption") or ""
            if not probe and spec.get("entities"):
                probe = spec["entities"][0].get("label", "")
            if probe and norm(probe) not in norm(text):
                ck.fail("pdf_text", f"PDF 文本层缺少关键文字: {probe[:40]!r}", "导出")
            else:
                ck.ok("pdf_text", f"PDF 文本层可提取，含关键文字 {probe[:30]!r}", "导出")


def verify(spec: dict, svg_text: str, material: str, png_path: str, pdf_path: str, meta: dict) -> dict:
    ck = Checks()
    check_structure(ck, spec, svg_text)
    check_render_closure(ck, spec, svg_text)
    check_source_binding(ck, spec, svg_text, material)
    check_entities(ck, spec, material)
    check_semantic_spans(ck, spec, material)
    check_type_evidence(ck, spec, material)
    check_relations(ck, spec)
    check_values(ck, spec, material)
    check_cell_trace(ck, spec, material)
    check_data_geometry(ck, spec, svg_text)
    check_legend(ck, spec, svg_text)
    check_annotations(ck, spec, svg_text)
    check_layout(ck, spec, svg_text)
    check_bbox_canvas(ck, svg_text)
    check_color_and_stroke(ck, svg_text, pdf_path)
    check_export(ck, spec, png_path, pdf_path, meta)
    return {"checks": ck.items, "summary": ck.summary}


def render_report(spec: dict, result: dict, meta: dict) -> str:
    chk = result["checks"]
    s = result["summary"]
    lines = [f"# 核验报告：{spec.get('case_id', '')}", ""]
    kind = {"workorder_relation": "关系描述工作单", "manuscript_caption": "文献图注/正文",
            "data_table": "数据表"}.get(spec.get("material_type"), spec.get("material_type"))
    lines += [
        f"- 材料：`{spec.get('material', {}).get('path') or '(内联文本)'}`，类型判定 **{kind}**，共 {spec.get('material', {}).get('lines')} 行",
        f"- 渲染：{meta.get('renderer')}（{meta.get('pdf_mode')} PDF），{meta.get('dpi')} dpi，"
        f"物理宽 {meta.get('width_mm')} mm，PNG {meta.get('png_px')}",
        f"- 结论：**pass {s['pass']} / warn {s['warn']} / fail {s['fail']}**",
        "",
    ]

    lines += ["## 1. 实体清单", ""]
    if spec.get("entities"):
        lines += ["| ID | 名称（canonical） | 类型 | 置信 | 粒度备选 | 来源行 | 原文 |",
                  "|---|---|---|---|---|---|---|"]
        for e in spec["entities"]:
            q = (e["source"]["quote"] or "").replace("|", "\\|")
            alts = "；".join(f"{a['label']}（{a['reason']}）" for a in e.get("alternatives", [])) or "—"
            lines.append(f"| {e['id']} | {e['label']} | {e['type']} | {e.get('certainty', 'direct')} | "
                         f"{alts} | L{e['source']['line']} | {q[:50]} |")
    else:
        lines.append("数据表案例，无实体。")
    lines.append("")

    lines += ["## 2. 关系清单", ""]
    if spec.get("relations"):
        lines += ["| ID | from → to | 类型 | 原动词 | 方向依据 | 来源行 | 置信 |",
                  "|---|---|---|---|---|---|---|"]
        for r in spec["relations"]:
            q = (r["source"]["quote"] or "").replace("|", "\\|")
            arrow = {"normal": "→", "inhibition": "⊣", "none": "—"}.get(r["arrow"], "?")
            lines.append(f"| {r['id']} | {r['from']} {arrow} {r['to']} | {r['type']} | {r['verb']} | "
                         f"{q[:50]} | L{r['source']['line']} | {r.get('certainty', 'direct')} |")
    else:
        lines.append("未识别出关系。" if spec.get("material_type") != "data_table" else "数据表案例，无关系。")
    lines.append("")

    lines += ["## 3. 数值与单位", ""]
    table = (spec.get("data") or {}).get("table") or {}
    if table.get("columns"):
        units = table.get("units") or {}
        cols = "、".join(f"{c}（{units.get(c) or '无单位'}）" for c in table["columns"])
        lines += [f"列与单位：{cols}", "",
                  "| 行号 | " + " | ".join(table["columns"]) + " |",
                  "|---" * (len(table["columns"]) + 1) + "|"]
        lm = table.get("line_map") or []
        for ri, row in enumerate(table["rows"]):
            lines.append(f"| L{lm[ri] if ri < len(lm) else '?'} | " + " | ".join(row) + " |")
    else:
        lines.append("本案例无数据表。")
    lines.append("")

    lines += ["## 4. 图例映射", ""]
    if spec.get("legend"):
        lines += ["**图中实际使用（drawn）**", "",
                  "| 类别 | 颜色 | 标记 | 图元/数据条数 |", "|---|---|---|---|"]
        for i in spec["legend"]:
            lines.append(f"| {i['label']} | `{i['color']}` | {i['marker']} | {i['count']} |")
        for key, title in (("legend_by_category", "按类别口径（legend_by_category）"),
                           ("legend_by_series", "按系列口径（legend_by_series）")):
            items = spec.get(key) or []
            if not items:
                continue
            same = [(i["key"], i["color"]) for i in items] == [(i["key"], i["color"]) for i in spec["legend"]]
            lines += ["", f"**{title}**" + ("（与 drawn 一致）" if same else ""), "",
                      "| 键 | 颜色 | 条数 |", "|---|---|---|"]
            for i in items:
                lines.append(f"| {i['label']} | `{i['color']}` | {i['count']} |")
    else:
        lines.append("无图例。")
    lines.append("")

    lines += ["## 5. 语义、数值与图例检查", ""]
    lines += ["| 检查 | 结果 | 说明 |", "|---|---|---|"]
    for c in chk:
        if c["group"] in ("实体", "关系", "数值", "图例", "general"):
            mark = {"pass": "通过", "warn": "告警", "fail": "失败"}[c["status"]]
            lines.append(f"| {c['id']} | {mark} | {c['detail']} |")
    lines.append("")

    lines += ["## 5a. 排版与导出检查", ""]
    lines += ["| 检查 | 结果 | 说明 |", "|---|---|---|"]
    for c in chk:
        if c["group"] in ("排版", "导出", "标注"):
            mark = {"pass": "通过", "warn": "告警", "fail": "失败"}[c["status"]]
            lines.append(f"| {c['id']} | {mark} | {c['detail']} |")
    lines.append("")

    dropped = [m for m in spec.get("missing", []) if str(m.get("field", "")).startswith("entity:")]
    lines += ["## 5b. 材料提到但未画出", ""]
    if dropped:
        lines += ["| 实体 | 原因 | 置信 |", "|---|---|---|"]
        for m in dropped:
            lines.append(f"| {m['field'].split(':', 1)[1]} | {m.get('reason', '')} | {m.get('certainty', 'undetermined')} |")
    else:
        lines.append("无：材料中识别到的实体均已画出或从未被识别为实体。")
    lines.append("")

    fails = [c for c in chk if c["status"] == "fail"]
    warns = [c for c in chk if c["status"] == "warn"]
    lines += ["## 6. 未通过项", ""]
    if fails:
        for c in fails:
            lines.append(f"- **FAIL** `{c['id']}`（{c['group']}）：{c['detail']}")
    else:
        lines.append("无 FAIL。")
    if warns:
        for c in warns:
            lines.append(f"- WARN `{c['id']}`（{c['group']}）：{c['detail']}")
    lines.append("")
    lines += [
        "## 7. 方法与限制", "",
        f"- 渲染链路：SVG → {meta.get('renderer')} → PNG/PDF；PDF 模式 `{meta.get('pdf_mode')}`。",
        "- 本报告只核对「图上元素能否回到材料」，不判断生物学结论是否正确。",
        "- 本报告由 independent_verify.py 读取 spec/SVG/PNG/PDF 独立核对；实体/关系/数值/图例/导出检查不复用生成器的布局结果。",
        "- bbox 用 Noto 实际字体度量与最终 SVG 图元坐标复算；实体重叠、文字溢出、PDF 头/尾/页数均为独立检查。",
    ]
    if meta.get("fallback_reason"):
        lines.append(f"- 已退化到内置渲染器：{meta['fallback_reason']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--svg", required=True)
    ap.add_argument("--png", required=True)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--material", required=True)
    ap.add_argument("--meta", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    spec = json.load(open(args.spec, encoding="utf-8"))
    svg_text = open(args.svg, encoding="utf-8").read()
    material = open(args.material, encoding="utf-8").read()
    meta = json.load(open(args.meta, encoding="utf-8")) if args.meta and os.path.exists(args.meta) else {}
    res = verify(spec, svg_text, material, args.png, args.pdf, meta)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(render_report(spec, res, meta))
    if args.json:
        json.dump(res, open(args.json, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(res["summary"], ensure_ascii=False))
    return 0 if res["summary"]["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
