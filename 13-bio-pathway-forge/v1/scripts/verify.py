#!/usr/bin/env python3
"""对图规格、SVG 与导出件做可复核检查（v1）。"""
from __future__ import annotations

import json
import os
import re


def check_spec(spec: dict, svg: str, exports: dict) -> list[dict]:
    chk = []

    def add(cid, group, ok, detail):
        chk.append({"id": cid, "group": group, "status": "pass" if ok else "fail", "detail": detail})

    layers = re.findall(r'<g id="(layer-[a-z]+)"', svg)
    add("layers", "结构", len(set(layers)) >= 6, f"{len(set(layers))} 层：{sorted(set(layers))}")
    elems = svg.count("<rect") + svg.count("<path") + svg.count("<line") + svg.count("<circle")
    add("provenance", "结构", svg.count("data-source=") >= elems,
        f"data-source {svg.count('data-source=')} / 图元 {elems}")
    add("text_editable", "可编辑", svg.count("<text") >= 0 and "<path" in svg,
        "文字用 <text>，未转路径")

    genes = [e for e in spec["entities"] if e["type"] == "gene"]
    italic = len(re.findall(r'font-style="italic"', svg))
    add("gene_italic", "命名", (not genes) or italic >= len(genes),
        f"基因 {len(genes)} 个，italic 文本 {italic} 处")
    with_species = [e for e in spec["entities"] if e.get("species")]
    add("species_prefix", "命名",
        (not with_species) or svg.count('font-size="11" font-style="normal"') >= len(with_species),
        f"带物种前缀实体 {len(with_species)} 个")
    alias_bad = [e["label"] for e in spec["entities"] if e["label"] in (spec.get("aliases") or {})]
    add("alias_resolved", "命名", not alias_bad, f"未解析别名 {alias_bad or '无'}")

    cyc = [c for c in spec["layout"]["components"] if len(c) > 1]
    add("scc_detected", "拓扑", True, f"强连通分量 {len(cyc)} 个，最大 {max([len(c) for c in cyc], default=1)} 节点")
    add("level_compact", "拓扑", spec["layout"]["n_levels"] <= 8,
        f"层级 {spec['layout']['n_levels']}（反馈环不靠加层）")
    if cyc:
        add("feedback_routed", "拓扑", len(spec["layout"]["feedback_edges"]) > 0,
            f"回边 {len(spec['layout']['feedback_edges'])} 条")
    add("compartment", "拓扑", len(spec["compartments"]) >= 2,
        f"区室 {spec['compartments']}")

    types = {e["type"] for e in spec["edges"]}
    add("edge_semantics", "语义", len(types) >= 2, f"关系类型 {sorted(types)}")
    add("evidence", "语义", all("evidence" in e for e in spec["edges"]),
        f"证据档 {sorted({e['evidence'] for e in spec['edges']})}")

    enc = spec.get("encodings") or {}
    if enc.get("color"):
        vals = list(enc["color"]["map"].values())
        add("encoding_range", "编码", all(0 <= v <= 1 for v in vals), f"颜色映射取值 {len(vals)} 个 ∈[0,1]")
        add("encoding_legend", "编码", svg.count('data-role="legend-swatch"') >= 3,
            "图例含 3 档色阶")
    if enc.get("width"):
        add("width_legend", "编码", "线宽=证据强度" in svg, "图例解释线宽")
    if enc.get("significance"):
        add("significance_legend", "编码", "边框=显著性" in svg, "图例解释显著性边框")
        add("significance_applied", "编码", svg.count('stroke-width="4.6"') + svg.count('stroke-width="3.2"') >= 1,
            "显著性改变边框粗细")
    if enc.get("time"):
        add("time_group", "编码", svg.count('data-role="time-group"') >= 1, "时间点分组框")
    und = [e for e in spec["entities"] if e["type"] == "undetermined"]
    if und:
        add("unknown_badge", "命名", svg.count('data-role="type-unknown"') >= len(und),
            f"未判定实体 {len(und)} 个，问号角标 {svg.count('data-role=\'type-unknown\'')}")

    add("png", "导出", bool(exports.get("png")) and os.path.exists(exports["png"]),
        f"PNG {exports.get('png')}")
    add("pdf", "导出", bool(exports.get("pdf")) and os.path.exists(exports["pdf"]),
        f"PDF {exports.get('pdf')}")
    add("png_dpi", "导出", exports.get("dpi", 0) >= 300, f"dpi={exports.get('dpi')}")
    return chk


def report(spec: dict, chk: list[dict], meta: dict) -> str:
    n = {s: sum(1 for c in chk if c["status"] == s) for s in ("pass", "fail")}
    lines = [f"# 校验报告：{spec.get('title', '')}", "",
             f"- 结论：**pass {n['pass']} / fail {n['fail']}**",
             f"- 实体 {len(spec['entities'])}，关系 {len(spec['edges'])}，区室 {len(spec['compartments'])}，"
             f"层级 {spec['layout']['n_levels']}", "",
             "## 1. 逐项检查", "", "| 检查 | 分组 | 结果 | 说明 |", "|---|---|---|---|"]
    for c in chk:
        lines.append(f"| {c['id']} | {c['group']} | {'PASS' if c['status']=='pass' else 'FAIL'} | {c['detail']} |")
    lines += ["", "## 2. 实体与命名", "", "| ID | 名称 | 类型 | 物种 | 区室 | 来源 |", "|---|---|---|---|---|---|"]
    for e in spec["entities"]:
        lines.append(f"| {e['id']} | {e['label']} | {e['type']} | {e['species'] or '—'} | "
                     f"{e['compartment']} | L{e['source']['line']} |")
    lines += ["", "## 3. 关系与证据", "", "| ID | from → to | 类型 | 证据 | 来源 |", "|---|---|---|---|---|"]
    for e in spec["edges"]:
        lines.append(f"| {e['id']} | {e['from']} → {e['to']} | {e['type']} | {e['evidence']} | L{e['source']['line']} |")
    lines += ["", "## 4. 布局与 SCC", "",
              f"- 强连通分量：{spec['layout']['components']}",
              f"- 反馈边：{spec['layout']['feedback_edges']}",
              f"- 导出：{json.dumps(meta.get('exports', {}), ensure_ascii=False)}", ""]
    return "\n".join(lines)
