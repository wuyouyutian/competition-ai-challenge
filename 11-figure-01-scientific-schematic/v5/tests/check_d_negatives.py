#!/usr/bin/env python3
"""D2：独立 verifier 的硬负例。

每个负例都必须让 independent_verify 产生指定的 FAIL；只统计实际拒绝结果。
"""
from __future__ import annotations

import ast
import copy
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_svg          # noqa: E402
import case_runner        # noqa: E402
import export_assets      # noqa: E402
import parse_material     # noqa: E402
import verify_figure      # noqa: E402

PASS, FAIL = 0, 0
COLORS = ["#2F6DB3", "#C0392B", "#2E8B57", "#8E44AD", "#D68910", "#16788C"]


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def run_case(name: str, tmp: str) -> tuple[dict, dict, str, str]:
    case = os.path.join(ROOT, "examples", f"case{name}.json")
    out = os.path.join(tmp, f"out{name or '_workorder'}")
    work = os.path.join(tmp, f"work{name or '_workorder'}")
    res = case_runner.run(case, out, work)
    spec = json.load(open(os.path.join(work, "spec.json"), encoding="utf-8"))
    material = open(os.path.join(work, "material.txt"), encoding="utf-8").read()
    return res, spec, material, os.path.join(out, "figure.svg")


def render_and_verify(spec: dict, material: str, tmp: str, tag: str, pdf_override: str | None = None):
    svg = build_svg.build(spec)
    d = os.path.join(tmp, f"neg-{tag}")
    os.makedirs(d, exist_ok=True)
    svg_path = os.path.join(d, "figure.svg")
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    meta = export_assets.export(svg_path, d, "figure", int(spec["figure"].get("dpi", 300)), 180)
    pdf = pdf_override or os.path.join(d, "figure.pdf")
    return verify_figure.verify(spec, svg, material, os.path.join(d, "figure.png"), pdf, meta)


def fails(res: dict) -> set[str]:
    return {c["id"] for c in res["checks"] if c["status"] == "fail"}


def make_line_spec(tmp: str) -> tuple[dict, str]:
    d = os.path.join(tmp, "line-base")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "m.csv"), "w", encoding="utf-8").write(
        "x,y\n0,1\n1,3\n2,2\n3,5\n4,4\n")
    case = {"case_id": "line-geom", "material_path": "m.csv", "chart_hint": "bar"}
    cp = os.path.join(d, "case.json")
    json.dump(case, open(cp, "w", encoding="utf-8"))
    spec = parse_material.build_spec(case, cp)
    table = spec["data"]["table"]
    rows = table["rows"]
    cats = [r[0] for r in rows]
    vals = [float(r[1]) for r in rows]
    spec["data"]["chart"] = {"type": "line", "x": "x", "y": "y", "series": "",
                             "categories": cats, "y_label": "y", "y_unit": "",
                             "x_label": "x", "x_unit": "",
                             "domain": {"y_min": 0.0, "y_max": max(vals) * 1.1}}
    spec["legend"] = [{"key": k, "label": k, "color": COLORS[i % len(COLORS)],
                       "marker": "swatch", "count": 1, "line": 2}
                      for i, k in enumerate(cats)]
    spec["legend_by_category"] = list(spec["legend"])
    spec["legend_by_series"] = list(spec["legend"])
    spec["caption"] = "图 1 折线几何负例"
    return spec, open(os.path.join(d, "m.csv"), encoding="utf-8").read()


def make_heat_spec(tmp: str) -> tuple[dict, str]:
    d = os.path.join(tmp, "heat-base")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "m.csv"), "w", encoding="utf-8").write(
        "x,s,y\n0,A,1\n0,B,2\n1,A,3\n1,B,4\n2,A,5\n2,B,6\n")
    case = {"case_id": "heat-geom", "material_path": "m.csv", "chart_hint": "bar"}
    cp = os.path.join(d, "case.json")
    json.dump(case, open(cp, "w", encoding="utf-8"))
    spec = parse_material.build_spec(case, cp)
    table = spec["data"]["table"]
    rows = table["rows"]
    vals = [float(r[2]) for r in rows]
    spec["data"]["chart"] = {"type": "heatmap", "x": "x", "y": "y", "series": "s",
                             "categories": ["0", "1", "2", "A", "B"],
                             "y_label": "y", "y_unit": "", "x_label": "x", "x_unit": "",
                             "domain": {"y_min": 0.0, "y_max": max(vals) * 1.1}}
    spec["legend"] = [{"key": k, "label": k, "color": COLORS[i % len(COLORS)],
                       "marker": "swatch", "count": 1, "line": 2}
                      for i, k in enumerate(spec["data"]["chart"]["categories"])]
    spec["legend_by_category"] = list(spec["legend"])
    spec["legend_by_series"] = list(spec["legend"])
    spec["caption"] = "图 1 热图几何负例"
    return spec, open(os.path.join(d, "m.csv"), encoding="utf-8").read()


