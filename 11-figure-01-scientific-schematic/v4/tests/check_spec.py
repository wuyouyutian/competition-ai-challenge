#!/usr/bin/env python3
"""规格与负例测试。

正例：三份示例各自跑通，0 FAIL。
负例（必须被判错）：
  1. 材料里没有的实体
  2. 抑制改成促进
  3. 图例颜色数与数据类别数不一致
  4. 数值与源表不符
  5. SVG 文字必须用 <text>，PNG 尺寸必须与 viewBox/DPI 一致
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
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


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def run_case(name: str, tmp: str) -> tuple[dict, str, dict]:
    case_path = os.path.join(ROOT, "examples", f"case{name}.json")
    out = os.path.join(tmp, f"out{name or '_workorder'}")
    work = os.path.join(tmp, f"work{name or '_workorder'}")
    res = case_runner.run(case_path, out, work)
    spec = json.load(open(os.path.join(work, "spec.json"), encoding="utf-8"))
    material = open(os.path.join(work, "material.txt"), encoding="utf-8").read()
    return res, material, spec


def verify_spec(spec: dict, material: str, tmp: str, tag: str) -> dict:
    svg = build_svg.build(spec)
    d = os.path.join(tmp, f"neg-{tag}")
    os.makedirs(d, exist_ok=True)
    svg_path = os.path.join(d, "figure.svg")
    open(svg_path, "w", encoding="utf-8").write(svg)
    meta = export_assets.export(svg_path, d, "figure", int(spec["figure"].get("dpi", 300)))
    return verify_figure.verify(spec, svg, material,
                                os.path.join(d, "figure.png"),
                                os.path.join(d, "figure.pdf"), meta)


def failed_ids(res: dict) -> list[str]:
    return [c["id"] for c in res["checks"] if c["status"] == "fail"]


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="figtest-")
    print(f"[tmp] {tmp}")

    print("\n[1] 三份示例正例")
    results = {}
    for name in ("", "_caption", "_chart"):
        res, material, spec = run_case(name, tmp)
        key = name or "_workorder"
        results[key] = (res, material, spec)
        check(f"case{name} run_status", res["run_status"] in ("success", "partial"), res["run_status"])
        check(f"case{name} 0 FAIL", res["checks_summary"]["fail"] == 0,
              json.dumps(res["checks_summary"], ensure_ascii=False))
        check(f"case{name} 三件套齐全",
              all(os.path.exists(res["artifacts"][k]) for k in ("svg", "png", "pdf")))

    res_w, mat_w, spec_w = results["_workorder"]
    res_c, mat_c, spec_c = results["_caption"]
    res_t, mat_t, spec_t = results["_chart"]

    print("\n[2] 负例 1：材料里没有的实体")
    bad = copy.deepcopy(spec_w)
    bad["entities"][0]["label"] = "不存在的蛋白X"
    bad["entities"][0]["source"]["quote"] = bad["entities"][0]["source"]["quote"]
    ids = failed_ids(verify_spec(bad, mat_w, tmp, "ghost"))
    check("ghost entity 被判错", "entity_trace" in ids, str(ids))

    print("\n[3] 负例 2：抑制改成促进")
    bad = copy.deepcopy(spec_w)
    inh = next(r for r in bad["relations"] if r["type"] == "inhibition")
    inh["type"], inh["arrow"] = "activation", "normal"
    ids = failed_ids(verify_spec(bad, mat_w, tmp, "flip"))
    check("方向翻转被判错", "relation_trace" in ids, str(ids))

    print("\n[4] 负例 3：图例颜色数与数据类别数不一致")
    bad = copy.deepcopy(spec_t)
    bad["legend"] = bad["legend"][:2]          # 4 类数据只留 2 个图例
    ids = failed_ids(verify_spec(bad, mat_t, tmp, "legend"))
    check("图例缺类被判错", "legend_category_match" in ids, str(ids))
    bad2 = copy.deepcopy(spec_t)
    bad2["legend"][0]["color"] = bad2["legend"][1]["color"]
    ids2 = failed_ids(verify_spec(bad2, mat_t, tmp, "legendcolor"))
    check("图例颜色重复被判错", "legend_unique_color" in ids2, str(ids2))

    print("\n[5] 负例 4：数值与源表不符")
    bad = copy.deepcopy(spec_t)
    bad["data"]["table"]["rows"][0][1] = "99.9"
    ids = failed_ids(verify_spec(bad, mat_t, tmp, "value"))
    check("数值篡改被判错", "value_trace" in ids, str(ids))

    print("\n[6] SVG/PNG 硬断言")
    svg_text = open(res_w["artifacts"]["svg"], encoding="utf-8").read()
    check("SVG 含 <text>", "<text" in svg_text)
    check("无 path 承载文字", 'data-role="text' not in svg_text)
    from PIL import Image
    with Image.open(res_w["artifacts"]["png"]) as im:
        px = list(im.size)
    vb = [float(x) for x in spec_w["figure"]["viewBox"].split()[2:]]
    mm = float(spec_w["figure"].get("physical_width_mm") or 180)
    w_px = int(round(mm / 25.4 * 300))
    exp = [w_px, int(round(vb[1] * w_px / vb[0]))]
    check("PNG 尺寸 = 180mm×300dpi", px == exp, f"{px} vs {exp}")

    print("\n[6b] 两套图例口径")
    for key, (res, _mat, spec) in results.items():
        by_cat = spec.get("legend_by_category") or []
        by_ser = spec.get("legend_by_series") or []
        check(f"{key} 双图例存在", bool(by_cat) and bool(by_ser), f"{len(by_cat)}/{len(by_ser)}")
        drawn = {(i["key"], i["color"]) for i in spec.get("legend", [])}
        cats = {(i["key"], i["color"]) for i in by_cat}
        check(f"{key} by_category 与 drawn 一致", drawn == cats, f"{drawn} vs {cats}")

    print("\n[6c] 标注：轴标题、单位、图注")
    res_ch, mat_ch, spec_ch = results["_chart"]
    svg_ch = open(res_ch["artifacts"]["svg"], encoding="utf-8").read()
    check("图表有图注", 'data-role="caption"' in svg_ch)
    ch = spec_ch["data"]["chart"]
    check("图表 Y 轴名与单位齐全", bool(ch.get("y_label")) and bool(ch.get("y_unit")),
          f"{ch.get('y_label')}/{ch.get('y_unit')}")
    check("图表 X 轴名存在", bool(ch.get("x_label")), str(ch.get("x_label")))
    bad = copy.deepcopy(spec_ch)
    bad["caption"] = ""
    bad["data"]["chart"]["y_label"] = ""
    bad["data"]["chart"]["x_label"] = ""
    res_bad = verify_spec(bad, mat_ch, tmp, "nocap")
    ids = [c["id"] for c in res_bad["checks"] if c["status"] == "warn"]
    check("缺图注被判 WARN", "caption_present" in ids, str(ids))
    check("缺轴标题被判 WARN", "axis_titles" in ids, str(ids))

    res_mech, mat_mech, spec_mech = results["_workorder"]
    svg_mech = open(res_mech["artifacts"]["svg"], encoding="utf-8").read()
    check("机制图有图注", 'data-role="caption"' in svg_mech)
    check("机制图图注含行号范围", "L" in (spec_mech.get("caption") or ""), spec_mech.get("caption", ""))
    bad = copy.deepcopy(spec_mech)
    bad["caption"] = ""
    res_bad = verify_spec(bad, mat_mech, tmp, "mecap")
    ids = [c["id"] for c in res_bad["checks"] if c["status"] == "warn"]
    check("机制图缺图注被判 WARN", "caption_present" in ids, str(ids))

    print("\n[7] 图层与溯源")
    import re
    layers = re.findall(r'<g id="(layer-[a-z]+)"', svg_text)
    check("五个图层齐全", len(set(layers)) >= 5, str(sorted(set(layers))))
    check("每个图元有 data-source", svg_text.count("data-source=") >= svg_text.count("<rect") + svg_text.count("<path"))
    n_ent = len(spec_w["entities"])
    check("实体数 >= 6", n_ent >= 6, str(n_ent))
    check("关系数 >= 6", len(spec_w["relations"]) >= 6, str(len(spec_w["relations"])))

    print("\n[8] 结果契约")
    rj = json.load(open(res_w["artifacts"]["spec"].replace("spec.json", "result.json"), encoding="utf-8")) \
        if os.path.exists(res_w["artifacts"]["spec"].replace("spec.json", "result.json")) else None
    if rj is None:
        rj = json.load(open(os.path.join(os.path.dirname(res_w["artifacts"]["svg"]), "result.json"), encoding="utf-8"))
    for key in ("case_id", "artifacts", "evidence", "run_status", "notes"):
        check(f"result.json 含 {key}", key in rj)
    check("evidence 每条带 locator",
          all("locator" in e and "line" in e["locator"] for e in rj["evidence"]))
    check("run_status 合法", rj["run_status"] in ("success", "partial", "undetermined"))

    print("\n[9] /input 兜底扫描")
    import shutil
    scan_dir = os.path.join(tmp, "scan")
    os.makedirs(scan_dir, exist_ok=True)
    open(os.path.join(scan_dir, "case.json"), "w", encoding="utf-8").write(
        '{"case_id":"scan","payload":{"unknown_key":"x"}}')
    for src, want in (("workorder_relation.txt", "workorder_relation"),
                      ("caption_figure3.txt", "manuscript_caption"),
                      ("chart_data.csv", "data_table")):
        for f in os.listdir(scan_dir):
            if f != "case.json":
                os.remove(os.path.join(scan_dir, f))
        shutil.copy(os.path.join(ROOT, "examples", src), scan_dir)
        import case_runner as cr
        out = os.path.join(tmp, "scan-out")
        work = os.path.join(tmp, "scan-work")
        res = cr.run(os.path.join(scan_dir, "case.json"), out, work)
        spec = json.load(open(os.path.join(work, "spec.json"), encoding="utf-8"))
        check(f"扫描识别 {src}", spec["material_type"] == want,
              f"{spec['material_type']} != {want}")

    print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
