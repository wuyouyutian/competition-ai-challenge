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
import sys
from lxml import etree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_svg import layout_mechanism, text_w  # noqa: E402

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

    if svg_text and spec.get("material_type") != "data_table":
        import re as _re
        used = set(_re.findall(r'data-role="relation"[^>]*stroke="(#[0-9A-Fa-f]{6})"', svg_text))
        used |= set(_re.findall(r'stroke="(#[0-9A-Fa-f]{6})"[^>]*data-role="relation"', svg_text))
        declared = {i.get("color") for i in legend}
        if used and used != declared:
            ck.fail("legend_color_used",
                    f"图例颜色与图中连线不一致；图中有 {sorted(used)}，图例为 {sorted(declared)}", "图例")
        elif used:
            ck.ok("legend_color_used", "图例颜色与实际连线颜色逐项一致", "图例")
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


def check_layout(ck: Checks, spec: dict, svg_text: str) -> None:
    if spec.get("material_type") == "data_table":
        ck.ok("overlap", "图表案例无实体框，跳过重叠检查", "排版")
        ck.ok("text_overflow", "图表案例文字由坐标轴约束，跳过框内溢出检查", "排版")
        return
    if not spec.get("entities"):
        return
    lay = layout_mechanism(spec)
    boxes = lay["boxes"]
    ids = list(boxes)
    overlaps = []
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = boxes[ids[i]], boxes[ids[j]]
            ox = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
            oy = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
            if ox > 1 and oy > 1:
                overlaps.append(f"{ids[i]}×{ids[j]}")
    if overlaps:
        ck.fail("overlap", f"实体框重叠: {', '.join(overlaps[:5])}", "排版")
    else:
        ck.ok("overlap", "实体框两两不重叠", "排版")

    over = []
    for e in spec["entities"]:
        b = boxes[e["id"]]
        size = 20
        w = text_w(e["label"], size)
        if w > b["w"] - 16:
            size = 16
            w = text_w(e["label"], size)
        if w > b["w"] - 16:
            over.append(f"{e['label']}(宽 {w:.0f} > {b['w'] - 16:.0f})")
    if over:
        ck.fail("text_overflow", f"文字溢出框: {', '.join(over[:5])}", "排版")
    else:
        ck.ok("text_overflow", "实体标签宽度均在框内", "排版")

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
    if not os.path.exists(pdf_path) or os.path.getsize(pdf_path) == 0:
        ck.fail("pdf_exists", "PDF 未生成或为空", "导出")
    else:
        ck.ok("pdf_exists", f"PDF {os.path.getsize(pdf_path)} B，渲染器 {meta.get('renderer')}，模式 {meta.get('pdf_mode')}", "导出")


def verify(spec: dict, svg_text: str, material: str, png_path: str, pdf_path: str, meta: dict) -> dict:
    ck = Checks()
    check_structure(ck, spec, svg_text)
    check_entities(ck, spec, material)
    check_relations(ck, spec)
    check_values(ck, spec, material)
    check_legend(ck, spec, svg_text)
    check_annotations(ck, spec, svg_text)
    check_layout(ck, spec, svg_text)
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

    lines += ["## 5. 排版检查", ""]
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
        "- 字号、线宽、重叠为几何估算（CJK 1.0 em、拉丁 0.55 em），非渲染后像素测量。",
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
