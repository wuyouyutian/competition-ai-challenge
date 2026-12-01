#!/usr/bin/env python3
"""Build a terminology glossary candidate list from source chunks.

Known terms are filled from references/term_base.json; unknown candidates are left
blank for the translating agent to complete.

Usage:
    python make_glossary.py chunks.json [-o glossary.json] [--seed PATH]
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

ACRONYM_DEF = re.compile(r"\b([A-Z][A-Za-z-]+(?:\s+[A-Za-z-]+){0,5})\s*\(([A-Z]{2,9})\)")
ACRONYM_BARE = re.compile(r"\b([A-Z][A-Z]{1,8})\b")
PHRASE = re.compile(r"\b(?:[A-Z][a-z][A-Za-z-]*\s+){1,3}[A-Z][a-z][A-Za-z-]*\b")
STOP_START = {
    "This", "These", "Those", "The", "A", "An", "In", "As", "For", "However", "Moreover",
    "Furthermore", "Fig", "Table", "Eq", "Equation", "Section", "Note", "Overall", "Notably",
    "Compared", "Based", "With", "After", "Before", "During", "At", "By", "From", "To", "We",
}
ELEMENTS = {
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si", "P", "S",
    "Cl", "Ar", "K", "Ca", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge",
    "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag",
    "Cd", "In", "Sn", "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd", "W", "Pt", "Au",
}
FORMULA = re.compile(r"\b((?:[A-Z][a-z]?\d*){2,8})\b")
ACRONYM_ZH = {
    "VED": "体积能量密度", "LDED": "激光定向能量沉积", "LPBF": "激光粉末床熔融",
    "EHEA": "共晶高熵合金", "EHEAS": "共晶高熵合金", "HEA": "高熵合金", "HEAS": "高熵合金",
    "AM": "增材制造", "XRD": "X射线衍射", "EBSD": "电子背散射衍射", "SEM": "扫描电子显微镜",
    "TEM": "透射电子显微镜", "EDS": "能量色散谱", "XPS": "X射线光电子能谱", "OCP": "开路电位",
    "EIS": "电化学阻抗谱", "KAM": "核平均取向差", "IPF": "反极图", "AFM": "原子力显微镜",
    "SKPFM": "扫描开尔文探针力显微镜", "CRS": "压缩残余应力", "RS": "残余应力",
    "BF": "明场像", "SAED": "选区电子衍射", "SSCE": "饱和银/氯化银电极",
}
ACRONYM_BLACKLIST = {"THE", "AND", "FOR", "FROM", "WITH", "THIS", "THAT", "FIG", "ETC"}


def load_seed(path: Path | None) -> dict[str, str]:
    default = Path(__file__).resolve().parents[1] / "references" / "term_base.json"
    target = path or default
    if not target.exists():
        return {}
    data = json.loads(target.read_text(encoding="utf-8"))
    return {k.lower(): v for k, v in data.get("terms", {}).items()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path, help="chunks.json from chunk_text.py")
    ap.add_argument("-o", "--output", type=Path)
    ap.add_argument("--seed", type=Path, help="Custom term_base.json")
    args = ap.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    chunks = data.get("chunks", [])
    seed = load_seed(args.seed)
    counts: Counter[str] = Counter()
    contexts: dict[str, str] = {}
    kind: dict[str, str] = {}

    def add(term: str, category: str, context: str) -> None:
        term = term.strip(" ,.;:()[]")
        if len(term) < 2:
            return
        key = term.lower()
        counts[key] += 1
        kind.setdefault(key, category)
        contexts.setdefault(key, context[:220])

    for chunk in chunks:
        text = chunk.get("text", "")
        for expansion, acronym in ACRONYM_DEF.findall(text):
            add(expansion, "短语", text)
            add(acronym, "缩写", text)
        for acronym in ACRONYM_BARE.findall(text):
            if acronym not in ACRONYM_BLACKLIST:
                add(acronym, "缩写", text)
        for phrase in PHRASE.findall(text):
            if phrase.split()[0] in STOP_START:
                continue
            add(phrase, "短语", text)
        for formula in FORMULA.findall(text):
            symbols = re.findall(r"[A-Z][a-z]?", formula)
            if len(symbols) >= 2 and all(s.rstrip("0123456789") in ELEMENTS for s in symbols):
                add(formula, "化学式", text)
        for term, zh in seed.items():
            if term in text.lower():
                add(term, "术语", text)

    terms = []
    for key, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if count < 2 and key not in seed:
            continue
        display = key
        for chunk_text in (c.get("text", "") for c in chunks):
            match = re.search(re.escape(key), chunk_text, re.IGNORECASE)
            if match:
                display = match.group(0)
                break
        terms.append(
            {
                "en": display,
                "zh": seed.get(key) or ACRONYM_ZH.get(key.upper(), ""),
                "type": kind.get(key, "术语"),
                "count": count,
                "context": contexts.get(key, ""),
                "note": "",
            }
        )
    result = {
        "source": data.get("source"),
        "terms": terms,
        "stats": {"total": len(terms), "seeded": sum(1 for t in terms if t["zh"])},
    }
    out = args.output or args.input.with_name("glossary.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Glossary: {len(terms)} candidates, {result['stats']['seeded']} predefined -> {out}")


if __name__ == "__main__":
    main()
