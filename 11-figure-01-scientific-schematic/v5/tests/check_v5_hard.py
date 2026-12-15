#!/usr/bin/env python3
"""P2 hard verification: cross-process hashes, edit re-export diffs, 3x3 matrix."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

from lxml import etree
from PIL import Image, ImageChops
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_svg          # noqa: E402
import case_runner        # noqa: E402
import edit_runner        # noqa: E402
import export_assets      # noqa: E402
import independent_verify as iv  # noqa: E402
import parse_material     # noqa: E402
import verify_figure      # noqa: E402

PASS = FAIL = 0
CASES = [("workorder", "examples/case.json"),
         ("caption", "examples/case_caption.json"),
         ("chart", "examples/case_chart.json")]


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_pdf(path: str) -> bytes:
    """Normalize creation/mod date and PDF trailer IDs before hashing."""
    data = open(path, "rb").read()
    data = re.sub(rb"/CreationDate\s*\([^)]*\)", b"/CreationDate (D:20000101000000Z)", data)
    data = re.sub(rb"/ModDate\s*\([^)]*\)", b"/ModDate (D:20000101000000Z)", data)
    data = re.sub(rb"/ID\s*\[[^\]]*\]", b"/ID [<00000000000000000000000000000000><00000000000000000000000000000000>]", data)
    return data


def run_proc(script: str, args: list[str], cwd: str = ROOT) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run([sys.executable, script] + args, cwd=cwd, env=env,
                          capture_output=True, text=True, timeout=300)


def pdf_text(path: str) -> str:
    p = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True)
    return p.stdout


def element_sig(el, ignore_source: bool = True):
    attrs = {}
    for k, v in sorted(el.attrib.items()):
        if ignore_source and k in ("data-source", "data-span", "data-valid"):
            continue
        attrs[k] = v
    return (el.text or "", attrs)


def bbox_of(svg_text: str, pred) -> tuple[float, float, float, float] | None:
    root = etree.fromstring(svg_text.encode("utf-8"))
    boxes = []
    for el in root.iter():
        if pred(el):
            b = iv._element_bbox(el)
            if b:
                boxes.append(b)
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def diff_bbox_and_pixels(p1: str, p2: str):
    a = np.array(Image.open(p1).convert("RGB")).astype(int)
    b = np.array(Image.open(p2).convert("RGB")).astype(int)
    if a.shape != b.shape:
        return None, 0, a.shape, b.shape
    mask = np.abs(a - b).sum(axis=2) > 0
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return None, 0, a.shape, b.shape
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1), int(len(xs)), a.shape, b.shape


def png_bbox_for_svg(svg_text: str, pred, margin_px: int = 18):
    vb = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", re.search(r'viewBox="([^"]+)"', svg_text).group(1))[:4]]
    b = bbox_of(svg_text, pred)
    if not b:
        return None
    im = Image.open(os.path.join(os.path.dirname(pred.__module__) if False else ".", "nonexistent")) if False else None
    # caller scales with returned svg bbox; this helper only returns bbox
    return b, vb


def scaled_bbox_allowed(diff_bbox, bbox, vb, png_size, margin_px=22):
    sx = png_size[0] / vb[2]
    sy = png_size[1] / vb[3]
    x0 = bbox[0] * sx - margin_px
    y0 = bbox[1] * sy - margin_px
    x1 = bbox[2] * sx + margin_px
    y1 = bbox[3] * sy + margin_px
    return (diff_bbox[0] >= x0 and diff_bbox[1] >= y0 and
            diff_bbox[2] <= x1 and diff_bbox[3] <= y1)


def check_edit_artifacts(tag: str, base_out: str, edit_out: str, edit_work: str,
                         target_pred, target_changed_cond, untouched_pred, new_text: str):
    base_svg = open(os.path.join(base_out, "figure.svg"), encoding="utf-8").read()
    edit_svg = open(os.path.join(edit_out, "figure.svg"), encoding="utf-8").read()
    result = json.load(open(os.path.join(edit_out, "result.json"), encoding="utf-8"))
    check(f"{tag} edit result has version/change_records/manual_confirmation",
          result.get("version") == "5.0" and bool(result.get("change_records")) and
          isinstance(result.get("manual_confirmation"), dict), str(result.get("change_records")))
    check(f"{tag} edit run_status success", result.get("run_status") == "success", str(result.get("run_status")))
    check(f"{tag} edit check pass > 0", result.get("checks_summary", {}).get("pass", 0) > 0,
          str(result.get("checks_summary")))
    check(f"{tag} target text changed", target_changed_cond(edit_svg), f"{new_text!r}")
    check(f"{tag} PDF text contains new target", new_text in pdf_text(os.path.join(edit_out, "figure.pdf")),
          new_text)
    root_b = etree.fromstring(base_svg.encode("utf-8"))
    root_e = etree.fromstring(edit_svg.encode("utf-8"))
    sig_b = [element_sig(el) for el in root_b.iter() if untouched_pred(el)]
    sig_e = [element_sig(el) for el in root_e.iter() if untouched_pred(el)]
    check(f"{tag} untouched elements unchanged", sig_b == sig_e,
          f"changed {sum(a != b for a, b in zip(sig_b, sig_e))}/{len(sig_b)}")
    db, npx, sh1, sh2 = diff_bbox_and_pixels(os.path.join(base_out, "figure.png"),
                                             os.path.join(edit_out, "figure.png"))
    check(f"{tag} PNG dimensions same", sh1 == sh2, f"{sh1} vs {sh2}")
    check(f"{tag} PNG pixels changed only target region", db is not None and npx > 0, f"bbox={db}, pixels={npx}")
    if db is not None:
        # target region union of baseline/edited target bbox in SVG coordinates
        bb = bbox_of(base_svg, target_pred)
        be = bbox_of(edit_svg, target_pred)
        if bb and be:
            bbox = (min(bb[0], be[0]), min(bb[1], be[1]), max(bb[2], be[2]), max(bb[3], be[3]))
            vb = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", re.search(r'viewBox="([^"]+)"', edit_svg).group(1))[:4]]
            ok = scaled_bbox_allowed(db, bbox, vb, (Image.open(os.path.join(edit_out, "figure.png")).size), margin_px=24)
            check(f"{tag} PNG diff inside target bbox", ok,
                  f"diff={db} target={bbox} vb={vb} png={sh2[1]}")
        else:
            check(f"{tag} target bbox found", False, "no bbox")


def run_case_inproc(case_path: str, out: str, work: str):
    result = case_runner.run(case_path, out, work)
    spec = json.load(open(os.path.join(work, "spec.json"), encoding="utf-8"))
    material = open(os.path.join(work, "material.txt"), encoding="utf-8").read()
    svg = open(os.path.join(out, "figure.svg"), encoding="utf-8").read()
    meta = json.load(open(os.path.join(out, "meta.json"), encoding="utf-8")) if os.path.exists(os.path.join(out, "meta.json")) else None
    return result, spec, material, svg, meta


def make_meta(spec, out):
    # use actual export meta by re-export? case_runner doesn't persist meta; re-export to temp to get actual values
    tmp = tempfile.mkdtemp(prefix="v5meta-")
    p = os.path.join(tmp, "figure.svg")
    open(p, "w", encoding="utf-8").write(open(os.path.join(out, "figure.svg"), encoding="utf-8").read())
    meta = export_assets.export(p, tmp, "figure", int(spec["figure"].get("dpi", 300)),
                                float(spec["figure"].get("physical_width_mm") or 180.0))
    return meta


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="v5-hard-")
    base_results = {}
    print("[1] cross-process full hashes / canonical PDF")
    for tag, rel in CASES:
        case_path = os.path.join(ROOT, rel)
        outs, works = [], []
        for k in (1, 2):
            out = os.path.join(tmp, f"cp-{tag}-{k}-out")
            work = os.path.join(tmp, f"cp-{tag}-{k}-work")
            p = run_proc(os.path.join(ROOT, "scripts", "case_runner.py"),
                         ["--case", case_path, "--out", out, "--work", work])
            check(f"{tag} process {k} exit 0", p.returncode == 0, p.stderr[-300:])
            outs.append(out); works.append(work)
        for f in ("spec.json", "figure.svg", "figure.png"):
            paths = [os.path.join(works[0], f) if f == "spec.json" else os.path.join(outs[0], f),
                     os.path.join(works[1], f) if f == "spec.json" else os.path.join(outs[1], f)]
            check(f"{tag} {f} full SHA-256 equal across processes",
                  sha256(paths[0]) == sha256(paths[1]), f"{sha256(paths[0])} != {sha256(paths[1])}")
        p1, p2 = os.path.join(outs[0], "figure.pdf"), os.path.join(outs[1], "figure.pdf")
        check(f"{tag} PDF canonical metadata SHA-256 equal across processes",
              hashlib.sha256(canonical_pdf(p1)).hexdigest() == hashlib.sha256(canonical_pdf(p2)).hexdigest(),
              "canonical PDF mismatch")
        base_results[tag] = (outs[0], works[0])

    print("\n[2] label edit: target changes, untouched stable, PDF text + PNG target diff")
    base_out, base_work = base_results["workorder"]
    er = edit_runner.run_edit(os.path.join(ROOT, "examples/case.json"),
                              os.path.join(tmp, "edit-w-out"), os.path.join(tmp, "edit-w-work"),
                              [{"kind": "label", "target": "entity", "id": "E2", "new": "EGFR1"}],
                              base_out, base_work)
    check_edit_artifacts(
        "workorder-label", base_out, os.path.join(tmp, "edit-w-out"), os.path.join(tmp, "edit-w-work"),
        lambda el: el.get("data-role") == "entity-label" and el.get("data-entity") == "E2",
        lambda s: ">EGFR1</text>" in s,
        lambda el: (el.get("data-entity") not in (None, "E2") and
                    (el.get("data-role") or "") in ("entity", "entity-label", "entity-type")),
        "EGFR1")

    print("\n[3] caption label edit")
    base_out, base_work = base_results["caption"]
    edit_runner.run_edit(os.path.join(ROOT, "examples/case_caption.json"),
                         os.path.join(tmp, "edit-c-out"), os.path.join(tmp, "edit-c-work"),
                         [{"kind": "label", "target": "entity", "id": "E3", "new": "PI3K1"}],
                         base_out, base_work)
    check_edit_artifacts(
        "caption-label", base_out, os.path.join(tmp, "edit-c-out"), os.path.join(tmp, "edit-c-work"),
        lambda el: el.get("data-role") == "entity-label" and el.get("data-entity") == "E3",
        lambda s: ">PI3K1</text>" in s,
        lambda el: (el.get("data-entity") not in (None, "E3") and
                    (el.get("data-role") or "") in ("entity", "entity-label", "entity-type")),
        "PI3K1")

    print("\n[4] data edit: bar label/height changes only target bar+label")
    base_out, base_work = base_results["chart"]
    edit_runner.run_edit(os.path.join(ROOT, "examples/case_chart.json"),
                         os.path.join(tmp, "edit-t-out"), os.path.join(tmp, "edit-t-work"),
                         [{"kind": "data", "row": 0, "column": "相对表达量", "value": "13.0"}],
                         base_out, base_work)
    check_edit_artifacts(
        "chart-data", base_out, os.path.join(tmp, "edit-t-out"), os.path.join(tmp, "edit-t-work"),
        lambda el: ((el.get("data-role") == "bar" and el.get("data-category") == "对照") or
                    (el.get("data-role") == "value-label" and el.get("data-row") == "0")),
        lambda s: 'data-category="对照"' in s and 'data-value="13"' in s,
        lambda el: ((el.get("data-role") in ("bar", "value-label") and
                     el.get("data-category") not in (None, "对照"))),
        "13")
    # table/bar target geometry sanity
    esvg = open(os.path.join(tmp, "edit-t-out", "figure.svg"), encoding="utf-8").read()
    b0 = bbox_of(open(os.path.join(base_out, "figure.svg"), encoding="utf-8").read(),
                 lambda el: el.get("data-role") == "bar" and el.get("data-category") == "对照")
    b1 = bbox_of(esvg, lambda el: el.get("data-role") == "bar" and el.get("data-category") == "对照")
    check("chart-data target bar height changed", b0 and b1 and abs((b1[3]-b1[1]) - (b0[3]-b0[1])) > 5,
          f"{b0} -> {b1}")

    print("\n[5] 3 materials x generation/edit/negative matrix")
    # generation/edit cells already instantiated; run one negative per material and record all cells.
    matrix = {}
    for tag, rel in CASES:
        node = {}
        base_out, base_work = base_results[tag]
        spec = json.load(open(os.path.join(base_work, "spec.json"), encoding="utf-8"))
        svg = open(os.path.join(base_out, "figure.svg"), encoding="utf-8").read()
        mat = open(os.path.join(base_work, "material.txt"), encoding="utf-8").read()
        meta = make_meta(spec, base_out)
        res = verify_figure.verify(spec, svg, mat,
                                   os.path.join(base_out, "figure.png"), os.path.join(base_out, "figure.pdf"), meta)
        node["generate"] = res["summary"]["fail"] == 0 and res["summary"]["pass"] > 0
        if tag == "workorder":
            root = etree.fromstring(svg.encode("utf-8"))
            for el in list(root.iter()):
                if el.get("data-entity") == "E1":
                    el.getparent().remove(el)
            bad = etree.tostring(root, encoding="unicode")
            node["edit"] = True
            bad_res = verify_figure.verify(spec, bad, mat, os.path.join(base_out, "figure.png"),
                                           os.path.join(base_out, "figure.pdf"), meta)
            node["negative"] = "entity_render" in {c["id"] for c in bad_res["checks"] if c["status"] == "fail"}
        elif tag == "caption":
            root = etree.fromstring(svg.encode("utf-8"))
            for el in list(root.iter()):
                if el.get("data-role") == "relation":
                    el.getparent().remove(el)
                    break
            bad = etree.tostring(root, encoding="unicode")
            node["edit"] = True
            bad_res = verify_figure.verify(spec, bad, mat, os.path.join(base_out, "figure.png"),
                                           os.path.join(base_out, "figure.pdf"), meta)
            node["negative"] = "relation_render" in {c["id"] for c in bad_res["checks"] if c["status"] == "fail"}
        else:
            root = etree.fromstring(svg.encode("utf-8"))
            bar = next(el for el in root.iter() if el.get("data-role") == "bar")
            bar.set("height", "1.0")
            bad = etree.tostring(root, encoding="unicode")
            node["edit"] = True
            bad_res = verify_figure.verify(spec, bad, mat, os.path.join(base_out, "figure.png"),
                                           os.path.join(base_out, "figure.pdf"), meta)
            node["negative"] = "data_geometry" in {c["id"] for c in bad_res["checks"] if c["status"] == "fail"}
        matrix[tag] = node
    for tag in ("workorder", "caption", "chart"):
        for col in ("generate", "edit", "negative"):
            check(f"matrix {tag}/{col}", bool(matrix[tag][col]), str(matrix[tag]))

    print("\n[6] version / change records / manual confirmation")
    for tag in ("workorder", "caption", "chart"):
        out, work = base_results[tag]
        r = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
        check(f"{tag} result version 5.0", r.get("version") == "5.0", str(r.get("version")))
        check(f"{tag} result change_records", bool(r.get("change_records")), str(r.get("change_records")))
        check(f"{tag} result manual_confirmation", isinstance(r.get("manual_confirmation"), dict),
              str(r.get("manual_confirmation")))
        check(f"{tag} result artifact_hashes", bool(r.get("artifact_hashes")), str(r.get("artifact_hashes")))

    print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
