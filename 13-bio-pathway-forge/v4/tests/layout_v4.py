#!/usr/bin/env python3
"""S3 acceptance: layout overlap + label contrast (v4).

- examples/layout_chain8.txt, layout_chain10.txt, layout_branch4.txt:
  layout_no_overlap passes and an independent rectangle-intersection audit
  on the rendered SVG finds 0 overlapping pairs (narrow columns shrink the
  base box; crowded cells grow their compartment band).
- encoded (and the other old examples): every entity label has WCAG contrast
  >= 4.5 against its own entity fill.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
EX = ROOT / "examples"
sys.path.insert(0, str(SCRIPTS))

from render_svg import contrast_ratio  # noqa: E402


def _run_case(text: Path, work: Path) -> tuple[dict, str]:
    case = work / (text.stem + ".json")
    case.write_text(json.dumps({"case_id": text.stem, "material_path": str(text)}),
                    encoding="utf-8")
    out = work / text.stem
    subprocess.run([sys.executable, str(SCRIPTS / "run_case.py"), "--case", str(case),
                    "--out", str(out)], capture_output=True, text=True, timeout=300)
    return (json.loads((out / "result.json").read_text(encoding="utf-8")),
            (out / "figure.svg").read_text(encoding="utf-8"))


def _rects(svg: str) -> dict:
    out = {}
    for m in re.finditer(r"<rect\b[^>]*>", svg):
        a = dict(re.findall(r'([\w:-]+)="([^"]*)"', m.group(0)))
        if a.get("data-role") == "entity":
            out[a["data-entity"]] = (float(a["x"]), float(a["y"]),
                                     float(a["width"]), float(a["height"]), a.get("fill"))
    return out


def _overlaps(rects: dict) -> list:
    ids = list(rects)
    bad = []
    for i in range(len(ids)):
        x1, y1, w1, h1, _ = rects[ids[i]]
        for j in range(i + 1, len(ids)):
            x2, y2, w2, h2, _ = rects[ids[j]]
            if x1 < x2 + w2 and x2 < x1 + w1 and y1 < y2 + h2 and y2 < y1 + h1:
                bad.append((ids[i], ids[j]))
    return bad


def _labels(svg: str) -> dict:
    out = {}
    for m in re.finditer(r"<text\b[^>]*>", svg):
        tag = m.group(0)
        a = dict(re.findall(r'([\w:-]+)="([^"]*)"', tag))
        if a.get("data-role") == "entity-label":
            out[a["data-entity"]] = a.get("fill")
    return out


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="bio-v4-layout-"))
    checks: dict[str, dict] = {}

    for name in ("layout_chain8", "layout_chain10", "layout_branch4"):
        res, svg = _run_case(EX / f"{name}.txt", work)
        rects = _rects(svg)
        bad = _overlaps(rects)
        chk = next((c for c in res["checks"]["items"] if c["id"] == "layout_no_overlap"), None)
        checks[name] = {
            "pass": (res["checks"]["fail"] == 0 and chk is not None
                     and chk["status"] == "pass" and not bad),
            "detail": {"status": res["status"], "fail": res["checks"]["fail"],
                       "n_entities": len(rects), "overlaps": bad,
                       "layout_no_overlap": chk and chk["detail"],
                       "svg_size": re.search(r'width="([0-9.]+)" height="([0-9.]+)"',
                                             svg).groups()}}

    # Label contrast on encoded plus the other old examples.
    contrast_rows = {}
    all_ok = True
    for name in ("encoded", "naming", "pathway", "full"):
        res, svg = _run_case(EX / f"{name}.txt", work)
        rects = _rects(svg)
        labels = _labels(svg)
        worst, n = 9.0, 0
        miss = []
        for eid, ink in labels.items():
            fill = rects.get(eid, (0, 0, 0, 0, None))[4]
            if not fill or not ink:
                miss.append(eid)
                continue
            cr = contrast_ratio(fill, ink)
            worst = min(worst, cr)
            n += 1
        good = not miss and worst >= 4.5 and n == len(rects)
        contrast_rows[name] = {"pass": good, "detail": {
            "labels": n, "entities": len(rects), "min_contrast": round(worst, 3),
            "missing": miss, "fail": res["checks"]["fail"]}}
        all_ok = all_ok and good
    checks["label_contrast"] = {"pass": all_ok, "detail": contrast_rows}

    passed = all(v["pass"] for v in checks.values())
    report = {"schema": "bio-v4-layout/1", "pass": passed,
              "fail_count": sum(0 if v["pass"] else 1 for v in checks.values()),
              "checks": checks}
    (HERE / "layout_v4_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"pass": passed, "fail_count": report["fail_count"],
                      "fail": [k for k, v in checks.items() if not v["pass"]]},
                     ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
