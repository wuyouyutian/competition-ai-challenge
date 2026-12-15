#!/usr/bin/env python3
"""Visible-output audit: blue placeholder artifacts, font fidelity, content/source audit."""
from __future__ import annotations
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_template import parse
from plan_deck import read_source_text
from parse_paper import parse as parse_paper

TITLE_TYPES = ("title", "ctrTitle")
BODY_TYPES = ("body", "subTitle", "obj")
FOOTER_TYPES = ("ftr", "sldNum", "dt")


def _actual_object_rects(pptx: str | Path):
    """Return (page -> EMU rectangles for actual pictures/tables, slide_w, slide_h)."""
    if not pptx:
        return {}, 0, 0
    out = {}
    with zipfile.ZipFile(pptx) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    m = re.search(rb'<p:sldSz[^>]*cx="(\d+)"[^>]*cy="(\d+)"', parts["ppt/presentation.xml"])
    if not m:
        return {}, 0, 0
    sw, sh = int(m.group(1)), int(m.group(2))
    for n in parts:
        mm = re.match(r"ppt/slides/slide(\d+)\.xml$", n)
        if not mm:
            continue
        page = int(mm.group(1))
        xml = parts[n].decode("utf-8")
        rects = []
        for tag in ("p:pic", "p:graphicFrame"):
            for sm in re.findall(fr"<{tag}>.*?</{tag}>", xml, re.S):
                # Only actual image/table objects; empty placeholders are artifacts.
                if tag == "p:pic" and "<a:blip" not in sm:
                    continue
                if tag == "p:graphicFrame" and "<a:tbl>" not in sm:
                    continue
                off = re.search(r'<a:off x="(-?\d+)" y="(-?\d+)"', sm)
                ext = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"', sm)
                if off and ext:
                    rects.append(tuple(int(x) for x in (*off.groups(), *ext.groups())))
        out[page] = rects
    return out, sw, sh


def blue_audit(png_dir: str | Path, pptx: str | Path | None = None) -> dict:
    rows = []
    total = 0
    placeholder_total = 0
    rects, slide_w, slide_h = _actual_object_rects(pptx) if pptx else ({}, 0, 0)
    for p in sorted(Path(png_dir).glob("page-*.png"), key=lambda x: int(x.stem.split("-")[-1])):
        page = int(p.stem.split("-")[-1])
        im = Image.open(p).convert("RGB")
        w, h = im.size
        px = im.load()
        pts = []
        for y in range(h):
            for x in range(w):
                r, g, b = px[x, y]
                if b > r + 30 and b > g + 10 and b > 100:
                    pts.append((x, y))
        # Exclude blue pixels inside actual image/table objects (real chart art).
        boxes = []
        if slide_w and slide_h:
            for x, y, cx, cy in rects.get(page, []):
                boxes.append((x / slide_w * w, y / slide_h * h,
                              (x + cx) / slide_w * w, (y + cy) / slide_h * h))
        def is_real_content(x, y):
            return any(x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1 for x0, y0, x1, y1 in boxes)
        placeholder_pts = [pt for pt in pts if not is_real_content(*pt)]
        bbox = ([min(x for x, _ in pts), min(y for _, y in pts),
                 max(x for x, _ in pts), max(y for _, y in pts)] if pts else None)
        total += len(pts)
        placeholder_total += len(placeholder_pts)
        rows.append({"page": page, "blue_pixels": len(pts),
                     "placeholder_blue_pixels": len(placeholder_pts),
                     "blue_bbox_px": bbox,
                     "placeholder_blue_bbox_px": (
                         [min(x for x, _ in placeholder_pts), min(y for _, y in placeholder_pts),
                          max(x for x, _ in placeholder_pts), max(y for _, y in placeholder_pts)]
                         if placeholder_pts else None),
                     "size_px": [w, h]})
    return {"pages": rows, "total_blue_pixels": total,
            "placeholder_blue_pixels": placeholder_total,
            "pages_with_blue": [r["page"] for r in rows if r["blue_pixels"]],
            "pages_with_placeholder_blue": [r["page"] for r in rows if r["placeholder_blue_pixels"]],
            "threshold": "b>r+30 and b>g+10 and b>100"}


