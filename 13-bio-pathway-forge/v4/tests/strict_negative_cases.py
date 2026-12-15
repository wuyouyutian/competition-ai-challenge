#!/usr/bin/env python3
"""v3 strict negative controls: six deliberately broken cases must be caught."""
from __future__ import annotations
import copy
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
from render_svg import render  # noqa: E402


def _ids(chk: list[dict]) -> list[str]:
    return [c["id"] for c in chk if c["status"] == "fail"]


def main() -> int:
    work = tempfile.mkdtemp(prefix="bio-v3-strict-negative-")
    reports = {}

    # Base healthy builds.
    p_out = os.path.join(work, "pathway")
    p_res = run(os.path.join(ROOT, "examples", "case_pathway.json"), p_out)
    p_spec = json.load(open(os.path.join(p_out, "spec.json"), encoding="utf-8"))
    p_svg = open(os.path.join(p_out, "figure.svg"), encoding="utf-8").read()
    p_text = open(os.path.join(ROOT, "examples", "pathway.txt"), encoding="utf-8").read()
    e_out = os.path.join(work, "encoded")
    e_res = run(os.path.join(ROOT, "examples", "case_encoded.json"), e_out)
    e_spec = json.load(open(os.path.join(e_out, "spec.json"), encoding="utf-8"))
    e_svg = open(os.path.join(e_out, "figure.svg"), encoding="utf-8").read()
    e_text = open(os.path.join(ROOT, "examples", "encoded.txt"), encoding="utf-8").read()
    lines = p_text.splitlines()

    # 1. Wrong line number (quote is still present elsewhere in source).
    s = copy.deepcopy(p_spec)
    target = next(e for e in s["entities"] if e["label"] == "EGF")
    target["source"]["line"] = target["source"]["line"] + 1
    f = _ids(check_spec(s, p_svg, p_res["exports"], p_text))
    reports["wrong_line"] = {"expected": ["source_verbatim"], "actual_fail_ids": f,
                             "pass": "source_verbatim" in f,
                             "detail": "source.line +1, quote still in another line"}

    # 2. Quote is from another line (old code accepted any full-text occurrence).
    s = copy.deepcopy(p_spec)
    target = next(e for e in s["entities"] if e["label"] == "EGF")
    other = next((ln for ln in lines if target["source"]["quote"] not in ln and ln.strip()), "")
    target["source"]["quote"] = other
    f = _ids(check_spec(s, p_svg, p_res["exports"], p_text))
    reports["quote_not_in_line"] = {"expected": ["source_verbatim"], "actual_fail_ids": f,
                                    "pass": "source_verbatim" in f,
                                    "detail": f"quote from another line ({other[:20]}...)"}

    # 3. Missing attributes: data-compartment and edge stroke-width.
    svg = p_svg
    svg = re.sub(r' data-compartment="[^"]*"', "", svg, count=1)
    mrel = re.search(r'<path\b[^>]*data-role="relation"[^>]*>', svg)
    if mrel:
        tag = mrel.group(0)
        svg = svg.replace(tag, re.sub(r' stroke-width="[^"]*"', "", tag, count=1), 1)
    f = _ids(check_spec(p_spec, svg, p_res["exports"], p_text))
    reports["missing_attributes"] = {
        "expected": ["compartment_render_match", "edge_style_match"],
        "actual_fail_ids": f,
        "pass": "compartment_render_match" in f and "edge_style_match" in f,
        "detail": "removed one data-compartment and one edge stroke-width",
    }

    # 4. Legend self-reports a clean bbox while actual geometry overflows.
    s = copy.deepcopy(p_spec)
    s["legend_items"] = [{"key": "overflow", "kind": "text", "label": "X" * 200,
                          "source_line": 1}]
    overflow_svg = render(s)
    overflow_svg = re.sub(r'data-legend-bbox="[^"]*"',
                          'data-legend-bbox="70,678,249.5,988"', overflow_svg, count=1)
    f = _ids(check_spec(s, overflow_svg, p_res["exports"], p_text))
    reports["legend_reported_bbox"] = {
        "expected": ["legend_in_canvas", "legend_bbox_match"],
        "actual_fail_ids": f,
        "pass": "legend_in_canvas" in f and "legend_bbox_match" in f,
        "detail": "reported bbox=(70,678,249.5,988), actual text width > canvas",
    }

    # 5. Encoding value mismatch: change color map without re-rendering.
    s = copy.deepcopy(e_spec)
    cmap = s["encodings"]["color"]["map"]
    key = next(iter(cmap))
    cmap[key] = 1.0 if cmap[key] < 0.5 else 0.0
    f = _ids(check_spec(s, e_svg, e_res["exports"], e_text))
    reports["encoding_value_mismatch"] = {
        "expected": ["encoding_color_match"],
        "actual_fail_ids": f,
        "pass": "encoding_color_match" in f,
        "detail": f"color map[{key}] changed; SVG fill unchanged",
    }

    # 6. Export failure: missing real export files.
    f = _ids(check_spec(p_spec, p_svg,
                        {"png": os.path.join(work, "missing.png"),
                         "pdf": os.path.join(work, "missing.pdf")}, p_text))
    wanted = ["png_pixels", "png_dpi", "pdf_opens", "pdf_pages",
              "pdf_fonts_embedded", "pdf_text_complete"]
    reports["export_failure"] = {"expected": wanted, "actual_fail_ids": f,
                                 "pass": all(x in f for x in wanted),
                                 "detail": "PNG/PDF paths do not exist"}

    out = {"cases": reports,
           "pass": all(v["pass"] for v in reports.values()),
           "fail_count": sum(0 if v["pass"] else 1 for v in reports.values())}
    json.dump(out, open(os.path.join(ROOT, "tests", "strict_negative_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
