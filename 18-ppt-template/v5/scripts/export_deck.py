#!/usr/bin/env python3
"""Export PPTX to PDF with LibreOffice and PDF pages to 300-dpi PNG."""
from __future__ import annotations
import hashlib, json, os, subprocess, sys
from pathlib import Path

def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def canonicalize(pdf: Path) -> bytes:
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, ByteStringObject
    reader = PdfReader(str(pdf))
    writer = PdfWriter()
    for p in reader.pages:
        writer.add_page(p)
    writer.add_metadata({"/Producer": "pptx-export", "/Creator": "pptx-export"})
    fixed = ByteStringObject(b"0" * 16)
    writer.generate_file_identifiers = lambda: setattr(writer, "_ID", ArrayObject((fixed, fixed)))
    buf = __import__("io").BytesIO()
    writer.write(buf)
    return buf.getvalue()


def convert(pptx: Path, outdir: Path) -> Path:
    outdir.mkdir(parents=True, exist_ok=True)
    for old in outdir.glob(pptx.stem + ".pdf"):
        old.unlink()
    r = subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(outdir), str(pptx)],
                       capture_output=True, text=True, timeout=180)
    pdf = outdir / (pptx.stem + ".pdf")
    if r.returncode != 0 or not pdf.exists():
        raise RuntimeError("pdf_export_failed: " + (r.stderr or r.stdout)[-500:])
    pdf.write_bytes(canonicalize(pdf))
    return pdf

def raster(pdf: Path, outdir: Path, dpi: int = 300) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    for old in outdir.glob("page-*.png"):
        old.unlink()
    prefix = outdir / "page"
    r = subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(pdf), str(prefix)],
                       capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        raise RuntimeError("png_export_failed: " + (r.stderr or r.stdout)[-500:])
    pages = sorted(outdir.glob("page-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
    if not pages:
        raise RuntimeError("png_export_empty")
    # pin DPI metadata; pdftoppm writes 300-dpi pixels but no reliable pHYs
    from PIL import Image
    for p in pages:
        with Image.open(p) as im:
            im.convert("RGB").save(p, format="PNG", dpi=(dpi, dpi), optimize=False)
    return pages

def export(pptx: str, outdir: str, dpi: int = 300) -> dict:
    pptx_p, out = Path(pptx), Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    pdf = convert(pptx_p, out)
    pngs = raster(pdf, out / "png", dpi)
    manifest = {"pptx": os.path.relpath(pptx_p, out), "pdf": os.path.relpath(pdf, out),
                "png_dir": os.path.relpath(out / "png", out),
                "dpi": dpi, "pdf_pages": len(__import__("pypdf").PdfReader(str(pdf)).pages),
                "png_pages": len(pngs),
                "sha256": {"pptx": sha(pptx_p), "pdf": sha(pdf),
                           "png": {p.name: sha(p) for p in pngs}},
                "paths_relative_to": "render/"}
    (out / "export_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return {**manifest, "_abs": {"pptx": str(pptx_p.resolve()), "pdf": str(pdf.resolve()),
                                  "png_dir": str((out / "png").resolve())}}

def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", required=True); ap.add_argument("--outdir", required=True)
    ap.add_argument("--dpi", type=int, default=300)
    a = ap.parse_args()
    m = export(a.pptx, a.outdir, a.dpi)
    print(json.dumps({"pdf_pages": m["pdf_pages"], "png_pages": m["png_pages"]}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
