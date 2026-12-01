#!/usr/bin/env python3
"""Detect academic-writing style issues in English or Chinese text.

Usage:
    python analyze_style.py INPUT.txt|INPUT.json [-o report.json] [--lang auto|en|zh]

INPUT.json may be a chunks.json produced by doc_extract.py / chunk_text.py.
Each issue carries the exact matched text so it can be used as an `old` value
in apply_polish.py.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

EN_WORDY = {
    "in order to": "to",
    "due to the fact that": "because",
    "a lot of": "many / much",
    "utilize": "use",
    "utilized": "used",
    "it is important to note that": "notably / (删去)",
    "it should be noted that": "notably / (删去)",
    "in the present study": "in this study / here",
    "with regard to": "regarding",
    "at this point in time": "now",
    "make ... become": "make / become",
    "has the ability to": "can",
}
EN_CONTRACTIONS = re.compile(r"\b(?:can't|don't|doesn't|isn't|aren't|wasn't|weren't|it's|we've|they're|won't|let's)\b", re.I)
EN_PASSIVE = re.compile(r"\b(?:am|is|are|was|were|be|been|being)\s+\w+(?:ed|en)\b", re.I)
EN_ACRONYM = re.compile(r"\b[A-Z]{2,9}\b")
EN_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"(])")
EN_STOP = set("the a an and or but of in on at to for with by from as is are was were be been being this that these those it its we our they their he she which who whom while whereas than then thus thus also can may might should would could have has had do does did not no into via using used due".split())
EN_SPACING = re.compile(r"\s+[,.;:]|,(?=[A-Za-z])")
EN_UNIT = re.compile(r"\b\d+(?:MPa|mV|nm|μm|wt%|vol%|Hz|eV)")
EN_VARIANTS = [
    ("phase field", "phase-field"), ("high entropy", "high-entropy"),
    ("Mott Schottky", "Mott-Schottky"), ("micro galvanic", "micro-galvanic"),
]
ZH_COLLOQUIAL = ["搞定", "很多东西", "其实", "的话", "基本上", "大幅度", "比如说", "大量的", "非常", "东西", "挺好的", "差不多"]
ZH_VERBOSE = re.compile(r"(?:进行|做)了[^。；，]{0,30}(?:的)?(?:研究|分析|测试|讨论|调查)|对[^。；，]{1,25}进行了")
ZH_SENTENCE = re.compile(r"(?<=[。！？；])")
ZH_DE = re.compile(r"的")
ZH_CAUSAL_DUP = re.compile(r"(?:由于|因为)[^。；！？]{0,40}?(?:因此|所以|故而|以致)")
ZH_EMPTY_LEAD = ["可以看出", "不难看出", "显而易见", "众所周知", "由上可知", "综上可见", "由此可见", "一般来说"]
ZH_INTENSIFIER = ["十分", "极大地", "相当", "极其", "极为", "异常", "格外"]
GLOSSARY_TERM_RULE = "术语统一"


def read_source(path: Path) -> str:
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if "chunks" in data:
            return "\n\n".join(c.get("text", "") for c in data["chunks"])
        if "blocks" in data:
            return "\n\n".join(b.get("text", "") for b in data["blocks"])
        return str(data.get("text", ""))
    return path.read_text(encoding="utf-8", errors="replace")


def detect_lang(text: str) -> str:
    zh = len(re.findall(r"[\u4e00-\u9fff]", text))
    en = len(re.findall(r"[A-Za-z]", text))
    return "zh" if zh > en * 0.4 else "en"


def make_issue(issues: list[dict], offset: int, original: str, category: str, severity: str,
               suggestion: str, explanation: str) -> None:
    if not original:
        return
    position = text_find(issues, original, offset)
    issues.append({
        "id": f"i{len(issues)+1:03d}",
        "offset": position,
        "original": original,
        "category": category,
        "severity": severity,
        "suggestion": suggestion,
        "explanation": explanation,
    })


def text_find(issues: list[dict], original: str, offset: int) -> int:
    # Offsets are advisory; apply_polish.py matches the literal `old` string.
    return offset


def analyze_en(text: str, issues: list[dict]) -> dict:
    sentences = [s.strip() for s in EN_SENTENCE.split(text) if s.strip()]
    word_counts = [len(re.findall(r"\b[\w'-]+\b", s)) for s in sentences]
    for pos, sentence in zip(_sentence_offsets(text, sentences), sentences):
        count = len(re.findall(r"\b[\w'-]+\b", sentence))
        if count > 40:
            make_issue(issues, pos, sentence[:160], "句式", "warn", "拆分为 2 个短句，保留逻辑连接词",
                       f"长句约 {count} 词，超过 40 词建议拆分")
        if re.match(r"^(And|But|So|Also)\b", sentence):
            make_issue(issues, pos, sentence[:60], "语体", "info", "删除句首连接词或改用 However / Therefore",
                       "正式学术写作避免口语化句首连接词")

    for phrase, replacement in EN_WORDY.items():
        for m in re.finditer(re.escape(phrase), text, re.I):
            make_issue(issues, m.start(), m.group(0), "冗词", "warn", replacement, f"冗余表达：{phrase}")
    for m in EN_CONTRACTIONS.finditer(text):
        make_issue(issues, m.start(), m.group(0), "语体", "warn", "cannot / do not / it is（展开缩写）", "正式论文避免缩写形式")
    for m in re.finditer(r"\bI\b", text):
        make_issue(issues, m.start(), "I", "语体", "info", "we / this work", "多数期刊偏好避免第一人称单数")

    passive_hits = len(EN_PASSIVE.findall(text))
    passive_ratio = passive_hits / max(len(sentences), 1)
    if passive_ratio > 0.45:
        make_issue(issues, 0, text[:60], "语态", "info", "将部分被动句改为主动句（如 We measured ...）",
                   f"被动结构约 {passive_hits} 处 / {len(sentences)} 句")

    paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    for para in paragraphs:
        words = [w.lower() for w in re.findall(r"\b[A-Za-z][A-Za-z'-]{3,}\b", para)]
        counts = Counter(w for w in words if w not in EN_STOP)
        for word, count in counts.most_common(3):
            if count >= 5:
                make_issue(issues, para.find(word), word, "重复", "info", "使用同义替换或代词回指",
                           f"同一实词在段落中出现 {count} 次")

    expansions = set(re.findall(r"\b([A-Za-z][a-z]+(?:\s+[A-Za-z-]+){0,5})\s*\(([A-Z]{2,9})\)", text))
    defined = {acronym for _, acronym in expansions}
    for m in EN_ACRONYM.finditer(text):
        if m.group(0) not in defined and m.group(0) not in {"I", "A", "XRD", "SEM", "TEM", "EDS", "XPS", "EIS", "OCP"}:
            make_issue(issues, m.start(), m.group(0), "术语", "info", "首次出现给出全称（缩写）", "缩写未在附近定义")

    for form_a, form_b in EN_VARIANTS:
        a = len(re.findall(re.escape(form_a), text, re.I))
        b = len(re.findall(re.escape(form_b), text, re.I))
        if a and b:
            make_issue(issues, 0, f"{form_a} / {form_b}", "术语", "warn", f"全文统一为 '{form_b}'", "同一术语出现连字符与不连字符两种写法")

    for m in EN_SPACING.finditer(text):
        make_issue(issues, m.start(), m.group(0), "格式", "info", "修正标点前空格或补逗号后空格", "标点空格不规范")
    for m in EN_UNIT.finditer(text):
        make_issue(issues, m.start(), m.group(0), "格式", "info", "在数值与单位之间加半角空格", "数值与单位紧贴")

    return {
        "sentences": len(sentences),
        "avg_sentence_words": round(sum(word_counts) / max(len(word_counts), 1), 1),
        "passive_hits": passive_hits,
        "passive_ratio": round(passive_ratio, 3),
    }


def _sentence_offsets(text: str, sentences: list[str]) -> list[int]:
    offsets, cursor = [], 0
    for sentence in sentences:
        idx = text.find(sentence, cursor)
        offsets.append(max(idx, 0))
        cursor = max(idx + len(sentence), cursor)
    return offsets


def check_glossary(text: str, glossary: dict, issues: list[dict]) -> int:
    """Flag surface forms that contradict the glossary's canonical form."""
    added = 0
    for term in glossary.get("terms", []):
        canonical = str(term.get("canonical", "")).strip()
        if not canonical:
            continue
        canon_hits = len(re.findall(re.escape(canonical), text, re.I))
        for variant in term.get("variants", []):
            form = str(variant.get("form", "")).strip()
            if not form:
                continue
            if re.search(r"[A-Za-z]", form):
                n = len(re.findall(r"(?<![A-Za-z])" + re.escape(form) + r"(?![A-Za-z])", text, re.I))
            else:
                n = text.count(form)
            if not n:
                continue
            severity = "warn" if canon_hits else "info"
            make_issue(issues, max(text.find(form), 0), form, "术语", severity,
                       f"统一为「{canonical}」",
                       f"{GLOSSARY_TERM_RULE}：{form} 出现 {n} 次，与术语表规范写法不一致")
            added += 1
    return added


