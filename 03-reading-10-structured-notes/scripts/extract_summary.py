#!/usr/bin/env python3
"""Extract summary candidates (metadata, metrics, figures/tables, relations) from chunks.

Usage:
    python extract_summary.py chunks.json -o candidates.json

Reads the output of chunk_text.py and produces heuristic candidates that the
model must confirm against the source. Candidates are hints, not conclusions.

Only the Python 3.9+ standard library is required.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
AUTHORS_RE = re.compile(r"^([A-Z][A-Za-z.\-']+(?:,?\s+(?:and\s+)?[A-Z][A-Za-z.\-']+)*)\s*$")
METRIC_RE = re.compile(
    r"([+-]?\d+(?:\.\d+)?)\s*(%|nm|μm|µm|mm|cm|MPa|GPa|K|°C|A|mA|V|mV|wt\.?%|at\.?%|mJ|J|kJ|mol|M|eV|s|min|h)"
)
RATIO_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:%|percent)\b")
COMPARE_RE = re.compile(
    r"\b(increased?|decreased?|reduced?|improved?|enhanced?|promoted?|inhibited?|lowered?|raised?|higher|lower|greater|smaller)\b",
    re.IGNORECASE,
)
CAUSAL_RE = re.compile(
    r"\b(leads?\s+to|result(?:s|ing)?\s+in|due\s+to|attributed\s+to|induced\s+by|caused\s+by|promoted?\s+by|driven\s+by|contributes?\s+to|is\s+responsible\s+for)\b",
    re.IGNORECASE,
)
FIGCAP_RE = re.compile(r"^\s*(Fig(?:ure)?\.?\s*\d+[a-z]?|Table\s*\d+)\b", re.IGNORECASE)

# Section-name heuristics for the model's convenience.
SECTION_HINTS = {
    "research_question": re.compile(r"objective|aim|purpose|research question|goal", re.IGNORECASE),
    "method": re.compile(r"method|experimental|materials|procedure|setup|protocol", re.IGNORECASE),
    "limitations": re.compile(r"limitation|future work|further (?:work|study)|open question", re.IGNORECASE),
    "contributions": re.compile(r"contribution|novelty|in this (?:work|paper|study)", re.IGNORECASE),
}


def add_metric(metrics, chunk, m, value, unit, suffix):
    ctx = chunk["text"][max(0, m.start() - 40): m.end() + 40].strip()
    key = (value, unit)
    if key in metrics:
        if chunk["id"] not in metrics[key]["chunk_ids"]:
            metrics[key]["chunk_ids"].append(chunk["id"])
        metrics[key]["count"] += 1
        if len(metrics[key]["context"]) < 240:
            metrics[key]["context"] += " … " + ctx
    else:
        metrics[key] = {
            "value": value, "unit": unit, "context": ctx,
            "chunk_ids": [chunk["id"]], "count": 1, "suffix": suffix,
        }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("chunks", type=Path, help="chunks.json from chunk_text.py")
    ap.add_argument("-o", "--output", type=Path, required=True)
    args = ap.parse_args()

    data = json.loads(args.chunks.read_text(encoding="utf-8"))
    chunks = data["chunks"]

    meta_candidates: dict = {"title": [], "authors": [], "year": [], "venue": [], "doi": []}
    metrics: dict = {}
    figures: list = []
    relations: list = []
    section_map: dict = defaultdict(list)

    first_text = chunks[0]["text"] if chunks else ""
    # Title: first heading-ish or first non-empty line of front matter.
    for c in chunks:
        if c["section"].lower() in {"front matter", "title", "abstract"}:
            for line in c["text"].splitlines():
                line = line.strip()
                if len(line) > 12 and not line.startswith("http"):
                    meta_candidates["title"].append({"text": line[:160], "chunk_id": c["id"]})
                    break
            break
    if not meta_candidates["title"] and chunks:
        meta_candidates["title"].append({"text": chunks[0]["text"].strip().splitlines()[0][:160], "chunk_id": chunks[0]["id"]})

    for c in chunks:
        text = c["text"]
        sec = c["section"]

        # DOI / year
        for m in DOI_RE.finditer(text):
            meta_candidates["doi"].append({"doi": m.group(0), "chunk_id": c["id"]})
        for m in YEAR_RE.finditer(text):
            yr = m.group(0)
            if 1900 <= int(yr) <= 2026:
                meta_candidates["year"].append({"year": yr, "chunk_id": c["id"], "context": text[max(0, m.start()-30):m.end()+30].strip()})

        # Authors: front-matter line of capitalized names.
        if sec.lower() in {"front matter"} and len(text) < 400 and "," in text:
            meta_candidates["authors"].append({"line": text[:200], "chunk_id": c["id"]})

        # Venue: front matter or first chunk lines.
        if sec.lower() in {"front matter"} and len(text) < 120:
            meta_candidates["venue"].append({"line": text.strip()[:160], "chunk_id": c["id"]})

        # Metrics.
        for m in METRIC_RE.finditer(text):
            add_metric(metrics, c, m, m.group(1), m.group(2), "")
        for m in RATIO_RE.finditer(text):
            add_metric(metrics, c, m, m.group(1), "%", "")

        # Figures / tables.
        for m in FIGCAP_RE.finditer(text):
            cap = text[m.start():m.start()+120].strip()
            figures.append({"caption": cap, "kind": "table" if "table" in m.group(1).lower() else "figure", "chunk_id": c["id"]})

        # Relations (causal / comparative hints).
        for m in CAUSAL_RE.finditer(text):
            before = text[max(0, m.start()-60):m.start()].strip()
            after = text[m.end():m.end()+60].strip()
            relations.append({"hint": "causal", "phrase": m.group(0), "before": before, "after": after, "chunk_id": c["id"]})
        for m in COMPARE_RE.finditer(text):
            before = text[max(0, m.start()-50):m.start()].strip()
            after = text[m.end():m.end()+50].strip()
            relations.append({"hint": "compare", "phrase": m.group(0), "before": before, "after": after, "chunk_id": c["id"]})

        # Section hints for the model.
        for field, pat in SECTION_HINTS.items():
            if pat.search(text):
                section_map[field].append(c["id"])

    result = {
        "source": data.get("source", ""),
        "title": data.get("title", ""),
        "meta_candidates": meta_candidates,
        "metrics": [v for v in metrics.values()],
        "figures_tables": figures,
        "relation_hints": relations,
        "section_hints": {k: sorted(set(v)) for k, v in section_map.items()},
        "stats": {
            "chunks": len(chunks),
            "meta_title": len(meta_candidates["title"]),
            "meta_doi": len(meta_candidates["doi"]),
            "meta_year": len(set(x["year"] for x in meta_candidates["year"])),
            "metrics": len(metrics),
            "figures_tables": len(figures),
            "relation_hints": len(relations),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: {args.output}  metrics={len(metrics)} figures={len(figures)} relations={len(relations)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
