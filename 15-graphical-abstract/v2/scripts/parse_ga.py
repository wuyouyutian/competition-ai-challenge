#!/usr/bin/env python3
"""图形摘要材料 → 四要素 + 实体/关系/数值/panel_map（逐项行号与 quote）。

v2 保留 v1 的固定 P1-P4 阅读顺序，但补：
- 逐实体、逐关系、逐数值的 source{line, quote}；
- 中文实体与显式标签/多分句归属；
- 无单位数值 undetermined、方法参数 text_only 的诚实状态。
"""
from __future__ import annotations

import json
import re
import sys

ROLE_ORDER = ["problem", "approach", "finding", "implication"]
ROLE_CN = {"problem": "研究问题", "approach": "方法路线",
           "finding": "核心结果", "implication": "结论"}
ROLE_WORDS = {
    "problem": ("研究问题", "问题", "旨在", "目的", "探究", "提出", "假设", "如何", "哪种"),
    "approach": ("方法路线", "方法", "采用", "通过", "构建", "建立", "设计", "策略", "实验"),
    "finding": ("核心结果", "结果", "发现", "表明", "显示", "提高", "降低", "增加", "抑制", "增强", "升高", "达到"),
    "implication": ("结论", "意义", "提示", "有望", "因此", "综上", "说明", "推广", "值得", "进一步", "优化"),
}
LABEL_TO_ROLE = {
    "研究问题": "problem", "问题": "problem",
    "方法路线": "approach", "方法": "approach",
    "核心结果": "finding", "结果": "finding",
    "结论": "implication", "意义": "implication",
}
UNIT_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(%|％|μmol/L|mmol/L|nmol/L|mg/kg|mg/L|μg/mL|倍|小时|h|天|min|℃)")
BARE_RE = re.compile(r"(?<![A-Za-z\d.])(\d+(?:\.\d+)?)(?![\d.])")
LATIN_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-+/]{1,}")
# 常见中文名词短语后缀；只取这些名词片段，不把整句当实体。
CN_SUFFIXES = (
    "肿瘤微环境", "微环境", "纳米载体", "载体", "阿霉素", "药物渗透", "药物", "肿瘤抑制率",
    "抑制率", "肿瘤温度", "温度", "抑瘤率", "脱靶率", "激酶活性", "激酶", "先导化合物",
    "化合物库", "化合物", "小分子", "光热剂", "近红外二区", "实体瘤", "渗透", "效率",
    "穿透", "活性", "治疗", "细胞", "蛋白", "基因", "受体", "抑制剂",
)
CN_ENTITY_RE = re.compile(
    r"(?:" + "|".join(sorted(CN_SUFFIXES, key=len, reverse=True)) + r")")
VERB_RE = r"提高|降低|升高|下降|增加|减少|抑制|增强|达到|降至|升至|提升"
EFFECT_RE = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9\-/]{2,18}?)\s*(" + VERB_RE + r")\s*(?:至|到)?\s*"
    r"(\d+(?:\.\d+)?\s*(?:%|％|μmol/L|mmol/L|nmol/L|mg/kg|mg/L|μg/mL|倍|小时|h|天|min|℃)?)")
GENERAL_RE = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9\-/]{2,14}?)\s*(递送|限制|抑制|激活|结合|促进|介导|靶向)\s*"
    r"([\u4e00-\u9fffA-Za-z0-9\-/]{2,14})")
VERB_TYPE = {
    "提高": "increase", "增加": "increase", "升高": "increase", "提升": "increase",
    "降低": "decrease", "减少": "decrease", "下降": "decrease", "降至": "decrease",
    "达到": "reach", "升至": "reach", "抑制": "inhibit", "增强": "enhance",
    "递送": "deliver", "限制": "limit", "激活": "activate", "结合": "bind",
    "促进": "promote", "介导": "mediate", "靶向": "target",
}
STOP_PREFIX = re.compile(
    r"^(?:该|的|在|通过|采用|构建|提高|降低|升高|下降|增加|减少|抑制|增强|限制|递送|"
    r"达到|至|用于|有望|如何|哪种|值得|进一步|优化|对|为|是|有|了|和|与|及|个|种|并|"
    r"结果显示|结果表明|结果发现|结果显示为|显示|表明|发现|结果)+")
