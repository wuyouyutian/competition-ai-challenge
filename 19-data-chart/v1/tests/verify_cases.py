#!/usr/bin/env python3
"""L4：正常三份 + 四个负控，打印实际 FAIL 片段。"""
from __future__ import annotations
import json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from render_svg import render  # noqa: E402
from verify_svg import check  # noqa: E402


def prepare(case: str):
    base = os.path.join(ROOT, "examples", case)
    out = tempfile.mkdtemp(prefix=f"v-{case}-")
    cj = os.path.join(base, "case.json")
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "extract_table.py"), cj,
                    "--base", base, "--out", os.path.join(out, "dataset.json")], check=True, capture_output=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "map_spec.py"), cj,
                    "--dataset", os.path.join(out, "dataset.json"), "--outdir", out], check=True, capture_output=True)
    b = json.load(open(os.path.join(out, "bindings.json"), encoding="utf-8"))
    s = json.load(open(os.path.join(out, "figure_spec.json"), encoding="utf-8"))
    d = json.load(open(os.path.join(out, "dataset.json"), encoding="utf-8"))
    c = json.load(open(cj, encoding="utf-8"))
    svg, meta = render(b, s)
    return c, d, b, s, svg


def fails(checks):
    return [c for c in checks if c["status"] == "fail"]


def show(tag, checks):
    fs = fails(checks)
    print(f"\n## {tag}: {len(checks) - len(fs)} pass / {len(fs)} fail")
    for c in fs:
        print(json.dumps(c, ensure_ascii=False))


def main() -> int:
    material = {}
    for case in ("A", "B", "C"):
        material[case] = prepare(case)
    # 正常三份
    for case in ("A", "B", "C"):
        c, d, b, s, svg = material[case]
        checks = check(svg, b, c, d)
        show(f"正常 {case}", checks)
        assert not fails(checks), f"{case} 正常样本不应失败"

    # 负控 1：改 A 一根柱的 data-value
    c, d, b, s, svg = material["A"]
    bad = svg.replace('data-value="68.400"', 'data-value="99.900"', 1)
    show("负控1 改 data-value", check(bad, b, c, d))

    # 负控 2：B 的堆叠 y_bottom 下移 10px
    c, d, b, s, svg = material["B"]
    bad = svg.replace('data-y-bottom="390.000"', 'data-y-bottom="400.000"', 1)
    show("负控2 挪 y_bottom +10px", check(bad, b, c, d))

    # 负控 3：删 A 图例一条
    c, d, b, s, svg = material["A"]
    bad = re.sub(r'<g id="legend_lg_a_s2".*?</g>', "", svg, count=1, flags=re.S)
    show("负控3 删图例条目", check(bad, b, c, d))

    # 负控 4：A 轴单位 % 改 ‰
    c, d, b, s, svg = material["A"]
    bad = svg.replace('data-unit="%"', 'data-unit="‰"', 1).replace("value (%)", "value (‰)", 1)
    show("负控4 改轴单位", check(bad, b, c, d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
