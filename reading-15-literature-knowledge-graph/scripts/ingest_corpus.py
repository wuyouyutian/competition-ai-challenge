#!/usr/bin/env python3
"""Ingest the platform corpus JSON files into normalized chunks with source IDs.

The evaluation input (per the topic's "输入修订") is a JSON corpus, not a PDF:
  - corpus-manifest.json      per-paper DOI / authors / source hash / license
  - material.json             aggregate paragraph index of both papers
  - primary-material.json     first paper's text (JATS paragraphs)
  - secondary-material.json   second paper's text (JATS paragraphs)
  - secondary-publisher.xml   kept only for checking linearized formulas

This script reads the manifest + the two material files and writes chunks.json
whose every paragraph carries a `source_id` and a `paragraph_id` (the JATS id).
These fields are the ONLY valid source locators for this challenge: positions
are JATS paragraph ids, NOT PDF page numbers.

Usage:
    python ingest_corpus.py --manifest corpus-manifest.json \
        --primary primary-material.json --secondary secondary-material.json \
        -o work/chunks.json

If the input JSON does not match any recognized shape, the script exits with a
clear message; the agent should then read the files directly and produce a
chunks.json with the documented fields (see SKILL.md step 1).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

# Candidate key names for the paragraph text and the JATS paragraph id.
TEXT_KEYS = ("text", "body", "content", "passage", "paragraph_text", "p")
ID_KEYS = ("paragraph_id", "pid", "id", "p_id", "ref", "key")
SECTION_KEYS = ("section", "section_title", "title", "heading")


def _first(obj: dict, keys, default=""):
    for k in keys:
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return default


def _as_list(obj):
    """Return a list of paragraph objects from many common JSON shapes."""
    if isinstance(obj, list):
        # Could be a flat list of paragraph dicts, or list of sections.
        return obj
    if isinstance(obj, dict):
        for key in ("paragraphs", "items", "units", "segments", "blocks", "body", "content",
                    "papers", "documents", "manifest", "records", "entries"):
            v = obj.get(key)
            if isinstance(v, list):
                return v
        # A dict mapping paragraph_id -> text
        if all(isinstance(v, str) for v in obj.values()):
            return [{"id": k, "text": v} for k, v in obj.items()]
    return []


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def read_material(path: Path) -> list[dict]:
    """Extract a list of {paragraph_id, section, text} from a material file."""
    data = load_json(path)
    paragraphs: list[dict] = []
    seen_ids: set[str] = set()

    def add(item: dict, fallback_idx: int):
        pid = _first(item, ID_KEYS)
        text = _first(item, TEXT_KEYS)
        if not text:
            return
        if not pid:
            pid = f"p{fallback_idx:04d}"
        if pid in seen_ids:
            return
        seen_ids.add(pid)
        paragraphs.append({
            "paragraph_id": pid,
            "section": _first(item, SECTION_KEYS),
            "text": text,
        })

    items = _as_list(data)
    if not items:
        raise SystemExit(
            f"ingest_corpus.py: cannot locate paragraph list in {path}; "
            f"expected keys {TEXT_KEYS}/{ID_KEYS} or a list. Read the file "
            f"directly and build chunks.json manually per SKILL.md step 1."
        )
    for i, item in enumerate(items):
        if isinstance(item, str):
            paragraphs.append({"paragraph_id": f"p{i:04d}", "section": "", "text": item.strip()})
        elif isinstance(item, dict):
            add(item, i)
        else:
            continue
    return paragraphs


def read_manifest(path: Path) -> dict[str, dict]:
    """Map source_id -> {doi, title, authors, license} from corpus-manifest.json."""
    data = load_json(path)
    docs: dict[str, dict] = {}
    # Common shapes: {"papers": [...]}, {"documents": [...]}, {"items": [...]}, or a list.
    items = _as_list(data)
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        sid = str(_first(item, ("source_id", "paper_id", "id", "doi", "ref"), "") or f"doc{i+1}")
        docs[sid] = {
            "source_id": sid,
            "doi": _first(item, ("doi", "DOI")),
            "title": _first(item, ("title", "name")),
            "authors": item.get("authors", item.get("author", [])),
            "license": _first(item, ("license", "licence")),
        }
    return docs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", type=Path, help="corpus-manifest.json")
    ap.add_argument("--primary", type=Path, required=True, help="primary-material.json")
    ap.add_argument("--secondary", type=Path, help="secondary-material.json")
    ap.add_argument("--primary-id", default="doc1", help="source_id for primary paper")
    ap.add_argument("--secondary-id", default="doc2", help="source_id for secondary paper")
    ap.add_argument("-o", "--output", type=Path, default=Path("chunks.json"))
    args = ap.parse_args()

    docs: dict[str, dict] = {}
    if args.manifest:
        docs = read_manifest(args.manifest)

    chunks: list[dict] = []
    for src_id, path in ((args.primary_id, args.primary), (args.secondary_id, args.secondary)):
        if path is None:
            continue
        for para in read_material(path):
            cid = f"{src_id}_{para['paragraph_id']}"
            chunks.append({
                "id": cid,
                "source_id": src_id,
                "paragraph_id": para["paragraph_id"],
                "section": para["section"],
                "text": para["text"],
            })

    if not chunks:
        raise SystemExit("ingest_corpus.py: no paragraphs extracted; check the input files.")

    # Fill in manifest metadata for source_ids the manifest does not name.
    for sid in sorted({c["source_id"] for c in chunks}):
        docs.setdefault(sid, {"source_id": sid})

    out = {
        "source": "corpus",
        "documents": sorted(docs.values(), key=lambda d: d.get("source_id", "")),
        "chunks": chunks,
        "stats": {
            "chunks": len(chunks),
            "documents": len({c["source_id"] for c in chunks}),
            "characters": sum(len(c["text"]) for c in chunks),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Ingested {out['stats']['chunks']} paragraphs / {out['stats']['documents']} documents -> {args.output}")


if __name__ == "__main__":
    main()
