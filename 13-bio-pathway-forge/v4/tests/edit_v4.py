#!/usr/bin/env python3
"""S1 acceptance: starting-figure edit branch (v4).

Checks the six S1 claims end to end:
  1. input_mode=starting_figure, 4 edits applied, edits_failed=[]
  2. untouched 5 entities keep x/y/w/h and data-source
  3. renamed label appears in PDF text; PNG diff bbox stays inside that box
  4. set_metric changes data-node-scale and keeps the 3-tier size legend
  5. two runs give identical SVG/PNG sha256
  6. bad id -> exit != 0 with edit_target_not_found; 2 svgs -> ambiguous
Plus small probes for raster / external / structured inputs.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
EX = ROOT / "examples"
sys.path.insert(0, str(SCRIPTS))

import numpy as np  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402

from export_assets import export  # noqa: E402
from read_svg_spec import parse_svg  # noqa: E402
from verify import check_spec  # noqa: E402  (imports are also exercised)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _rects(svg_text: str) -> dict:
    out = {}
    for m in re.finditer(r"<rect\b[^>]*>", svg_text):
        tag = m.group(0)
        a = dict(re.findall(r'([\w:-]+)="([^"]*)"', tag))
        if a.get("data-role") == "entity":
            out[a["data-entity"]] = {
                "x": float(a["x"]), "y": float(a["y"]),
                "w": float(a["width"]), "h": float(a["height"]),
                "data-source": a.get("data-source"), "scale": a.get("data-node-scale"),
                "fill": a.get("fill"),
            }
    return out


def _run_edit(case_path: Path, out: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "edit_case.py"), "--case", str(case_path),
         "--out", str(out)], capture_output=True, text=True, timeout=300)


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="bio-v4-edit-"))
    checks: dict[str, dict] = {}
    base_svg = (EX / "starting_pathway.svg").read_text(encoding="utf-8")
    base_rects = _rects(base_svg)

    out1 = work / "run1"
    r1 = _run_edit(EX / "case_edit.json", out1)
    res1 = json.loads((out1 / "result.json").read_text(encoding="utf-8"))
    spec1 = json.loads((out1 / "spec.json").read_text(encoding="utf-8"))
    svg1 = (out1 / "figure.svg").read_text(encoding="utf-8")
    rects1 = _rects(svg1)

    checks["input_mode"] = {
        "pass": res1.get("input_mode") == "starting_figure",
        "detail": res1.get("input_mode")}

    checks["edits"] = {
        "pass": (res1.get("edits_applied") == 4 and res1.get("edits_failed") == []
                 and [x["op"] for x in res1.get("edit_records", [])]
                 == ["rename_label", "set_metric", "add_edge", "remove_edge"]),
        "detail": {"applied": res1.get("edits_applied"),
                   "failed": res1.get("edits_failed"),
                   "ops": [x["op"] for x in res1.get("edit_records", [])]}}

    edited_ids = set(res1.get("edit", {}).get("edited_entities", []))
    kept, bad = 0, []
    for eid, b in base_rects.items():
        if eid in edited_ids:
            continue
        cur = rects1.get(eid)
        if not cur:
            bad.append(eid)
            continue
        same = (abs(cur["x"] - b["x"]) <= 0.05 and abs(cur["y"] - b["y"]) <= 0.05
                and abs(cur["w"] - b["w"]) <= 0.05 and abs(cur["h"] - b["h"]) <= 0.05
                and cur["data-source"] == b["data-source"])
        if same:
            kept += 1
        else:
            bad.append(eid)
    checks["preserved_entities"] = {
        "pass": kept == 5 and not bad and edited_ids == {"protein-1"},
        "detail": {"kept": kept, "bad": bad, "edited": sorted(edited_ids)}}

    # PDF text contains the new label (full edited output).
    pdf_text = subprocess.run(["pdftotext", "-layout", str(out1 / "figure.pdf"), "-"],
                              capture_output=True, text=True).stdout
    checks["pdf_label"] = {
        "pass": "EGF_X" in pdf_text and "EGF_X" in svg1,
        "detail": {"pdf_has_EGF_X": "EGF_X" in pdf_text, "svg_has_EGF_X": "EGF_X" in svg1}}

    # Rename-only run: PNG diff bbox must lie inside the renamed entity's box.
    rename_only = work / "rename_only_case.json"
    rename_only.write_text(json.dumps({
        "case_id": "edit-rename-only", "starting_figure": str(EX / "starting_pathway.svg"),
        "edits": [{"op": "rename_label", "entity": "protein-1", "to": "EGF_X"}]}),
        encoding="utf-8")
    out_ren = work / "rename_only"
    r_ren = _run_edit(rename_only, out_ren)
    base_out = work / "base_render"
    base_out.mkdir(parents=True, exist_ok=True)
    export(str(EX / "starting_pathway.svg"), str(base_out), stem="base", dpi=300, width_mm=180)
    png_base = Image.open(base_out / "base.png").convert("RGB")
    png_ren = Image.open(out_ren / "figure.png").convert("RGB")
    diff_bbox = None
    comp_info = {}
    if png_base.size == png_ren.size:
        da = np.abs(np.asarray(png_base).astype(int) - np.asarray(png_ren).astype(int)).max(axis=2)
        ys, xs = np.where(da > 20)
        # The delivered PNG is palette-optimised (global adaptive palette), so
        # changing one label can nudge isolated pixels elsewhere.  Keep only
        # connected components >= 25 px (the real glyph change) and report the
        # noise separately.
        todo = set(zip(ys.tolist(), xs.tolist()))
        comps = []
        while todo:
            seed = todo.pop()
            stack = [seed]
            comp = [seed]
            while stack:
                y0, x0 = stack.pop()
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        nb = (y0 + dy, x0 + dx)
                        if nb in todo:
                            todo.remove(nb)
                            stack.append(nb)
                            comp.append(nb)
            comps.append(comp)
        big = [c for c in comps if len(c) >= 25]
        noise = sum(len(c) for c in comps if len(c) < 25)
        if big:
            bx = [x for c in big for _, x in c]
            by = [y for c in big for y, _ in c]
            diff_bbox = [min(bx), min(by), max(bx) + 1, max(by) + 1]
        comp_info = {"components": len(comps), "big": len(big), "noise_px": noise,
                     "signal_px": sum(len(c) for c in big)}
    b = base_rects["protein-1"]
    vb_w = 1200.0
    scale_px = png_base.size[0] / vb_w
    box_px = [b["x"] * scale_px, b["y"] * scale_px,
              (b["x"] + b["w"]) * scale_px, (b["y"] + b["h"]) * scale_px]
    tol = 3.0
    inside = bool(diff_bbox) and all([
        diff_bbox[0] >= box_px[0] - tol, diff_bbox[1] >= box_px[1] - tol,
        diff_bbox[2] <= box_px[2] + tol, diff_bbox[3] <= box_px[3] + tol])
    checks["png_diff_bbox_in_box"] = {
        "pass": r_ren.returncode == 0 and inside,
        "detail": {"diff_bbox_px": diff_bbox,
                   "entity_box_px": [round(v, 1) for v in box_px],
                   "scale_px": round(scale_px, 4), **comp_info}}

    # set_metric: data-node-scale changes, 3-tier size legend still present.
    e1 = next(e for e in spec1["entities"] if e["id"] == "protein-1")
    scale_now = rects1["protein-1"]["scale"]
    scale_before = base_rects["protein-1"]["scale"]
    size_samples = re.findall(r'data-role="size-sample"', svg1)
    size_keys = sorted(set(re.findall(r'data-legend-key="(size:[a-z]+)"', svg1)))
    enc_size_check = next((c for c in res1["checks"]["items"]
                           if c["id"] == "encoding_size_match"), None)
    checks["set_metric_size"] = {
        "pass": (scale_now != scale_before and str(scale_now) == "0.862"
                 and len(size_samples) == 3
                 and all(k in size_keys for k in ("size:low", "size:mid", "size:high"))
                 and enc_size_check and enc_size_check["status"] == "pass"
                 and any(m["entity"] == "protein-1" for m in res1["edit_records"]
                         if m["op"] == "set_metric")),
        "detail": {"scale_before": scale_before, "scale_after": scale_now,
                   "size_samples": len(size_samples), "size_keys": size_keys,
                   "encoding_size_match": enc_size_check and enc_size_check["status"]}}

    # Determinism: two runs -> identical SVG/PNG sha256.
    out2 = work / "run2"
    r2 = _run_edit(EX / "case_edit.json", out2)
    same_svg = _sha(out1 / "figure.svg") == _sha(out2 / "figure.svg")
    same_png = _sha(out1 / "figure.png") == _sha(out2 / "figure.png")
    checks["deterministic"] = {
        "pass": same_svg and same_png,
        "detail": {"svg_sha_equal": same_svg, "png_sha_equal": same_png,
                   "svg_sha256": _sha(out1 / "figure.svg"),
                   "png_sha256": _sha(out1 / "figure.png")}}

    # Bad id -> non-zero exit + edit_target_not_found.
    bad_dir = work / "badid"
    bad_dir.mkdir()
    (bad_dir / "case.json").write_text(json.dumps({
        "case_id": "bad", "starting_figure": str(EX / "starting_pathway.svg"),
        "edits": [{"op": "rename_label", "entity": "does-not-exist", "to": "X"}]}),
        encoding="utf-8")
    r_bad = subprocess.run([sys.executable, str(SCRIPTS / "edit_case.py"),
                            "--case", str(bad_dir / "case.json"),
                            "--out", str(bad_dir / "out")],
                           capture_output=True, text=True, timeout=120)
    blob = (r_bad.stdout + r_bad.stderr)
    checks["bad_target"] = {
        "pass": r_bad.returncode != 0 and "edit_target_not_found" in blob,
        "detail": {"returncode": r_bad.returncode, "stdout": r_bad.stdout.strip()[:200]}}

    # Two svgs in the directory -> starting_figure_ambiguous.
    amb = work / "amb"
    amb.mkdir()
    shutil.copyfile(EX / "starting_pathway.svg", amb / "a.svg")
    shutil.copyfile(EX / "starting_pathway.svg", amb / "b.svg")
    (amb / "case.json").write_text('{"case_id":"amb"}', encoding="utf-8")
    r_amb = subprocess.run([sys.executable, str(SCRIPTS / "run_case.py"),
                            "--case", str(amb / "case.json"), "--out", str(amb / "out")],
                           capture_output=True, text=True, timeout=120)
    checks["ambiguous"] = {
        "pass": r_amb.returncode != 0 and "starting_figure_ambiguous" in (r_amb.stdout + r_amb.stderr),
        "detail": {"returncode": r_amb.returncode, "stdout": r_amb.stdout.strip()[:200]}}

    # Raster starting figure: recorded as starting_figure_raster, refused, no OCR.
    ras = work / "raster"
    ras.mkdir()
    Image.new("RGB", (200, 100), "white").save(ras / "starting_figure.png")
    (ras / "case.json").write_text('{"case_id":"raster-1"}', encoding="utf-8")
    r_ras = subprocess.run([sys.executable, str(SCRIPTS / "run_case.py"),
                            "--case", str(ras / "case.json"), "--out", str(ras / "out")],
                           capture_output=True, text=True, timeout=120)
    rras = json.loads((ras / "out" / "result.json").read_text(encoding="utf-8"))
    checks["raster_refused"] = {
        "pass": (rras.get("input_mode") == "starting_figure_raster"
                 and rras.get("status") == "error" and r_ras.returncode != 0),
        "detail": {"input_mode": rras.get("input_mode"), "status": rras.get("status"),
                   "error": rras.get("error", "")[:120]}}

    # External SVG (no data-*): rebuilt from <text>, provenance inherited.
    ext = work / "external"
    ext.mkdir()
    (ext / "in.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400">'
        '<text x="50" y="80" font-size="20">EGFR</text>'
        '<text x="50" y="120" font-size="20">AKT</text></svg>', encoding="utf-8")
    (ext / "case.json").write_text('{"case_id":"ext-1","starting_figure":"in.svg"}',
                                   encoding="utf-8")
    r_ext = subprocess.run([sys.executable, str(SCRIPTS / "edit_case.py"),
                            "--case", str(ext / "case.json"), "--out", str(ext / "out")],
                           capture_output=True, text=True, timeout=120)
    spex = json.loads((ext / "out" / "spec.json").read_text(encoding="utf-8"))
    checks["external_inherited"] = {
        "pass": (spex["entities"] and all(e["source"].get("provenance") == "inherited"
                                          for e in spex["entities"])
                 and not any(e["source"].get("line") for e in spex["entities"])),
        "detail": {"format": r_ext.returncode, "n": len(spex["entities"]),
                   "sources": [e["source"] for e in spex["entities"]][:2]}}

    # Structured input: case.json entities/relations/metrics are really consumed.
    st = work / "structured"
    st.mkdir()
    (st / "case.json").write_text(json.dumps({
        "case_id": "struct-1",
        "entities": [
            {"id": "e1", "label": "EGFR", "type": "protein", "compartment": "membrane"},
            {"id": "e2", "label": "AKT", "type": "protein", "compartment": "intracellular"},
            {"id": "e3", "label": "MYC", "type": "gene", "compartment": "nucleus"}],
        "relations": [{"from": "e1", "to": "e2", "type": "activation"},
                      {"from": "e2", "to": "e3", "type": "phosphorylation"}],
        "metrics": {"EGFR": {"表达量": 8.2}, "AKT": {"表达量": 3.1}}}),
        encoding="utf-8")
    r_st = subprocess.run([sys.executable, str(SCRIPTS / "run_case.py"),
                           "--case", str(st / "case.json"), "--out", str(st / "out")],
                          capture_output=True, text=True, timeout=120)
    rst = json.loads((st / "out" / "result.json").read_text(encoding="utf-8"))
    checks["structured_consumed"] = {
        "pass": (rst.get("input_mode") == "structured_source"
                 and rst["counts"]["entities"] == 3 and rst["counts"]["edges"] == 2
                 and r_st.returncode == 0 and rst["checks"]["fail"] == 0),
        "detail": {"input_mode": rst.get("input_mode"), "counts": rst.get("counts"),
                   "fail": rst["checks"]["fail"]}}

    passed = all(v["pass"] for v in checks.values())
    report = {"schema": "bio-v4-edit/1", "pass": passed,
              "fail_count": sum(0 if v["pass"] else 1 for v in checks.values()),
              "checks": checks}
    out_path = HERE / "edit_v4_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"pass": report["pass"], "fail_count": report["fail_count"],
                      "fail": [k for k, v in checks.items() if not v["pass"]]},
                     ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
