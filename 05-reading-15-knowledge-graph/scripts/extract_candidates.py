#!/usr/bin/env python3
"""Generate entity / relation / measurement CANDIDATES from paper chunks.

Candidates are heuristics for the agent to verify and enrich semantically;
nothing here is asserted as a final graph fact.

Usage:
    python extract_candidates.py chunks.json [-o candidates.json] [--min-count 1]
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

ACRONYM_DEF = re.compile(r"\b([A-Z][A-Za-z-]+(?:\s+[A-Za-z-]+){1,5})\s*\(([A-Z]{2,10})\)")
ACRONYM_BARE = re.compile(r"\b[A-Z]{2,9}\b")
PHRASE = re.compile(r"\b(?:[A-Z][a-z][A-Za-z-]*\s+){1,3}[A-Z][a-z][A-Za-z-]*\b")
FORMULA = re.compile(r"\b((?:[A-Z][a-z]?\d*){2,8})\b")
MEASUREMENT = re.compile(
    r"\b\d+(?:\.\d+)?(?:\s*[×x]\s*10\s*[−-]\s*\d+)?\s*"
    r"(?:MPa|mV|μm|nm|wt%|vol%|A·cm|J·mm|Hz|eV|Ω·cm)\b"
)
RELATION = re.compile(
    r"\b([A-Z][\w.-]*(?:\s+[A-Za-z][\w.-]*){0,4})\s+"
    r"(?:can be\s+|was\s+|were\s+|is\s+|are\s+)?"
    r"(attributed to|induced by|led to|leads to|resulted in|promoted|suppressed|"
    r"enhanced|improved|reduced|refined|fabricated via|produced via|performed using|"
    r"exhibited|possessed|revealed|demonstrated|confirmed|suggested|generated during|"
    r"contributed to|associated with)\s+([^.;]{3,90})",
    re.IGNORECASE,
)
STOP_START = {
    "This", "These", "Those", "The", "A", "An", "In", "As", "For", "However", "Moreover",
    "Furthermore", "Fig", "Table", "Eq", "Equation", "Section", "Note", "Overall", "Notably",
    "Compared", "Based", "With", "After", "Before", "During", "At", "By", "From", "To", "We",
    "It", "They", "All", "Such", "Here", "Thus", "Therefore", "In contrast", "Similarly",
}
NOISE_ENTITY = {"ABSTRACT", "ARTICLE", "INFO", "KEYWORDS", "INTRODUCTION", "RESULTS", "METHODS"}
ELEMENTS = {
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si", "P", "S",
    "Cl", "Ar", "K", "Ca", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge",
    "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag",
    "Cd", "In", "Sn", "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd", "W", "Pt", "Au",
}
BAD_SUBJECT = {"were", "was", "are", "is", "have", "has", "had", "been", "being", "it", "they",
               "this", "that", "these", "those", "sample", "samples", "results", "found", "reported",
               "moreover", "however", "overall", "notably"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path, help="chunks.json")
    ap.add_argument("-o", "--output", type=Path)
    ap.add_argument("--min-count", type=int, default=1)
    args = ap.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    entities: Counter[str] = Counter()
    kinds: dict[str, str] = {}
    contexts: dict[str, dict] = {}
    measurements: list[dict] = []
    relations: list[dict] = []

    def add_entity(name: str, kind: str, chunk: dict) -> None:
        name = name.strip(" ,.;:()[]")
        if len(name) < 2 or name.upper() in NOISE_ENTITY:
            return
        entities[name] += 1
        kinds.setdefault(name, kind)
        contexts.setdefault(name, {"chunk_id": chunk["id"], "section": chunk["section"], "evidence": chunk["text"][:260]})

    for chunk in data.get("chunks", []):
        text = chunk.get("text", "")
        for expansion, acronym in ACRONYM_DEF.findall(text):
            add_entity(expansion, "概念/方法", chunk)
            add_entity(acronym, "缩写", chunk)
        for phrase in PHRASE.findall(text):
            if phrase.split()[0] in STOP_START:
                continue
            add_entity(phrase, "概念/实体", chunk)
        for formula in FORMULA.findall(text):
            symbols = re.findall(r"[A-Z][a-z]?\d*", formula)
            if len(symbols) >= 2 and all(s.rstrip("0123456789") in ELEMENTS for s in symbols):
                add_entity(formula, "材料/化学式", chunk)
        for value in MEASUREMENT.findall(text):
            measurements.append({"value": re.sub(r"\s+", "", value), "chunk_id": chunk["id"], "context": text[:200]})
        for match in RELATION.finditer(text):
            subject, predicate, obj = match.group(1), match.group(2), match.group(3)
            if subject.lower().strip() in BAD_SUBJECT or len(subject.split()) > 5:
                continue
            relations.append(
                {
                    "subject": subject.strip(),
                    "predicate": predicate.lower(),
                    "object": obj.strip(),
                    "confidence": "candidate",
                    "evidence": match.group(0)[:260],
                    "chunk_id": chunk["id"],
                }
            )

    result = {
        "source": data.get("source"),
        "title": data.get("title"),
        "entity_candidates": [
            {"name": name, "count": count, "suggested_type": kinds[name], **contexts[name]}
            for name, count in entities.most_common()
            if count >= args.min_count
        ],
        "relation_candidates": relations,
        "measurements": measurements,
        "stats": {
            "entities": len(entities),
            "relations": len(relations),
            "measurements": len(measurements),
        },
    }
    out = args.output or args.input.with_name("candidates.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Candidates: {result['stats']} -> {out}")


if __name__ == "__main__":
    main()
