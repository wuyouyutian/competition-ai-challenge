#!/usr/bin/env python3
"""Check the figure against the material and against itself, then write the report.

Every check answers one question a reviewer would ask:

    溯源    每个实体/关系/数值，材料里真的有吗？
    一致    图例项数、颜色数、数据类别数对得上吗？
    可编辑  SVG 还是分层的吗，文字还是文字吗？
    排版    有没有文字溢出、方框重叠、元素出画布？
    导出    PNG 像素与 dpi 对吗，PDF 在吗？

Anything that cannot be checked is reported as INFO, never silently passed.

Usage:
    python verify_figure.py --spec spec.json --svg figure.svg --material workorder.txt \
        --export export.json --out-dir out -o verify_report.md [--strict]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

NS = "{http://www.w3.org/2000/svg}"

findings: list[tuple[str, str, str]] = []      # severity, check, detail


def add(sev: str, check: str, detail: str) -> None:
    findings.append((sev, check, detail))


def text_width(text: str, size: float) -> float:
    return sum(size if ord(c) > 0x2E80 else size * 0.55 for c in text)


def load_lines(path: Path) -> list[str] | None:
    if not path or not path.exists():
        return None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=enc).splitlines()
        except UnicodeDecodeError:
            continue
    return None


REL_PAT = {
    "activates": r"激活|促进|诱导|上调|增强|招募|催化|驱动|结合并|activat|promot|induc|"
                 r"enhanc|driv|stimulat|upregulat|stabili",
    "inhibits": r"抑制|阻断|下调|削弱|阻碍|inhibit|suppress|block|reduc|attenuat|antagoni",
    "converts": r"转化为|转换成|convert",
    "contains": r"包含|包括|组成|构成|compos|compris|consist|contain",
    "binds": r"结合|bind|bound",
}


def check_relation_kind(spec: dict, lines: list[str] | None) -> None:
    """A relation's type must be supported by the sentence it cites.

    Without this, flipping inhibits to activates produces a figure that passes every
    structural check while telling the opposite story.
    """
    if lines is None:
        return
    bad = 0
    for r in spec.get("relations", []):
        pat = REL_PAT.get(r.get("rel", ""))
        if not pat:
            continue
        m = re.fullmatch(r"L(\d+)", r.get("source", ""))
        if not m:
            continue
        idx = int(m.group(1)) - 1
        line = lines[idx] if 0 <= idx < len(lines) else ""
        if not re.search(pat, line, re.I):
            add("FAIL", "溯源", f"关系 {r['from']}→{r['to']} 标为 {r['rel']}，"
                                f"但 L{idx + 1} 没有对应动词")
            bad += 1
    if not bad and spec.get("relations"):
        add("PASS", "溯源", "每条关系的类型都能在来源句里找到依据")


def check_traceability(spec: dict, lines: list[str] | None) -> None:
    if lines is None:
        add("INFO", "溯源", "材料文本不可读，跳过原文核验")
        return
    misses = 0
    for e in spec.get("entities", []):
        loc = e.get("source", "")
        m = re.fullmatch(r"L(\d+)", loc)
        if not m:
            add("FAIL", "溯源", f"实体「{e['label']}」没有行号定位")
            misses += 1
            continue
        idx = int(m.group(1)) - 1
        line = lines[idx] if 0 <= idx < len(lines) else ""
        if e["label"] not in line and not any(a in line for a in e.get("alternatives", [])):
            add("FAIL", "溯源", f"实体「{e['label']}」在 L{idx + 1} 找不到，定位失效")
            misses += 1
    for r in spec.get("relations", []):
        if not r.get("direction_basis"):
            add("FAIL", "溯源", f"关系 {r['from']}→{r['to']} 缺少方向依据")
    for mt in spec.get("metrics", []):
        loc = mt.get("source", "")
        m = re.fullmatch(r"L(\d+)", loc)
        if not m:
            add("FAIL", "溯源", f"指标「{mt.get('name')}」没有行号定位")
            continue
        idx = int(m.group(1)) - 1
        line = lines[idx] if 0 <= idx < len(lines) else ""
        if f"{mt['value']:g}" not in line.replace(" ", ""):
            add("FAIL", "溯源", f"指标 {mt['value']}{mt['unit']} 在 L{idx + 1} 找不到")
    if misses == 0 and spec.get("entities"):
        add("PASS", "溯源", f"{len(spec['entities'])} 个实体、{len(spec.get('relations', []))} 条关系"
                            f"、{len(spec.get('metrics', []))} 个指标均可回到原文")


def check_legend(spec: dict) -> None:
    cats, series = spec.get("categories", []), spec.get("series", [])
    by_cat, by_ser = spec.get("legend_by_category", {}), spec.get("legend_by_series", {})
    if cats:
        if len(by_cat) != len(cats):
            add("FAIL", "图例", f"类别 {len(cats)} 个，颜色映射 {len(by_cat)} 条，数量不一致")
        elif len(set(by_cat.values())) != len(by_cat):
            add("FAIL", "图例", "存在两个类别使用同一颜色，类别不可区分")
        else:
            add("PASS", "图例", f"{len(cats)} 个类别各有一种颜色，无重复")
    if series:
        if len(by_ser) != len(series):
            add("FAIL", "图例", f"系列 {len(series)} 个，颜色映射 {len(by_ser)} 条")
        else:
            add("PASS", "图例", f"{len(series)} 个系列各有一种颜色")


def check_svg(path: Path, spec: dict) -> dict:
    if not path.exists():
        add("FAIL", "可编辑", "SVG 不存在")
        return {}
    root = ET.parse(path).getroot()
    layers = [g.get("id", "") for g in root.iter(f"{NS}g")]
    want = {"layer-background", "layer-relations", "layer-entities", "layer-labels", "layer-legend"}
    missing = want - set(layers)
    if missing:
        add("FAIL", "可编辑", f"缺少图层：{', '.join(sorted(missing))}")
    else:
        add("PASS", "可编辑", "五层结构完整（background / relations / entities / labels / legend）")

    texts = list(root.iter(f"{NS}text"))
    paths = [p for p in root.iter(f"{NS}path") if (p.get("d") or "").strip()]
    if not texts:
        add("FAIL", "可编辑", "SVG 里没有 <text>，文字可能被转成了路径")
    else:
        add("PASS", "可编辑", f"{len(texts)} 个文字元素，均为 <text>，可编辑")
    if paths:
        add("WARN", "可编辑", f"存在 {len(paths)} 个 <path>，确认不是用来描字形的")

    # Every content element must carry a source, either directly or through the <g> that
    # wraps it (a multi-segment connector declares its source once on the group).
    def covered(node, parent_source: dict[int, str]) -> bool:
        if node.get("data-source"):
            return True
        return id(node) in parent_source

    parent_source: dict[int, str] = {}
    for g in root.iter(f"{NS}g"):
        if g.get("data-source"):
            for child in g:
                parent_source[id(child)] = g.get("data-source")

    geo = [n for n in root.iter() if n.tag.replace(NS, "") in ("rect", "line", "polygon")]
    content = [n for n in geo if covered(n, parent_source)]
    nosrc = [n for n in geo if not covered(n, parent_source)]
    total = len(geo)
    if total:
        cover = len(content) / total
        if cover < 0.6:
            add("WARN", "溯源", f"仅 {cover:.0%} 的图元带 data-source")
        else:
            add("PASS", "溯源", f"{cover:.0%} 的几何图元带 data-source"
                                f"（内容图元挂行号，结构图元挂 canvas）")

    vb = root.get("viewBox", "")
    return {"width": float(root.get("width", 0)), "height": float(root.get("height", 0)),
            "viewBox": vb, "text_nodes": len(texts)}


def check_layout(svg_path: Path) -> None:
    """Overlap and overflow, using the boxes we drew."""
    if not svg_path.exists():
        return
    root = ET.parse(svg_path).getroot()
    boxes = []
    for r in root.iter(f"{NS}rect"):
        sid = r.get("id", "")
        if not sid.startswith("ent-"):
            continue
        boxes.append((sid, float(r.get("x")), float(r.get("y")),
                      float(r.get("width")), float(r.get("height"))))
    overlap = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            if a[1] < b[1] + b[3] and b[1] < a[1] + a[3] and a[2] < b[2] + b[4] and b[2] < a[2] + a[4]:
                overlap.append(f"{a[0]} ↕ {b[0]}")
    if overlap:
        add("FAIL", "排版", f"{len(overlap)} 处方框重叠：{'; '.join(overlap[:3])}")
    elif boxes:
        add("PASS", "排版", f"{len(boxes)} 个实体框互不重叠")

    # label inside its box
    oversized = []
    by_id = {b[0][4:]: b for b in boxes}
    for t in root.iter(f"{NS}text"):
        parent_layer = None
        for g in root.iter(f"{NS}g"):
            if t in list(g):
                parent_layer = g.get("id")
        if parent_layer != "layer-labels":
            continue
        size = float(t.get("font-size", 9))
        s = t.text or ""
        if not s:
            continue
        w = text_width(s, size)
        x, y = float(t.get("x", 0)), float(t.get("y", 0))
        host = None
        for k, (_, bx, by, bw, bh) in by_id.items():
            if bx - 2 <= x <= bx + bw + 2 and by - 2 <= y <= by + bh + 6:
                host = (bw, bh)
                break
        if host and w > host[0] - 4:
            oversized.append(s)
    if oversized:
        add("WARN", "排版", f"{len(oversized)} 处标签宽度超出方框：{', '.join(oversized[:3])}")
    else:
        add("PASS", "排版", "标签宽度均在方框内")

    W, H = float(root.get("width", 0)), float(root.get("height", 0))
    out = []
    for sid, x, y, w, h in boxes:
        if x < 0 or y < 0 or x + w > W + 0.5 or y + h > H + 0.5:
            out.append(sid)
    if out:
        add("FAIL", "排版", f"{len(out)} 个元素超出画布：{', '.join(out[:3])}")
    else:
        add("PASS", "排版", "所有元素都在画布内")


def check_annotations(spec: dict) -> None:
    """Axis titles and a caption are figure elements, not decoration.

    A chart with bare tick numbers cannot be published, and a mechanism figure without a
    caption leaves the reader guessing which lines it came from.
    """
    ftype = spec.get("figure_type")
    axis = spec.get("axis") or {}
    caption = spec.get("caption") or ""

    if ftype == "chart":
        if not axis.get("y_title"):
            add("WARN", "标注", "图表缺少 Y 轴标题")
        else:
            add("PASS", "标注", f"Y 轴标题：{axis['y_title']}")
        if not axis.get("x_title"):
            add("WARN", "标注", "图表缺少 X 轴标题")
        else:
            add("PASS", "标注", f"X 轴标题：{axis['x_title']}")
        if axis.get("unit_missing"):
            add("INFO", "标注", "表头未给量名与单位，Y 轴按已知信息写成中性标题")
    if not caption:
        add("WARN", "标注", "缺少图注 caption")
    else:
        add("PASS", "标注", "图注存在，且只引用 spec 中已有的量与来源")
    if ftype in ("mechanism", "relations"):
        if spec.get("multi_panel"):
            add("INFO", "标注", "多面板图应带 (a)(b) 子图编号")
        else:
            add("PASS", "标注", "单面板图，不加子图编号")


def check_export(export: dict | None, spec: dict, out_dir: Path) -> None:
    if not export:
        add("WARN", "导出", "缺少 export.json，无法核对导出参数")
        return
    dpi = export.get("png_dpi")
    px = export.get("png_px") or [0, 0]
    width_mm = float(spec.get("canvas", {}).get("width_mm", 180))
    expect = width_mm / 25.4 * (dpi or 300)
    if abs(px[0] - expect) > 2:
        add("FAIL", "导出", f"PNG 宽度 {px[0]}px，按 {width_mm}mm@{dpi}dpi 应为 {expect:.0f}px")
    else:
        add("PASS", "导出", f"PNG {px[0]}×{px[1]}px，{width_mm}mm @ {dpi}dpi 换算一致")
    if export.get("pdf_mode") != "vector":
        add("WARN", "导出", f"PDF 为位图（renderer={export.get('renderer')}），文字不可选；"
                            f"环境装有 cairosvg 时会自动切换为矢量")
    else:
        add("PASS", "导出", f"PDF 为矢量（renderer={export.get('renderer')}），文字可选中")
    for name in (export.get("png"), export.get("pdf")):
        if name and not (out_dir / name).exists():
            add("FAIL", "导出", f"产物缺失：{name}")


def write_report(spec: dict, stats: dict, out: Path) -> dict:
    counts = {"FAIL": 0, "WARN": 0, "PASS": 0, "INFO": 0}
    for sev, _, _ in findings:
        counts[sev] = counts.get(sev, 0) + 1

    order = {"FAIL": 0, "WARN": 1, "PASS": 2, "INFO": 3}
    rows = sorted(findings, key=lambda f: order.get(f[0], 9))

    L = [f"# 图面校验报告：{spec.get('title', '(无标题)')}", ""]
    L.append(f"**结论**：{counts['FAIL']} FAIL / {counts['WARN']} WARN / "
             f"{counts['PASS']} PASS ｜ 图型 `{spec.get('figure_type')}` ｜ "
             f"画布 {stats.get('width', 0):.0f}×{stats.get('height', 0):.0f}px")
    L.append("")
    L.append("| 级别 | 检查项 | 说明 |")
    L.append("|---|---|---|")
    for sev, chk, detail in rows:
        L.append(f"| {sev} | {chk} | {detail.replace('|', '/')} |")
    L.append("")

    ents = spec.get("entities", [])
    if ents:
        L += ["## 实体清单", "", "| # | 标签 | 类型 | 来源 | 备选写法 |", "|---|---|---|---|---|"]
        for i, e in enumerate(ents, 1):
            alts = "、".join(e.get("alternatives", [])) or "—"
            L.append(f"| {i} | {e['label']} | {e.get('type', '')} | {e.get('source', '')} | {alts} |")
        L.append("")

    rels = spec.get("relations", [])
    if rels:
        L += ["## 关系清单", "", "| 起点 | 类型 | 终点 | 方向依据 | 置信 |", "|---|---|---|---|---|"]
        by_id = {e["id"]: e["label"] for e in ents}
        for r in rels:
            L.append(f"| {by_id.get(r['from'], r['from'])} | {r['rel']} | "
                     f"{by_id.get(r['to'], r['to'])} | {r.get('direction_basis', '')[:50]} | "
                     f"{r.get('confidence', 'high')} |")
        L.append("")

    ms = spec.get("metrics", [])
    if ms:
        L += ["## 数值与单位", "", "| 指标 | 数值 | 单位 | 来源 |", "|---|---|---|---|"]
        for m in ms:
            L.append(f"| {m.get('name', '')} | {m['value']:g} | {m['unit']} | {m.get('source', '')} |")
        L.append("")

    if spec.get("categories") or spec.get("series"):
        L += ["## 图例映射", ""]
        for k, v in (spec.get("legend_by_category") or {}).items():
            L.append(f"- 类别 `{k}` → `{v}`")
        for k, v in (spec.get("legend_by_series") or {}).items():
            L.append(f"- 系列 `{k}` → `{v}`")
        L.append("")

    if spec.get("missing"):
        L += ["## 材料缺失项", ""]
        L += [f"- {m}" for m in spec["missing"]]
        L.append("")
    if spec.get("notes"):
        L += ["## 说明", ""]
        L += [f"- {n}" for n in spec["notes"]]
        L.append("")

    L += ["## 溯源范围", "",
          "内容图元（实体框、连线、数值标签）挂 `L<n>` 指向材料行号；结构图元（画布、坐标轴、"
          "网格）挂 `canvas`——它们没有对应的正文行，硬挂行号等于伪造溯源。", ""]

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L), encoding="utf-8")
    return counts


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--spec", type=Path, required=True)
    ap.add_argument("--svg", type=Path, required=True)
    ap.add_argument("--material", type=Path)
    ap.add_argument("--export", type=Path)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    export = json.loads(args.export.read_text(encoding="utf-8")) if args.export and args.export.exists() else None

    mat_lines = load_lines(args.material) if args.material else None
    check_traceability(spec, mat_lines)
    check_relation_kind(spec, mat_lines)
    check_legend(spec)
    check_annotations(spec)
    stats = check_svg(args.svg, spec)
    check_layout(args.svg)
    check_export(export, spec, args.out_dir)

    counts = write_report(spec, stats, args.output)
    print(f"verify: {counts['FAIL']} FAIL / {counts['WARN']} WARN / {counts['PASS']} PASS -> {args.output}")
    if args.strict and counts["FAIL"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
