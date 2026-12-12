#!/usr/bin/env python3
"""导出检查：PDF 页尺寸/字体嵌入，PNG 尺寸/DPI/色彩模式。"""
from __future__ import annotations
import json, sys
from PIL import Image
from pypdf import PdfReader


def fonts(pdf: str) -> list[dict]:
    out = []
    r = PdfReader(pdf)
    for pi, page in enumerate(r.pages):
        res = page.get("/Resources") or {}
        fonts = res.get("/Font") or {}
        for name, ref in fonts.items():
            f = ref.get_object()
            base = str(f.get("/BaseFont", ""))
            emb, kind = False, "referenced"
            descs = []
            if "/DescendantFonts" in f:
                d0 = f["/DescendantFonts"][0].get_object()
                if "/FontDescriptor" in d0:
                    descs.append(d0["/FontDescriptor"].get_object())
            if "/FontDescriptor" in f:
                descs.append(f["/FontDescriptor"].get_object())
            for d in descs:
                for k in ("/FontFile", "/FontFile2", "/FontFile3"):
                    if k in d:
                        emb, kind = True, k
            out.append({"page": pi + 1, "name": str(name), "basefont": base,
                        "embedded": emb, "kind": kind})
    return out


def verify(pdf: str, png: str, canvas: dict, dpi: int = 300) -> list[dict]:
    res = []

    def add(cid, ok, detail):
        res.append({"id": cid, "status": "pass" if ok else "fail", "detail": detail})

    r = PdfReader(pdf)
    box = r.pages[0].mediabox
    add("pdf_pages", len(r.pages) == 1, f"PDF {len(r.pages)} 页")
    add("pdf_size", abs(float(box.width) - canvas["width_px"]) < 0.5
        and abs(float(box.height) - canvas["height_px"]) < 0.5,
        f"PDF {float(box.width)}×{float(box.height)} pt / 画布 {canvas['width_px']}×{canvas['height_px']} px")
    fs = fonts(pdf)
    not_emb = [f for f in fs if not f["embedded"]]
    add("pdf_fonts", not not_emb, f"字体 {[(f['basefont'], f['kind']) for f in fs]}；未嵌入 {not_emb or '无'}")
    im = Image.open(png)
    add("png_mode", im.mode in ("RGB", "RGBA"), f"PNG 模式 {im.mode}")
    d = im.info.get("dpi", (0, 0))[0]
    add("png_dpi", abs(float(d) - dpi) < 1, f"PNG DPI {d:.2f}（目标 {dpi}）")
    add("png_size", im.size == (round(canvas["width_px"] * dpi / 96), round(canvas["height_px"] * dpi / 96)),
        f"PNG {im.size} px / 期望 {round(canvas['width_px']*dpi/96)}×{round(canvas['height_px']*dpi/96)}")
    return res


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--png", required=True)
    ap.add_argument("--bindings", required=True)
    ap.add_argument("--dpi", type=int, default=300)
    a = ap.parse_args()
    b = json.load(open(a.bindings, encoding="utf-8"))
    checks = verify(a.pdf, a.png, b["canvas"], a.dpi)
    print(json.dumps(checks, ensure_ascii=False, indent=1))
    sys.exit(0 if all(c["status"] == "pass" for c in checks) else 1)
