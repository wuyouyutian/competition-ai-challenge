#!/usr/bin/env python3
"""Visible-diff and audience-level audits for v4.

Unlike v3's JSON-only matrix, this module compares the *exported* PNG/PDF
pages, the built deck text, the storyboard claims and the applied layout style.
"""
from __future__ import annotations
import hashlib
import json
import re
import zipfile
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image

from terms import slide_texts


def png_diff(a: Path, b: Path) -> dict:
    ia = np.asarray(Image.open(a).convert("RGB"), dtype=np.int16)
    ib = np.asarray(Image.open(b).convert("RGB"), dtype=np.int16)
    if ia.shape != ib.shape:
        return {"changed_pixels": int(max(ia.size, ib.size)), "mean_abs_diff": 255.0,
                "same_shape": False, "bbox": None}
    d = np.abs(ia - ib).max(axis=2)
    mask = d > 0
    changed = int(mask.sum())
    bbox = None
    if changed:
        ys, xs = np.where(mask)
        bbox = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
    return {"changed_pixels": changed, "mean_abs_diff": float(d.mean()),
            "same_shape": True, "bbox": bbox}


def deck_slide_text(deck: Path) -> tuple[list[str], list[str]]:
    with zipfile.ZipFile(deck) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    return slide_texts(parts)


def pdf_page_texts(pdf: Path) -> list[str]:
    from pypdf import PdfReader
    r = PdfReader(str(pdf))
    return [(p.extract_text() or "").strip() for p in r.pages]