def geometry_signature(kind: str, svg: str) -> str:
    if kind == "line":
        return "|".join(re.findall(r'data-role="point"[^>]*data-value="([^"]+)"', svg))
    out = []
    for tag in re.findall(r"<rect[^>]*data-role=\"cell\"[^>]*>", svg):
        value = re.search(r'data-value="([^"]+)"', tag)
        fill = re.search(r'fill="([^"]+)"', tag)
        out.append(f"{value.group(1) if value else '?'}/{fill.group(1) if fill else '?'}")
    return "|".join(out)


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="d2-neg-")
    print(f"[tmp] {tmp}")

    _, spec_w, mat_w, svg_w = run_case("", tmp)
    _, spec_t, mat_t, svg_t = run_case("_chart", tmp)
    _, spec_c, mat_c, svg_c = run_case("_caption", tmp)

    print("[0] 验证器独立性")
    src = open(os.path.join(ROOT, "scripts", "independent_verify.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    forbidden = {"build_svg", "layout_plan", "scene", "parse_material",
                 "export_assets", "semantic_spec", "source_document"}
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    check("independent_verify 不导入生成器模块", not (imported & forbidden),
          str(sorted(imported & forbidden)))

    print("[1] 交换 from/to")
    bad = copy.deepcopy(spec_w)
    r0 = bad["relations"][0]
    r0["from"], r0["to"] = r0["to"], r0["from"]
    ids = fails(render_and_verify(bad, mat_w, tmp, "swap-direction"))
    check("交换 from/to 被 relation_trace 拒绝", "relation_trace" in ids, str(ids))

    print("[2] 交换两个图例颜色")
    bad = copy.deepcopy(spec_w)
    bad["legend"][0]["color"], bad["legend"][1]["color"] = (
        bad["legend"][1]["color"], bad["legend"][0]["color"])
    ids = fails(render_and_verify(bad, mat_w, tmp, "swap-legend-mech"))
    check("机制图交换图例颜色被 legend_color_used 拒绝",
          "legend_color_used" in ids, str(ids))
    bad = copy.deepcopy(spec_t)
    bad["legend"][0]["color"], bad["legend"][1]["color"] = (
        bad["legend"][1]["color"], bad["legend"][0]["color"])
    ids = fails(render_and_verify(bad, mat_t, tmp, "swap-legend-chart"))
    check("图表交换图例颜色被 legend_color_used 拒绝",
          "legend_color_used" in ids, str(ids))

    print("[3] 9 字节假 PDF")
    d = os.path.join(tmp, "pdf-fake")
    os.makedirs(d, exist_ok=True)
    fake = os.path.join(d, "fake.pdf")
    with open(fake, "wb") as fh:
        fh.write(b"fake pdf\n")
    res = render_and_verify(spec_w, mat_w, tmp, "pdf-valid", pdf_override=fake)
    ids = fails(res)
    check("9 字节 PDF 被 pdf_valid 拒绝", "pdf_valid" in ids, str(ids))

    print("[4] 12.4 -> 同行的 3")
    bad = copy.deepcopy(spec_t)
    bad["data"]["table"]["rows"][0][1] = "3"
    ids = fails(render_and_verify(bad, mat_t, tmp, "cell-shift"))
    check("列错位被 cell_trace 拒绝", "cell_trace" in ids, str(ids))

    print("[5] 删除 SourceSpan")
    bad = copy.deepcopy(spec_w)
    bad["entities"][0]["source"].pop("span_id", None)
    ids = fails(render_and_verify(bad, mat_w, tmp, "span-missing"))
    check("缺失 span 被 semantic_spans 拒绝", "semantic_spans" in ids, str(ids))

    print("[6] 折线/热图数据变化必须改变几何")
    for kind, maker in (("line", make_line_spec), ("heatmap", make_heat_spec)):
        spec, material = maker(tmp)
        base_svg = build_svg.build(spec)
        base_sig = geometry_signature(kind, base_svg)
        base_ids = fails(render_and_verify(spec, material, tmp, f"{kind}-base"))
        check(f"{kind} 基线 data_geometry 通过", "data_geometry" not in base_ids, str(base_ids))
        # 只改表值：图必须随之变化，同时独立 verifier 的 cell_trace 会拒绝陈旧的 cell 记录
        bad = copy.deepcopy(spec)
        if kind == "line":
            bad["data"]["table"]["rows"][0][1] = "2.5"
        else:
            bad["data"]["table"]["rows"][0][2] = "7"
        bad_svg = build_svg.build(bad)
        bad_sig = geometry_signature(kind, bad_svg)
        check(f"{kind} 表值变化改变 SVG 几何", base_sig != bad_sig,
              f"{base_sig} vs {bad_sig}")
        ids = fails(render_and_verify(bad, material, tmp, f"{kind}-stale"))
        check(f"{kind} 表值变化与 cell 记录不一致被 cell_trace 拒绝",
              "cell_trace" in ids, str(ids))

    print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
