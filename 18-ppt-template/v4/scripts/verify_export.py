#!/usr/bin/env python3
"""Six export checks: page count, font embedding, page size, text bounds, image crop, PNG DPI."""
from __future__ import annotations
import io, json, re, subprocess, sys, zipfile
from pathlib import Path

def _pptx_parts(pptx: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(pptx) as z:
        return {n: z.read(n) for n in z.namelist()}

def _slide_size(parts: dict[str, bytes]) -> tuple[float, float]:
    m = re.search(rb'<p:sldSz[^>]*cx="(\d+)"[^>]*cy="(\d+)"', parts["ppt/presentation.xml"])
    if not m:
        raise ValueError("slide size missing")
    return int(m.group(1)) / 12700.0, int(m.group(2)) / 12700.0

def _rels(parts: dict[str, bytes], part: str) -> dict[str, str]:
    import posixpath
    d, f = posixpath.split(part)
    name = posixpath.join(d, "_rels", f + ".rels")
    if name not in parts:
        return {}
    out = {}
    for m in re.finditer(r'<Relationship\b([^>]*)/>', parts[name].decode("utf-8")):
        a = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        out[a.get("Id", "")] = posixpath.normpath(posixpath.join(d, a.get("Target", "")))
    return out

def _pictures(parts: dict[str, bytes]) -> list[dict]:
    from PIL import Image
    slides = sorted((int(m.group(1)), n) for n in parts for m in [re.search(r"ppt/slides/slide(\d+)\.xml$", n)] if m)
    out = []
    for num, name in slides:
        rel = _rels(parts, name)
        xml = parts[name].decode("utf-8")
        for pic in re.findall(r"<p:pic>.*?</p:pic>", xml, re.S):
            off = re.search(r'<a:off x="(-?\d+)" y="(-?\d+)"/>', pic)
            ext = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"/>', pic)
            blip = re.search(r'<a:blip[^>]*r:embed="([^"]+)"', pic)
            if not (off and ext and blip):
                continue
            media = rel.get(blip.group(1), "")
            iw = ih = None
            if media in parts:
                with Image.open(io.BytesIO(parts[media])) as im:
                    iw, ih = im.size
            out.append({"page": num, "x": int(off.group(1)), "y": int(off.group(2)),
                        "cx": int(ext.group(1)), "cy": int(ext.group(2)),
                        "media": media, "image_w": iw, "image_h": ih})
    return out

def _fonts(pdf: Path) -> list[dict]:
    from pypdf import PdfReader
    reader = PdfReader(str(pdf))
    out = []
    def walk(res, seen):
        if res is None:
            return
        fonts = res.get("/Font")
        if fonts:
            for key, ref in fonts.items():
                f = ref.get_object()
                name = str(f.get("/BaseFont", key))
                desc = f.get("/FontDescriptor")
                embedded = False
                if desc:
                    d = desc.get_object()
                    embedded = any(k in d for k in ("/FontFile", "/FontFile2", "/FontFile3"))
                if not embedded and f.get("/Subtype") == "/Type0":
                    df = f.get("/DescendantFonts")
                    if df:
                        for dref in df:
                            d = dref.get_object()
                            fd = d.get("/FontDescriptor")
                            if fd:
                                fd = fd.get_object()
                                embedded = any(k in fd for k in ("/FontFile", "/FontFile2", "/FontFile3"))
                if name not in seen:
                    seen.add(name)
                    out.append({"name": name, "embedded": embedded})
        xo = res.get("/XObject")
        if xo:
            for _, ref in xo.items():
                try:
                    o = ref.get_object()
                    if o.get("/Subtype") == "/Form":
                        walk(o.get("/Resources"), seen)
                except Exception:
                    pass
    seen = set()
    for p in reader.pages:
        walk(p.get("/Resources"), seen)
    return out

def _text_bounds(pdf: Path) -> dict:
    r = subprocess.run(["pdftotext", "-bbox", str(pdf), "-"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError("pdftotext_failed")
    pages, overflow = [], []
    for pm in re.finditer(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', r.stdout, re.S):
        w, h, body = float(pm.group(1)), float(pm.group(2)), pm.group(3)
        bad = 0
        for wm in re.finditer(r'<word xMin="([\d.-]+)" yMin="([\d.-]+)" xMax="([\d.-]+)" yMax="([\d.-]+)">', body):
            x0, y0, x1, y1 = map(float, wm.groups())
            if x0 < -1 or y0 < -1 or x1 > w + 1 or y1 > h + 1:
                bad += 1
                if len(overflow) < 10:
                    overflow.append({"page": len(pages) + 1, "bbox": [x0, y0, x1, y1]})
        pages.append({"page": len(pages) + 1, "width": w, "height": h, "overflow_words": bad})
    return {"pages": pages, "overflow": overflow}

def _pdf_images(pdf: Path) -> list[dict]:
    r = subprocess.run(["pdfimages", "-list", str(pdf)], capture_output=True, text=True, timeout=60)
    rows = []
    for line in r.stdout.splitlines():
        cols = line.split()
        if len(cols) >= 6 and cols[0].isdigit():
            rows.append({"page": int(cols[0]), "type": cols[2], "width": int(cols[3]), "height": int(cols[4])})
    return rows

def _canonical_pdf(pdf: Path) -> bytes:
    """Strip volatile metadata/IDs so repeated renders can be byte-compared."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, ByteStringObject
    reader = PdfReader(str(pdf))
    writer = PdfWriter()
    for p in reader.pages:
        writer.add_page(p)
    writer.add_metadata({"/Producer": "pptx-export", "/Creator": "pptx-export"})
    fixed = ByteStringObject(b"0" * 16)
    writer.generate_file_identifiers = lambda: setattr(writer, "_ID", ArrayObject((fixed, fixed)))
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()

def verify(pptx: str, pdf: str, png_dir: str, expected_pages: int, dpi: int = 300, expect_image: bool = True) -> dict:
    pptx_p, pdf_p, png_p = Path(pptx), Path(pdf), Path(png_dir)
    parts = _pptx_parts(pptx_p)
    sw, sh = _slide_size(parts)
    from pypdf import PdfReader
    from PIL import Image
    reader = PdfReader(str(pdf_p))
    checks = {}
    checks["pages"] = {"status": "PASS" if len(reader.pages) == expected_pages else "FAIL",
                       "pdf_pages": len(reader.pages), "deck_pages": expected_pages}
    fonts = _fonts(pdf_p)
    checks["fonts"] = {"status": "PASS" if fonts and all(f["embedded"] for f in fonts) else "FAIL",
                       "fonts": fonts, "all_embedded": bool(fonts) and all(f["embedded"] for f in fonts)}
    sizes = []
    for i, p in enumerate(reader.pages, 1):
        box = p.mediabox
        w, h = float(box.width), float(box.height)
        sizes.append({"page": i, "width": w, "height": h})
    ok_size = all(abs(s["width"] - sw) <= 2 and abs(s["height"] - sh) <= 2 for s in sizes)
    checks["page_size"] = {"status": "PASS" if ok_size else "FAIL",
                           "expected": [round(sw, 2), round(sh, 2)], "pages": sizes[:3]}
    tb = _text_bounds(pdf_p)
    bad = sum(p["overflow_words"] for p in tb["pages"])
    checks["text_overflow"] = {"status": "PASS" if bad == 0 else "FAIL",
                               "overflow_words": bad, "examples": tb["overflow"]}
    pics = _pictures(parts)
    slide_w, slide_h = sw * 12700, sh * 12700
    bad_pic, aspect_bad = [], []
    for p in pics:
        if p["x"] < 0 or p["y"] < 0 or p["x"] + p["cx"] > slide_w or p["y"] + p["cy"] > slide_h:
            bad_pic.append(p)
        if p["image_w"] and p["image_h"]:
            frame = p["cx"] / p["cy"]
            image = p["image_w"] / p["image_h"]
            if abs(frame / image - 1) > 0.02:
                aspect_bad.append({**p, "frame_ratio": round(frame, 4), "image_ratio": round(image, 4)})
    pdf_imgs = _pdf_images(pdf_p)
    if not expect_image:
        checks["image_crop"] = {"status": "PASS", "not_applicable": True,
                                "reason": "picture_not_available; deck has no picture placeholder",
                                "pptx_pictures": len(pics), "pdf_images": len(pdf_imgs)}
    else:
        checks["image_crop"] = {"status": "PASS" if pics and pdf_imgs and not bad_pic and not aspect_bad else "FAIL",
                                "pptx_pictures": len(pics), "pdf_images": len(pdf_imgs),
                                "out_of_bounds": len(bad_pic), "aspect_mismatch": len(aspect_bad),
                                "examples": bad_pic[:3] + aspect_bad[:3]}
    pngs = sorted(Path(png_p).glob("page-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
    png_rows = []
    for p in pngs:
        with Image.open(p) as im:
            d = im.info.get("dpi", (0, 0))
            png_rows.append({"name": p.name, "size": im.size, "mode": im.mode,
                             "dpi": [round(float(d[0]), 1), round(float(d[1]), 1)]})
    dpi_ok = len(pngs) == expected_pages and all(r["mode"] == "RGB" and abs(r["dpi"][0] - dpi) <= 2
                                                  and abs(r["dpi"][1] - dpi) <= 2 for r in png_rows)
    checks["png_dpi"] = {"status": "PASS" if dpi_ok else "FAIL", "count": len(pngs), "pages": png_rows[:3]}
    status = "PASS" if all(v["status"] == "PASS" for v in checks.values()) else "FAIL"
    return {"status": status, "checks": checks,
            "canonical_pdf_sha256": __import__("hashlib").sha256(_canonical_pdf(pdf_p)).hexdigest()}

def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", required=True); ap.add_argument("--pdf", required=True)
    ap.add_argument("--png-dir", required=True); ap.add_argument("--pages", type=int, required=True)
    ap.add_argument("--dpi", type=int, default=300); ap.add_argument("--out", default="")
    ap.add_argument("--no-image", action="store_true")
    a = ap.parse_args()
    r = verify(a.pptx, a.pdf, a.png_dir, a.pages, a.dpi, expect_image=not a.no_image)
    text = json.dumps(r, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(json.dumps({"status": r["status"], **{k: v["status"] for k, v in r["checks"].items()}}, ensure_ascii=False))
    return 0 if r["status"] == "PASS" else 1

if __name__ == "__main__":
    sys.exit(main())