STOP_SUFFIX = re.compile(r"(?:能|可|会|的|在|中|了)+$")
UNIT_TOKENS = {"mol/L", "mmol/L", "μmol/L", "mg/kg", "mg/L", "mL", "min", "kg", "h"}


def split_sentences(line: str):
    parts = re.split(r"(?<=[。；;])", line)
    return [p.strip() for p in parts if p.strip()]


def split_clauses(sentence: str):
    parts = re.split(r"[，,]", sentence)
    return [p.strip() for p in parts if p.strip()]


def strip_label(sentence: str):
    m = re.match(r"^\s*(研究问题|方法路线|核心结果|结论|问题|方法|结果|意义)\s*[:：]\s*", sentence)
    if not m:
        return None, sentence.strip()
    return LABEL_TO_ROLE.get(m.group(1)), sentence[m.end():].strip()


def pick_role(sentence: str, explicit: str | None = None):
    if explicit:
        return explicit
    scores = {r: sum(1 for w in ROLE_WORDS[r] if w in sentence) for r in ROLE_ORDER}
    best = max(ROLE_ORDER, key=lambda r: (scores[r], -ROLE_ORDER.index(r)))
    return best if scores[best] > 0 else None


def clean_cn(s: str) -> str:
    s = STOP_PREFIX.sub("", s.strip())
    s = STOP_SUFFIX.sub("", s)
    return s.strip("，,。；;：: ")


def extract_entities(sentence: str):
    found = []
    for m in LATIN_RE.finditer(sentence):
        tok = m.group(0)
        if tok not in UNIT_TOKENS and not tok.lower().endswith("/l"):
            found.append(tok)
    for m in CN_ENTITY_RE.finditer(sentence):
        c = clean_cn(m.group(0))
        if 2 <= len(c) <= 12:
            found.append(c)
    # 显式关系的主语/宾语也作为候选实体（如“先导化合物活性提高 37”）。
    for m in EFFECT_RE.finditer(sentence):
        c = clean_cn(m.group(1))
        if 2 <= len(c) <= 12:
            found.append(c)
    # 通用关系的主语/宾语只在它们本身不是动词片段时加入。
    for m in GENERAL_RE.finditer(sentence):
        for raw in (m.group(1), m.group(3)):
            c = clean_cn(raw)
            if (2 <= len(c) <= 12 and not re.search(VERB_RE, c)
                    and not any(w in c for w in ("递送", "限制", "激活", "结合", "促进", "介导", "靶向"))):
                found.append(c)
    uniq = []
    for x in found:
        if x not in uniq:
            uniq.append(x)
    uniq.sort(key=lambda x: (sentence.find(x), x))
    return uniq


def extract_values(sentence: str, role: str = "finding"):
    """结果数值（finding）才编码；方法参数（approach）只随文字进面板。"""
    found = []
    spans = []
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
    # 允许 raw 去掉首尾空白后匹配
    for v in values:
        if v["raw"].strip() == raw.strip():
            return v
    return None


def extract_relations(sentence: str, values: list[dict], entity_labels: list[str],
                      line: int, quote: str):
    """显式关系：结果效应（主语+动词+数值）和常见传递/调控动词。"""
    out = []
    used_spans = []
    for m in EFFECT_RE.finditer(sentence):
        left = clean_cn(m.group(1))
        verb, raw = m.group(2), m.group(3).strip()
        if len(left) < 2:
            continue
        val = _value_at(values, raw)
        if not val:
            continue
        used_spans.append((m.start(), m.end()))
        render = val.get("status") == "ok"
        out.append({"type": VERB_TYPE.get(verb, verb), "verb": verb,
                    "from_label": left, "to_label": raw,
                    "from_id": None, "to_id": val.get("id"),
                    "to_kind": "value", "render": render,
                    "label": f"{left}{verb}{raw}", "source": {"line": line, "quote": quote}})
    for m in GENERAL_RE.finditer(sentence):
        if any(a <= m.start() < b or a <= m.end() <= b for a, b in used_spans):
            continue
        left, verb, right = clean_cn(m.group(1)), m.group(2), clean_cn(m.group(3))
        if len(left) < 2 or len(right) < 2:
            continue
        if left in ("材料", "方法", "结果", "采用", "通过") or right in ("材料", "方法", "结果"):
            continue
        out.append({"type": VERB_TYPE.get(verb, verb), "verb": verb,
                    "from_label": left, "to_label": right,
                    "from_id": None, "to_id": None,
                    "to_kind": "entity", "render": True,
                    "label": f"{left}{verb}{right}", "source": {"line": line, "quote": quote}})
    # 去重，保持首次出现顺序。
    seen, uniq = set(), []
    for r in out:
        key = (r["type"], r["from_label"], r["to_label"])
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    return uniq


