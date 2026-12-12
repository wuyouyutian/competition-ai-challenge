#!/usr/bin/env python3
"""L6：单个案例端到端 → result.json + SVG/PDF/PNG。"""
from __future__ import annotations
import hashlib, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_table import extract  # noqa: E402
from map_spec import build, validate  # noqa: E402
from render_svg import render  # noqa: E402
from export_figure import svg_to_pdf, svg_to_png  # noqa: E402
from verify_svg import check as check_svg  # noqa: E402
from verify_export import verify as check_export  # noqa: E402


def sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def run(case_dir: str, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    case = json.load(open(os.path.join(case_dir, "case.json"), encoding="utf-8"))
    dataset = extract(case, case_dir)
    fig, bind = build(case, dataset)
    bind["validation"] = validate(case, bind, dataset)
    svg, meta = render(bind, fig)
    paths = {"svg": os.path.join(outdir, "figure.svg"),
             "pdf": os.path.join(outdir, "figure.pdf"),
             "png": os.path.join(outdir, "figure.png")}
    open(paths["svg"], "w", encoding="utf-8").write(svg)
    svg_to_pdf(svg, paths["pdf"])
    svg_to_png(svg, paths["png"], 300, False)

    checks = check_svg(svg, bind, case, dataset)
    export_checks = check_export(paths["pdf"], paths["png"], bind["canvas"], 300)
    all_checks = checks + export_checks
    failed = [c["id"] for c in all_checks if c["status"] == "fail"]
    unknown = [m for m in dataset.get("missing", [])] + \
              [n for n in dataset.get("n_values", []) if n.get("value") is None]
    status = "failed" if failed else ("partial" if unknown else "ok")

    result = {
        "case_id": case["case_id"],
        "status": status,
        "source_index": {
            "version": case.get("dataset_version", "source-v1"),
            "files": [{"path": t["path"], "sha256": t["sha256"], "rows": len(t["rows"])}
                      for t in dataset["tables"]],
            "caption": case.get("caption", ""),
        },
        "dataset": {
            "tables": [{"name": t["name"], "columns": t["columns"], "rows": len(t["rows"])}
                       for t in dataset["tables"]],
            "missing": dataset.get("missing", []),
            "rows_total": sum(len(t["rows"]) for t in dataset["tables"]),
        },
        "bindings": {
            "schema_version": bind["schema_version"],
            "elements": len(bind["elements"]),
            "coverage": bind["coverage"],
            "unbound": bind["unbound"],
            "missing": bind["missing"],
            "checks": bind["validation"],
        },
        "exports": {
            "svg": {"path": "figure.svg", "sha256": sha(paths["svg"]), "bytes": os.path.getsize(paths["svg"])},
            "pdf": {"path": "figure.pdf", "sha256": sha(paths["pdf"]), "bytes": os.path.getsize(paths["pdf"]),
                    "checks": export_checks},
            "png": {"path": "figure.png", "sha256": sha(paths["png"]), "bytes": os.path.getsize(paths["png"])},
            "render_meta": meta,
        },
        "verify": {"checks": all_checks, "pass": sum(1 for c in all_checks if c["status"] == "pass"),
                   "fail": len(failed), "failed_ids": failed},
        "uncertainty": {
            "missing_cells": dataset.get("missing", []),
            "n_values": dataset.get("n_values", []),
            "undetermined": [{"kind": "missing_cell", "detail": m} for m in dataset.get("missing", [])] +
                            [{"kind": "n", "detail": n} for n in dataset.get("n_values", []) if n.get("value") is None],
        },
        "change_records": [
            {"step": "extract", "action": "源表逐格读取，缺失标 undetermined"},
            {"step": "bind", "action": "按面板/轴/系列建图元绑定"},
            {"step": "render", "action": "确定性 SVG 渲染"},
            {"step": "export", "action": "PDF/PNG 导出并固定元数据"},
            {"step": "verify", "action": "SVG 回读 + 三层对账 + 导出检查"},
        ],
    }
    json.dump(result, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    return result


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case_dir")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    r = run(a.case_dir, a.out)
    print(json.dumps({"case_id": r["case_id"], "status": r["status"],
                      "checks": r["verify"]["pass"], "fail": r["verify"]["fail"],
                      "coverage": r["bindings"]["coverage"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
