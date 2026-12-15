#!/usr/bin/env python3
"""P1 hard negatives: each required mutation must fail a named check ID.

Also verifies the positive baseline has pass > 0 and carries the fixed P1 check ID set.
"""
from __future__ import annotations

import copy
import json
import os
import re
import sys
import tempfile
from lxml import etree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_svg          # noqa: E402
import export_assets      # noqa: E402
import parse_material     # noqa: E402
import verify_figure      # noqa: E402

PASS = FAIL = 0
REQUIRED_MECH = {
    "entity_render", "entity_label_render", "entity_type_render",
    "relation_render", "group_render", "legend_render", "legend_label_render",
    "legend_dual_claim", "semantic_attrs", "canvas_forbidden", "source_binding",
    "relation_source_binding", "group_source_binding", "legend_source_binding",
    "type_evidence", "legend_color_used", "legend_data_mapping", "legend_marker_match",
    "overlap", "text_overflow",
}
REQUIRED_CHART = {
    "legend_render", "legend_label_render", "legend_dual_claim", "semantic_attrs",
    "canvas_forbidden", "cell_quote_binding", "value_source_binding", "data_geometry",
    "axis_ticks", "x_axis_ticks", "axis_render", "legend_color_used",
    "legend_data_mapping", "legend_marker_match", "overlap", "text_overflow",
    "source_binding", "legend_source_binding",
}
REQUIRED_IDS = REQUIRED_MECH | REQUIRED_CHART


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def make_case(case_path: str, tmp: str, tag: str):
    case = json.load(open(case_path, encoding="utf-8"))
    out = os.path.join(tmp, f"out-{tag}")
    work = os.path.join(tmp, f"work-{tag}")
    os.makedirs(out, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    spec = parse_material.build_spec(case, case_path)
    mat_path, inline = parse_material.resolve_material(case, os.path.dirname(os.path.abspath(case_path)))
    material = inline
    if mat_path:
        material = parse_material.read_material(mat_path)[0]
    elif not material:
        material = case.get("material_text") or ""
    svg = build_svg.build(spec)
    svg_path = os.path.join(out, "figure.svg")
    open(svg_path, "w", encoding="utf-8").write(svg)
    meta = export_assets.export(svg_path, out, "figure", int(spec["figure"].get("dpi", 300)),
                                float(spec["figure"].get("physical_width_mm") or 180.0))
    return spec, material, svg, out, meta


def verify(spec, material, svg, out, meta):
    return verify_figure.verify(spec, svg, material,
                                os.path.join(out, "figure.png"),
                                os.path.join(out, "figure.pdf"), meta)


def fail_ids(res):
    return {c["id"] for c in res["checks"] if c["status"] == "fail"}


def root_of(svg):
    return etree.fromstring(svg.encode("utf-8"))


def dump(root):
    return etree.tostring(root, encoding="unicode")


def remove_els(pred):
    def _fn(root):
        for el in list(root.iter()):
            if pred(el):
                parent = el.getparent()
                if parent is not None:
                    parent.remove(el)
    return _fn


def mutate_svg(svg, fn):
    root = root_of(svg)
    fn(root)
    return dump(root)


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="v5-neg-")
    spec_w, mat_w, svg_w, out_w, meta_w = make_case(os.path.join(ROOT, "examples", "case.json"), tmp, "workorder")
    spec_c, mat_c, svg_c, out_c, meta_c = make_case(os.path.join(ROOT, "examples", "case_caption.json"), tmp, "caption")
    spec_t, mat_t, svg_t, out_t, meta_t = make_case(os.path.join(ROOT, "examples", "case_chart.json"), tmp, "chart")

    print("[0] positive baselines: required IDs and pass > 0")
    for tag, (sp, mat, svg, out, meta) in {
        "workorder": (spec_w, mat_w, svg_w, out_w, meta_w),
        "caption": (spec_c, mat_c, svg_c, out_c, meta_c),
        "chart": (spec_t, mat_t, svg_t, out_t, meta_t),
    }.items():
        res = verify(sp, mat, svg, out, meta)
        ids = {c["id"] for c in res["checks"]}
        check(f"{tag} pass > 0", res["summary"]["pass"] > 0, str(res["summary"]))
        req = REQUIRED_CHART if tag == "chart" else REQUIRED_MECH
        check(f"{tag} required check IDs present", req <= ids, str(sorted(req - ids)))
        check(f"{tag} 0 FAIL baseline", res["summary"]["fail"] == 0, json.dumps(res["summary"], ensure_ascii=False))
        skip = [c for c in res["checks"] if "跳过" in c["detail"] and c["id"] in ("overlap", "text_overflow")]
        check(f"{tag} no skipped overlap/text_overflow", not skip, str(skip))

    print("[1] delete entity")
    bad = mutate_svg(svg_w, remove_els(lambda el: el.get("data-entity") == "E1"))
    ids = fail_ids(verify(spec_w, mat_w, bad, out_w, meta_w))
    check("删除 entity 被 entity_render 拒绝", "entity_render" in ids, str(sorted(ids)))

    print("[2] delete relation")
    bad = mutate_svg(svg_w, remove_els(lambda el: el.get("data-role") == "relation" and el.get("data-rel") == "R1"))
    ids = fail_ids(verify(spec_w, mat_w, bad, out_w, meta_w))
    check("删除 relation 被 relation_render 拒绝", "relation_render" in ids, str(sorted(ids)))

    print("[3] delete bar")
    bad = mutate_svg(svg_t, remove_els(lambda el: el.get("data-role") == "bar" and el.get("data-category") == "对照"))
    ids = fail_ids(verify(spec_t, mat_t, bad, out_t, meta_t))
    check("删除 bar 被 data_geometry 拒绝", "data_geometry" in ids, str(sorted(ids)))

    print("[4] wrong data-source")
    def wrong_src(r):
        el = next(el for el in r.iter() if el.get("data-role") == "bar")
        el.set("data-source", "L1")
    bad = mutate_svg(svg_t, wrong_src)
    ids = fail_ids(verify(spec_t, mat_t, bad, out_t, meta_t))
    check("错误 data-source 被 value_source_binding 拒绝", "value_source_binding" in ids, str(sorted(ids)))
    check("错误 data-source 不再被范围检查放过", any(x in ids for x in ("value_source_binding", "source_binding")), str(sorted(ids)))

    print("[5] canvas spoof")
    def canvas_spoof(r):
        el = next(el for el in r.iter() if el.get("data-role") == "entity" and el.get("data-entity") == "E1")
        el.set("data-source", "canvas")
    bad = mutate_svg(svg_w, canvas_spoof)
    ids = fail_ids(verify(spec_w, mat_w, bad, out_w, meta_w))
    check("canvas 伪装被 canvas_forbidden 拒绝", "canvas_forbidden" in ids, str(sorted(ids)))

    print("[6] cell value != source.quote")
    bad_spec = copy.deepcopy(spec_t)
    bad_spec["data"]["table"]["rows"][0][1] = "3"
    for cell in bad_spec["data"]["cells"]:
        if cell["row"] == 0 and cell["column"] == "相对表达量":
            cell["value"] = "3"
            # leave source.quote == 12.4
    bad_svg = build_svg.build(bad_spec)
    out_bad = os.path.join(tmp, "cellbad")
    os.makedirs(out_bad, exist_ok=True)
    open(os.path.join(out_bad, "figure.svg"), "w", encoding="utf-8").write(bad_svg)
    meta_bad = export_assets.export(os.path.join(out_bad, "figure.svg"), out_bad, "figure", 300, 180)
    ids = fail_ids(verify(bad_spec, mat_t, bad_svg, out_bad, meta_bad))
    check("cell value != quote 被 cell_quote_binding 拒绝", "cell_quote_binding" in ids, str(sorted(ids)))
    check("cell value != quote 被 cell_trace/value_trace 拒绝",
          "cell_trace" in ids or "value_trace" in ids, str(sorted(ids)))

    print("[7] wrong bar height")
    def bad_height(r):
        el = next(el for el in r.iter() if el.get("data-role") == "bar")
        el.set("height", "1.0")
    bad = mutate_svg(svg_t, bad_height)
    ids = fail_ids(verify(spec_t, mat_t, bad, out_t, meta_t))
    check("柱高错误被 data_geometry 拒绝", "data_geometry" in ids, str(sorted(ids)))

    print("[8] line geometry / heatmap color")
    line_text = "x,y\n0,1\n1,3\n2,2\n3,5\n4,4\n"
    line_case = os.path.join(tmp, "line_case.json")
    open(line_case, "w", encoding="utf-8").write(json.dumps({"case_id": "line", "material_text": line_text, "chart_hint": "line"}))
    sp_l, mat_l, svg_l, out_l, meta_l = make_case(line_case, tmp, "line")
    res_l = verify(sp_l, mat_l, svg_l, out_l, meta_l)
    check("line inline baseline 0 FAIL", res_l["summary"]["fail"] == 0, str(res_l["summary"]))
    check("line legend_source_binding pass",
          any(c["id"] == "legend_source_binding" and c["status"] == "pass" for c in res_l["checks"]),
          str([c for c in res_l["checks"] if c["id"] == "legend_source_binding"]))
    def bad_line(r):
        el = next(el for el in r.iter() if el.get("data-role") == "point")
        el.set("cy", str(float(el.get("cy")) + 80))
    bad = mutate_svg(svg_l, bad_line)
    ids = fail_ids(verify(sp_l, mat_l, bad, out_l, meta_l))
    check("折线点坐标错误被 data_geometry 拒绝", "data_geometry" in ids, str(sorted(ids)))

    heat_text = "x,s,y\n0,A,1\n0,B,2\n1,A,3\n1,B,4\n2,A,5\n2,B,6\n"
    heat_case = os.path.join(tmp, "heat_case.json")
    open(heat_case, "w", encoding="utf-8").write(json.dumps({"case_id": "heat", "material_text": heat_text, "chart_hint": "heatmap"}))
    sp_h, mat_h, svg_h, out_h, meta_h = make_case(heat_case, tmp, "heat")
    res_h = verify(sp_h, mat_h, svg_h, out_h, meta_h)
    check("heat inline baseline 0 FAIL", res_h["summary"]["fail"] == 0, str(res_h["summary"]))
    check("heat legend_source_binding pass",
          any(c["id"] == "legend_source_binding" and c["status"] == "pass" for c in res_h["checks"]),
          str([c for c in res_h["checks"] if c["id"] == "legend_source_binding"]))
    check("heat colorbar_domain pass",
          any(c["id"] == "colorbar_domain" and c["status"] == "pass" for c in res_h["checks"]),
          str([c for c in res_h["checks"] if c["id"] == "colorbar_domain"]))
    def bad_heat(r):
        el = next(el for el in r.iter() if el.get("data-role") == "cell")
        el.set("fill", "#000000")
    bad = mutate_svg(svg_h, bad_heat)
    ids = fail_ids(verify(sp_h, mat_h, bad, out_h, meta_h))
    check("热图颜色错误被 data_geometry 拒绝", "data_geometry" in ids, str(sorted(ids)))

    print("[9] fake dual legend")
    bad_spec = copy.deepcopy(spec_w)
    bad_spec["legend_by_category"] = [{"key": "fake", "label": "fake", "color": "#111111", "count": 9}]
    bad_spec["legend_by_series"] = [{"key": "fake2", "label": "fake2", "color": "#222222", "count": 8}]
    bad_svg = build_svg.build(bad_spec)
    out_bad = os.path.join(tmp, "dualbad")
    os.makedirs(out_bad, exist_ok=True)
    open(os.path.join(out_bad, "figure.svg"), "w", encoding="utf-8").write(bad_svg)
    meta_bad = export_assets.export(os.path.join(out_bad, "figure.svg"), out_bad, "figure", 300, 180)
    ids = fail_ids(verify(bad_spec, mat_w, bad_svg, out_bad, meta_bad))
    check("伪造双图例被 legend_dual_claim 拒绝", "legend_dual_claim" in ids, str(sorted(ids)))

    print("[10] missing legend mark")
    bad = mutate_svg(svg_w, remove_els(lambda el: el.get("data-role") == "legend-mark" and el.get("data-key") == "activation"))
    ids = fail_ids(verify(spec_w, mat_w, bad, out_w, meta_w))
    check("图例缺键被 legend_render/legend_color_used 拒绝",
          "legend_render" in ids or "legend_color_used" in ids, str(sorted(ids)))

    print("[11] text overflow")
    def overflow(r):
        el = next(el for el in r.iter() if el.get("data-role") == "entity-label" and el.get("data-entity") == "E1")
        el.text = "超长实体标签" * 20
    bad = mutate_svg(svg_w, overflow)
    ids = fail_ids(verify(spec_w, mat_w, bad, out_w, meta_w))
    check("文字溢出被 text_overflow 拒绝", "text_overflow" in ids, str(sorted(ids)))

    print("[12] type evidence span")
    bad_spec = copy.deepcopy(spec_w)
    for e in bad_spec["entities"]:
        if e.get("type") != "unknown" and e.get("type_evidence"):
            e["type_evidence"]["source"]["char_start"] += 1
            e["type_evidence"]["source"]["quote"] = "x"
            break
    bad_svg = build_svg.build(bad_spec)
    out_bad = os.path.join(tmp, "typebad")
    os.makedirs(out_bad, exist_ok=True)
    open(os.path.join(out_bad, "figure.svg"), "w", encoding="utf-8").write(bad_svg)
    meta_bad = export_assets.export(os.path.join(out_bad, "figure.svg"), out_bad, "figure", 300, 180)
    ids = fail_ids(verify(bad_spec, mat_w, bad_svg, out_bad, meta_bad))
    check("类型证据 span 错误被 type_evidence/source_binding 拒绝",
          "type_evidence" in ids or "source_binding" in ids, str(sorted(ids)))

    print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