def parse(text: str, case_id: str = "case") -> dict:
    lines = text.splitlines()
    records = []  # clause-level records with role, clean sentence, clause, line, values
    for i, raw in enumerate(lines, 1):
        if re.match(r"^\s*(图|表|Figure|Fig\.?)\s*\d", raw):
            continue
        for sent in split_sentences(raw):
            explicit, clean = strip_label(sent)
            for cl in split_clauses(clean):
                role = pick_role(cl, explicit)
                if not role:
                    continue
                vals = extract_values(cl, role)
                ent = extract_entities(cl)
                records.append({"role": role, "sentence": clean or sent, "clause": cl,
                                "line": i, "quote": cl, "values": vals,
                                "entities": ent, "relations": []})

    # 1) 按角色汇总；每个角色可有多个分句（不丢第二句）。
    by_role = {r: [x for x in records if x["role"] == r] for r in ROLE_ORDER}
    # 2) 全局实体记录（首次出现位置优先）。
    entities = []
    ent_by_label = {}
    panel_of_role = {r: f"P{i+1}" for i, r in enumerate(ROLE_ORDER)}
    for rec in records:
        for label in rec["entities"]:
            if label in ent_by_label:
                continue
            eid = f"entity-{len(entities) + 1}"
            e = {"id": eid, "label": label, "panel": panel_of_role[rec["role"]],
                 "role": rec["role"], "source": {"line": rec["line"], "quote": rec["quote"]}}
            entities.append(e)
            ent_by_label[label] = e
    # 3) 全局数值记录。
    values = []
    for rec in records:
        for v in rec["values"]:
            vid = f"value-{len(values) + 1}"
            v2 = dict(v)
            v2["id"] = vid
            v2["panel"] = panel_of_role[rec["role"]]
            v2["role"] = rec["role"]
            v2["source"] = {"line": rec["line"], "quote": rec["quote"]}
            values.append(v2)
            # 写回 clause 记录中的同对象（按位置顺序更稳妥）
            v["id"] = vid
            v["panel"] = panel_of_role[rec["role"]]
            v["role"] = rec["role"]
            v["source"] = {"line": rec["line"], "quote": rec["quote"]}
    # 4) 关系记录（需要 value id 和 entity id）。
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

    panels, elements, missing = [], [], []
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
        # 面板 point 取该角色首个完整句（逐字子串），clauses 保留全部归属分句。
        first_sentence = recs[0]["sentence"]
        recs_sorted = recs
        ents, eids = [], []
        for rec in recs_sorted:
            for lab in rec["entities"]:
                if lab not in ents:
                    ents.append(lab)
                    if lab in ent_by_label:
                        eids.append(ent_by_label[lab]["id"])
        vals = []
        for rec in recs_sorted:
            vals.extend(rec["values"])
        rels = []
        for rec in recs_sorted:
            rels.extend(rec["relations"])
        panels.append({"id": pid, "role": role, "role_cn": ROLE_CN[role],
                       "missing": False, "point": first_sentence, "entities": ents,
                       "entity_ids": eids, "values": vals, "relations": rels,
                       "evidence": {"line": recs[0]["line"], "quote": first_sentence},
                       "clauses": [{"text": r["clause"], "line": r["line"], "quote": r["quote"]}
                                   for r in recs_sorted]})
        elements.append({"role": role, "role_cn": ROLE_CN[role],
                         "sentence": first_sentence,
                         "evidence": {"line": recs[0]["line"], "quote": first_sentence},
                         "values": vals, "entities": ents, "relations": rels})

    spec = {"case_id": case_id, "elements": elements, "panels": panels,
            "reading_order": [p["id"] for p in panels], "missing": missing,
            "entities": entities, "relations": relations, "values": values,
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
    print(json.dumps({"elements": len(spec["elements"]),
                      "panels": len(spec["panels"]),
                      "entities": len(spec["entities"]),
                      "relations": len(spec["relations"]),
                      "values": len(spec["values"]),
                      "missing": [m["field"] for m in spec["missing"]]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
