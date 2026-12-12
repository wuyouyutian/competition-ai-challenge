#!/usr/bin/env python3
"""L3：三份材料 SVG 两次渲染 + 堆叠 y_bottom 反算 + n 解析汇总。"""
from __future__ import annotations
import json, math, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from render_svg import render  # noqa: E402


def prepare(case: str):
    base = os.path.join(ROOT, "examples", case)
    out = tempfile.mkdtemp(prefix=f"svg-{case}-")
    cj = os.path.join(base, "case.json")
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "extract_table.py"), cj,
                    "--base", base, "--out", os.path.join(out, "dataset.json")],
                   check=True, capture_output=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "map_spec.py"), cj,
                    "--dataset", os.path.join(out, "dataset.json"), "--outdir", out],
                   check=True, capture_output=True)
    return (json.load(open(os.path.join(out, "bindings.json"), encoding="utf-8")),
            json.load(open(os.path.join(out, "figure_spec.json"), encoding="utf-8")),
            json.load(open(os.path.join(out, "dataset.json"), encoding="utf-8")))


def inv_y(ax: dict, panel: dict, y: float) -> float:
    x, py, w, ph = panel["rect_px"]
    lo, hi = ax["y"]["resolved_limits"]
    t = 1 - (y - py) / ph
    if ax["y"].get("scale") == "log10":
        return 10 ** (math.log10(lo) + t * (math.log10(hi) - math.log10(lo)))
    return lo + t * (hi - lo)


def main() -> int:
    rows, bad = [], 0
    for case in ("A", "B", "C"):
        b, spec, ds = prepare(case)
        svg1, meta1 = render(b, spec)
        svg2, meta2 = render(b, spec)
        same = svg1 == svg2
        bad += 0 if same else 1
        # 堆叠 y_bottom 反算
        panels = {p["pane_id"]: p for p in b["panels"]}
        axes = {a["axis_id"]: a for a in b["axes"]}
        errs = []
        for e in b["elements"]:
            if not e.get("stack"):
                continue
            ax, pan = axes[e["axis_id"]], panels[e["pane_id"]]
            got = inv_y(ax, pan, e["geometry"]["y_bottom_px"])
            want = e["stack"]["cumulative_before"] if e["stack"]["index"] > 0 \
                else float(ax["y"].get("baseline", ax["y"]["resolved_limits"][0]))
            errs.append(abs(got - want))
        n_found = sum(1 for x in ds.get("n_values", []) if isinstance(x.get("value"), int))
        n_und = sum(1 for x in ds.get("n_values", []) if x.get("value") is None)
        rows.append({"case": case, "same": same, "sha": meta1["sha256"][:16],
                     "bytes": len(svg1.encode()), "stack_max_err": round(max(errs), 6) if errs else 0,
                     "n_found": n_found, "n_undetermined": n_und,
                     "font": meta1["font"]["resolved"]})
        print(json.dumps(rows[-1], ensure_ascii=False))
        if case == "A":
            m = re.search(r'<rect id="a_bar_data_r0002_0"[^>]*/>', svg1)
            print("SVG sample:", m.group(0) if m else "NOT FOUND")
    open(os.path.join(HERE, "render_report.json"), "w", encoding="utf-8").write(
        json.dumps(rows, ensure_ascii=False, indent=1))
    print("结论:", "PASS" if bad == 0 else "FAIL")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
