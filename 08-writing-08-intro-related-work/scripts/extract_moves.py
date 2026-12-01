#!/usr/bin/env python3
"""Extract CARS-style rhetorical moves from paper chunks.

Usage:
    python extract_moves.py chunks.json -o moves.json

Input is the chunks.json produced by chunk_text.py. The script splits each
chunk into sentences and classifies them into introduction / related-work
moves with lightweight, auditable cues. It does NOT claim semantic accuracy;
it provides candidates for the writing agent to confirm.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[])")
CITE_RE = re.compile(r"\[([^\]]*?\d+[^\]]*?)\]|\[@([A-Za-z0-9_-]+)\]")

MOVE_RULES = [
    ("M1_territory", [
        r"\bwidely used\b", r"\bhave attracted\b", r"\bis important\b", r"\bof great importance\b",
        r"\bplay(?:s|ed)? an? (?:important|key|crucial) role\b", r"\bhave been extensively\b",
        r"\bis a (?:novel|promising|widely) \b", r"\bhave garnered\b", r"\bpast two decades\b",
        r"\bare extensively utilized\b", r"\bhave significant impact\b",
    ]),
    ("M2_gap", [
        r"\bhowever\b", r"\byet\b", r"\bnevertheless\b", r"\balthough\b", r"\bdespite\b",
        r"\bfew studies\b", r"\blimited\b", r"\bremains? unclear\b", r"\bhas yet to be\b",
        r"\brequire\b", r"\bneed to be\b", r"\binsufficiently\b", r"\bnot very clear\b",
        r"\bis still lacking\b", r"\bremain inadequately\b",
    ]),
    ("M3_purpose", [
        r"\bin this (?:work|study|paper)\b", r"\bthis study (?:focused|aims|investigates)\b",
        r"\bwe (?:investigate|study|propose|present|report|examine|develop)\b",
        r"\bherein\b", r"\bthe aim of this\b", r"\bto (?:investigate|explore|clarify|elucidate)\b",
    ]),
    ("M4_method", [
        r"\bby (?:combining|using|means of)\b", r"\bwas (?:conducted|performed|carried out)\b",
        r"\busing (?:a|an|the)?\s*(?:[A-Z]{2,}|[a-z]+\s+microscope)\b",
        r"\bwere characterized by\b", r"\bfinite element modeling\b", r"\bsimulated\b",
    ]),
    ("M5_finding", [
        r"\bresults? (?:showed|show|demonstrated|revealed|indicated)\b",
        r"\bwe found that\b", r"\bexhibited\b", r"\bdemonstrated that\b", r"\bwas observed\b",
    ]),
    ("M6_contribution", [
        r"\bprovide(?:s|d)? (?:fundamental )?(?:insights|guidance|a basis)\b",
        r"\bpromising strategy\b", r"\bnovel\b", r"\bfor the first time\b",
        r"\bcontribute\b", r"\bnew understanding\b",
    ]),
    ("M0_related_work", [
        r"\b\w+ et al\.?\b", r"\breported\b", r"\bdemonstrated\b", r"\bfound that\b",
        r"\bwas shown\b", r"\baccording to\b", r"\bin \[?\d",
    ]),
]


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    parts = SENT_SPLIT.split(text)
    return [p.strip() for p in parts if len(p.strip()) >= 25]


def extract_citations(sentence: str) -> list[str]:
    out: list[str] = []
    for m in CITE_RE.finditer(sentence):
        token = m.group(1) or m.group(2)
        if token:
            out.append(token.strip())
    return out


def classify(sentence: str) -> tuple[str, list[str]]:
    hits: list[tuple[str, int]] = []
    for move, patterns in MOVE_RULES:
        score = sum(1 for p in patterns if re.search(p, sentence, re.I))
        if score:
            hits.append((move, score))
    if not hits:
        return "M1_territory", ["默认归入背景；需人工确认"]
    hits.sort(key=lambda x: -x[1])
    move = hits[0][0]
    if move == "M0_related_work" and any(m in {h[0] for h in hits} for m in ("M1_territory", "M2_gap", "M6_contribution")):
        move = next(h[0] for h in hits if h[0] != "M0_related_work")
    cues = [p for p in dict(MOVE_RULES)[move] if re.search(p, sentence, re.I)]
    return move, cues[:3]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path, help="chunks.json")
    ap.add_argument("-o", "--output", type=Path, required=True)
    args = ap.parse_args()

    data = json.loads(args.input.read_text(encoding="utf-8"))
    moves = []
    for chunk in data.get("chunks", []):
        for idx, sentence in enumerate(split_sentences(chunk.get("text", "")), 1):
            move, cues = classify(sentence)
            moves.append({
                "id": f"m{len(moves)+1:03d}",
                "chunk": chunk.get("id", ""),
                "section": chunk.get("section", ""),
                "sentence_index": idx,
                "move": move,
                "sentence": sentence,
                "citations": extract_citations(sentence),
                "cues": cues,
            })

    counters = Counter(m["move"] for m in moves)
    result = {
        "source": data.get("source", str(args.input)),
        "title": data.get("title", ""),
        "stats": {"sentences": len(moves), "by_move": dict(counters)},
        "moves": moves,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Moves: {len(moves)} sentences -> {args.output}")
    for move, count in counters.most_common():
        print(f"  {move}: {count}")


if __name__ == "__main__":
    main()
