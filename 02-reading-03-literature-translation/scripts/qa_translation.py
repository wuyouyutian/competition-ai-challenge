#!/usr/bin/env python3
"""Quality-check an agent translation against its source chunks.

Checks: missing chunks, numeric/unit fidelity, citation fidelity, acronym coverage,
untranslated English residue, length-ratio outliers, and terminology consistency.

Usage:
    python qa_translation.py --source chunks.json --translations translations.json \
        [--glossary glossary.json] -o qa.md [--strict]
Exit code: 0 (report written); with --strict, 1 when any FAIL is present.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?(?:\s*[×x]\s*10\s*[−-]\s*\d+)?")
CITATION_RE = re.compile(r"\[(\d+(?:[–-]\d+)?(?:,\s*\d+)*)\]")
ACRONYM_RE = re.compile(r"\b[A-Z]{2,9}\b")
ASCII_RUN_RE = re.compile(r"[A-Za-z][A-Za-z ,\-()]{39,}")
UNIT_RE = re.compile(r"\b(?:MPa|mV|A·cm|A⋅cm|J·mm|J⋅mm|μm|nm|wt%|vol%|Hz|eV|W|mV)\b")


def norm_number(match: str) -> str:
    return re.sub(r"\s+", "", match).replace("−", "-").replace("x10", "×10")


def numeric_fingerprint(text: str) -> Counter[str]:
    return Counter(norm_number(m.group(0)) for m in NUMBER_RE.finditer(text))


def citation_fingerprint(text: str) -> Counter[str]:
    return Counter(m.group(1).replace(" ", "") for m in CITATION_RE.finditer(text))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, required=True)
    ap.add_argument("--translations", type=Path, required=True)
    ap.add_argument("--glossary", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    data = json.loads(args.source.read_text(encoding="utf-8"))
    items = json.loads(args.translations.read_text(encoding="utf-8"))
    glossary = json.loads(args.glossary.read_text(encoding="utf-8")) if args.glossary else {}
    by_id = {item["chunk_id"]: item for item in items}
    glossary_zh = {t.get("en", "").lower(): t.get("zh", "") for t in glossary.get("terms", [])}

    findings: list[tuple[str, str, str]] = []  # severity, check, detail

    missing = [c["id"] for c in data["chunks"] if c["id"] not in by_id]
    if missing:
        findings.append(("FAIL", "完整性", f"未翻译单元：{', '.join(missing)}"))

    all_en = " ".join(c["text"] for c in data["chunks"])
    all_zh = " ".join(item.get("zh", "") for item in items)
    en_nums, zh_nums = numeric_fingerprint(all_en), numeric_fingerprint(all_zh)
    missed_nums = list((en_nums - zh_nums).elements())
    extra_nums = list((zh_nums - en_nums).elements())
    if missed_nums:
        findings.append(("FAIL", "数值保真", f"原文数值未在译文中出现：{', '.join(missed_nums[:15])}"))
    if extra_nums:
        findings.append(("WARN", "数值保真", f"译文出现原文没有的数值：{', '.join(extra_nums[:15])}"))

    en_cites, zh_cites = citation_fingerprint(all_en), citation_fingerprint(all_zh)
    missed_cites = list((en_cites - zh_cites).elements())
    if missed_cites:
        findings.append(("FAIL", "引文保真", f"丢失引用标注：{missed_cites[:15]}"))

    section_words = {"ABSTRACT", "ARTICLE", "INFO", "KEYWORDS", "INTRODUCTION", "METHODS", "RESULTS"}
    acronyms = set(ACRONYM_RE.findall(all_en)) - section_words
    unresolved = [a for a in sorted(acronyms) if a not in all_zh and not glossary_zh.get(a.lower())]
    if unresolved:
        findings.append(("WARN", "术语一致性", f"未在译文或术语表中保留/翻译的缩写：{', '.join(unresolved[:15])}"))

    residue = []
    for item in items:
        for run in ASCII_RUN_RE.findall(item.get("zh", "")):
            words = run.split()
            if len(words) >= 7 and not re.search(r"[\u4e00-\u9fff]", run):
                residue.append(f"{item['chunk_id']}: {run[:60]}")
    if residue:
        findings.append(("WARN", "未翻译残留", "；".join(residue[:6])))

    ratio_outliers = []
    for chunk in data["chunks"]:
        item = by_id.get(chunk["id"])
        if not item:
            continue
        en_len, zh_len = len(chunk["text"]), len(item.get("zh", ""))
        ratio = zh_len / max(en_len, 1)
        if ratio < 0.25 or ratio > 1.6:
            ratio_outliers.append(f"{chunk['id']} 比值={ratio:.2f}")
    if ratio_outliers:
        findings.append(("WARN", "长度异常", f"译文/原文字符比异常：{', '.join(ratio_outliers[:10])}"))

    inconsistent = []
    for term in glossary.get("terms", []):
        zh = term.get("zh")
        en = term.get("en", "")
        if not zh or not en or term.get("type") == "缩写":
            continue
        if len(re.findall(re.escape(en), all_en, re.IGNORECASE)) >= 2 and zh not in all_zh:
            inconsistent.append(f"{en} → {zh}")
    if inconsistent:
        findings.append(("WARN", "术语一致性", f"术语表中给出译法但正文未采用：{', '.join(inconsistent[:10])}"))

    blank = [item["chunk_id"] for item in items if not item.get("zh", "").strip()]
    if blank:
        findings.append(("FAIL", "完整性", f"译文为空：{', '.join(blank)}"))

    counts = Counter(sev for sev, _, _ in findings)
    lines = [
        "# 译文质量检查报告",
        "",
        f"源文档：`{data.get('source', '')}`",
        "",
        f"检查结果：**{counts.get('FAIL', 0)} 项 FAIL，{counts.get('WARN', 0)} 项 WARN**",
        "",
        "| 级别 | 检查项 | 说明 |",
        "|---|---|---|",
    ]
    if not findings:
        lines.append("| PASS | 全部 | 未发现问题 |")
    for severity, check, detail in findings:
        lines.append(f"| {severity} | {check} | {detail.replace('|', '\\|')} |")
    lines += [
        "",
        "## 检查口径",
        "",
        "- FAIL：影响交付的硬伤（缺译、空译、数值或引文丢失）。",
        "- WARN：需人工确认的项（术语、残留英文、长度异常、多余数值）。",
        f"- 原文数值 {sum(en_nums.values())} 处，译文数值 {sum(zh_nums.values())} 处；"
        f"引用标注 {sum(en_cites.values())} 处 / {sum(zh_cites.values())} 处。",
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    print(f"QA report -> {args.output} ({counts.get('FAIL',0)} FAIL / {counts.get('WARN',0)} WARN)")
    if args.strict and counts.get("FAIL", 0):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
