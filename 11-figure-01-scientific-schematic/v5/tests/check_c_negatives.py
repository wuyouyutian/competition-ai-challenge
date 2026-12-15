#!/usr/bin/env python3
"""C 层负例：单元格列错位、SourceSpan 缺失必须被硬检查拒绝。"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_svg          # noqa: E402
import case_runner        # noqa: E402
import export_assets      # noqa: E402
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


def run(name: str, tmp: str):
    case = os.path.join(ROOT, "examples", f"case{name}.json")
    out = os.path.join(tmp, f"out{name or '_workorder'}")
    work = os.path.join(tmp, f"work{name or '_workorder'}")
    res = case_runner.run(case, out, work)
    spec = json.load(open(os.path.join(work, "spec.json"), encoding="utf-8"))
    material = open(os.path.join(work, "material.txt"), encoding="utf-8").read()
    return res, spec, material


def verify_spec(spec: dict, material: str, tmp: str, tag: str) -> dict:
    svg = build_svg.build(spec)
    d = os.path.join(tmp, f"neg-{tag}")
    os.makedirs(d, exist_ok=True)
    svg_path = os.path.join(d, "figure.svg")
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    meta = export_assets.export(svg_path, d, "figure", 300, 180)
    return verify_figure.verify(spec, svg, material,
                                os.path.join(d, "figure.png"),
                                os.path.join(d, "figure.pdf"), meta)


def fails(res: dict) -> set[str]:
    return {c["id"] for c in res["checks"] if c["status"] == "fail"}


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="c-neg-")
    _, spec_t, mat_t = run("_chart", tmp)
    _, spec_w, mat_w = run("", tmp)

    print("[1] 12.4 -> 同行的 3（列错位）")
    bad = copy.deepcopy(spec_t)
    bad["data"]["table"]["rows"][0][1] = "3"
    ids = fails(verify_spec(bad, mat_t, tmp, "cell-shift"))
    check("cell_trace 拒绝列错位", "cell_trace" in ids, str(ids))

    print("\n[2] 删除实体的 SourceSpan")
    bad = copy.deepcopy(spec_w)
    bad["entities"][0]["source"].pop("span_id", None)
    ids = fails(verify_spec(bad, mat_w, tmp, "span-missing"))
    check("semantic_spans 拒绝缺失 span", "semantic_spans" in ids, str(ids))

    print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
