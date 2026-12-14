#!/usr/bin/env python3
"""Render-level checks: PDF pages, embedded fonts, text extraction, bbox."""
from __future__ import annotations
import re
import subprocess
from lxml import etree


def _run(args: list[str]) -> tuple[int, str, str]:
    p = subprocess.run(args, capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout, p.stderr


def _pdfinfo(pdf: str) -> dict:
    rc, out, err = _run(["pdfinfo", pdf])
    if rc != 0:
        return {"ok": False, "error": err.strip()[:300]}
    pages = re.search(r"^Pages:\s+(\d+)", out, re.M)
    size = re.search(r"^Page size:\s+([\d.]+)\s+x\s+([\d.]+)\s+pts", out, re.M)
    return {"ok": True, "pages": int(pages.group(1)) if pages else None,
            "page_size_pt": [float(size.group(1)), float(size.group(2))] if size else None,
            "producer": (re.search(r"^Producer:\s+(.+)$", out, re.M) or [None, ""])[1].strip()}


def _fonts(pdf: str) -> list[dict]:
    rc, out, err = _run(["pdffonts", pdf])
    if rc != 0:
        return []
    rows = []
    for line in out.splitlines():
        if not line.strip() or line.startswith("name ") or line.startswith("----"):
            continue
        parts = line.split()
        if len(parts) < 7:
            continue
        # name, type (possibly multi-word), encoding, emb, sub, uni, object ID...
        emb, sub, uni = parts[-5], parts[-4], parts[-3]
        rows.append({"name": parts[0], "type": " ".join(parts[1:-5]),
                     "embedded": emb == "yes", "subset": sub == "yes",
                     "unicode": uni == "yes"})
    return rows


def _bbox(pdf: str) -> dict:
    rc, out, err = _run(["pdftotext", "-bbox", pdf, "-"])
    if rc != 0:
        return {"ok": False, "error": err.strip()[:300]}
    root = etree.fromstring(out.encode("utf-8"))
    pages = root.findall(".//{http://www.w3.org/1999/xhtml}page")
    if not pages:
        pages = root.findall(".//page")
    bad, words = [], 0
    for pi, page in enumerate(pages, 1):
        try:
            w, h = float(page.get("width")), float(page.get("height"))
        except (TypeError, ValueError):
            continue
        for node in page.iter():
            if not node.tag.endswith("word"):
                continue
            words += 1
            try:
                x0, y0, x1, y1 = (float(node.get(k)) for k in
                                   ("xMin", "yMin", "xMax", "yMax"))
            except (TypeError, ValueError):
                bad.append({"page": pi, "word": (node.text or "")[:40], "reason": "no_bbox"})
                continue
            if x0 < -0.5 or y0 < -0.5 or x1 > w + 0.5 or y1 > h + 0.5 or x1 < x0 or y1 < y0:
                bad.append({"page": pi, "word": (node.text or "")[:40],
                            "bbox": [x0, y0, x1, y1], "page_size": [w, h]})
    return {"ok": True, "words": words, "bad": bad,
            "pages": len(pages)}


def verify(pdf: str, expected_pages: int | None = None,
           expected_page_size_pt: list[float] | None = None) -> dict:
    info = _pdfinfo(pdf)
    fonts = _fonts(pdf)
    bbox = _bbox(pdf)
    text_rc, text, text_err = _run(["pdftotext", pdf, "-"])
    text = text if text_rc == 0 else ""
    checks = {
        "pdf_pages": info.get("ok") and (expected_pages is None or info.get("pages") == expected_pages),
        "font_embedded": bool(fonts) and all(f["embedded"] for f in fonts),
        "text_extractable": text_rc == 0 and bool(text.strip()),
        "bbox_inside": bbox.get("ok") and not bbox.get("bad"),
        "page_size": info.get("ok") and (expected_page_size_pt is None or
            info.get("page_size_pt") is not None and
            abs(info["page_size_pt"][0] - expected_page_size_pt[0]) <= 2.0 and
            abs(info["page_size_pt"][1] - expected_page_size_pt[1]) <= 2.0),
    }
    return {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": {k: bool(v) for k, v in checks.items()},
        "pdf_pages": info.get("pages"),
        "page_size_pt": info.get("page_size_pt"),
        "producer": info.get("producer"),
        "fonts": fonts,
        "text_chars": len(text),
        "bbox_words": bbox.get("words"),
        "bbox_bad": bbox.get("bad", [])[:20],
        "errors": {k: v for k, v in {"pdfinfo": info.get("error"), "bbox": bbox.get("error"),
                                     "pdftotext": text_err.strip()[:300]}.items() if v},
    }


def main() -> int:
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--pages", type=int)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    r = verify(a.pdf, a.pages)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(json.dumps(r, ensure_ascii=False, indent=1))
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
