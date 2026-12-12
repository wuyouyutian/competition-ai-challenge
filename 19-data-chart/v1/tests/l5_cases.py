#!/usr/bin/env python3
"""L5：spec 改色、手改几何、手改数值冲突、PDF/PNG 导出确定性。"""
from __future__ import annotations
import hashlib, json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from edit_spec import set_element_color  # noqa: E402
from export_figure import svg_to_pdf, svg_to_png  # noqa: E402
from render_svg import render  # noqa: E402
from verify_svg import check  # noqa: E402
from verify_export import fonts, verify as vexport  # noqa: E402


def prepare(case: str):
    base = os.path.join(ROOT, "examples", case)
    out = tempfile.mkdtemp(prefix=f"l5-{case}-")
    cj = os.path.join(base, "case.json")
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "extract_table.py"), cj,
                    "--base", base, "--out", os.path.join(out, "dataset.json")], check=True, capture_output=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "map_spec.py"), cj,
                    "--dataset", os.path.join(out, "dataset.json"), "--outdir", out], check=True, capture_output=True)
    return (json.load(open(cj, encoding="utf-8")),
            json.load(open(os.path.join(out, "dataset.json"), encoding="utf-8")),
            json.load(open(os.path.join(out, "bindings.json"), encoding="utf-8")),
            json.load(open(os.path.join(out, "figure_spec.json"), encoding="utf-8")))


def markup(svg: str, sid: str) -> str:
    m = re.search(rf'<(?:rect|line) id="{re.escape(sid)}"[^>]*/>', svg)
    return m.group(0) if m else ""


def fails(checks):
    return [c for c in checks if c["status"] == "fail"]


def main() -> int:
    case, ds, b, spec = prepare("A")
    svg0, _ = render(b, spec)
    target = "a:bar:data:r0002:0"
    sid = next(e["geometry"]["svg_id"] for e in b["elements"] if e["element_id"] == target)

    # 场景 1：改 spec 颜色
    spec2 = set_element_color(spec, target, "#D62728")
    svg1, _ = render(b, spec2)
    changed = [e["element_id"] for e in b["elements"]
               if markup(svg0, e["geometry"]["svg_id"]) != markup(svg1, e["geometry"]["svg_id"])]
    print("## 场景1 改色：变化图元", changed, "期望", [target])
    print("颜色属性:", re.search(r'fill="[^"]+"', markup(svg1, sid)).group(0))

    # 场景 2：手改几何 +10px
    old = markup(svg0, sid)
    x = float(re.search(r'x="([\d.]+)"', old).group(1))
    moved = old.replace(f'x="{x:.3f}"', f'x="{x+10:.3f}"', 1)
    svg2 = svg0.replace(old, moved, 1)
    print("## 场景2 手改几何 +10px：")
    for c in fails(check(svg2, b, case, ds)):
        print(json.dumps(c, ensure_ascii=False))

    # 场景 3：手改数值 68.4 → 88.8
    bad = old.replace('data-value="68.400"', 'data-value="88.800"', 1)
    svg3 = svg0.replace(old, bad, 1)
    print("## 场景3 手改数值：")
    for c in fails(check(svg3, b, case, ds)):
        print(json.dumps(c, ensure_ascii=False))

    # 导出确定性
    rows = []
    for c in ("A", "B", "C"):
        cc, dd, bb, ss = prepare(c)
        svg, _ = render(bb, ss)
        hashes = {}
        for run in (1, 2):
            d = tempfile.mkdtemp(prefix=f"exp-{c}-{run}-")
            svg_to_pdf(svg, os.path.join(d, "fig.pdf"))
            svg_to_png(svg, os.path.join(d, "fig.png"), 300, False)
            hashes[run] = {k: hashlib.sha256(open(os.path.join(d, "fig." + k), "rb").read()).hexdigest()[:12]
                           for k in ("pdf", "png")}
            if run == 1:
                checks = vexport(os.path.join(d, "fig.pdf"), os.path.join(d, "fig.png"), bb["canvas"])
                fl = fonts(os.path.join(d, "fig.pdf"))
        same = hashes[1] == hashes[2]
        rows.append({"case": c, "same": same, "hashes": hashes[1],
                     "fails": [x["id"] for x in checks if x["status"] == "fail"],
                     "fonts": [(f["basefont"], f["embedded"], f["kind"]) for f in fl]})
        print("## 导出", c, json.dumps(rows[-1], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
