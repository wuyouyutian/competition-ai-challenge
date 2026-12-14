#!/usr/bin/env python3
"""Real checks for the A+ bio-pathway revision.

A check that cannot fail is not a check.  Every assertion below is tied to a
source span, an SVG data attribute, a rendered legend bbox, or an export tool.
Unavailable tools are reported as skipped, never as PASS.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

from PIL import Image

from render_svg import EDGE_COLOR, EVIDENCE_WIDTH, build_legend, lerp


def _add(chk: list[dict], cid: str, group: str, ok: bool | None, detail: str) -> None:
    status = "pass" if ok is True else "fail" if ok is False else "skipped"
    chk.append({"id": cid, "group": group, "status": status, "detail": detail})


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def _run(cmd: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def _source_ok(spec: dict, source_text: str, obj: dict) -> tuple[bool, str]:
    src = obj.get("source") or {}
    line, quote = src.get("line"), src.get("quote", "")
    if not line or not quote:
        return False, "缺 source.line/quote"
    lines = source_text.splitlines()
    if not (1 <= int(line) <= len(lines)):
        return False, f"行号越界 {line}"
    if quote not in lines[int(line) - 1] and quote not in source_text:
        return False, f"quote 不在原文 L{line}"
    return True, f"L{line}"


def check_spec(spec: dict, svg: str, exports: dict, source_text: str = "") -> list[dict]:
    chk: list[dict] = []

    # 1. Structure and provenance
    layers = re.findall(r'<g id="layer-([a-z]+)"', svg)
    _add(chk, "layers", "结构", len(set(layers)) >= 6,
         f"{len(set(layers))} 层：{sorted(set(layers))}")
    entity_ids = {e["id"] for e in spec["entities"]}
    edge_ids = {e["id"] for e in spec["edges"]}
    svg_entities = set(re.findall(r'data-entity="([^"]+)"', svg))
    svg_edges = set(re.findall(r'data-rel="([^"]+)"', svg))
    _add(chk, "svg_entity_provenance", "结构", entity_ids <= svg_entities,
         f"实体 {len(entity_ids)}，SVG 覆盖 {len(entity_ids & svg_entities)}")
    _add(chk, "svg_edge_provenance", "结构", edge_ids <= svg_edges,
         f"边 {len(edge_ids)}，SVG 覆盖 {len(edge_ids & svg_edges)}")

    # 2. Every entity/edge/metric/encoding quote must be verbatim in source.
    if source_text:
        bad = []
        for e in spec["entities"]:
            ok, why = _source_ok(spec, source_text, e)
            if not ok:
                bad.append(f'{e["id"]}:{why}')
            cs = e.get("compartment_source") or {}
            if cs.get("line") and cs.get("quote") and cs["quote"] != "默认 intracellular":
                ok, why = _source_ok(spec, source_text, {"source": cs})
                if not ok:
                    bad.append(f'{e["id"]}:compartment:{why}')
        for e in spec["edges"]:
            ok, why = _source_ok(spec, source_text, e)
            if not ok:
                bad.append(f'{e["id"]}:{why}')
        for label, metrics in (spec.get("metrics") or {}).items():
            for metric in metrics:
                src = (spec.get("metric_sources") or {}).get(label, {}).get(metric)
                if not src:
                    bad.append(f"metric:{label}:{metric}:缺 source")
                    continue
                ok, why = _source_ok(spec, source_text, {"source": src})
                if not ok:
                    bad.append(f"metric:{label}:{metric}:{why}")
        for key, src in (spec.get("encoding_source") or {}).items():
            ok, why = _source_ok(spec, source_text, {"source": src})
            if not ok:
                bad.append(f"encoding:{key}:{why}")
        _add(chk, "source_verbatim", "证据", not bad,
             "实体/边/数值/编码的 quote 均逐字命中" if not bad else f"未命中 {bad[:6]}")
    else:
        _add(chk, "source_verbatim", "证据", None, "未提供源文本，无法做逐字校验")

    # 3. Compartment: every entity has a valid compartment, and SVG agrees.
    valid_zones = {"extracellular", "membrane", "intracellular", "nucleus"}
    bad_zone = [e["id"] for e in spec["entities"] if e.get("compartment") not in valid_zones]
    _add(chk, "compartment_known", "拓扑", not bad_zone, f"非法区室 {bad_zone}")
    svg_comp = dict(re.findall(r'data-entity="([^"]+)"[^>]*data-compartment="([^"]+)"', svg))
    mism = [e["id"] for e in spec["entities"]
            if svg_comp.get(e["id"]) not in (None, e.get("compartment"))]
    _add(chk, "compartment_render_match", "拓扑", not mism,
         "SVG 区室与 spec 一致" if not mism else f"不一致 {mism[:8]}")
    conflicts = spec.get("compartment_conflicts") or []
    _add(chk, "compartment_conflict_free", "拓扑", not conflicts,
         "无区室冲突" if not conflicts else f"冲突 {[c.get('label') for c in conflicts]}")

    # 4. SCC / feedback: no hard-coded True.
    cyc = [c for c in spec["layout"]["components"] if len(c) > 1]
    if cyc:
        _add(chk, "scc_detected", "拓扑", True,
             f"检测到 {len(cyc)} 个强连通分量，最大 {max(len(c) for c in cyc)} 节点")
        _add(chk, "feedback_routed", "拓扑", bool(spec["layout"]["feedback_edges"]),
             f"回边 {spec['layout']['feedback_edges']}")
    else:
        _add(chk, "scc_detected", "拓扑", None, "无环，SCC 不适用")
        _add(chk, "feedback_routed", "拓扑", None, "无环，回边不适用")
    _add(chk, "level_compact", "拓扑", spec["layout"]["n_levels"] <= 8,
         f"层级 {spec['layout']['n_levels']}")

    # 5. Edge semantics and source verb:
    types = {e["type"] for e in spec["edges"]}
    _add(chk, "edge_semantics", "语义", len(types) >= 2, f"关系类型 {sorted(types)}")
    bad_verb = [e["id"] for e in spec["edges"]
                if e.get("verb") and e["verb"] not in (e.get("source", {}).get("quote", ""))]
    _add(chk, "edge_verb_in_source", "语义", not bad_verb,
         "关系动词可在来源行找到" if not bad_verb else f"缺失 {bad_verb}")
    _add(chk, "evidence", "语义", all("evidence" in e for e in spec["edges"]),
         f"证据档 {sorted({e['evidence'] for e in spec['edges']})}")

    # 6. Encodings have sources.
    enc_sources = spec.get("encoding_source") or {}
    missing_enc = [k for k in (spec.get("encodings") or {}) if k not in enc_sources]
    _add(chk, "encoding_source", "编码", not missing_enc,
         "每个编码声明有来源" if not missing_enc else f"缺来源 {missing_enc}")

    # 7. Legend bbox and colour/width consistency.
    m = re.search(r'data-legend-bbox="([\d.]+),([\d.]+),([\d.]+),([\d.]+)"', svg)
    if m:
        x0, y0, x1, y1 = map(float, m.groups())
        wm = re.search(r'width="(\d+)" height="(\d+)"', svg)
        W, H = (float(wm.group(1)), float(wm.group(2))) if wm else (1200, 840)
        _add(chk, "legend_in_canvas", "图例", x0 >= 0 and y0 >= 0 and x1 <= W and y1 <= H,
             f"bbox=({x0:g},{y0:g},{x1:g},{y1:g}) canvas={W:g}x{H:g}")
    else:
        _add(chk, "legend_in_canvas", "图例", False, "找不到 data-legend-bbox")

    items = spec.get("legend_items") or build_legend(spec)
    svg_items = {}
    for tag in re.findall(r"<[^>]*data-legend-key=\"[^\"]+\"[^>]*>", svg):
        key = re.search(r'data-legend-key="([^"]+)"', tag)
        if key:
            svg_items[key.group(1)] = tag
    missing_items = [it["key"] for it in items if it["key"] not in svg_items]
    _add(chk, "legend_items_present", "图例", not missing_items,
         "图例项齐全" if not missing_items else f"缺 {missing_items}")
    color_bad = []
    for it in items:
        tag = svg_items.get(it["key"], "")
        if it["kind"] == "edge":
            if f'data-legend-color="{it["color"]}"' not in tag:
                color_bad.append(it["key"])
        elif it["kind"] == "color":
            if f'data-legend-color="{it["color"]}"' not in tag:
                color_bad.append(it["key"])
        elif it["kind"] == "width":
            if f'data-legend-width="{it["line_width"]}"' not in tag:
                color_bad.append(it["key"])
    _add(chk, "legend_color_width_match", "图例", not color_bad,
         "图例色/线宽与图面一致" if not color_bad else f"不一致 {color_bad}")

    # Actual edge colours and evidence widths must match the same tables.
    style_bad = []
    for tag in re.findall(r"<path[^>]*data-rel-type=\"[^\"]+\"[^>]*>", svg):
        t = re.search(r'data-rel-type="([^"]+)"', tag)
        e = re.search(r'data-evidence="([^"]+)"', tag)
        c = re.search(r'stroke="(#[0-9A-Fa-f]{6})"', tag)
        w = re.search(r'stroke-width="([^"]+)"', tag)
        if t and c and c.group(1) != EDGE_COLOR.get(t.group(1)):
            style_bad.append(t.group(1) + ":color")
        if e and w and abs(float(w.group(1)) - EVIDENCE_WIDTH.get(e.group(1), 2.2)) > 0.01:
            style_bad.append(e.group(1) + ":width")
    _add(chk, "edge_style_match", "编码", not style_bad,
         "边颜色/线宽与图例一致" if not style_bad else f"不一致 {style_bad[:8]}")

    # 8. Export checks: real tools, skipped is not pass.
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