def _read_json(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _paired_pages(a_png: Path, b_png: Path) -> tuple[list[dict], int]:
    a = sorted(a_png.glob("page-*.png"), key=lambda x: int(x.stem.split("-")[-1]))
    b = sorted(b_png.glob("page-*.png"), key=lambda x: int(x.stem.split("-")[-1]))
    rows, changed_pages = [], 0
    for i in range(min(len(a), len(b))):
        d = png_diff(a[i], b[i])
        d["page"] = i + 1
        if d["changed_pixels"] > 0:
            changed_pages += 1
        rows.append(d)
    return rows, changed_pages


def audience_audit(case_root: Path, audiences=("mentor", "reviewer", "peer"),
                   min_changed_pixels: int = 1) -> dict:
    """Audit 3 audience outputs under case_root/{audience}/."""
    root = Path(case_root)
    stories = {a: _read_json(root / a / "storyboard.json") for a in audiences}
    metas = {a: _read_json(root / a / "build_meta.json") for a in audiences}
    decks = {a: root / a / "deck.pptx" for a in audiences}
    pdfs = {a: root / a / "render" / "deck.pdf" for a in audiences}
    png_dirs = {a: root / a / "render" / "png" for a in audiences}
    n_pages = max((len((stories[a] or {}).get("pages", [])) for a in audiences), default=0)
    pair_rows, failures = [], []
    for i in range(len(audiences)):
        for j in range(i + 1, len(audiences)):
            a, b = audiences[i], audiences[j]
            rows, changed = _paired_pages(png_dirs[a], png_dirs[b])
            pdf_a, pdf_b = pdf_page_texts(pdfs[a]), pdf_page_texts(pdfs[b])
            pdf_changed = sum(1 for x, y in zip(pdf_a, pdf_b) if x != y)
            pdf_same = _sha(pdfs[a]) == _sha(pdfs[b]) if pdfs[a].exists() and pdfs[b].exists() else False
            pair_rows.append({"pair": [a, b], "pages": rows,
                              "changed_pages": changed,
                              "pdf_pages": len(pdf_a),
                              "pdf_text_changed_pages": pdf_changed,
                              "pdf_a_sha256": _sha(pdfs[a]) if pdfs[a].exists() else "",
                              "pdf_b_sha256": _sha(pdfs[b]) if pdfs[b].exists() else "",
                              "pdf_bytes_differ": not pdf_same})
            if len(rows) != n_pages or changed != n_pages:
                failures.append(f"png_diff:{a}-{b}:{changed}/{n_pages}")
            if pdf_changed != n_pages:
                failures.append(f"pdf_text_diff:{a}-{b}:{pdf_changed}/{n_pages}")
            if pdf_same:
                failures.append(f"pdf_bytes_same:{a}-{b}")
    # storyboard claims and selected evidence must differ, not just labels
    claim_pages, evidence_pages, claim_sets = [], [], []
    for i in range(n_pages):
        claims = [(stories[a]["pages"][i].get("one_sentence_claim", "") if stories[a] else "") for a in audiences]
        ev = []
        for a in audiences:
            page = stories[a]["pages"][i] if stories[a] else {}
            ev.append(tuple((p.get("text", ""), p.get("source_locator", ""))
                            for p in (page.get("selected_points") or [])))
        claim_pages.append({"page": i + 1, "distinct": len(set(claims)),
                            "claims": dict(zip(audiences, claims))})
        evidence_pages.append({"page": i + 1, "distinct": len(set(ev))})
        if len(set(claims)) != len(audiences):
            failures.append(f"claim_same:page{i+1}")
        if len(set(ev)) != len(audiences):
            failures.append(f"evidence_same:page{i+1}")
    # style must be visibly different: title/body pt and title/body/pic boxes
    style_keys = ("title_pt", "body_pt", "body_geom", "pic_geom", "density")
    style = {a: {k: (metas[a] or {}).get("style", {}).get(k) for k in style_keys} for a in audiences}
    for i in range(len(audiences)):
        for j in range(i + 1, len(audiences)):
            a, b = audiences[i], audiences[j]
            if style[a] == style[b]:
                failures.append(f"style_same:{a}-{b}")
    # textual diff across decks should not be only a single label
    slide_texts_by = {a: deck_slide_text(decks[a])[0] for a in audiences}
    page_text_diff = []
    for i in range(n_pages):
        vals = [slide_texts_by[a][i] if i < len(slide_texts_by[a]) else "" for a in audiences]
        page_text_diff.append({"page": i + 1, "distinct": len(set(vals))})
        if len(set(vals)) != len(audiences):
            failures.append(f"slide_text_same:page{i+1}")
    report = {
        "schema": "pptx-v4-audience-visible/v1",
        "case_root": str(root),
        "audiences": list(audiences),
        "pages": n_pages,
        "pairwise_png_diff": pair_rows,
        "claim_pages": claim_pages,
        "evidence_pages": evidence_pages,
        "page_text_diff": page_text_diff,
        "style": style,
        "failures": failures,
        "status": "PASS" if not failures else "FAIL",
    }
    return report


def page_order_expected(case: dict, page_order: list[str] | None = None) -> list[str]:
    """v2-compatible page order; used as an independent regression oracle."""
    from plan_deck import BASE, _roles
    if page_order:
        return list(page_order)
    raw = case.get("audience", {}).get("profile", "review")
    base = raw if raw in BASE else {"mentor": "defense", "reviewer": "review", "peer": "lab"}.get(raw, "review")
    return _roles(base, int(case["constraints"]["slide_limit"]))


def page_order_audit(case_root: Path, case_path: Path, audiences=("mentor", "reviewer", "peer")) -> dict:
    case = _read_json(case_path, {}) or {}
    expected = page_order_expected(case, case.get("page_order"))
    rows, failures = [], []
    for a in audiences:
        story = _read_json(Path(case_root) / a / "storyboard.json", {}) or {}
        actual = [p.get("role") for p in story.get("pages", [])]
        ok = actual == expected
        rows.append({"audience": a, "expected": expected, "actual": actual, "ok": ok})
        if not ok:
            failures.append(a)
    return {"status": "PASS" if not failures else "FAIL",
            "expected": expected, "audiences": rows, "failures": failures}


def audience_page_order_fail_if_mismatch(case_root: Path, case_path: Path) -> bool:
    return page_order_audit(case_root, case_path)["status"] == "PASS"
