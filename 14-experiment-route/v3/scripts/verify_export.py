#!/usr/bin/env python3
"""Checks that exported SVG/PDF/PNG are actually usable and complete.

The checks are evidence, not decoration: if a tool is unavailable the check is
reported as skipped with a reason, never as PASS.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image


def _run(cmd: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def check_exports(svg: str, png: str, pdf: str, expected_texts: list[str], dpi: int = 300) -> list[dict]:
    checks: list[dict] = []

    def add(cid: str, ok: bool | None, detail: str) -> None:
        status = "pass" if ok is True else "fail" if ok is False else "skipped"
        checks.append({"id": cid, "status": status, "detail": detail})

    # SVG structural layers
    try:
        text = Path(svg).read_text(encoding="utf-8")
        layers = re.findall(r'<g id="layer-([^"]+)"', text)
        add("svg_layers", bool({"background", "nodes", "edges", "labels"} & set(layers)),
            f"layers={layers}")
        add("svg_has_text", "<text" in text, f"<text>={text.count('<text')}")
    except Exception as exc:  # noqa: BLE001
        add("svg_layers", False, f"{type(exc).__name__}: {exc}")
        add("svg_has_text", False, f"{type(exc).__name__}: {exc}")

    # PNG dimensions and DPI
    try:
        with Image.open(png) as im:
            w, h = im.size
            d = im.info.get("dpi", (0, 0))
            got_dpi = float(d[0]) if d and d[0] else 0.0
            add("png_pixels", w >= 800 and h >= 300, f"{w}x{h}")
            add("png_dpi", got_dpi >= dpi - 2, f"{got_dpi:g} dpi (expected {dpi})")
    except Exception as exc:  # noqa: BLE001
        add("png_pixels", False, f"{type(exc).__name__}: {exc}")
        add("png_dpi", False, f"{type(exc).__name__}: {exc}")

    # PDF opens, page count, text layer, font embedding
    pdfinfo = shutil.which("pdfinfo")
    if pdfinfo:
        cp = _run([pdfinfo, pdf])
        pages = re.search(r"^Pages:\s+(\d+)", cp.stdout, re.M)
        add("pdf_opens", cp.returncode == 0, (cp.stdout.splitlines()[0] if cp.stdout else cp.stderr[:120]))
        add("pdf_pages", bool(pages and int(pages.group(1)) >= 1),
            f"pages={pages.group(1) if pages else '?'}")
    else:
        add("pdf_opens", None, "pdfinfo not installed")
        add("pdf_pages", None, "pdfinfo not installed")

    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        cp = _run([pdftotext, "-layout", pdf, "-"])
        pdf_text = cp.stdout if cp.returncode == 0 else ""
        missing = [t for t in expected_texts if _norm(t) and _norm(t) not in _norm(pdf_text)]
        add("pdf_text_complete", not missing,
            "all expected texts present" if not missing else f"missing={missing[:5]}")
    else:
        add("pdf_text_complete", None, "pdftotext not installed")

    pdffonts = shutil.which("pdffonts")
    if pdffonts:
        cp = _run([pdffonts, pdf])
        rows = [ln for ln in cp.stdout.splitlines()[2:] if ln.strip()]
        # pdffonts columns are whitespace-aligned; type names such as
        # "CID Type 0C (OT)" add tokens, so find the first yes/no flag.
        states = []
        for ln in rows:
            toks = ln.split()
            flag = next((t for t in toks if t in ("yes", "no")), "")
            states.append(flag)
        embedded = bool(rows) and all(x == "yes" for x in states)
        add("pdf_fonts_embedded", embedded, f"{len(rows)} font(s); emb={states}")
    else:
        add("pdf_fonts_embedded", None, "pdffonts not installed")
    return checks


def summary(checks: list[dict]) -> dict:
    return {
        "pass": sum(c["status"] == "pass" for c in checks),
        "fail": sum(c["status"] == "fail" for c in checks),
        "skipped": sum(c["status"] == "skipped" for c in checks),
        "items": checks,
    }


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--png", required=True)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--text", action="append", default=[])
    ap.add_argument("--dpi", type=int, default=300)
    a = ap.parse_args()
    print(json.dumps(summary(check_exports(a.svg, a.png, a.pdf, a.text, a.dpi)),
                     ensure_ascii=False, indent=1))