def analyze_zh(text: str, issues: list[dict]) -> dict:
    for word in ZH_COLLOQUIAL:
        for m in re.finditer(re.escape(word), text):
            severity = "warn" if word in {"搞定", "很多东西", "其实", "基本上", "大幅度", "挺好的", "差不多"} else "info"
            make_issue(issues, m.start(), word, "语体", severity, "改为客观学术表述（见 style_guide_zh.md）", f"口语化/模糊表达：{word}")
    for m in ZH_VERBOSE.finditer(text):
        make_issue(issues, m.start(), m.group(0), "冗词", "warn", "压缩为直接动词短语，如「分析了……」", "「进行了……的研究」结构冗余")
    sentences = [s.strip() for s in ZH_SENTENCE.split(text) if s.strip()]
    for pos, sentence in zip(_sentence_offsets(text, sentences), sentences):
        length = len(re.findall(r"[\u4e00-\u9fff]", sentence))
        if length > 90:
            make_issue(issues, pos, sentence[:120], "句式", "warn", "拆分为 2 句，明确因果或转折关系", f"中文长句约 {length} 字")
    for m in re.finditer(r"的(?=.{0,20}的)", text):
        window = text[m.start():m.start()+26]
        if window.count("的") >= 4:
            make_issue(issues, m.start(), window, "句式", "info", "删去冗余「的」或改写为短句", "连续多个「的」降低可读性")
            break
    for m in ZH_CAUSAL_DUP.finditer(text):
        make_issue(issues, m.start(), m.group(0), "逻辑", "warn",
                   "保留一个因果标记，如「由于 A，B」或「A 因此 B」", "因果连词重复（由于……因此……）")
    for word in ZH_EMPTY_LEAD:
        for m in re.finditer(re.escape(word), text):
            make_issue(issues, m.start(), word, "语体", "warn",
                       "删除空引导语，直接给出事实或数据", f"空引导句：{word}")
    for word in ZH_INTENSIFIER:
        for m in re.finditer(re.escape(word), text):
            make_issue(issues, m.start(), word, "语体", "info",
                       "改为可量化的客观表述（如「提高 53%」）", f"程度副词：{word}")
    for m in re.finditer(r"[\u4e00-\u9fff][,;]|[,;][\u4e00-\u9fff]", text):
        make_issue(issues, m.start(), m.group(0), "格式", "info", "中文语境使用全角标点「，；」", "中英文标点混用")
    for idx, m in enumerate(re.finditer(r"[\u4e00-\u9fff][A-Z]{2,9}|[A-Z]{2,9}[\u4e00-\u9fff]", text)):
        if idx >= 6:
            break
        make_issue(issues, m.start(), m.group(0), "格式", "info", "中英文之间按需加半角空格（按期刊格式统一）", "中英文混排")
    return {"sentences": len(sentences), "avg_sentence_chars": round(sum(len(re.findall(r"[\u4e00-\u9fff]", s)) for s in sentences) / max(len(sentences), 1), 1)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path)
    ap.add_argument("--lang", choices=["auto", "en", "zh"], default="auto")
    ap.add_argument("--glossary", type=Path, help="glossary.json from build_glossary.py")
    args = ap.parse_args()
    text = read_source(args.input)
    lang = detect_lang(text) if args.lang == "auto" else args.lang
    issues: list[dict] = []
    metrics = analyze_en(text, issues) if lang == "en" else analyze_zh(text, issues)
    glossary_terms = 0
    if args.glossary and args.glossary.exists():
        glossary = json.loads(args.glossary.read_text(encoding="utf-8"))
        glossary_terms = check_glossary(text, glossary, issues)
    issues.sort(key=lambda i: (i["offset"], i["id"]))
    for idx, issue in enumerate(issues, start=1):
        issue["id"] = f"i{idx:03d}"
    summary = {
        "total": len(issues),
        "by_severity": dict(Counter(i["severity"] for i in issues)),
        "by_category": dict(Counter(i["category"] for i in issues).most_common()),
        "glossary_terms_flagged": glossary_terms,
        **metrics,
    }
    result = {"source": str(args.input.resolve()), "lang": lang, "summary": summary, "issues": issues, "text": text}
    out = args.output or args.input.with_name("style_report.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Style analysis ({lang}): {summary['total']} issues -> {out}")


if __name__ == "__main__":
    main()
