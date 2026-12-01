#!/usr/bin/env python3
"""Build a term glossary from a draft and flag inconsistent usage across it.

Extracted term families
  acronym    "volumetric energy density (VED)" -> concept VED
  hyphen     "phase-field" vs "phase field"
  case       "Phase Field" vs "phase field"
  bilingual  "微电偶腐蚀 (micro-galvanic corrosion)"

For every family the most frequent surface form is the canonical one; the others
are variants. A term is only reported as an inconsistency when the draft itself
uses more than one form, so the glossary never invents terminology.

Usage:
    python build_glossary.py draft.txt -o work/glossary.json
    python build_glossary.py draft.txt --check -o work/glossary.json   # also print issues

analyze_style.py --glossary work/glossary.json  turns the same variants into
style issues, so polishing and reporting share one source of truth.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

ACRONYM_DEF = re.compile(r"([A-Za-z][A-Za-z-]*(?:\s+[A-Za-z-]+){1,6})\s*\(([A-Z]{2,9})\)")
CJK_EN_PAIR = re.compile(r"([\u4e00-\u9fff]{2,12})\s*[（(]\s*([A-Za-z][A-Za-z0-9\s\-]{1,40})\s*[）)]")
HYPHEN_TERM = re.compile(r"\b([a-z]+(?:-[a-z]+)+)\b", re.I)


def read_text(path: Path) -> str:
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "text" in data:
            return str(data["text"])
        if isinstance(data, dict) and "chunks" in data:
            return "\n\n".join(c.get("text", "") for c in data["chunks"])
        if isinstance(data, dict) and "blocks" in data:
            return "\n\n".join(b.get("text", "") for b in data["blocks"])
    return path.read_text(encoding="utf-8", errors="replace")


def count_form(text: str, form: str) -> int:
    return len(re.findall(r"(?<![A-Za-z])" + re.escape(form) + r"(?![A-Za-z])", text, re.I))


def pick_canonical(forms: dict[str, int], first_seen: dict[str, int]) -> str:
    return sorted(forms.items(), key=lambda kv: (-kv[1], first_seen.get(kv[0], 0), kv[0]))[0][0]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path, default=Path("glossary.json"))
    ap.add_argument("--check", action="store_true", help="print variant inconsistencies to stdout")
    args = ap.parse_args()

    text = read_text(args.input)
    terms: list[dict] = []

    # 1. acronym definitions
    seen_acronyms: set[str] = set()
    for expansion, acronym in ACRONYM_DEF.findall(text):
        expansion, acronym = expansion.strip(), acronym.strip()
        if acronym.lower() in seen_acronyms:
            continue
        seen_acronyms.add(acronym.lower())
        forms = {f"{expansion} ({acronym})": max(1, count_form(text, f"{expansion} ({acronym})")),
                 acronym: count_form(text, acronym),
                 expansion: count_form(text, expansion)}
        forms = {k: v for k, v in forms.items() if v}
        if not forms:
            continue
        first = {k: text.lower().find(k.lower()) for k in forms}
        canonical = f"{expansion} ({acronym})"
        first.setdefault(canonical, 0)
        forms.setdefault(canonical, 1)
        terms.append({
            "concept": acronym,
            "kind": "acronym",
            "canonical": canonical,
            "expansion": expansion,
            "variants": [{"form": k, "count": v} for k, v in forms.items() if k != canonical],
            "note": "缩写首次出现给出全称，其后统一用缩写",
        })

    # 2. hyphen vs spaced variants
    hyphen_forms: dict[str, Counter] = {}
    for m in HYPHEN_TERM.finditer(text):
        form = m.group(1)
        key = form.lower().replace("-", " ")
        hyphen_forms.setdefault(key, Counter())[form] += 1
    for key, counter in hyphen_forms.items():
        spaced = key
        spaced_count = len(re.findall(r"(?<![A-Za-z])" + re.escape(spaced) + r"(?![A-Za-z])", text, re.I))
        if spaced_count:
            counter[spaced] = counter.get(spaced, 0) + spaced_count
        if len(counter) < 2:
            continue
        first = {k: text.lower().find(k.lower()) for k in counter}
        canonical = pick_canonical(dict(counter), first)
        terms.append({
            "concept": key,
            "kind": "hyphen",
            "canonical": canonical,
            "variants": [{"form": k, "count": v} for k, v in counter.items() if k != canonical],
            "note": "同一术语的连字符写法需全文统一",
        })

    # 3. bilingual pairs
    for zh, en in CJK_EN_PAIR.findall(text):
        zh, en = zh.strip(), en.strip()
        if not zh or not en:
            continue
        canonical = f"{zh}（{en}）"
        terms.append({
            "concept": zh,
            "kind": "bilingual",
            "canonical": canonical,
            "variants": [],
            "note": "首次出现给出中英对照，其后统一使用一种写法",
        })

    # 4. case-only variants for capitalised multiword terms
    cap_forms: dict[str, Counter] = {}
    for m in re.finditer(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3})\b", text):
        form = m.group(1)
        cap_forms.setdefault(form.lower(), Counter())[form] += 1
    for key, counter in cap_forms.items():
        if len(counter) < 2:
            continue
        first = {k: text.find(k) for k in counter}
        canonical = pick_canonical(dict(counter), first)
        terms.append({
            "concept": key,
            "kind": "case",
            "canonical": canonical,
            "variants": [{"form": k, "count": v} for k, v in counter.items() if k != canonical],
            "note": "同一专名的首字母大小写需统一",
        })

    deduped: list[dict] = []
    seen: set[str] = set()
    for term in terms:
        key = f"{term['kind']}:{term['concept']}"
        if key in seen:
            continue
        seen.add(key)
        deduped.append(term)

    payload = {
        "source": args.input.name,
        "terms": deduped,
        "stats": {
            "terms": len(deduped),
            "with_variants": sum(1 for t in deduped if t["variants"]),
            "by_kind": dict(Counter(t["kind"] for t in deduped).most_common()),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Glossary: {payload['stats']['terms']} terms "
          f"({payload['stats']['with_variants']} with variants) -> {args.output}")

    if args.check:
        for term in deduped:
            if term["variants"]:
                forms = "、".join(f"{v['form']}×{v['count']}" for v in term["variants"])
                print(f"  [{term['kind']}] 统一为「{term['canonical']}」；另有 {forms}")


if __name__ == "__main__":
    main()
