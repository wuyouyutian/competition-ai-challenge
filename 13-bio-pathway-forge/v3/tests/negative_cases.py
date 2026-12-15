#!/usr/bin/env python3
"""Negative cases: a check that cannot fail is not a check.

Run: python tests/negative_cases.py
The script returns non-zero unless every deliberately broken input is caught.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from run_case import run  # noqa: E402
from verify import check_spec  # noqa: E402


def _find(items: list[dict], cid: str) -> dict:
    return next(c for c in items if c["id"] == cid)


def main() -> int:
    work = tempfile.mkdtemp(prefix="bio-negative-")
    report = {}

    # 1. Compartment conflict must produce partial, not a silent final location.
    neg_out = os.path.join(work, "compartment")
    res = run(os.path.join(ROOT, "examples", "case_negative_compartment.json"), neg_out)
    spec = json.load(open(os.path.join(neg_out, "spec.json"), encoding="utf-8"))
    conflict = [m for m in res["uncertainty"] if m["field"].startswith("compartment_conflict:")]
    report["compartment_conflict"] = {
        "expected": "partial + compartment_conflict",
        "actual_status": res["status"],
        "conflict": conflict,
        "pass": res["status"] == "partial" and bool(conflict),
    }

    # 2. An edge without source.quote must fail source_verbatim.
    case = os.path.join(ROOT, "examples", "case_pathway.json")
    out = os.path.join(work, "edge")
    res2 = run(case, out)
    spec2 = json.load(open(os.path.join(out, "spec.json"), encoding="utf-8"))
    svg2 = open(os.path.join(out, "figure.svg"), encoding="utf-8").read()
    text2 = open(os.path.join(ROOT, "examples", "pathway.txt"), encoding="utf-8").read()
    spec2["edges"][0].pop("source", None)
    chk2 = check_spec(spec2, svg2, res2["exports"], text2)
    item = _find(chk2, "source_verbatim")
    report["edge_without_quote"] = {
        "expected": "FAIL source_verbatim",
        "actual": item,
        "pass": item["status"] == "fail",
    }

    # 3. An actually over-wide legend must fail, not be decorated as pass.
    from render_svg import render
    spec3 = json.load(open(os.path.join(out, "spec.json"), encoding="utf-8"))
    spec3["legend_items"] = [{"key": "overflow", "kind": "text",
                               "label": "X" * 200}]
    svg3 = render(spec3)
    chk3 = check_spec(spec3, svg3, res2["exports"], text2)
    item = _find(chk3, "legend_in_canvas")
    report["legend_overflow"] = {
        "expected": "FAIL legend_in_canvas",
        "actual": item,
        "pass": item["status"] == "fail",
    }

    # 4. A metric without a metric source must fail / partial, not disappear.
    metric_out = os.path.join(work, "metric")
    res4 = run(os.path.join(ROOT, "examples", "case_encoded.json"), metric_out)
    spec4 = json.load(open(os.path.join(metric_out, "spec.json"), encoding="utf-8"))
    svg4 = open(os.path.join(metric_out, "figure.svg"), encoding="utf-8").read()
    text4 = open(os.path.join(ROOT, "examples", "encoded.txt"), encoding="utf-8").read()
    first_label = next(iter(spec4["metrics"]))
    first_metric = next(iter(spec4["metrics"][first_label]))
    spec4["metric_sources"].get(first_label, {}).pop(first_metric, None)
    chk4 = check_spec(spec4, svg4, res4["exports"], text4)
    item = _find(chk4, "source_verbatim")
    report["metric_without_source"] = {
        "expected": "FAIL source_verbatim",
        "actual": item,
        "pass": item["status"] == "fail",
    }

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all(v["pass"] for v in report.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
