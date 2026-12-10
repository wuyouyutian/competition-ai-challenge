#!/usr/bin/env python3
"""跑一个案例：材料 → spec → SVG → PNG/PDF → result.json + 校验报告。"""
from __future__ import annotations

import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from export_assets import export  # noqa: E402
from parse_case import load as load_spec  # noqa: E402
from render_svg import save as save_svg  # noqa: E402
from verify import check_spec, report  # noqa: E402


def read_case(case_path: str) -> tuple[dict, str]:
    with open(case_path, encoding="utf-8") as fh:
        case = json.load(fh)
    text = case.get("material_text", "")
    if not text and case.get("material_path"):
        p = case["material_path"]
        if not os.path.isabs(p):
            p = os.path.join(os.path.dirname(os.path.abspath(case_path)), p)
        with open(p, encoding="utf-8") as fh:
            text = fh.read()
    return case, text


def run(case_path: str, out_dir: str) -> dict:
    case, text = read_case(case_path)
    os.makedirs(out_dir, exist_ok=True)
    from parse_case import parse_material
    spec = parse_material(text)
    spec["case_id"] = case.get("case_id", "case")
    spec["material"] = {"path": case.get("material_path", ""), "chars": len(text)}

    svg_path = os.path.join(out_dir, "figure.svg")
    save_svg(spec, svg_path)
    svg = open(svg_path, encoding="utf-8").read()
    meta = {"dpi": int(case.get("dpi", 300)), "width_mm": float(case.get("width_mm", 180))}
    exp = export(svg_path, out_dir, stem="figure", dpi=meta["dpi"], width_mm=meta["width_mm"])
    exports = {"png": os.path.join(out_dir, "figure.png"), "pdf": os.path.join(out_dir, "figure.pdf"),
               "dpi": exp.get("dpi", meta["dpi"]), "renderer": exp.get("renderer")}
    chk = check_spec(spec, svg, exports)
    fails = [c for c in chk if c["status"] == "fail"]
    spec_path = os.path.join(out_dir, "spec.json")
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "verify_report.md"), "w", encoding="utf-8") as fh:
        fh.write(report(spec, chk, {"exports": exports}))

    status = "success" if not fails and not spec["missing"] else "partial"
    result = {
        "case_id": spec["case_id"], "status": status,
        "figure": {"svg": svg_path, "png": exports["png"], "pdf": exports["pdf"]},
        "counts": {"entities": len(spec["entities"]), "edges": len(spec["edges"]),
                   "compartments": spec["compartments"], "levels": spec["layout"]["n_levels"],
                   "feedback_edges": spec["layout"]["feedback_edges"]},
        "encodings": spec.get("encodings", {}),
        "checks": {"pass": len(chk) - len(fails), "fail": len(fails), "items": chk},
        "sources": [{"id": e["id"], "line": e["source"]["line"]} for e in spec["entities"]],
        "uncertainty": spec["missing"],
        "exports": exports,
    }
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    return result


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    res = run(a.case, a.out)
    print(json.dumps({"case_id": res["case_id"], "status": res["status"],
                      "pass": res["checks"]["pass"], "fail": res["checks"]["fail"]},
                     ensure_ascii=False))
    return 0 if res["checks"]["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
