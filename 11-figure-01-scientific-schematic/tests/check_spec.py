#!/usr/bin/env python3
"""Red-line tests for the verifier.

Each case breaks one thing that a reviewer would call a defect, runs the verifier, and
asserts that the defect is reported as FAIL. A check that never fires is not a check.

    python tests/check_spec.py
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
EXAMPLES = ROOT / "examples"


def run(cmd: list[str]) -> tuple[int, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def build_baseline(tmp: Path) -> dict:
    """Produce a known-good spec/svg/export set to mutate."""
    spec = tmp / "spec.json"
    rc, log = run([sys.executable, str(SCRIPTS / "parse_material.py"),
                   "--material", str(EXAMPLES / "workorder_relation.txt"), "-o", str(spec)])
    assert rc == 0 and spec.exists(), f"parse failed: {log}"
    svg = tmp / "figure.svg"
    rc, log = run([sys.executable, str(SCRIPTS / "build_svg.py"), "--spec", str(spec), "-o", str(svg)])
    assert rc == 0, f"build failed: {log}"
    out = tmp / "out"
    rc, log = run([sys.executable, str(SCRIPTS / "export_assets.py"), "--svg", str(svg),
                   "--out-dir", str(out), "--width-mm", "180", "--dpi", "300"])
    assert rc == 0, f"export failed: {log}"
    return {"spec": spec, "svg": svg, "out": out, "export": out / "export.json"}


def verify(tmp: Path, base: dict, spec_obj: dict | None = None, svg_text: str | None = None,
           export_obj: dict | None = None) -> str:
    spec = tmp / "mut_spec.json"
    svg = tmp / "mut.svg"
    exp = tmp / "mut_export.json"

    spec.write_text(json.dumps(spec_obj if spec_obj is not None else
                               json.loads(base["spec"].read_text(encoding="utf-8")),
                               ensure_ascii=False), encoding="utf-8")
    svg.write_text(svg_text if svg_text is not None else base["svg"].read_text(encoding="utf-8"),
                   encoding="utf-8")
    exp.write_text(json.dumps(export_obj if export_obj is not None else
                              json.loads(base["export"].read_text(encoding="utf-8")),
                              ensure_ascii=False), encoding="utf-8")

    report = tmp / "mut_report.md"
    run([sys.executable, str(SCRIPTS / "verify_figure.py"), "--spec", str(spec), "--svg", str(svg),
         "--material", str(EXAMPLES / "workorder_relation.txt"), "--export", str(exp),
         "--out-dir", str(base["out"]), "-o", str(report)])
    return report.read_text(encoding="utf-8") if report.exists() else ""


def fails_in(report: str) -> list[str]:
    return [ln for ln in report.splitlines() if ln.startswith("| FAIL |")]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    tmp = Path(tempfile.mkdtemp(prefix="figcheck-"))
    checks: list[tuple[str, bool, str]] = []
    try:
        base = build_baseline(tmp)
        good = verify(tmp, base)
        checks.append(("基线：正常图稿应当 0 FAIL", not fails_in(good), str(fails_in(good)[:1])))

        # 1. entity that the material never mentions
        spec = json.loads(base["spec"].read_text(encoding="utf-8"))
        spec["entities"].append({"id": "e999", "label": "VEGFR2", "type": "receptor",
                                 "canonical": "VEGFR2", "alternatives": [], "source": "L3"})
        r = verify(tmp, base, spec_obj=spec)
        checks.append(("材料里没有的实体被报 FAIL", bool(fails_in(r)), str(len(fails_in(r)))))

        # 2. inhibition flipped to activation
        spec = json.loads(base["spec"].read_text(encoding="utf-8"))
        for rel in spec["relations"]:
            if rel["rel"] == "inhibits":
                rel["rel"] = "activates"
                break
        r = verify(tmp, base, spec_obj=spec)
        checks.append(("抑制改成促进被报 FAIL", bool(fails_in(r)), str(fails_in(r)[:1])))

        # 3. legend loses one colour
        spec = json.loads(base["spec"].read_text(encoding="utf-8"))
        spec["categories"] = ["0 h", "6 h", "12 h"]
        spec["legend_by_category"] = {"0 h": "#4C78A8", "6 h": "#F58518"}
        r = verify(tmp, base, spec_obj=spec)
        checks.append(("图例颜色数与类别数不符被报 FAIL", bool(fails_in(r)), str(fails_in(r)[:1])))

        # 4. metric value does not match the source line
        spec = json.loads(base["spec"].read_text(encoding="utf-8"))
        spec["metrics"] = [{"name": "腐蚀电位", "value": 0.99, "unit": "V", "source": "L1"}]
        r = verify(tmp, base, spec_obj=spec)
        checks.append(("数值与原文不符被报 FAIL", bool(fails_in(r)), str(fails_in(r)[:1])))

        # 5. text converted to paths
        svg = base["svg"].read_text(encoding="utf-8")
        stripped = re.sub(r"<text[^>]*>.*?</text>", "", svg, flags=re.S)
        r = verify(tmp, base, svg_text=stripped)
        checks.append(("文字被转成路径被报 FAIL", bool(fails_in(r)), str(fails_in(r)[:1])))

        # 6. PNG size inconsistent with the declared dpi
        exp = json.loads(base["export"].read_text(encoding="utf-8"))
        exp["png_px"] = [900, 600]
        r = verify(tmp, base, export_obj=exp)
        checks.append(("PNG 尺寸与 dpi 不符被报 FAIL", bool(fails_in(r)), str(fails_in(r)[:1])))

        # 7. chart loses axis titles
        spec = json.loads(base["spec"].read_text(encoding="utf-8"))
        spec["figure_type"] = "chart"
        spec["entities"], spec["relations"] = [], []
        spec["categories"] = ["0 h", "6 h"]
        spec["series"] = [{"name": "A", "values": [1.0, 2.0]}]
        spec["legend_by_category"] = {"0 h": "#4C78A8", "6 h": "#F58518"}
        spec["axis"] = {}
        r = verify(tmp, base, spec_obj=spec)
        checks.append(("图表缺轴标题被报 WARN", "| WARN | 标注 |" in r, ""))

        # 8. caption removed
        spec = json.loads(base["spec"].read_text(encoding="utf-8"))
        spec["caption"] = ""
        r = verify(tmp, base, spec_obj=spec)
        checks.append(("缺图注 caption 被报 WARN", "| WARN | 标注 |" in r, ""))

        # 9. layer removed
        svg = base["svg"].read_text(encoding="utf-8")
        no_legend = svg.replace('id="layer-legend"', 'id="layer-extra"')
        r = verify(tmp, base, svg_text=no_legend)
        checks.append(("缺图层被报 FAIL", bool(fails_in(r)), str(fails_in(r)[:1])))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, p, _ in checks if p)
    for name, passed, detail in checks:
        print(("[PASS] " if passed else "[FAIL] ") + name + ("" if passed else f"  <- {detail}"))
    print(f"\n{ok}/{len(checks)} 项通过")
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
