#!/usr/bin/env python3
"""v3 hard verification: two clean processes/dirs, hashes, edit-and-reexport, size encoding."""
from __future__ import annotations
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops
from pypdf import PdfReader, PdfWriter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
CASES = ("pathway", "naming", "encoded", "full")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def canonical_pdf_bytes(path: str) -> bytes:
    r = PdfReader(path)
    w = PdfWriter()
    for page in r.pages:
        w.add_page(page)
    w.add_metadata({"/Creator": "bio-pathway-forge-v3",
                    "/Producer": "cairo-or-matplotlib-rendered",
                    "/CreationDate": "D:20000101000000Z"})
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def run_case_process(case_name: str, out: Path) -> None:
    r = subprocess.run([sys.executable, str(SCRIPTS / "run_case.py"),
                        "--case", str(ROOT / "examples" / f"case_{case_name}.json"),
                        "--out", str(out)], capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1000:] or r.stdout[-1000:])


def extract_pdf_text(path: Path) -> str:
    r = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                       capture_output=True, text=True, timeout=30)
    return r.stdout if r.returncode == 0 else ""


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="bio-v3-hard-") as td:
        base = Path(td)
        cross_rows, cross_fail = [], []
        for c in CASES:
            dirs = [base / f"run{a}" / c for a in ("A", "B")]
            for d in dirs:
                d.mkdir(parents=True, exist_ok=True)
                run_case_process(c, d)
            row = {"case": c, "hashes": {}}
            for fname in ("figure.svg", "figure.png", "figure.pdf"):
                if fname == "figure.pdf":
                    a = canonical_pdf_bytes(str(dirs[0] / fname))
                    b = canonical_pdf_bytes(str(dirs[1] / fname))
                else:
                    a = (dirs[0] / fname).read_bytes()
                    b = (dirs[1] / fname).read_bytes()
                same = a == b
                row["hashes"][fname] = {"same": same, "sha256_a": _sha(a), "sha256_b": _sha(b)}
                if not same:
                    cross_fail.append(f"{c}/{fname}")
            # also include strict verify counts from the first clean build
            res = json.load(open(dirs[0] / "result.json", encoding="utf-8"))
            row["status"] = res["status"]
            row["checks"] = {k: res["checks"][k] for k in ("pass", "fail", "skipped")}
            cross_rows.append(row)
        cross = {"cases": cross_rows,
                 "comparisons": sum(len(r["hashes"]) for r in cross_rows),
                 "mismatches": cross_fail,
                 "status": "PASS" if not cross_fail else "FAIL"}

        # Edit a label in the generated SVG, re-export, and verify SVG/PDF/PNG all change.
        edit_case = "pathway"
        base_dir = base / "edit_base"
        base_dir.mkdir()
        run_case_process(edit_case, base_dir)
        svg_path = base_dir / "figure.svg"
        svg = svg_path.read_text(encoding="utf-8")
        old_label, new_label = "EGF", "EGF_X"
        pat = re.compile(r'(<text\b[^>]*data-role="entity-label"[^>]*>)' + re.escape(old_label) + r'(</text>)')
        if not pat.search(svg):
            raise RuntimeError("edit target label EGF not found in SVG")
        edited_svg = pat.sub(r"\1" + new_label + r"\2", svg, count=1)
        edited_dir = base / "edit_export"
        edited_dir.mkdir()
        edited_svg_path = edited_dir / "figure.svg"
        edited_svg_path.write_text(edited_svg, encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPTS / "export_assets.py"),
                            "--svg", str(edited_svg_path), "--out", str(edited_dir),
                            "--stem", "edited", "--dpi", "300", "--width-mm", "180"],
                           capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            raise RuntimeError(r.stderr[-1000:] or r.stdout[-1000:])
        base_text = extract_pdf_text(base_dir / "figure.pdf")
        edited_text = extract_pdf_text(edited_dir / "edited.pdf")
        ib = Image.open(base_dir / "figure.png").convert("RGB")
        ie = Image.open(edited_dir / "edited.png").convert("RGB")
        pixel_changed = ib.tobytes() != ie.tobytes()
        diff_bbox = ImageChops.difference(ib, ie).getbbox() if ib.size == ie.size else None
        if ib.size == ie.size:
            da = np.abs(np.asarray(ib).astype(int) - np.asarray(ie).astype(int)).max(axis=2)
            ys, xs = np.where(da > 20)
            strong_bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None
            strong_pixels = int((da > 20).sum())
        else:
            strong_bbox, strong_pixels = None, 0
        edit = {
            "case": edit_case,
            "edited_label": {"old": old_label, "new": new_label},
            "svg_contains_new": (">" + new_label + "</text>") in edited_svg,
            "svg_changed": edited_svg != svg,
            "pdf_text_contains_new": new_label in edited_text,
            "pdf_text_changed": base_text != edited_text,
            "png_pixel_changed": pixel_changed,
            "png_size_same": ib.size == ie.size,
            "png_diff_bbox": diff_bbox,
            "png_diff_bbox_threshold20": strong_bbox,
            "png_diff_pixels_threshold20": strong_pixels,
            "status": "PASS" if (edited_svg != svg and new_label in edited_text
                                 and base_text != edited_text and pixel_changed) else "FAIL",
        }

        # Size=表达量 implementation/proof.
        enc_dir = base / "size_check"
        enc_dir.mkdir()
        run_case_process("encoded", enc_dir)
        enc_svg = (enc_dir / "figure.svg").read_text(encoding="utf-8")
        scales = re.findall(r'data-role="entity"[^>]*data-node-scale="([\d.]+)"', enc_svg)
        size_samples = re.findall(r'data-role="size-sample"[^>]*data-node-scale="([\d.]+)"', enc_svg)
        size_legend_items = re.findall(r'data-legend-key="size:(?:low|mid|high)"', enc_svg)
        size_encoding = {
            "decision": "implemented",
            "entity_scales_sample": scales[:6],
            "unique_entity_scales": sorted(set(scales)),
            "legend_size_samples": len(size_samples),
            "legend_size_keys": len(size_legend_items),
            "status": "PASS" if (len(set(scales)) >= 2 and len(size_samples) >= 3
                                 and len(size_legend_items) >= 3) else "FAIL",
        }

        report = {"schema": "bio-v3-hard-verify/v1",
                  "cross_process": cross,
                  "edit_reexport": edit,
                  "size_encoding": size_encoding,
                  "status": "PASS" if (cross["status"] == "PASS" and edit["status"] == "PASS"
                                       and size_encoding["status"] == "PASS") else "FAIL"}
        (HERE / "hard_verify_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({
            "status": report["status"],
            "cross_comparisons": cross["comparisons"],
            "cross_mismatches": cross["mismatches"],
            "edit": {k: edit[k] for k in ("status", "svg_changed", "pdf_text_contains_new",
                                          "pdf_text_changed", "png_pixel_changed", "png_diff_bbox_threshold20",
                                          "png_diff_pixels_threshold20")},
            "size": {k: size_encoding[k] for k in ("decision", "unique_entity_scales",
                                                   "legend_size_samples", "legend_size_keys", "status")},
        }, ensure_ascii=False, indent=1))
        return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
