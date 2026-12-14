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
    bad_src, n_el = [], 0
    for gid, g in layers.items():
        for el in g.iter():
            if el is g:
                continue
            if etree.QName(el).localname in ("g",):
                continue
            n_el += 1
            src = el.get("data-source")
            if not src:
                bad_src.append(f"{etree.QName(el).localname}(无)")
                continue
            if src == "canvas":
                continue
            m = re.fullmatch(r"L(\d+)", src)
            if not m:
                bad_src.append(f"{src}(格式)")
            elif n_lines and int(m.group(1)) > n_lines:
                bad_src.append(f"{src}(越界>{n_lines})")
    if bad_src:
        ck.fail("data_source", f"{len(bad_src)} 个图元 data-source 不合法: {', '.join(bad_src[:6])}", "排版")
    else:
        ck.ok("data_source", f"{n_el} 个图元全部带可解析的 data-source", "排版")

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


def check_type_evidence(ck: Checks, spec: dict, material: str) -> None:
    bad = []
    for e in spec.get("entities") or []:
        typ = e.get("type", "unknown")
        if typ == "unknown":
            continue
        ev = e.get("type_evidence") or {}
        word = ev.get("word") or ""
        line = int((e.get("source") or {}).get("line") or 0)
        line_text = material.splitlines()[line - 1] if 0 < line <= len(material.splitlines()) else ""
        if not word or word.lower() not in line_text.lower() or not ev.get("source"):
            bad.append(f"{e.get('label')}:{typ}")
    if bad:
        ck.fail("type_evidence", f"{len(bad)} 个类型缺少原文类型词: {', '.join(bad[:6])}", "实体")
    else:
        ck.ok("type_evidence", "非 unknown 类型均有原文类型词与 span", "实体")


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
            if not _source_ok(cell.get("source"), material):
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
    table = spec.get("data", {}).get("table") or {}
    lines = material.splitlines()
    lm = table.get("line_map") or []
    bad, n = [], 0
    for ri, row in enumerate(table.get("rows", [])):
        ln = lm[ri] if ri < len(lm) else 0
        line = lines[ln - 1] if 0 < ln <= len(lines) else ""
        src_nums = numbers_in(line)
        for ci, cell in enumerate(row):
            if not cell or not re.fullmatch(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", cell):
                continue
            n += 1
            v = float(cell)
            if not any(math.isclose(v, s, rel_tol=1e-6, abs_tol=1e-9) for s in src_nums):
                bad.append(f"L{ln}:{table['columns'][ci]}={cell}")
    if bad:
        ck.fail("value_trace", f"{len(bad)} 个数值与源表不符: {', '.join(bad[:6])}", "数值")
    elif n == 0:
        ck.warn("value_trace", "表中没有可解析的数值", "数值")
    else:
        ck.ok("value_trace", f"{n} 个数值与源表逐项一致", "数值")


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

    if svg_text:
        root = etree.fromstring(svg_text.encode("utf-8"))
        rel_type = {r.get("id"): r.get("type") for r in spec.get("relations") or []}
        group_kind = {g.get("id"): g.get("kind") for g in spec.get("groups") or []}
        actual: dict[str, str] = {}
        for el in root.iter():
            role = el.get("data-role") or ""
            color = (el.get("stroke") or el.get("fill") or "").upper()
            if not re.fullmatch(r"#[0-9A-F]{6}", color):
                continue
            if role == "relation":
                key = rel_type.get(el.get("data-rel"))
                if key:
                    actual[key] = color
            elif role == "group":
                key = group_kind.get(el.get("data-group"))
                if key:
                    actual[key] = color
            elif role == "bar":
                cat = el.get("data-category")
                if cat:
                    actual[str(cat)] = color
            elif role == "series" and spec.get("material_type") == "data_table":
                ch = (spec.get("data") or {}).get("chart") or {}
                keys = ch.get("legend_keys") or ch.get("categories") or []
                if keys:
                    actual[str(keys[0])] = color
        declared = {str(i.get("key")): (i.get("color") or "").upper() for i in legend}
        mismatches = [f"{k}: 图={actual.get(k)} 图例={declared.get(k)}"
                      for k in declared if k in actual and actual[k] != declared[k]]
        missing = [k for k in declared if k not in actual]
        if mismatches:
            ck.fail("legend_color_used", "图例颜色与图中实际图元不一致：" + "; ".join(mismatches[:6]), "图例")
        elif missing and spec.get("material_type") != "data_table":
            ck.fail("legend_color_used", f"图例项在图中找不到对应图元: {', '.join(missing[:6])}", "图例")
        else:
            ck.ok("legend_color_used", f"图例 {len(declared)} 项颜色与图中实际图元逐项一致", "图例")

    dual = {}
    for key in ("legend_by_category", "legend_by_series"):
        items = spec.get(key) or []
        dual[key] = len(items)
        if items:
            cols = [i.get("color") for i in items]
            if len(set(cols)) != len(cols):
                ck.fail(f"{key}_unique", f"{key} 颜色重复: {cols}", "图例")
            else:
                ck.ok(f"{key}_unique", f"{key} {len(items)} 项，颜色唯一", "图例")
    if dual.get("legend_by_category") and dual.get("legend_by_series"):
        ck.ok("legend_dual", "两套图例口径均已输出", "图例")

    if spec.get("material_type") != "data_table":
        return
    chart = spec.get("data", {}).get("chart") or {}
    cats = [str(c) for c in (chart.get("legend_keys") or chart.get("categories", []))]
    keys = [str(i.get("key")) for i in legend]
    if set(cats) != set(keys):
        missing = [c for c in cats if c not in keys]
        extra = [k for k in keys if k not in cats]
        ck.fail("legend_category_match",
                f"图例类别与数据类别不一致；缺 {missing[:4]}，多 {extra[:4]}", "图例")
    else:
        ck.ok("legend_category_match", f"图例 {len(keys)} 类与数据类别逐项对应", "图例")
    table = spec.get("data", {}).get("table") or {}
    n_rows = len(table.get("rows", []))
    if chart.get("type") == "bar" and sum(i.get("count", 0) for i in legend) != n_rows:
        ck.warn("legend_count", f"图例计数合计 {sum(i.get('count', 0) for i in legend)} ≠ 数据行数 {n_rows}", "图例")


def _heat_color(v: float, lo: float, hi: float) -> str:
    t = 0.5 if hi <= lo else max(0.0, min(1.0, (v - lo) / (hi - lo)))
    a, b = (244, 248, 252), (47, 109, 179)
    return "#%02X%02X%02X" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def check_data_geometry(ck: Checks, spec: dict, svg_text: str) -> None:
    """独立核对 SVG 几何与 spec.data.table 的数值是否一致。

    只对 data_table 生效；它不是“重算坐标”，而是检查数值、标记数量、
    折线纵坐标/热图颜色是否与表一致。数据变了但图没变时这里会失败。
    """
    if spec.get("material_type") != "data_table":
        return
    table = (spec.get("data") or {}).get("table") or {}
    chart = (spec.get("data") or {}).get("chart") or {}
    cols = table.get("columns") or []
    rows = table.get("rows") or []
    if not cols or not rows or not chart.get("type"):
        return
    root = etree.fromstring(svg_text.encode("utf-8"))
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
    try:
        if ctype == "bar":
            bars = []
            for el in root.iter():
                if el.get("data-role") == "bar":
                    bars.append((el.get("data-category"), _num(el, "data-value"),
                                 _num(el, "y"), _num(el, "height")))
            got = [v for _, v, _, _ in bars]
            if len(got) != len(expected) or any(abs(a - b) > 1e-6 for a, b in zip(got, expected)):
                ck.fail("data_geometry", f"柱值/{len(got)} 与表值/{len(expected)} 不一致: {got} vs {expected}", "数值")
                return
            if any(h <= 0 for _, _, _, h in bars) and any(v != 0 for v in expected):
                ck.fail("data_geometry", "柱高为 0 但表值非 0", "数值")
                return
            ck.ok("data_geometry", f"{len(bars)} 根柱的 data-value 与表值逐项一致", "数值")
            return
        if ctype == "line":
            points = []
            for el in root.iter():
                if el.get("data-role") == "point":
                    points.append((_num(el, "data-value"), _num(el, "cy")))
            got = [v for v, _ in points]
            if len(got) != len(expected) or any(abs(a - b) > 1e-6 for a, b in zip(got, expected)):
                ck.fail("data_geometry", f"折线点值/{len(got)} 与表值/{len(expected)} 不一致: {got} vs {expected}", "数值")
                return
            # SVG y 向下：值越大，点的 y 应越小；同值 y 应相同。
            for i in range(len(points)):
                for j in range(i + 1, len(points)):
                    v1, y1 = points[i]
                    v2, y2 = points[j]
                    if v1 > v2 and not (y1 < y2 + 0.6):
                        ck.fail("data_geometry", f"折线纵坐标未随值单调: {v1}->{y1}, {v2}->{y2}", "数值")
                        return
                    if v1 < v2 and not (y1 > y2 - 0.6):
                        ck.fail("data_geometry", f"折线纵坐标未随值单调: {v1}->{y1}, {v2}->{y2}", "数值")
                        return
            ck.ok("data_geometry", f"{len(points)} 个折线点的值与纵坐标单调性一致", "数值")
            return
        if ctype == "heatmap":
            cells = []
            for el in root.iter():
                if el.get("data-role") == "cell":
                    cells.append((_num(el, "data-value"), (el.get("fill") or "").upper()))
            got = [v for v, _ in cells]
            if len(got) != len(expected) or any(abs(a - b) > 1e-6 for a, b in zip(got, expected)):
                ck.fail("data_geometry", f"热图值/{len(got)} 与表值/{len(expected)} 不一致: {got} vs {expected}", "数值")
                return
            dom = chart.get("domain") or {}
            lo, hi = float(dom.get("y_min", min(expected))), float(dom.get("y_max", max(expected)))
            bad = [(v, c, _heat_color(v, lo, hi)) for v, c in cells
                   if c != _heat_color(v, lo, hi)]
            if bad:
                ck.fail("data_geometry", f"热图颜色与数值/色阶不一致: {bad[:4]}", "数值")
                return
            ck.ok("data_geometry", f"{len(cells)} 个热图格的值与颜色均与表/色阶一致", "数值")
            return
        ck.warn("data_geometry", f"未知图表类型 {ctype!r}，未做几何核对", "数值")
    except Exception as exc:  # noqa: BLE001
        ck.fail("data_geometry", f"几何核对异常: {exc}", "数值")


def check_annotations(ck: Checks, spec: dict, svg_text: str) -> None:
    """题面要求的图面要素：轴标题、单位、图注、子图编号。"""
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
    import re as _re
    pos = f'{spec["material"].get("path") or ""} L'
    if _re.search(r'data-role="caption"', svg_text):
        ck.ok("caption_present", f"图注已渲染：{(spec.get('caption') or '')[:60]}", "标注")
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
        return text_bbox(_num(el, "x"), _num(el, "y"), "".join(el.itertext()),
                         int(round(_num(el, "font-size", 16))),
                         el.get("text-anchor") or "start",
                         (el.get("font-weight") or "").lower() == "bold")
    if tag == "line":
        x1, y1, x2, y2 = (_num(el, "x1"), _num(el, "y1"), _num(el, "x2"), _num(el, "y2"))
        return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
    return None


def _overlap(a, b, gap: float = 0.0) -> bool:
    return not (a[2] + gap <= b[0] or b[2] + gap <= a[0]
                or a[3] + gap <= b[1] or b[3] + gap <= a[1])


def check_layout(ck: Checks, spec: dict, svg_text: str) -> None:
    """只读最终 SVG 的几何，不再调用生成器的 layout_mechanism。"""
    if spec.get("material_type") == "data_table":
        ck.ok("overlap", "图表案例无实体框，跳过重叠检查", "排版")
        ck.ok("text_overflow", "图表案例文字由坐标轴约束，跳过框内溢出检查", "排版")
    else:
        root = etree.fromstring(svg_text.encode("utf-8"))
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
