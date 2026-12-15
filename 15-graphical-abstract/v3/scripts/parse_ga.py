#!/usr/bin/env python3
"""图形摘要材料 → 四要素 + 实体/关系/数值/panel_map（逐项行号与 quote）。

v3 在 v2 基础上做两件事：
- 去掉固定的领域名词后缀词表；实体候选改为通用的中英文短语/缩写抽取，
  关系与数值使用通用动词、单位和数值形态，并保留候选账本用于漏抽召回检查；
- 每个 source/evidence 增加 source_hash = sha256(quote)，同时输出 candidates
  供 verify_ga 做“候选出现但漏抽”的 FAIL 检查。固定 P1-P4 与 v2 的数值状态
  语义保持不变。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys

ROLE_ORDER = ["problem", "approach", "finding", "implication"]
ROLE_CN = {"problem": "研究问题", "approach": "方法路线",
           "finding": "核心结果", "implication": "结论"}
ROLE_WORDS = {
    "problem": ("研究问题", "问题", "旨在", "目的", "探究", "提出", "假设", "如何", "哪种",
                "problem", "question", "aim", "objective", "how", "which", "whether"),
    "approach": ("方法路线", "方法", "采用", "通过", "构建", "建立", "设计", "策略", "实验",
                 "approach", "method", "methods", "using", "used", "via", "design", "strategy"),
    "finding": ("核心结果", "结果", "发现", "表明", "显示", "提高", "降低", "增加", "减少",
                "抑制", "增强", "升高", "达到", "result", "results", "finding", "findings",
                "showed", "show", "increased", "decreased", "reduced", "inhibited", "reached"),
    "implication": ("结论", "意义", "提示", "有望", "因此", "综上", "说明", "推广", "值得",
                    "进一步", "优化", "conclusion", "conclusions", "implication", "suggest",
                    "suggests", "therefore", "promising", "further", "optimize"),
}
LABEL_TO_ROLE = {
    "研究问题": "problem", "问题": "problem", "目的": "problem",
    "方法路线": "approach", "方法": "approach",
    "核心结果": "finding", "结果": "finding",
    "结论": "implication", "意义": "implication",
    "problem": "problem", "question": "problem", "objective": "problem",
    "approach": "approach", "method": "approach", "methods": "approach",
    "result": "finding", "results": "finding", "finding": "finding",
    "conclusion": "implication", "implications": "implication",
}

# 通用单位/数值形态：不依赖具体学科领域；保留 v2 的 raw 形式以维持旧真值。
_UNIT_ALT = (
    r"%|％|‰|℃|°C|μmol/L|µmol/L|mmol/L|nmol/L|mol/L|mg/kg|mg/mL|mg/L|μg/mL|µg/mL|"
    r"ng/mL|g/L|kDa|Da|mA/cm(?:2|²)?|A/cm(?:2|²)?|mA|μA|µA|Ω|S/cm|cm|mm|μm|µm|nm|"
    r"kDa|Da|mM|μM|µM|nM|pM|kPa|MPa|Pa|mV|V|Hz|rpm|min|hours?|hr|h|days?|d|"
    r"weeks?|wk|months?|years?|秒|分钟|小时|天|周|个月|年|倍|fold|个|只|例|次|"
    r"cells?|cell|wt%|vol%|a\.u\."
)
UNIT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(" + _UNIT_ALT + r")")
BARE_RE = re.compile(r"(?<![A-Za-z\d.])(\d+(?:\.\d+)?)(?![\d.])")
LATIN_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-+/]*(?:[α-ωΑ-Ω][A-Za-z0-9\-+/]*)?")
EN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-+/]*")
NUM_CAND_RE = re.compile(r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)(?![A-Za-z0-9_.])")

# 通用功能词/动词，不含任何具体学科名词。切分只用于候选短语边界。
_CN_STOP_WORDS = [
    "研究问题", "方法路线", "核心结果", "结论", "问题", "方法", "结果", "意义", "目的",
    "旨在", "探究", "提出", "假设", "如何", "哪种", "采用", "通过", "构建", "建立",
    "设计", "显示", "表明", "发现", "结果显示", "提高", "降低", "升高", "下降",
    "增加", "减少", "抑制", "增强", "达到", "降至", "升至", "提升", "递送", "限制",
    "激活", "结合", "促进", "介导", "靶向", "用于", "有望", "值得", "进一步", "优化",
    "并", "与", "及", "和", "在", "于", "对", "为", "是", "该", "其", "能", "可",
    "会", "中", "内", "后", "等", "了", "以", "而", "从", "由", "将", "使", "把",
    "被", "一种", "新型", "显著", "明显", "同时", "分别", "具有", "具备", "实现",
    "完成", "进行", "作为", "以及", "从而", "因此", "其中", "包括", "表现", "形成",
    "带来", "产生", "的", "地", "得", "所", "者", "个", "种", "项", "类", "此",
]
_CN_STOP_PHRASES = sorted(_CN_STOP_WORDS, key=len, reverse=True)
_CN_STOP_RE = re.compile("|".join(re.escape(x) for x in _CN_STOP_PHRASES))
_CN_FUNC_CHARS = "的了和与及在为是该其能可会中内后等并以而将从由将使把被个种项类此所者"
_CN_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_PROTECT_AFTER_VERB = ("率", "性", "剂", "活", "作", "效", "系", "载", "能", "功", "力", "化", "物")

_EN_STOP = {
    "a", "an", "the", "of", "in", "on", "at", "to", "for", "from", "by", "with", "and",
    "or", "but", "as", "is", "are", "was", "were", "be", "been", "being", "this",
    "that", "these", "those", "we", "our", "it", "its", "their", "they", "using",
    "used", "use", "via", "showed", "show", "shows", "results", "result", "finding",
    "findings", "approach", "method", "methods", "problem", "question", "objective",
    "conclusion", "conclusions", "implication", "increased", "decreased", "reduced",
    "inhibited", "promoted", "reached", "was", "were", "has", "have", "had", "than",
    "by", "after", "before", "into", "over", "under", "between", "among", "which",
    "who", "what", "how", "whether", "can", "could", "may", "might", "will", "would",
    "also", "more", "most", "less", "significantly", "respectively", "compared",
    "improve", "improves", "improved", "increasing", "decreasing", "reducing",
    "inhibiting", "promoting", "reaching", "and", "but", "while", "whereas", "then",
    "these", "those", "such", "via", "toward", "towards", "using", "used",
}
_VERB_CN = "提高|降低|升高|下降|增加|减少|抑制|增强|达到|降至|升至|提升"
_GENERAL_CN = "递送|限制|抑制|激活|结合|促进|介导|靶向"
_VERB_EN = (r"increase[sd]?|decrease[sd]?|raise[sd]?|elevate[sd]?|reduce[sd]?|"
            r"lower(?:s|ed)?|enhance[sd]?|inhibit(?:s|ed)?|promote(?:s|ed)?|"
            r"reach(?:es|ed)?|deliver(?:s|ed)?|limit(?:s|ed)?|activate[sd]?|"
            r"bind(?:s|ing)?|mediate[sd]?|target(?:s|ed)?")
_EFFECT_CN_RE = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9\-/]{2,24}?)\s*(" + _VERB_CN + r")\s*(?:至|到|了)?\s*"
    r"(\d+(?:\.\d+)?\s*(?:" + _UNIT_ALT + r")?)"
)
_GENERAL_CN_RE = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9\-/]{2,18}?)\s*(" + _GENERAL_CN + r")\s*"
    r"([\u4e00-\u9fffA-Za-z0-9\-/]{2,18})"
)
_EFFECT_EN_RE = re.compile(
    r"([A-Za-z][A-Za-z0-9\- ]{2,40}?)\s+(" + _VERB_EN + r")\s+(?:by|to|at)?\s*"
    r"(\d+(?:\.\d+)?\s*(?:" + _UNIT_ALT + r")?)(?!\.\d|[0-9])", re.I)
_GENERAL_EN_RE = re.compile(
    r"([A-Za-z][A-Za-z0-9\- ]{2,36}?)\s+(" + _VERB_EN + r")\s+"
    r"([A-Za-z][A-Za-z\- ]{2,36})", re.I)
VERB_TYPE = {
    "提高": "increase", "增加": "increase", "升高": "increase", "提升": "increase",
    "降低": "decrease", "减少": "decrease", "下降": "decrease", "降至": "decrease",
    "达到": "reach", "升至": "reach", "抑制": "inhibit", "增强": "enhance",
    "递送": "deliver", "限制": "limit", "激活": "activate", "结合": "bind",
    "促进": "promote", "介导": "mediate", "靶向": "target",
    "increase": "increase", "increased": "increase", "increases": "increase",
    "decrease": "decrease", "decreased": "decrease", "decreases": "decrease",
    "reduce": "decrease", "reduced": "decrease", "reduces": "decrease",
    "inhibit": "inhibit", "inhibited": "inhibit", "inhibits": "inhibit",
    "promote": "promote", "promoted": "promote", "promotes": "promote",
    "deliver": "deliver", "delivered": "deliver", "delivers": "deliver",
    "limit": "limit", "limited": "limit", "limits": "limit",
    "activate": "activate", "activated": "activate", "activates": "activate",
    "bind": "bind", "binds": "bind", "binding": "bind",
    "mediate": "mediate", "mediated": "mediate", "mediates": "mediate",
    "target": "target", "targeted": "target", "targets": "target",
}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def source_obj(line: int, quote: str) -> dict:
    return {"line": line, "quote": quote, "source_hash": sha256_text(quote)}


def split_sentences(line: str):
    parts = re.split(r"(?<=[。；;！？!?])", line)
    return [p.strip() for p in parts if p.strip()]


def split_clauses(sentence: str):
    parts = re.split(r"[，,]", sentence)
    return [p.strip() for p in parts if p.strip()]


def strip_label(sentence: str):
    m = re.match(
        r"^\s*(研究问题|方法路线|核心结果|结论|问题|方法|结果|意义|"
        r"problem|question|objective|approach|methods?|results?|findings?|conclusions?|implications?)"
        r"\s*[:：]\s*", sentence, re.I)
    if not m:
        return None, sentence.strip()
    return LABEL_TO_ROLE.get(m.group(1).lower(), LABEL_TO_ROLE.get(m.group(1))), sentence[m.end():].strip()


def pick_role(sentence: str, explicit: str | None = None):
    if explicit:
        return explicit
    low = sentence.lower()
    scores = {}
    for r in ROLE_ORDER:
        n = 0
        for w in ROLE_WORDS[r]:
            if w.isascii():
                n += 1 if re.search(r"(?<![a-z])" + re.escape(w.lower()) + r"(?![a-z])", low) else 0
            else:
                n += 1 if w in sentence else 0
        scores[r] = n
    best = max(ROLE_ORDER, key=lambda r: (scores[r], -ROLE_ORDER.index(r)))
    return best if scores[best] > 0 else None


def clean_cn(s: str) -> str:
    s = s.strip("，,。；;：: ")
    changed = True
    while changed and s:
        changed = False
        for w in _CN_STOP_PHRASES:
            if s.startswith(w):
                s = s[len(w):].strip("，,。；;：: ")
                changed = True
                break
        s = s.strip(_CN_FUNC_CHARS).strip("，,。；;：: ")
    return s.strip("，,。；;：: ")


def _split_protected(text: str):
    """按通用功能词/动词切中文片段；动词作为名词构词成分时保护。"""
    out, start, pos = [], 0, 0
    for m in _CN_STOP_RE.finditer(text):
        w = m.group(0)
        protected = (w in {"抑制", "递送", "激活", "结合", "限制", "促进", "介导", "靶向",
                           "提高", "降低", "升高", "下降", "增加", "减少", "增强", "达到"}
                     and text[m.end():m.end() + 1] in _PROTECT_AFTER_VERB)
        if protected:
            continue
        if m.start() > 0:
            out.append(text[start:m.start()])
        start = m.end()
    if start < len(text):
        out.append(text[start:])
    return out


def _clean_chunks(chunks):
    out = []
    for c in chunks:
        c = clean_cn(c)
        if 2 <= len(c) <= 18 and not re.fullmatch(r"[\d.\s]+", c):
            out.append(c)
    return out


def _english_candidates(sentence: str):
    """英文短语候选：连续实词组成的最大短语（1-4 词），过滤功能词/通用动词。"""
    toks = [t for t in EN_WORD_RE.findall(sentence)]
    if not toks:
        return []
    content = []
    for t in toks:
        low = t.lower()
        if (low in _EN_STOP or low in {"fig", "figure", "table", "graphical", "abstract"}
                or re.fullmatch(r"\d+(?:\.\d+)?", t)
                or re.fullmatch(r"(?:[a-zμµ]+)/(?:[a-z0-9]+)", low)):
            content.append(None)
        else:
            content.append(t)
    found, cur = [], []
    for t in content + [None]:
        if t is not None:
            cur.append(t)
        else:
            if cur:
                phrase = " ".join(cur).strip()
                if 2 <= len(phrase) <= 80:
                    found.append(phrase)
                # 超长实词串按 windows 保留，不把所有 n-gram 都当实体。
                if len(cur) > 4:
                    for k in range(0, len(cur), 4):
                        sub = " ".join(cur[k:k + 4]).strip()
                        if 2 <= len(sub) <= 80:
                            found.append(sub)
                cur = []
    return found


def _broad_entity_candidates(sentence: str):
    """宽候选账本：不做最终长度/过滤收窄，用来暴露 parse 的漏抽。"""
    found = []
    if _CN_RUN_RE.search(sentence):
        for m in LATIN_RE.finditer(sentence):
            tok = m.group(0).strip("-/")
            low = tok.lower()
            if (len(tok) >= 2 and low not in _EN_STOP
                    and "/" not in tok and not re.fullmatch(r"[A-Za-zμµ]+", tok)
                    or low in {"ph"}):
                found.append(tok)
        for run in _CN_RUN_RE.findall(sentence):
            for raw in _split_protected(run):
                c = clean_cn(raw)
                if 2 <= len(c) <= 32 and not re.fullmatch(r"[\d.\s]+", c):
                    found.append(c)
    else:
        found.extend(_english_candidates(sentence))
    uniq = []
    for x in found:
        if x not in uniq:
            uniq.append(x)
    return uniq


def extract_entities(sentence: str):
    found = []
    has_cn = bool(_CN_RUN_RE.search(sentence))
    if has_cn:
        for m in LATIN_RE.finditer(sentence):
            tok = m.group(0).strip("-/")
            low = tok.lower()
            # 排除单位/化学浓度形态（如 mol/L、μmol/L）与英文功能词。
            if (len(tok) < 2 or low in _EN_STOP or low in {"mol", "l", "ml", "kg", "mg", "min", "h", "d"}
                    or ("/" in tok and not tok.lower().startswith("ph"))
                    or (re.fullmatch(r"[A-Za-zμµ]+(?:/[A-Za-z]+)?", tok)
                        and low in {"mol/l", "μmol/l", "mmol/l", "nmol/l"})):
                continue
            found.append(tok)
    for run in _CN_RUN_RE.findall(sentence):
        for c in _clean_chunks(_split_protected(run)):
            found.append(c)
    if not has_cn:
        for phrase in _english_candidates(sentence):
            found.append(phrase)
    uniq = []
    for x in found:
        if x not in uniq:
            uniq.append(x)
    uniq.sort(key=lambda x: (sentence.find(x) if sentence.find(x) >= 0 else 10 ** 6, x))
    return uniq


def extract_values(sentence: str, role: str = "finding"):
    """结果数值（finding）才编码；方法参数（approach）只随文字进面板。"""
    found, spans = [], []
    for m in UNIT_RE.finditer(sentence):
        spans.append((m.start(), m.end()))
        found.append((m.start(), {"raw": m.group(0), "value": float(m.group(1)),
                                  "unit": m.group(2),
                                  "status": "ok" if role == "finding" else "text_only",
                                  "reason": "" if role == "finding" else "方法参数，仅文字不编码"}))
    for m in BARE_RE.finditer(sentence):
        if any(a <= m.start() < b for a, b in spans):
            continue
        found.append((m.start(), {"raw": m.group(0), "value": float(m.group(0)),
                                  "unit": None,
                                  "status": "undetermined" if role == "finding" else "text_only",
                                  "reason": "材料未给单位，不猜" if role == "finding" else "方法参数，仅文字不编码"}))
    found.sort(key=lambda x: x[0])
    return [v for _, v in found]


def _value_at(values, raw: str):
    for v in values:
        if v["raw"] == raw:
            return v
    for v in values:
        if v["raw"].strip() == raw.strip():
            return v
    return None


def extract_relations(sentence: str, values: list[dict], entity_labels: list[str],
                      line: int, quote: str):
    """显式关系：中文/英文结果效应与通用传递/调控动词。"""
    out, used_spans = [], []
    for m in _EFFECT_CN_RE.finditer(sentence):
        left = clean_cn(m.group(1))
        verb, raw = m.group(2), m.group(3).strip()
        if len(left) < 2:
            continue
        val = _value_at(values, raw)
        if not val:
            continue
        used_spans.append((m.start(), m.end()))
        out.append({"type": VERB_TYPE.get(verb, verb), "verb": verb,
                    "from_label": left, "to_label": raw,
                    "from_id": None, "to_id": val.get("id"), "to_kind": "value",
                    "render": val.get("status") == "ok",
                    "label": f"{left}{verb}{raw}", "source": source_obj(line, quote)})
    for m in _GENERAL_CN_RE.finditer(sentence):
        if any(a <= m.start() < b or a <= m.end() <= b for a, b in used_spans):
            continue
        left, verb, right = clean_cn(m.group(1)), m.group(2), clean_cn(m.group(3))
        if len(left) < 2 or len(right) < 2:
            continue
        if left in ("材料", "方法", "结果", "采用", "通过") or right in ("材料", "方法", "结果"):
            continue
        out.append({"type": VERB_TYPE.get(verb, verb), "verb": verb,
                    "from_label": left, "to_label": right,
                    "from_id": None, "to_id": None, "to_kind": "entity",
                    "render": True, "label": f"{left}{verb}{right}",
                    "source": source_obj(line, quote)})
    # 英文关系（仅在没有中文关系时补充，避免中英混排重复）。
    if not _CN_RUN_RE.search(sentence):
        for m in _EFFECT_EN_RE.finditer(sentence):
            left = re.sub(r"^(?:and|but|while|whereas|that|which)\s+", "",
                          re.sub(r"\s+", " ", m.group(1)).strip(), flags=re.I)
            verb, raw = m.group(2).lower(), m.group(3).strip()
            val = _value_at(values, raw)
            if len(left) < 2 or not val:
                continue
            out.append({"type": VERB_TYPE.get(verb, verb), "verb": verb,
                        "from_label": left, "to_label": raw,
                        "from_id": None, "to_id": val.get("id"), "to_kind": "value",
                        "render": val.get("status") == "ok",
                        "label": f"{left} {verb} {raw}", "source": source_obj(line, quote)})
        for m in _GENERAL_EN_RE.finditer(sentence):
            left = re.sub(r"^(?:and|but|while|whereas|that|which)\s+", "",
                          re.sub(r"\s+", " ", m.group(1)).strip(), flags=re.I)
            verb, right = m.group(2).lower(), re.sub(r"\s+", " ", m.group(3)).strip()
            if len(left) < 2 or len(right) < 2 or left.lower() in _EN_STOP or right.lower() in _EN_STOP:
                continue
            out.append({"type": VERB_TYPE.get(verb, verb), "verb": verb,
                        "from_label": left, "to_label": right,
                        "from_id": None, "to_id": None, "to_kind": "entity",
                        "render": True, "label": f"{left} {verb} {right}",
                        "source": source_obj(line, quote)})
    seen, uniq = set(), []
    for r in out:
        key = (r["type"], r["from_label"], r["to_label"])
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    return uniq


def _relation_candidates(sentence: str):
    """独立于抽取结果的宽候选账本：记录 from/verb/to 供漏抽比对。"""
    out = []

    def make(m, verb_idx, from_idx, to_idx):
        cue = m.group(0).strip()
        left = clean_cn(m.group(from_idx))
        right = clean_cn(m.group(to_idx))
        if not _CN_RUN_RE.search(left):
            left = re.sub(r"^(?:and|but|while|whereas|that|which)\s+", "", left, flags=re.I).strip()
        if not _CN_RUN_RE.search(right):
            right = re.sub(r"^(?:and|but|while|whereas|that|which)\s+", "", right, flags=re.I).strip()
        return {"kind": "relation", "cue": cue,
                "from": left, "verb": m.group(verb_idx), "to": right,
                "span": [m.start(), m.end()]}

    def valid(item):
        return (len(item["from"]) >= 2 and len(item["to"]) >= 2
                and item["from"].lower() not in _EN_STOP
                and item["to"].lower() not in _EN_STOP
                and item["from"] not in ("材料", "方法", "结果", "采用", "通过")
                and item["to"] not in ("材料", "方法", "结果")
                and not any(w in item["from"] or w in item["to"] for w in
                            ("提高", "降低", "升高", "下降", "增加", "减少", "增强", "达到",
                             "递送", "限制", "激活", "结合", "促进", "介导", "靶向")))

    effect_spans = []
    for m in _EFFECT_CN_RE.finditer(sentence):
        item = make(m, 2, 1, 3)
        effect_spans.append((m.start(), m.end()))
        if valid(item):
            out.append(item)
    for m in _GENERAL_CN_RE.finditer(sentence):
        if any(a <= m.start() < b or a <= m.end() <= b for a, b in effect_spans):
            continue
        item = make(m, 2, 1, 3)
        if valid(item):
            out.append(item)
    if not _CN_RUN_RE.search(sentence):
        e_spans = []
        for m in _EFFECT_EN_RE.finditer(sentence):
            item = make(m, 2, 1, 3)
            e_spans.append((m.start(), m.end()))
            if valid(item):
                out.append(item)
        for m in _GENERAL_EN_RE.finditer(sentence):
            if any(a <= m.start() < b or a <= m.end() <= b for a, b in e_spans):
                continue
            item = make(m, 2, 1, 3)
            if valid(item):
                out.append(item)
    return out


def _candidate_ledger(records, entities, relations, values):
    """候选账本：candidate 出现但未绑定到 spec 对象时记录 unbound。"""
    ent_labels = {e["label"] for e in entities}
    rel_keys = {(r["from_label"], r["to_label"], r["source"]["quote"]) for r in relations}
    val_raws = {v["raw"] for v in values}
    cand = {"entities": [], "relations": [], "values": [], "unbound": []}
    for rec in records:
        for label in rec.get("entity_candidates", []):
            bound = label in ent_labels
            item = {"label": label, "line": rec["line"], "quote": rec["quote"], "bound": bound}
            cand["entities"].append(item)
            if not bound:
                cand["unbound"].append({"kind": "entity", "value": label,
                                        "line": rec["line"], "quote": rec["quote"]})
        for c in rec.get("relation_candidates", []):
            cue = c["cue"]
            c_from = re.sub(r"\s+", "", c.get("from", ""))
            c_to = re.sub(r"\s+", "", c.get("to", ""))
            c_verb = c.get("verb", "")
            bound = any(
                re.sub(r"\s+", "", str(r.get("from_label", ""))) == c_from
                and re.sub(r"\s+", "", str(r.get("to_label", ""))) == c_to
                and (r.get("verb") == c_verb or c_verb in str(r.get("label", "")))
                for r in relations
            )
            item = {"cue": cue, "from": c.get("from", ""), "verb": c.get("verb", ""),
                    "to": c.get("to", ""), "line": rec["line"], "quote": rec["quote"],
                    "bound": bound}
            cand["relations"].append(item)
            if not bound:
                cand["unbound"].append({"kind": "relation", "value": cue,
                                        "line": rec["line"], "quote": rec["quote"]})
        for n in rec.get("number_candidates", []):
            bound = any(n in raw for raw in val_raws)
            item = {"value": n, "line": rec["line"], "quote": rec["quote"], "bound": bound}
            cand["values"].append(item)
            if not bound:
                cand["unbound"].append({"kind": "value", "value": n,
                                        "line": rec["line"], "quote": rec["quote"]})
    return cand


def parse(text: str, case_id: str = "case") -> dict:
    lines = text.splitlines()
    records = []
    for i, raw in enumerate(lines, 1):
        if re.match(r"^\s*(图|表|Figure|Fig\.?)\s*\d", raw, re.I):
            continue
        for sent in split_sentences(raw):
            explicit, clean = strip_label(sent)
            for cl in split_clauses(clean):
                role = pick_role(cl, explicit)
                if not role:
                    continue
                vals = extract_values(cl, role)
                ents = extract_entities(cl)
                records.append({"role": role, "sentence": clean or sent, "clause": cl,
                                "line": i, "quote": cl, "values": vals,
                                "entities": ents, "entity_candidates": _broad_entity_candidates(cl),
                                "relation_candidates": _relation_candidates(cl),
                                "number_candidates": sorted(set(NUM_CAND_RE.findall(cl))),
                                "relations": []})

    by_role = {r: [x for x in records if x["role"] == r] for r in ROLE_ORDER}
    entities, ent_by_label = [], {}
    panel_of_role = {r: f"P{i+1}" for i, r in enumerate(ROLE_ORDER)}
    for rec in records:
        for label in rec["entities"]:
            if label in ent_by_label:
                continue
            eid = f"entity-{len(entities) + 1}"
            e = {"id": eid, "label": label, "panel": panel_of_role[rec["role"]],
                 "role": rec["role"], "source": source_obj(rec["line"], rec["quote"])}
            entities.append(e)
            ent_by_label[label] = e

    values = []
    for rec in records:
        for v in rec["values"]:
            vid = f"value-{len(values) + 1}"
            v2 = dict(v)
            v2["id"] = vid
            v2["panel"] = panel_of_role[rec["role"]]
            v2["role"] = rec["role"]
            v2["source"] = source_obj(rec["line"], rec["quote"])
            values.append(v2)
            v["id"] = vid
            v["panel"] = panel_of_role[rec["role"]]
            v["role"] = rec["role"]
            v["source"] = source_obj(rec["line"], rec["quote"])

    relations = []
    for rec in records:
        rels = extract_relations(rec["clause"], rec["values"], rec["entities"],
                                 rec["line"], rec["quote"])
        for rel in rels:
            rel["id"] = f"relation-{len(relations) + 1}"
            rel["panel"] = panel_of_role[rec["role"]]
            rel["role"] = rec["role"]
            rel["from_id"] = ent_by_label.get(rel["from_label"], {}).get("id")
            if rel.get("to_kind") == "entity":
                rel["to_id"] = ent_by_label.get(rel["to_label"], {}).get("id")
            relations.append(rel)
            rec["relations"].append(rel)

    cand = _candidate_ledger(records, entities, relations, values)
    missing = []
    for item in cand["unbound"]:
        missing.append({"field": f"candidate:{item['kind']}:{item['value']}",
                        "kind": item["kind"], "line": item["line"], "quote": item["quote"],
                        "reason": "候选出现但未被解析绑定"})
    panels, elements = [], []
    for idx, role in enumerate(ROLE_ORDER, 1):
        pid = f"P{idx}"
        recs = by_role[role]
        if not recs:
            missing.append({"field": f"element:{role}", "role": role,
                            "reason": "材料未写该要素，不编造"})
            panels.append({"id": pid, "role": role, "role_cn": ROLE_CN[role],
                           "missing": True, "point": None, "entities": [], "entity_ids": [],
                           "values": [], "relations": [], "evidence": None, "clauses": []})
            continue
        first_sentence = recs[0]["sentence"]
        ents, eids = [], []
        for rec in recs:
            for lab in rec["entities"]:
                if lab not in ents:
                    ents.append(lab)
                    if lab in ent_by_label:
                        eids.append(ent_by_label[lab]["id"])
        vals = []
        for rec in recs:
            vals.extend(rec["values"])
        rels = []
        for rec in recs:
            rels.extend(rec["relations"])
        panels.append({"id": pid, "role": role, "role_cn": ROLE_CN[role],
                       "missing": False, "point": first_sentence, "entities": ents,
                       "entity_ids": eids, "values": vals, "relations": rels,
                       "evidence": source_obj(recs[0]["line"], first_sentence),
                       "clauses": [{"text": r["clause"], "line": r["line"], "quote": r["quote"]}
                                   for r in recs]})
        elements.append({"role": role, "role_cn": ROLE_CN[role],
                         "sentence": first_sentence,
                         "evidence": source_obj(recs[0]["line"], first_sentence),
                         "values": vals, "entities": ents, "relations": rels})

    spec = {"case_id": case_id, "elements": elements, "panels": panels,
            "reading_order": [p["id"] for p in panels], "missing": missing,
            "entities": entities, "relations": relations, "values": values,
            "candidates": cand,
            "source_hash_algo": "sha256(quote)",
            "title": next((ln.strip() for ln in lines if ln.strip()), "图形摘要")}
    return spec


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("material")
    ap.add_argument("--out", default="panel_map.json")
    ap.add_argument("--case-id", default="case")
    a = ap.parse_args()
    spec = parse(open(a.material, encoding="utf-8").read(), a.case_id)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps({"elements": len(spec["elements"]), "panels": len(spec["panels"]),
                      "entities": len(spec["entities"]), "relations": len(spec["relations"]),
                      "values": len(spec["values"]),
                      "unbound": len(spec["candidates"]["unbound"]),
                      "missing": [m["field"] for m in spec["missing"]]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
