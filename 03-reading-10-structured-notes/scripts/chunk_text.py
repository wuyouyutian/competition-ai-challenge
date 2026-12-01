#!/usr/bin/env python3
"""Pack extracted blocks into translation-sized chunks, respecting section boundaries.

Usage:
    python chunk_text.py blocks.json [-o chunks.json] [--max-chars 1400] [--overlap 80]
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"(])")


def pack_section(blocks: list[dict], max_chars: int, overlap: int, start_id: int) -> list[dict]:
    chunks: list[dict] = []
    current: list[dict] = []
    length = 0
    for block in blocks:
        if block["type"] == "heading":
            continue
        text = block["text"]
        if length + len(text) > max_chars and current:
            chunks.append(_make_chunk(current, start_id + len(chunks)))
            tail = _tail_text(current, overlap)
            current = [{"id": current[-1]["id"], "type": "context", "section": current[-1]["section"], "text": tail}] if tail else []
            length = len(tail)
        current.append(block)
        length += len(text)
    if current:
        chunks.append(_make_chunk(current, start_id + len(chunks)))
    return chunks


def _tail_text(blocks: list[dict], overlap: int) -> str:
    if overlap <= 0:
        return ""
    joined = " ".join(b["text"] for b in blocks)
    sentences = SENTENCE_SPLIT.split(joined)
    tail = []
    total = 0
    for sentence in reversed(sentences):
        if total + len(sentence) > overlap:
            break
        tail.insert(0, sentence)
        total += len(sentence)
    return " ".join(tail)


def _make_chunk(blocks: list[dict], index: int) -> dict:
    text_blocks = [b for b in blocks if b["type"] != "context"]
    context = next((b["text"] for b in blocks if b["type"] == "context"), "")
    pages = [b.get("page") for b in text_blocks if b.get("page")]
    return {
        "id": f"c{index:03d}",
        "section": text_blocks[0]["section"] if text_blocks else "",
        "block_ids": [b["id"] for b in text_blocks],
        "context": context,
        "text": " ".join(b["text"] for b in text_blocks),
        "char_count": sum(len(b["text"]) for b in text_blocks),
        # 页码随块传下来：笔记的 locator 可以直接写 page，不必再靠人工数页
        "page": pages[0] if pages else None,
        "pages": [min(pages), max(pages)] if pages else [],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path, help="blocks.json from doc_extract.py")
    ap.add_argument("-o", "--output", type=Path)
    ap.add_argument("--max-chars", type=int, default=1400)
    ap.add_argument("--overlap", type=int, default=80)
    args = ap.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    by_section: dict[str, list[dict]] = {}
    for block in data["blocks"]:
        if block["type"] in {"heading", "formula"} and block["type"] == "heading":
            continue
        by_section.setdefault(block["section"], []).append(block)
    chunks: list[dict] = []
    for section_blocks in by_section.values():
        parts = pack_section(section_blocks, args.max_chars, args.overlap, len(chunks))
        chunks.extend(parts)
    result = {
        "source": data.get("source"),
        "title": data.get("title"),
        "chunks": chunks,
        "stats": {"chunks": len(chunks), "characters": sum(c["char_count"] for c in chunks)},
    }
    out = args.output or args.input.with_name("chunks.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Created {len(chunks)} chunks -> {out}")


if __name__ == "__main__":
    main()
