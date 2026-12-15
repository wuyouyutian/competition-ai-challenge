#!/usr/bin/env python3
"""Unified v5 hard gate.

- checks a fixed list of real check IDs on fresh generation for all three materials;
- requires pass > 0, zero FAIL on positive cases, and no skipped overlap/text_overflow;
- forbids constant-true/skip placeholders in shipping scripts;
- runs every old and v5 test script and propagates failures.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import case_runner         # noqa: E402
import export_assets       # noqa: E402
import independent_verify as iv  # noqa: E402
import parse_material      # noqa: E402
import verify_figure       # noqa: E402

REQUIRED_MECH = {
    "entity_render", "entity_label_render", "entity_type_render",
    "relation_render", "group_render", "legend_render", "legend_label_render",
    "legend_dual_claim", "semantic_attrs", "canvas_forbidden", "source_binding",
    "relation_source_binding", "group_source_binding", "legend_source_binding",
    "type_evidence", "legend_data_mapping", "legend_color_used", "legend_marker_match",
    "overlap", "text_overflow",
}
REQUIRED_CHART = {
    "legend_render", "legend_label_render", "legend_dual_claim", "semantic_attrs",
    "canvas_forbidden", "cell_quote_binding", "value_source_binding", "data_geometry",
    "axis_ticks", "x_axis_ticks", "axis_render", "legend_data_mapping",
    "legend_color_used", "legend_marker_match", "overlap", "text_overflow",
    "source_binding", "legend_source_binding",
}
FIXED_CHECKS = REQUIRED_MECH | REQUIRED_CHART
SUITES = [
    "check_spec.py", "check_semantics.py", "check_layout.py",
    "check_c_negatives.py", "check_d_negatives.py", "check_d3_export.py",
    "check_exceptions.py", "check_v5_negatives.py", "check_v5_hard.py",
]


def fail(msg: str) -> int:
    print(f"FAIL {msg}")
    return 1


def baseline_gate() -> int:
    tmp = tempfile.mkdtemp(prefix="v5-check-")
    for tag, rel, req in [
        ("workorder", "examples/case.json", REQUIRED_MECH),
        ("caption", "examples/case_caption.json", REQUIRED_MECH),
        ("chart", "examples/case_chart.json", REQUIRED_CHART),
    ]:
        case_path = os.path.join(ROOT, rel)
        out = os.path.join(tmp, tag + "-out")
        work = os.path.join(tmp, tag + "-work")
        r = case_runner.run(case_path, out, work)
        if r.get("run_status") != "success":
            return fail(f"{tag} generation run_status={r.get('run_status')}")
        spec = json.load(open(os.path.join(work, "spec.json"), encoding="utf-8"))
        material = open(os.path.join(work, "material.txt"), encoding="utf-8").read()
        svg = open(os.path.join(out, "figure.svg"), encoding="utf-8").read()
        meta_tmp = os.path.join(tmp, tag + "-meta")
        os.makedirs(meta_tmp, exist_ok=True)
        svg_tmp = os.path.join(meta_tmp, "figure.svg")
        open(svg_tmp, "w", encoding="utf-8").write(svg)
        meta = export_assets.export(svg_tmp, meta_tmp, "figure",
                                    int(spec["figure"].get("dpi", 300)),
                                    float(spec["figure"].get("physical_width_mm") or 180.0))
        res = verify_figure.verify(spec, svg, material,
                                   os.path.join(out, "figure.png"),
                                   os.path.join(out, "figure.pdf"), meta)
        ids = {c["id"] for c in res["checks"]}
        missing = sorted(req - ids)
        if missing:
            return fail(f"{tag} missing fixed check IDs: {missing}")
        if res["summary"].get("pass", 0) <= 0:
            return fail(f"{tag} pass <= 0")
        if res["summary"].get("fail", 1) != 0:
            bad = [c["id"] for c in res["checks"] if c["status"] == "fail"]
            return fail(f"{tag} baseline FAIL: {bad}")
        if any(("跳过" in c.get("detail", "") and c["id"] in ("overlap", "text_overflow"))
               for c in res["checks"]):
            return fail(f"{tag} overlap/text_overflow still skipped")
        print(f"  ok   {tag}: fixed IDs={len(req)}, pass={res['summary']['pass']}, fail=0")
    return 0


def static_gate() -> int:
    bad_patterns = [r"\bor\s+True\b", r"\bassert\s+True\b", r"pass\s*#\s*always"]
    for name in os.listdir(os.path.join(ROOT, "scripts")):
        if not name.endswith(".py"):
            continue
        text = open(os.path.join(ROOT, "scripts", name), encoding="utf-8").read()
        for pat in bad_patterns:
            if re.search(pat, text):
                return fail(f"constant-true placeholder {pat} in scripts/{name}")
    print("  ok   no constant-true placeholders in scripts/*.py")
    return 0


def main() -> int:
    print("== unified check.py: fixed check ID gate")
    if baseline_gate() != 0:
        return 1
    if static_gate() != 0:
        return 1
    print("== run all suites")
    for suite in SUITES:
        path = os.path.join(ROOT, "tests", suite)
        print(f"-> {suite}")
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        p = subprocess.run([sys.executable, path], cwd=ROOT, env=env)
        if p.returncode != 0:
            return fail(f"suite {suite} exited {p.returncode}")
    print("UNIFIED CHECK PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
