#!/usr/bin/env python3
"""Run one bio-pathway case with A+ input, source and export closure."""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from export_assets import export  # noqa: E402
from load_case import CaseInputError, load_case  # noqa: E402
from parse_case import parse_material  # noqa: E402
from render_svg import build_legend, save as save_svg  # noqa: E402
from verify import check_spec, report  # noqa: E402


def read_case(case_path: str) -> tuple[dict, str]:
    case = load_case(case_path)
    return case, case["_normalized"]["text"]


def run(case_path: str, out_dir: str) -> dict:
    case, text = read_case(case_path)
    norm = case["_normalized"]
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    spec = parse_material(text)
    spec["case_id"] = norm["case_id"]
    spec["title"] = norm["title"] or spec.get("title", "")
    spec["material"] = {"source": norm["source"], "path": norm["source_path"],
                        "chars": len(text), "lines": len(text.splitlines())}
    spec["legend_items"] = build_legend(spec)

    svg_path = os.path.join(out_dir, "figure.svg")
    save_svg(spec, svg_path)
    with open(svg_path, encoding="utf-8") as fh:
        svg = fh.read()
    meta = {"dpi": int(case.get("dpi", 300)), "width_mm": float(case.get("width_mm", 180))}
    exp = export(svg_path, out_dir, stem="figure", dpi=meta["dpi"], width_mm=meta["width_mm"])
    exports = {"png": os.path.join(out_dir, "figure.png"),
               "pdf": os.path.join(out_dir, "figure.pdf"),
               "dpi": exp.get("dpi", meta["dpi"]), "renderer": exp.get("renderer")}
    chk = check_spec(spec, svg, exports, text)
    fails = [c for c in chk if c["status"] == "fail"]
    status = "success" if not fails and not spec["missing"] else "partial"
    result = {
        "case_id": spec["case_id"], "status": status, "mode": "bio-pathway",
        "figure": {"svg": svg_path, "png": exports["png"], "pdf": exports["pdf"]},
        "counts": {"entities": len(spec["entities"]), "edges": len(spec["edges"]),
                   "compartments": spec["compartments"], "levels": spec["layout"]["n_levels"],
                   "feedback_edges": spec["layout"]["feedback_edges"]},
        "encodings": spec.get("encodings", {}),
        "checks": {"pass": sum(c["status"] == "pass" for c in chk),
                   "fail": len(fails),
                   "skipped": sum(c["status"] == "skipped" for c in chk),
                   "items": chk},
        "sources": {
            "entities": [{"id": e["id"], **e.get("source", {}),
                          "compartment_source": e.get("compartment_source", {})}
                         for e in spec["entities"]],
            "edges": [{"id": e["id"], **e.get("source", {})} for e in spec["edges"]],
            "metrics": [{"name": k, "metric": m, **s}
                        for k, v in (spec.get("metric_sources") or {}).items()
                        for m, s in v.items()],
            "encodings": [{"key": k, **s} for k, s in (spec.get("encoding_source") or {}).items()],
        },
        "uncertainty": spec["missing"],
        "compartment_conflicts": spec.get("compartment_conflicts", []),
        "exports": exports,
    }
    with open(os.path.join(out_dir, "spec.json"), "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "verify_report.md"), "w", encoding="utf-8") as fh:
        fh.write(report(spec, chk, {"exports": exports}))
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    return result


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    a = ap.parse_args()
    try:
        res = run(a.case, a.out)
    except (CaseInputError, FileNotFoundError) as exc:
        print(json.dumps({"case_id": "", "status": "error", "error": str(exc)},
                         ensure_ascii=False))
        return 1
    print(json.dumps({"case_id": res["case_id"], "status": res["status"],
                      "pass": res["checks"]["pass"], "fail": res["checks"]["fail"],
                      "skipped": res["checks"]["skipped"]}, ensure_ascii=False))
    return 0 if res["checks"]["fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
