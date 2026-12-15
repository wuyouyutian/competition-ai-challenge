#!/usr/bin/env python3
"""A+ case entry: input adapter -> process/stage/apparatus -> SVG/PDF/PNG
-> source, render and export checks -> result.json.

The Skill is allowed to return a partial result.  A missing connection, stage
field, or failed export is never hidden behind status=success.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from export_assets import export  # noqa: E402
from load_case import CaseInputError, load_case  # noqa: E402
from parse_apparatus import parse_apparatus  # noqa: E402
from parse_faults import parse_faults  # noqa: E402
from parse_process import build as build_process  # noqa: E402
from parse_stages import parse_stages  # noqa: E402
from render_apparatus import save as save_apparatus  # noqa: E402
from render_faults import save as save_faults  # noqa: E402
from render_flow import save as save_flow  # noqa: E402
from render_stages import save as save_stages  # noqa: E402
from verify_aplus import (check_apparatus, check_apparatus_render, check_faults,  # noqa: E402
                          check_process_plus, check_process_render, check_stages)
from verify_export import check_exports, summary as export_summary  # noqa: E402
from verify_process import check as check_process  # noqa: E402


def _figure(spec: dict, out_dir: str, stem: str, renderer, title: str,
            dpi: int, width_mm: float, expected: list[str]) -> dict:
    svg = os.path.join(out_dir, f"{stem}.svg")
    renderer(spec, svg, title) if renderer is save_apparatus else renderer(spec, svg)
    meta = export(svg, out_dir, stem=stem, dpi=dpi, width_mm=width_mm)
    png = os.path.join(out_dir, f"{stem}.png")
    pdf = os.path.join(out_dir, f"{stem}.pdf")
    return {
        "svg": svg, "png": png, "pdf": pdf,
        "export": meta,
        "checks": check_exports(svg, png, pdf, expected, dpi),
    }


def run(case_path: str, out_dir: str) -> dict:
    case = load_case(case_path)
    norm = case["_normalized"]
    text = norm["text"]
    case_id = norm["case_id"]
    title = norm["title"]
    dpi = int(case.get("dpi", 300))
    width_mm = float(case.get("width_mm", 180))

    spec = build_process(text, case_id)
    spec["title"] = title
    route = parse_stages(text, case_id)
    apparatus = parse_apparatus(case, text)
    diagnosis = parse_faults(case, text, apparatus["entities"])
    spec["stages"] = route["stages"]
    spec["entities"] = apparatus["entities"]
    spec["connections"] = apparatus["connections"]
    spec["faults"] = diagnosis["faults"]
    spec["symptoms"] = diagnosis["symptoms"]
    spec["causes"] = diagnosis["causes"]
    spec["checks"] = diagnosis["checks"]
    spec["actions"] = diagnosis["actions"]
    spec["diagnosis"] = diagnosis["diagnosis"]
    spec["diagnosis_detected"] = diagnosis["detected"]
    spec["mode"] = ("apparatus" if apparatus["detected"] else
                    ("diagnosis" if diagnosis["detected"] else
                     ("route" if route["detected"] else "flow")))
    spec["route"] = {"detected": route["detected"], "missing": route["missing"]}

    os.makedirs(out_dir, exist_ok=True)
    checks: list[dict] = []
    missing: list[dict] = []
    figures: dict[str, dict] = {}

    if spec["steps"]:
        checks.extend(check_process(spec, text))
        checks.extend(check_process_plus(spec, text))
        expected = [s["text"] for s in spec["steps"]] + [title]
        figures["flow"] = _figure(spec, out_dir, "flow", save_flow, title, dpi, width_mm, expected)
        checks.extend(figures["flow"]["checks"])
        checks.extend(check_process_render(spec, Path(figures["flow"]["svg"]).read_text(encoding="utf-8")))
        missing.extend(spec.get("missing", []))
    elif not spec["stages"] and not spec["entities"] and not diagnosis["detected"]:
        missing.append({"field": "steps", "reason": "未识别到编号步骤"})

    if spec["stages"]:
        checks.extend(check_stages(spec["stages"], text))
        expected = []
        for s in spec["stages"]:
            expected.extend([s.get(k, "") for k in ("label", "goal", "methods", "inputs",
                                                    "outputs", "depends_on", "milestone")])
        figures["route"] = _figure(spec, out_dir, "route", save_stages, title, dpi, width_mm, expected)
        checks.extend(figures["route"]["checks"])
        missing.extend(route["missing"])
    elif route["detected"]:
        missing.append({"field": "stages", "reason": "检测到技术路线词，但未识别出阶段标题"})

    if spec["entities"] or spec["connections"]:
        checks.extend(check_apparatus(spec["entities"], spec["connections"], text))
        expected = [e["label"] for e in spec["entities"]]
        expected += [c.get("medium", "") for c in spec["connections"] if c.get("medium")]
        figures["apparatus"] = _figure(spec, out_dir, "apparatus", save_apparatus,
                                       title, dpi, width_mm, expected)
        checks.extend(figures["apparatus"]["checks"])
        checks.extend(check_apparatus_render(spec, Path(figures["apparatus"]["svg"]).read_text(encoding="utf-8")))
        missing.extend(apparatus["missing"])
    if diagnosis["detected"]:
        checks.extend(check_faults(diagnosis, spec["entities"], text))
        expected = []
        for kind in ("faults", "symptoms", "causes", "checks", "actions"):
            for it in diagnosis.get(kind, []):
                expected.append(it.get("label", ""))
                if it.get("target"):
                    expected.append(it["target"])
        figures["diagnosis"] = _figure(spec, out_dir, "diagnosis", save_faults,
                                       title, dpi, width_mm, expected)
        checks.extend(figures["diagnosis"]["checks"])
        missing.extend(diagnosis["missing"])

    # A pure apparatus case is allowed to have no step list; do not report that
    # as a missing result when the case actually contains an apparatus.
    if spec["mode"] == "apparatus":
        missing = [m for m in missing if m.get("field") != "steps"]

    # De-duplicate missing entries while preserving order.
    seen, uniq = set(), []
    for m in missing:
        key = (m.get("field"), m.get("reason"))
        if key not in seen:
            seen.add(key)
            uniq.append(m)
    missing = uniq
    fails = [c for c in checks if c["status"] == "fail"]
    status = "partial" if (fails or missing) else "success"
    result = {
        "case_id": case_id,
        "status": status,
        "mode": spec["mode"],
        "title": title,
        "source": {"kind": norm["source"], "path": norm["source_path"],
                   "chars": len(text), "lines": len(text.splitlines())},
        "figures": figures,
        "counts": {
            "steps": len(spec["steps"]), "edges": len(spec["edges"]),
            "stages": len(spec["stages"]), "entities": len(spec["entities"]),
            "connections": len(spec["connections"]),
            "faults": len(spec["faults"]), "symptoms": len(spec["symptoms"]),
            "causes": len(spec["causes"]), "checks": len(spec["checks"]),
            "actions": len(spec["actions"]),
        },
        "diagnosis": spec.get("diagnosis", {}),
        "checks": {
            "pass": sum(c["status"] == "pass" for c in checks),
            "fail": len(fails),
            "skipped": sum(c["status"] == "skipped" for c in checks),
            "items": checks,
        },
        "missing": missing,
        "artifacts": {k: {"svg": v["svg"], "png": v["png"], "pdf": v["pdf"]}
                      for k, v in figures.items()},
        "source_contract": {
            "strict_line_quote_required": True,
            "source_hash": "sha256(source_span.quote)",
        },
    }
    with open(os.path.join(out_dir, "diagram_spec.json"), "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=1)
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
        r = run(a.case, a.out)
    except (CaseInputError, FileNotFoundError) as exc:
        print(json.dumps({"case_id": "", "status": "error", "error": str(exc)},
                         ensure_ascii=False))
        return 1
    print(json.dumps({"case_id": r["case_id"], "status": r["status"],
                      "mode": r["mode"], "counts": r["counts"],
                      "pass": r["checks"]["pass"], "fail": r["checks"]["fail"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