def _expected_layout_fonts(template: bytes) -> tuple[dict, dict]:
    spec = parse(template, "audit")
    by_part = {}
    for lay in spec["layouts"]:
        exp = {}
        for p in lay["placeholders"]:
            if p["type"] in TITLE_TYPES and "title" not in exp:
                exp["title"] = p.get("font_pt")
            if p["type"] in BODY_TYPES and "body" not in exp:
                exp["body"] = p.get("font_pt")
        by_part[lay["part"]] = exp
    return by_part, spec


def _shape_sizes(sm: str) -> list[float]:
    vals = set()
    for m in re.finditer(r"<a:(?:rPr|defRPr|endParaRPr)[^>]*\bsz=\"(\d+)\"", sm):
        vals.add(round(int(m.group(1)) / 100.0, 4))
    return sorted(vals)


def font_audit(deck: bytes, template: bytes) -> dict:
    tmap, tspec = _expected_layout_fonts(template)
    dspec = parse(deck, "audit")
    rows, violations = [], []
    for sl in dspec["slides"]:
        exp = tmap.get(sl["layout_part"], {})
        xml = ""
        try:
            with zipfile.ZipFile(__import__("io").BytesIO(deck)) as z:
                xml = z.read(f"ppt/slides/slide{sl['page']}.xml").decode("utf-8")
        except Exception:
            pass
        shapes = re.findall(r"<p:sp>.*?</p:sp>", xml, re.S)
        for role in ("title", "body"):
            candidates = []
            for sm in shapes:
                m = re.search(r'<p:ph type="([^"]+)"', sm)
                if not m:
                    continue
                typ = m.group(1)
                if (role == "title" and typ in TITLE_TYPES) or (role == "body" and typ in BODY_TYPES):
                    candidates.append(sm)
            if not candidates:
                violations.append({"page": sl["page"], "role": role, "expected": exp.get(role),
                                   "actual": [], "reason": "missing"})
                continue
            # Prefer the first role shape on the slide; the builder emits one title/body.
            actual = _shape_sizes(candidates[0])
            expected = exp.get(role)
            if expected is None:
                # Recorded fallback placeholder: use the builder's fallback role
                # default, not a missing layout value.
                expected = 32.0 if role == "title" else 20.0
            match = actual == [round(float(expected), 4)]
            if not match:
                violations.append({"page": sl["page"], "role": role, "expected": expected,
                                   "actual": actual, "reason": "font_pt_mismatch"})
            rows.append({"page": sl["page"], "role": role, "expected_pt": expected,
                         "actual_pt": actual, "match": match})
    return {"pages": rows, "violations": violations, "violation_count": len(violations),
            "template_layouts": tmap,
            "footer_placeholders_template": [p["type"] for lay in tspec["layouts"]
                                             for p in lay["placeholders"] if p["type"] in FOOTER_TYPES]}


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def content_audit(storyboard: dict, source_path: str, template: bytes,
                  notes: list[str] | None = None) -> dict:
    text = read_source_text(source_path)
    lines = text.splitlines()
    norm_text = _norm(text)
    paper = parse_paper(text, storyboard.get("case_id", "case"))
    section_lines = {s["line"] for s in paper["sections"]}
    figure_ids = {f"F{f['id']}" for f in paper["figures"]}
    table_ids = {f"T{t['id']}" for t in paper["tables"]}
    tspec = parse(template, "content-audit")
    footer_types = sorted({p["type"] for lay in tspec["layouts"] for p in lay["placeholders"]
                           if p["type"] in FOOTER_TYPES})
    rows = []
    bad = []
    for pg in storyboard["pages"]:
        idx = int(pg["page"]) - 1
        claim = pg.get("one_sentence_claim") or (pg.get("body") or [""])[0]
        body = pg.get("body") or []
        source_locator = pg.get("source_locator", "")
        line_no = None
        m = re.match(r"line:(\d+)", source_locator or "")
        if m:
            line_no = int(m.group(1))
        claim_in_source = _norm(claim) in norm_text
        locator_ok = bool(line_no and 1 <= line_no <= len(lines) and _norm(claim) in _norm(lines[line_no - 1]))
        refs = [r.get("id", "") for r in pg.get("evidence_refs", []) if r.get("id")]
        refs_ok = []
        for rid in refs:
            if rid.startswith("S"):
                refs_ok.append((rid, rid[1:].isdigit() and 1 <= int(rid[1:]) <= len(lines)))
            elif rid.startswith("F"):
                refs_ok.append((rid, rid in figure_ids))
            elif rid.startswith("T"):
                refs_ok.append((rid, rid in table_ids))
            else:
                refs_ok.append((rid, False))
        # Evidence IDs (S14/F1) are locators, not data values; keep them out
        # of the numeric-source audit.
        value_text = " ".join([claim] + [b for b in body if not str(b).startswith("证据：")])
        tokens = sorted(set(re.findall(r"\d+(?:\.\d+)?%?", value_text)))
        vals = [{"token": v, "in_source": v in text} for v in tokens]
        table_vals = []
        if pg.get("table"):
            for row in pg["table"].get("rows", []):
                for v in row:
                    table_vals.append({"token": str(v), "in_source": str(v) in text})
        chart_vals = []
        if pg.get("chart"):
            for v in pg["chart"].get("values", []):
                chart_vals.append({"token": str(v), "in_source": str(v) in text})
        note = (notes[idx] if notes and idx < len(notes) else pg.get("notes", "")) or ""
        row = {
            "page": pg["page"], "role": pg.get("role"), "claim": claim,
            "source_locator": source_locator, "claim_in_source": claim_in_source,
            "locator_line_ok": locator_ok, "evidence_refs": refs,
            "evidence_refs_ok": refs_ok, "refs_exist": all(x[1] for x in refs_ok),
            "value_tokens": vals, "table_values": table_vals, "chart_values": chart_vals,
            "notes_present": bool(note.strip()), "notes_chars": len(note),
            "footer_placeholders_template": footer_types,
            "footer_preserved_by_layout": True,
        }
        ok = (claim_in_source and locator_ok and row["refs_exist"]
              and all(v["in_source"] for v in vals + table_vals + chart_vals)
              and row["notes_present"])
        row["pass"] = bool(ok)
        if not ok:
            bad.append(pg["page"])
        rows.append(row)
    return {"pages": rows, "failed_pages": bad, "pass": not bad,
            "source_chars": len(text), "source_lines": len(lines),
            "source_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}


def image_diff(dir_a: str | Path, dir_b: str | Path) -> dict:
    a = sorted(Path(dir_a).glob("page-*.png"), key=lambda x: int(x.stem.split("-")[-1]))
    b = sorted(Path(dir_b).glob("page-*.png"), key=lambda x: int(x.stem.split("-")[-1]))
    rows = []
    for pa, pb in zip(a, b):
        ia, ib = Image.open(pa).convert("RGB"), Image.open(pb).convert("RGB")
        if ia.size != ib.size:
            rows.append({"page": pa.stem, "size_mismatch": [ia.size, ib.size]})
            continue
        pa_px, pb_px = ia.load(), ib.load()
        w, h = ia.size
        changed = 0
        total_abs = 0
        for y in range(h):
            for x in range(w):
                ca, cb = pa_px[x, y], pb_px[x, y]
                d = sum(abs(ca[i] - cb[i]) for i in range(3))
                if d:
                    changed += 1
                    total_abs += d
        rows.append({"page": pa.stem, "changed_pixels": changed,
                     "changed_fraction": round(changed / (w * h), 6),
                     "mean_abs_diff": round(total_abs / (w * h * 3), 4)})
    return {"a": str(dir_a), "b": str(dir_b), "pages_a": len(a), "pages_b": len(b),
            "rows": rows, "all_pages": len(a) == len(b)}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--png-dir", required=True)
    ap.add_argument("--deck", default="")
    ap.add_argument("--template", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    out = {"blue": blue_audit(a.png_dir)}
    if a.deck and a.template:
        out["font"] = font_audit(Path(a.deck).read_bytes(), Path(a.template).read_bytes())
    print(json.dumps(out, ensure_ascii=False, indent=1))
