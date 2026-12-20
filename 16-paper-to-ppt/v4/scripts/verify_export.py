#!/usr/bin/env python3
"""Render-level checks: PDF pages, embedded fonts, text extraction, bbox.

v3 adds two falsifiable checks:
  * export_text_coverage — the PDF must contain (almost) all text of the deck;
    LibreOffice clips overflowing placeholder text silently, so a clipped deck
    otherwise passes every page-level check.
  * template_fonts — the rendered font families must be ones declared by the
    template (theme / master / layouts, incl. bullet fonts), not substituted.
Checks that cannot run (missing tool / missing input) are recorded in
`skipped`, never reported as PASS.
"""
from __future__ import annotations
import re
import subprocess
import zipfile
from xml.etree import ElementTree as ET

from lxml import etree

TEXT_COVERAGE_MIN = 0.90
A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_PUNCT = set(" \t\r\n\u3000•·-–—«»,.;:!?()[]{}<>\"'“”‘’…、。，；：！？（）【】《》|")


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


def _pptx_text(pptx: str) -> str:
    """All slide XML <a:t> text of a .pptx (no notes, no comments)."""
    out = []
    with zipfile.ZipFile(pptx) as z:
        for n in sorted(z.namelist()):
            if not re.match(r"ppt/slides/slide\d+\.xml$", n):
                continue
            root = ET.fromstring(z.read(n))
            for t in root.iter(A_NS + "t"):
                if t.text:
                    out.append(t.text)
    return "\n".join(out)


def _norm_text(text: str) -> str:
    text = (text or "").lower()
    return "".join(ch for ch in text if ch not in _PUNCT and not ch.isspace())


def _ngrams(text: str, n: int = 2):
    """Multiset of character n-grams (counts matter: repeated lines still count)."""
    from collections import Counter
    if len(text) < n:
        return Counter({text: 1}) if text else Counter()
    return Counter(text[i:i + n] for i in range(len(text) - n + 1))


def text_coverage(pptx: str, pdf_text: str) -> dict:
    """Share of the deck's character-bigram occurrences the rendered PDF contains."""
    deck = _norm_text(_pptx_text(pptx))
    rendered = _norm_text(pdf_text)
    dg, rg = _ngrams(deck), _ngrams(rendered)
    total = sum(dg.values())
    hit = sum(min(c, rg.get(g, 0)) for g, c in dg.items())
    cov = (hit / total) if total else 1.0
    miss = [(g, c - rg.get(g, 0)) for g, c in dg.items() if c > rg.get(g, 0)]
    miss.sort(key=lambda x: -x[1])
    return {"coverage": round(cov, 4), "deck_chars": len(deck), "pdf_chars": len(rendered),
            "deck_ngram_occurrences": total, "missing_occurrences": total - hit,
            "missing_sample": [g for g, _ in miss[:8]],
            "min": TEXT_COVERAGE_MIN}


def _norm_font(name: str) -> str:
    name = re.sub(r"^[A-Z]{6}\+", "", name or "")
    return re.sub(r"[^a-z0-9]", "", name.lower())


def fonts_match(fonts: list[dict], allowed_families: list[str] | None) -> dict:
    allowed = [_norm_font(f) for f in (allowed_families or []) if f]
    bad = []
    for f in fonts or []:
        n = _norm_font(f.get("name", ""))
        if not n:
            continue
        ok = any(n.startswith(a) or (len(n) >= 4 and a.startswith(n))
                 for a in allowed if len(a) >= 3)
        if not ok:
            bad.append(f.get("name"))
    return {"ok": not bad, "bad": bad, "allowed": allowed_families or []}


def verify(pdf: str, expected_pages: int | None = None,
           expected_page_size_pt: list[float] | None = None,
           pptx: str | None = None,
           allowed_fonts: list[str] | None = None) -> dict:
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
    skipped: list[str] = []
    coverage = None
    if pptx:
        coverage = text_coverage(pptx, text)
        checks["export_text_coverage"] = coverage["coverage"] >= coverage["min"]
    else:
        skipped.append("export_text_coverage")
    font_check = None
    if allowed_fonts:
        font_check = fonts_match(fonts, allowed_fonts)
        checks["template_fonts"] = font_check["ok"]
    else:
        skipped.append("template_fonts")
    if all(checks.values()):
        status = "PASS" if not skipped else "PARTIAL"
    else:
        status = "FAIL"
    return {
        "status": status,
        "checks": {k: bool(v) for k, v in checks.items()},
        "skipped": skipped,
        "pdf_pages": info.get("pages"),
        "page_size_pt": info.get("page_size_pt"),
        "producer": info.get("producer"),
        "fonts": fonts,
        "font_mismatch": (font_check or {}).get("bad", []),
        "text_chars": len(text),
        "text_coverage": coverage,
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
    ap.add_argument("--pptx", default="")
    ap.add_argument("--allowed-fonts", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    fonts = [x for x in a.allowed_fonts.split(",") if x] if a.allowed_fonts else None
    r = verify(a.pdf, a.pages, pptx=a.pptx or None, allowed_fonts=fonts)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(json.dumps(r, ensure_ascii=False, indent=1))
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
