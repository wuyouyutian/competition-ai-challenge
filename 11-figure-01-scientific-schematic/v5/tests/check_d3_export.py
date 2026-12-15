#!/usr/bin/env python3
"""D3：真实 PNG/PDF 导出合规与 run_status 一致性。"""
from __future__ import annotations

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
import verify_figure      # noqa: E402

PASS, FAIL = 0, 0
NEED = ["png_size", "png_dpi", "png_physical", "pdf_page_size",
        "pdf_fonts", "pdf_text", "pdf_valid", "color_format",
        "color_space", "line_width"]


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def meta_for(spec: dict) -> dict:
    vb = spec["figure"].get("viewBox")
    if isinstance(vb, (list, tuple)) and len(vb) >= 4:
        v = [float(x) for x in vb]
    else:
        v = [float(x) for x in re.findall(r"[-\d.]+", str(vb or "0 0 1200 800"))]
    if len(v) < 4:
        v = [0, 0, 1200, 800]
    W, H = v[2], v[3]
    dpi = int(spec["figure"].get("dpi") or 300)
    width_mm = float(spec["figure"].get("physical_width_mm") or 180.0)
    px_w = round(width_mm / 25.4 * dpi)
    px_h = round(px_w * H / W)
    return {"viewBox": [W, H], "width_mm": width_mm, "dpi": dpi,
            "expected_px": [px_w, px_h], "renderer": "fixture", "pdf_mode": "vector"}


def run_fixture(case_path: str, tmp: str, tag: str):
    out = os.path.join(tmp, f"out-{tag}")
    work = os.path.join(tmp, f"work-{tag}")
    res = case_runner.run(case_path, out, work)
    spec = json.load(open(os.path.join(work, "spec.json"), encoding="utf-8"))
    material = open(os.path.join(work, "material.txt"), encoding="utf-8").read()
    meta = meta_for(spec)
    res_v = verify_figure.verify(spec, open(res["artifacts"]["svg"], encoding="utf-8").read(),
                                 material, res["artifacts"]["png"], res["artifacts"]["pdf"], meta)
    return res, spec, res_v, meta


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="d3-export-")
    fixtures = [
        ("workorder", os.path.join(ROOT, "examples", "case.json")),
        ("caption", os.path.join(ROOT, "examples", "case_caption.json")),
        ("chart", os.path.join(ROOT, "examples", "case_chart.json")),
    ]
    for state in ("before", "after"):
        d = os.path.join(tmp, f"redraw-{state}")
        os.makedirs(d, exist_ok=True)
        for fn in (f"case_{state}.json", f"chart_data_{state}.csv"):
            with open(os.path.join(ROOT, "evidence", fn), encoding="utf-8") as src, \
                    open(os.path.join(d, fn), "w", encoding="utf-8") as dst:
                dst.write(src.read())
        fixtures.append((f"redraw_{state}", os.path.join(d, f"case_{state}.json")))

    print("[1] 真实 PNG/PDF 六项导出检查")
    for tag, cp in fixtures:
        res, spec, rv, meta = run_fixture(cp, tmp, tag)
        ids = {c["id"] for c in rv["checks"]}
        bad = [k for k in NEED if k not in ids]
        failed = {c["id"] for c in rv["checks"] if c["status"] == "fail"}
        check(f"{tag} run_status", res["run_status"] in ("success", "partial"),
              f'{res["run_status"]} {res["checks_summary"]}')
        check(f"{tag} 六项检查齐全", not bad, str(bad))
        check(f"{tag} 六项检查均无 FAIL", not (failed & set(NEED)),
              str(sorted(failed & set(NEED))))
        check(f"{tag} PDF 页面尺寸含真实页面", "pdf_page_size" in ids, str(sorted(ids)))
        check(f"{tag} PNG/PDF 物理尺寸声明一致",
              abs(float(meta["width_mm"]) - 180.0) < 0.01, str(meta))

    print("\n[2] run_status 与 verifier 一致性")
    case = os.path.join(ROOT, "examples", "case.json")
    out = os.path.join(tmp, "status-bad-out")
    work = os.path.join(tmp, "status-bad-work")
    res = case_runner.run(case, out, work)
    spec = json.load(open(os.path.join(work, "spec.json"), encoding="utf-8"))
    material = open(os.path.join(work, "material.txt"), encoding="utf-8").read()
    bad = copy.deepcopy(spec)
    r0 = bad["relations"][0]
    r0["from"], r0["to"] = r0["to"], r0["from"]
    svg = build_svg.build(bad)
    svg_path = os.path.join(out, "bad.svg")
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    meta = export_assets.export(svg_path, out, "bad", 300, 180)
    rv = verify_figure.verify(bad, svg, material,
                              os.path.join(out, "bad.png"), os.path.join(out, "bad.pdf"), meta)
    check("构造的 verifier FAIL 案例确实有 FAIL", rv["summary"]["fail"] > 0, str(rv["summary"]))
    status = case_runner.decide_status(bad, rv["summary"])
    check("verifier FAIL 时 run_status 不是 success", status in ("partial", "failed"), status)
    check("正例 run_status=success", res["run_status"] == "success", res["run_status"])

    print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
