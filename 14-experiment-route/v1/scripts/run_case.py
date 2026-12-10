#!/usr/bin/env python3
"""案例入口：解析 → SVG → PNG/PDF → 校验 → result.json。"""
from __future__ import annotations
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from export_assets import export  # noqa: E402
from parse_process import build  # noqa: E402
from render_flow import save as save_svg  # noqa: E402
from verify_process import check, report  # noqa: E402


def run(case_path: str, out_dir: str) -> dict:
    case = json.load(open(case_path, encoding="utf-8"))
    mat = case["material_path"]
    mat = mat if os.path.isabs(mat) else os.path.join(os.path.dirname(os.path.abspath(case_path)), mat)
    text = open(mat, encoding="utf-8").read()
    spec = build(text, case.get("case_id", "case"))
    spec["title"] = next((ln.strip() for ln in text.splitlines() if ln.strip()), "步骤流程")
    os.makedirs(out_dir, exist_ok=True)
    svg_path = os.path.join(out_dir, "flow.svg")
    save_svg(spec, svg_path)
    exp = export(svg_path, out_dir, stem="flow", dpi=int(case.get("dpi", 300)),
                 width_mm=float(case.get("width_mm", 180)))
    exports = {"png": os.path.join(out_dir, "flow.png"), "pdf": os.path.join(out_dir, "flow.pdf"),
               "dpi": exp.get("dpi", 300), "renderer": exp.get("renderer")}
    chk = check(spec, text)
    fails = [c for c in chk if c["status"] == "fail"]
    json.dump(spec, open(os.path.join(out_dir, "process_spec.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    open(os.path.join(out_dir, "verify_report.md"), "w", encoding="utf-8").write(report(spec, chk))
    result = {"case_id": spec["case_id"], "status": "success" if not fails else "partial",
              "figure": {"svg": svg_path, "png": exports["png"], "pdf": exports["pdf"]},
              "steps": len(spec["steps"]), "edges": len(spec["edges"]),
              "checks": {"pass": len(chk) - len(fails), "fail": len(fails), "items": chk},
              "missing": spec["missing"], "exports": exports}
    json.dump(result, open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return result


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    r = run(a.case, a.out)
    print(json.dumps({"case_id": r["case_id"], "status": r["status"],
                      "pass": r["checks"]["pass"], "fail": r["checks"]["fail"]}, ensure_ascii=False))
    return 0 if r["checks"]["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
