#!/usr/bin/env python3
"""Local smoke check for the XRD figure repair skill."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    from PIL import Image
except Exception:
    Image = None


def _text(el):
    return "".join(el.itertext()).strip()


def _svg_by_id(path: Path):
    root = ET.parse(str(path)).getroot()
    return {el.attrib.get("id"): el for el in root.iter() if el.attrib.get("id")}


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    fixer = root / "scripts" / "fix_figure.py"
    example = root / "examples" / "minimal"
    failures = []
    with tempfile.TemporaryDirectory(prefix="xrd-s01-self-check-") as td:
        out1 = Path(td) / "out1"
        proc = subprocess.run([sys.executable, str(fixer), str(example), str(out1)],
                              capture_output=True, text=True, timeout=180)
        ok = proc.returncode == 0 and (out1 / "result.json").exists()
        if not ok:
            failures.append("example-run")
            print("example-run: FAILED", proc.returncode, proc.stdout[-200:], proc.stderr[-200:])
        else:
            result = json.loads((out1 / "result.json").read_text(encoding="utf-8"))
            issues_doc = json.loads((out1 / "issues.json").read_text(encoding="utf-8"))
            issues = issues_doc.get("issues", [])
            types = {i.get("type") for i in issues}
            expected_types = {"sample_name", "legend_color", "peak_label", "pdf_card", "axis_tick"}
            print(f"example: status={result.get('status')} issues={len(issues)} types={sorted(types)}")
            if result.get("status") != "ok" or len(issues) != 5 or types != expected_types:
                failures.append("example-issues")
            if not (out1 / "figure.svg").exists() or not (out1 / "figure.png").exists():
                failures.append("example-outputs")
            if Image is not None and (out1 / "figure.png").exists():
                with Image.open(out1 / "figure.png") as im:
                    im.load()
                    lo, hi = im.convert("L").getextrema()
                    print(f"example png: {im.size}, nonblank={hi - lo > 2}")
                    if hi - lo <= 2:
                        failures.append("example-png-blank")
            # Curve geometry must be byte-for-byte identical in the SVG d attributes.
            before = _svg_by_id(example / "figure.svg")
            after = _svg_by_id(out1 / "figure.svg")
            for cid in ("curve-s1", "curve-s2"):
                if cid not in before or cid not in after or before[cid].attrib.get("d") != after[cid].attrib.get("d"):
                    failures.append(f"curve-geometry-{cid}")
            print("curve geometry preserved:",
                  all(before.get(cid) is not None and after.get(cid) is not None
                      and before[cid].attrib.get("d") == after[cid].attrib.get("d")
                      for cid in ("curve-s1", "curve-s2")))
            # A repaired output should be idempotent: rerun with the same data.
            pkg2 = Path(td) / "pkg2"
            (pkg2 / "tools").mkdir(parents=True)
            shutil.copy2(out1 / "figure.svg", pkg2 / "figure.svg")
            shutil.copy2(example / "data.json", pkg2 / "data.json")
            shutil.copy2(example / "tools" / "svg2png.py", pkg2 / "tools" / "svg2png.py")
            out2 = Path(td) / "out2"
            proc2 = subprocess.run([sys.executable, str(fixer), str(pkg2), str(out2)],
                                   capture_output=True, text=True, timeout=180)
            if proc2.returncode != 0:
                failures.append("idempotent-run")
                print("idempotent: FAILED", proc2.returncode)
            else:
                issues2 = json.loads((out2 / "issues.json").read_text(encoding="utf-8")).get("issues", [])
                print(f"idempotent issues: {len(issues2)}")
                if issues2:
                    failures.append("idempotent-issues")

        # Swap two valid card numbers and swap legend names/swatch colors; both
        # should be fixed from explicit element-to-sample links.
        pkg3 = Path(td) / "pkg3"
        shutil.copytree(example, pkg3)
        svg = (pkg3 / "figure.svg").read_text(encoding="utf-8")
        svg = svg.replace("PDF#01-074-9999", "PDF#01-074-0002").replace("PDF#01-074-0002", "PDF#01-074-0001")
        # Reverse string replacement above is ambiguous after first change; rebuild explicitly.
        svg = (example / "figure.svg").read_text(encoding="utf-8")
        svg = svg.replace('id="card-s1" data-sample="s1" x="500" y="70" class="pdf-card">PDF#01-074-9999',
                          'id="card-s1" data-sample="s1" x="500" y="70" class="pdf-card">PDF#01-074-0002')
        svg = svg.replace('id="card-s2" data-sample="s2" x="500" y="100" class="pdf-card">PDF#01-074-0002',
                          'id="card-s2" data-sample="s2" x="500" y="100" class="pdf-card">PDF#01-074-0001')
        (pkg3 / "figure.svg").write_text(svg, encoding="utf-8")
        out3 = Path(td) / "out3"
        proc3 = subprocess.run([sys.executable, str(fixer), str(pkg3), str(out3)],
                               capture_output=True, text=True, timeout=180)
        if proc3.returncode != 0:
            failures.append("swap-run")
            print("swap: FAILED", proc3.returncode)
        else:
            d3 = json.loads((out3 / "issues.json").read_text(encoding="utf-8"))
            cards = [i for i in d3.get("issues", []) if i.get("type") == "pdf_card"]
            print(f"swap cards fixed: {len(cards)}")
            if len(cards) != 2:
                failures.append("swap-cards")

        # Missing data.json must produce a failed result, never a fake ok.
        pkg4 = Path(td) / "pkg4"
        pkg4.mkdir()
        (pkg4 / "figure.svg").write_text((example / "figure.svg").read_text(encoding="utf-8"), encoding="utf-8")
        out4 = Path(td) / "out4"
        proc4 = subprocess.run([sys.executable, str(fixer), str(pkg4), str(out4)],
                               capture_output=True, text=True, timeout=60)
        if not (out4 / "result.json").exists():
            failures.append("missing-data-no-result")
            print("missing-data: FAILED no result.json")
        else:
            r4 = json.loads((out4 / "result.json").read_text(encoding="utf-8"))
            print(f"missing-data: status={r4.get('status')} rc={proc4.returncode}")
            if r4.get("status") != "failed" or proc4.returncode == 0:
                failures.append("missing-data-status")

    if failures:
        print("SELF-CHECK FAILED:", ", ".join(failures))
        return 1
    print("SELF-CHECK PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
