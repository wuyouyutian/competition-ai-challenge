#!/usr/bin/env python3
"""Guard semantic preservation: compare each edit's `old`/`new` for changes that
must never happen during language polishing.

Protected classes
  num    numbers / measured values           e.g. 53%, 298 K, 1.35e-7
  unit   units attached to a number         e.g. A·cm-2, MPa, wt%
  cite   citation markers                   e.g. [12], [12,13], \\cite{di2026}
  xref   figure/table/equation references   e.g. Fig. 3, Table 2, \\ref{fig3}, 图3
  hedge  epistemic hedges / strength words  e.g. may, suggest, indicate, 可能, 往往
  neg    negation and scope words           e.g. not, only, never, 不, 仅
  degree claim-strength adverbs             e.g. significantly, slightly, 显著, 略微

Rules
  - a hedge or negation present in `old` but missing in `new`  -> FAIL (claim strengthened)
  - a hedge or negation absent in `old` but added in `new`      -> FAIL (claim weakened / polarity changed)
  - any number, unit or cross-reference not preserved           -> FAIL
  - a citation dropped or invented                              -> FAIL
  Each edit may whitelist a class with {"allow_change": ["num"], "allow_reason": "..."},
  which turns that class's findings into WARN and records the stated reason.

Usage:
    python guard_edits.py --original draft.txt --edits edits.json -o guard.json [--strict]

Exit code 1 with --strict when any FAIL is present. Only the standard library is used.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
MINUS = str.maketrans({"−": "-", "–": "-", "—": "-"})

HEDGE_EN = [
    "may", "might", "could", "would", "can", "likely", "unlikely", "possibly", "probably",
    "apparently", "presumably", "potentially", "approximately", "nearly", "roughly",
    "generally", "typically", "usually", "often", "sometimes", "partly", "partially",
    "suggest", "suggests", "suggested", "suggesting", "indicate", "indicates", "indicated",
    "indicating", "appear", "appears", "appeared", "seem", "seems", "seemed",
    "tend", "tends", "tended", "assume", "assumed", "presume", "hypothesize",
    "up to", "at least", "at most", "no more than", "to our knowledge", "in this work",
    "in the present work", "preliminary", "tentative",
]
HEDGE_ZH = [
    "可能", "或许", "也许", "大概", "大致", "左右", "初步", "似乎", "倾向于",
    "往往", "通常", "多数情况", "在一定程度上", "有望", "推测", "估计",
]
# 程度/强度副词：significantly -> slightly 这类改动不动数字，却把结论强度改了，
# 数值与限定词检查都抓不到，单独成一类。
DEGREE_STRONG = ["significantly", "substantially", "markedly", "dramatically", "considerably",
                 "greatly", "remarkably", "notably", "strongly", "highly", "extremely",
                 "显著", "明显", "大幅", "极大", "强烈", "高度", "有效地", "明显下降"]
DEGREE_MODERATE = ["moderately", "reasonably", "fairly", "relatively", "comparatively",
                   "一定", "相对", "较为", "中等"]
DEGREE_WEAK = ["slightly", "marginally", "modestly", "somewhat", "mildly", "subtly",
               "略微", "稍有", "轻微", "稍许"]
DEGREE_LEVELS = [("strong", DEGREE_STRONG), ("moderate", DEGREE_MODERATE), ("weak", DEGREE_WEAK)]

NEG_EN = ["not", "no", "never", "none", "neither", "nor", "only", "solely", "exclusively", "without"]
NEG_ZH = ["不能", "未能", "尚未", "无法", "并非", "未发现", "不具有", "不足以", "不再", "不存在"]

UNIT_PATTERN = (
    r"(?:mm/s|mol/L|mg/L|ohm·cm|Ω·cm|A·cm|A/cm|J·mm|"
    r"GPa|MPa|kPa|mAh|kHz|MHz|keV|MeV|"
    r"wt%|vol%|at%|mol%|"
    r"μm|um|nm|mm|cm|"
    r"Pa|kV|mV|Hz|eV|mA|V|A|K|min|h|s|m)"
)
MEASURE = re.compile(
    r"(\d+(?:\.\d+)?(?:\s*[×x]\s*10\s*[-+]?\d+)?(?:\s*e\s*[-+]?\d+)?)\s*(" + UNIT_PATTERN + r")?",
    re.I,
)
CITE_BRACKET = re.compile(r"\[\s*\d+(?:\s*[-,–]\s*\d+)*\s*\]")
CITE_LATEX = re.compile(r"\\[A-Za-z]*cite[A-Za-z]*\*?(?:\[[^\]]*\])*\{[^}]*\}")
XREF_EN = re.compile(
    r"\b(?:Figs?\.?|Figures?|Tabs?\.?|Tables?|Eqs?\.?|Equations?|Sections?|Sec\.?)\s*\(?\d+[a-zA-Z]?\)?",
    re.I,
)
XREF_LATEX = re.compile(r"\\(?:ref|eqref|autoref|cref|Cref)\{[^}]*\}")
XREF_ZH = re.compile(r"(?:图|表|式)\s*[（(]?\s*\d+[a-zA-Z]?\s*[）)]?")


def norm(text: str) -> str:
    return text.translate(SUPERSCRIPT).translate(MINUS)


def words_hits(text: str, words: list[str]) -> Counter:
    """Count whole-word (or CJK substring) occurrences."""
    lowered = text.lower()
    out: Counter = Counter()
    for w in words:
        if re.fullmatch(r"[\u4e00-\u9fff]+", w):
            n = lowered.count(w)
        else:
            n = len(re.findall(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])", lowered))
        if n:
            out[w] = n
    return out


def strip_spans(text: str) -> str:
    """Remove citation and cross-reference spans so their digits are not read as data."""
    text = CITE_BRACKET.sub(" ", text)
    text = CITE_LATEX.sub(" ", text)
    for rx in (XREF_EN, XREF_LATEX, XREF_ZH):
        text = rx.sub(" ", text)
    return text


def measurements(text: str) -> Counter:
    out: Counter = Counter()
    for value, unit in MEASURE.findall(norm(strip_spans(text))):
        v = re.sub(r"\s+", "", value).lower()
        if unit:
            out[f"{v}{unit.lower()}"] += 1
        else:
            out[v] += 1
    return out


def degree_signature(text: str) -> Counter:
    """强度副词按 strong/moderate/weak 三档计数。

    分档而不是数词：`非常有效地` -> `显著` 是同档替换（都是 strong），不算改动；
    `significantly` -> `slightly` 是 strong -> weak，必须 FAIL。
    """
    low = (text or "").lower()
    sig: Counter = Counter()
    for level, words in DEGREE_LEVELS:
        for w in words:
            n = low.count(w.lower())
            if n:
                sig[level] += n
    return sig


def citations(text: str) -> Counter:
    out: Counter = Counter()
    for m in CITE_BRACKET.findall(text):
        out[re.sub(r"\s+", "", m)] += 1
    for m in CITE_LATEX.findall(text):
        out[re.sub(r"\s+", "", m)] += 1
    return out


def xrefs(text: str) -> Counter:
    out: Counter = Counter()
    for rx in (XREF_EN, XREF_LATEX, XREF_ZH):
        for m in rx.findall(text):
            out[re.sub(r"\s+", "", m).lower()] += 1
    return out


def compare(counter_old: Counter, counter_new: Counter) -> tuple[list[str], list[str]]:
    dropped = sorted((counter_old - counter_new).elements())
    added = sorted((counter_new - counter_old).elements())
    return dropped, added


def check_edit(edit: dict) -> dict:
    old = str(edit.get("old", ""))
    new = str(edit.get("new", ""))
    allow = set(edit.get("allow_change") or [])
    allow_reason = str(edit.get("allow_reason", "")).strip()
    findings: list[dict] = []

    def add(severity: str, cls: str, detail: str) -> None:
        if cls in allow:
            severity = "WARN"
            detail += f"（作者声明放行：{allow_reason or '未说明原因'}）"
        findings.append({"severity": severity, "class": cls, "detail": detail})

    # 1. measurements (numbers + units)
    m_old, m_new = measurements(old), measurements(new)
    if m_old != m_new:
        dropped, added = compare(m_old, m_new)
        if dropped:
            add("FAIL", "num", f"数值/单位被删除或改动：{dropped[:6]}")
        if added:
            add("FAIL", "num", f"出现原文没有的数值/单位：{added[:6]}")

    # 2. citations
    c_old, c_new = citations(old), citations(new)
    if c_old != c_new:
        dropped, added = compare(c_old, c_new)
        if dropped:
            add("FAIL", "cite", f"引文标记被删除：{dropped[:6]}")
        if added:
            add("FAIL", "cite", f"新增原文没有的引文标记：{added[:6]}")

    # 3. cross references
    x_old, x_new = xrefs(old), xrefs(new)
    if x_old != x_new:
        dropped, added = compare(x_old, x_new)
        if dropped:
            add("FAIL", "xref", f"图表/公式指向被删除：{dropped[:6]}")
        if added:
            add("FAIL", "xref", f"新增原文没有的图表/公式指向：{added[:6]}")

    # 4. hedges
    h_old = words_hits(old, HEDGE_EN + HEDGE_ZH)
    h_new = words_hits(new, HEDGE_EN + HEDGE_ZH)
    if h_old != h_new:
        dropped, added = compare(h_old, h_new)
        if dropped:
            add("FAIL", "hedge", f"限定词被删除（结论被加强）：{dropped[:8]}")
        if added:
            add("FAIL", "hedge", f"新增限定词（结论被削弱）：{added[:8]}")

    # 5. negation / scope
    n_old = words_hits(old, NEG_EN + NEG_ZH)
    n_new = words_hits(new, NEG_EN + NEG_ZH)
    if n_old != n_new:
        dropped, added = compare(n_old, n_new)
        if dropped:
            add("FAIL", "neg", f"否定/范围词被删除：{dropped[:8]}")
        if added:
            add("FAIL", "neg", f"新增否定/范围词（可能反转语义）：{added[:8]}")

    # 4b. 程度/强度副词：档位一变，结论强弱就变了（significantly -> slightly）
    d_old, d_new = degree_signature(old), degree_signature(new)
    if d_old != d_new:
        add("FAIL", "degree",
            f"程度/强度词被改动（{dict(d_old)} -> {dict(d_new)}），可能改变结论强度")

    return {"id": edit.get("id", ""), "old": old, "new": new,
            "allow_change": sorted(allow), "findings": findings}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--original", type=Path, help="original draft (used to verify `old` still matches)")
    ap.add_argument("--edits", type=Path, help="edits.json")
    ap.add_argument("--changelog", type=Path, help="changelog.json produced by apply_polish.py")
    ap.add_argument("-o", "--output", type=Path, default=Path("guard.json"))
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    if args.changelog:
        data = json.loads(args.changelog.read_text(encoding="utf-8"))
        edits = data.get("changes", []) + data.get("failures", [])
    elif args.edits:
        edits = json.loads(args.edits.read_text(encoding="utf-8"))
    else:
        raise SystemExit("guard_edits.py: pass --edits or --changelog")

    if not isinstance(edits, list):
        raise SystemExit("guard_edits.py: edits payload must be a list")

    text = None
    if args.original and args.original.exists():
        text = args.original.read_text(encoding="utf-8", errors="replace")

    results: list[dict] = []
    missing = 0
    for edit in edits:
        item = check_edit(edit)
        if text is not None and item["old"] and item["old"] not in text:
            item["findings"].append({"severity": "WARN", "class": "match",
                                     "detail": "old 片段未在原文中逐字出现，编辑可能基于改写后的文本"})
            missing += 1
        results.append(item)

    by_class: Counter = Counter()
    sev: Counter = Counter()
    for item in results:
        for f in item["findings"]:
            by_class[f["class"]] += 1
            sev[f["severity"]] += 1

    payload = {
        "guarded_edits": len(results),
        "summary": {
            "FAIL": sev.get("FAIL", 0),
            "WARN": sev.get("WARN", 0),
            "by_class": dict(by_class.most_common()),
            "old_not_found": missing,
        },
        "edits": results,
        "note": "任一 FAIL 表示该处修改改变了数值/单位/引文/图表指向/限定强度/否定范围；"
                "如确属作者意图，请在 edits.json 中用 allow_change + allow_reason 显式声明。",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Guard: {payload['summary']['FAIL']} FAIL / {payload['summary']['WARN']} WARN "
          f"over {len(results)} edits -> {args.output}")
    if args.strict and payload["summary"]["FAIL"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
