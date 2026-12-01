#!/usr/bin/env python3
"""Turn candidate triples into a `graph_input.json` the graph builder accepts.

Usage:
    python auto_graph.py candidates.json -o work/graph_input.json [--chunks work/chunks.json]

What this does — and deliberately does not do:

  脚本能做的是「机械可判定的部分」：把候选谓词归到 schema 的 14 种关系类型、
  把主语/宾语上的语法噪声剥掉、按形态给实体归类型、跨篇同名术语**不合并**。
  语义判断（这句话到底是不是因果）仍然要模型或人来定，所以每条边都带
  `extraction: "pattern"` 与原文短引，方便逐条回原文核对。

  抽不准的宁可丢弃也不补造：谓词不在映射表里就不产边，
  宾语残缺（只剩 the / it 之类）就跳过，并把这些记进 dropped 供人工复核。
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

# ---- 谓词 -> schema 关系类型 -------------------------------------------------
# 键是正则（小写匹配），值是 schema.md 第二节定义的关系类型。
PREDICATE_TYPES = [
    (r"fabricated via|produced via|prepared (?:by|via|using)|deposited via", "使用"),
    (r"performed using|characteri[sz]ed (?:by|using)|measured (?:by|using)|"
     r"evaluated by|analysed (?:by|using)|analyzed (?:by|using)", "表征"),
    (r"attributed to|induced by|caused by|led to|leads to|resulted in|"
     r"responsible for|generated during|contributed to|driven by", "导致"),
    (r"promoted|enhanced|improved|increased|boosted|refined", "提升"),
    (r"suppressed|reduced|decreased|inhibited|lowered|deteriorated", "降低"),
    (r"outperformed|superior to|better than", "优于"),
    (r"confirmed|demonstrated|revealed|suggested|indicated|supports?|showed", "支持"),
    (r"contradict|conflicts? with|inconsistent with", "矛盾"),
    (r"consists? of|composed of|comprising", "组成"),
    (r"applied to|used for|suitable for", "适用于"),
    (r"compared (?:with|to)", "比较"),
    (r"associated with|correlated with|related to|exhibited|possessed", "关联"),
    (r"proposed|developed|introduced", "提出"),
]
PRED_RE = [(re.compile(p, re.I), t) for p, t in PREDICATE_TYPES]

# ------- 实体形态 -> schema 节点类型 ------------------------------------------
METHOD_WORDS = re.compile(
    r"\b(LDED|SLM|SPS|EBSD|XPS|XRD|SEM|TEM|EDS|EIS|ICP|DSC|TGA|annealing|"
    r"deposition|sintering|casting|printing|simulation|modelling|modeling)\b", re.I)
INDICATOR_WORDS = re.compile(
    r"(density|stress|hardness|strength|potential|current|fraction|rate|"
    r"温度|应力|密度|强度|硬度|电位|电流|分数|速率|含量)", re.I)
PERFORMANCE_WORDS = re.compile(
    r"(corrosion resistance|ductility|toughness|wear resistance|"
    r"耐蚀|耐腐蚀|塑性|韧性|耐磨)", re.I)
PHENOMENON_WORDS = re.compile(
    r"(pitting|segregation|refinement|corrosion|fracture|oxidation|precipitation|"
    r"点蚀|偏析|细化|腐蚀|断裂|氧化|析出)", re.I)
MATERIAL_WORDS = re.compile(r"(phase|alloy|steel|coating|powder|相|合金|钢|涂层|粉末)", re.I)
ELEMENT_SYM = re.compile(r"^(?:[A-Z][a-z]?\d*){2,}$")
# 判「化学式」必须每个符号都是真元素：VED 三个字母都是大写也像式子，但 E 不是元素
ELEMENTS = {"H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si",
            "P", "S", "Cl", "Ar", "K", "Ca", "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni",
            "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr", "Nb",
            "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn", "Sb", "Te", "I", "Xe",
            "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho",
            "Er", "Tm", "Yb", "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
            "Tl", "Pb", "Bi", "Th", "U"}


def is_formula(name: str) -> bool:
    """真化学式：整体符合元素+计量的写法，且每个符号都在元素表里。"""
    # 高熵合金常写成 AlCoCrFeNi2.1：把小数计量折成整数再判，否则会被当成非化学式
    compact = re.sub(r"(\d+)\.\d+", r"\1", name.replace(" ", ""))
    if not ELEMENT_SYM.match(compact):
        return False
    syms = re.findall(r"[A-Z][a-z]?", compact)
    return bool(syms) and all(s in ELEMENTS for s in syms)

# 主语/宾语清洗
TRAILING_AUX = re.compile(
    r"\s+(?:was|were|is|are|has been|have been|can be|may be|been|being)\s*$", re.I)
LEADING_ARTICLE = re.compile(r"^(?:the|a|an|this|these|those|其|该|这)\s+", re.I)
TAIL_MEASURE = re.compile(r"\s+by\s+[\d.]+\s*%?\s*$", re.I)
BAD_OBJECT = re.compile(r"^(?:it|them|this|that|these|those|以上|上述)$", re.I)
NOISE_HEAD = re.compile(
    r"^(?:however|moreover|furthermore|therefore|thus|in addition|overall|notably|"
    r"compared|based on|with|after|before|during|as a result)", re.I)


# 全称首字母常常是小写（"via laser directed energy deposition (LDED)"），
# 所以不卡大小写；匹配到之后再把前导介词剥掉。
ACRONYM_DEF = re.compile(r"((?:[A-Za-z][A-Za-z\-]+)(?:\s+[A-Za-z\-]+){0,6})\s*\(([A-Z]{2,10})\)")
LEAD_STOP = re.compile(r"^(?:via|by|using|with|and|of|in|at|the|a|an)\s+", re.I)
# 正则会把前面的谓语一起吃进来（"was fabricated via laser …"），
# 这些词开头的片段不是术语名，逐词剥掉
LEAD_JUNK = {"was", "were", "is", "are", "been", "being", "can", "could", "may", "might",
             "has", "have", "had", "fabricated", "produced", "prepared", "made", "deposited",
             "via", "by", "using", "with", "and", "of", "in", "at", "the", "a", "an",
             "through", "from", "process", "processes", "method", "methods"}


def alias_map(chunks: list[dict]) -> dict[str, list[str]]:
    """从原文抽「全称 (缩写)」配对，两个方向都建映射。

    没有别名时，查「LDED」永远命中不了名为「laser directed energy deposition」的节点，
    查询就变成了摆设。
    """
    out: dict[str, list[str]] = {}
    for c in chunks or []:
        for m in ACRONYM_DEF.finditer(c.get("text") or ""):
            full, abbr = clean_term(m.group(1)), m.group(2)
            words = full.split()
            while words and words[0].lower() in LEAD_JUNK:
                words.pop(0)
            full = " ".join(words)
            for _ in range(3):
                new = LEAD_STOP.sub("", full)
                if new == full:
                    break
                full = new
            if len(full) < 4 or len(abbr) < 2:
                continue
            out.setdefault(full.lower(), []).append(abbr)
            out.setdefault(abbr.lower(), []).append(full)
    return out


def clean_term(text: str, max_len: int = 60) -> str:
    """去掉主语/宾语上的语法噪声：尾部 be 动词、冠词、'by 53%' 这类量。"""
    s = re.sub(r"\s+", " ", (text or "").strip())
    s = s.strip(" ,.;:()[]")
    for _ in range(3):
        new = TRAILING_AUX.sub("", s)
        if new == s:
            break
        s = new
    s = LEADING_ARTICLE.sub("", s)
    s = TAIL_MEASURE.sub("", s).strip(" ,.;:")
    # 截断可能留下没配对的左括号：「laser directed energy deposition (LDED」
    if s.count("(") > s.count(")"):
        s = s[:s.rfind("(")].strip(" ,.;:")
    if len(s) > max_len:
        s = s[:max_len].rsplit(" ", 1)[0]
    return s.strip()


def entity_type(name: str) -> str:
    """按形态与词表给实体归类型；判不准就落到「概念」，不硬塞。"""
    if is_formula(name):
        return "材料"
    if re.search(r"\bphase\b|\bFCC\b|\bBCC\b|\bHCP\b", name):
        return "材料"
    if METHOD_WORDS.search(name):
        return "方法"
    if PERFORMANCE_WORDS.search(name):
        return "性能"
    if INDICATOR_WORDS.search(name):
        return "指标"
    if MATERIAL_WORDS.search(name):
        return "材料"
    if PHENOMENON_WORDS.search(name):
        return "现象"
    # 全大写缩写本身不说明类型（LDED 是方法，VED 是指标）：判不准就落「概念」，
    # 交给人工或模型在 schema 里改，不硬猜。
    return "概念"


def relation_type(predicate: str) -> str | None:
    for pat, typ in PRED_RE:
        if pat.search(predicate or ""):
            return typ
    return None


def build(candidates: dict, chunks: list[dict] | None = None) -> dict:
    """组装 entities / relations，并给出被丢弃的候选，便于人工复核。"""
    chunk_index = {}
    for c in chunks or []:
        chunk_index[c.get("id")] = c

    entities: dict[tuple, dict] = {}
    relations: list[dict] = []
    dropped: list[dict] = []
    aliases = alias_map(chunks)

    def ensure(name: str, chunk_id: str, section: str = ""):
        """同名实体在**同一篇论文内**视为同一节点；跨篇不合并（skill 的硬规矩）。"""
        chunk = chunk_index.get(chunk_id) or {}
        source_id = chunk.get("source_id") or chunk_id.split("_")[0]
        paragraph_id = chunk.get("paragraph_id") or chunk_id
        key = (source_id, name.lower())
        if key in entities:
            entities[key]["mentions"] += 1
            return entities[key]
        node = {"name": name, "type": entity_type(name),
                "aliases": sorted(set(aliases.get(name.lower(), [])))[:4],
                "source_id": source_id,
                "paragraph_id": paragraph_id, "section": section or chunk.get("section", ""),
                "quote": (chunk.get("text") or "")[:240], "mentions": 1,
                "extraction": "pattern"}
        entities[key] = node
        return node

    # 1) 实体候选：先占位，出现次数多的排前面
    for cand in sorted(candidates.get("entity_candidates") or [],
                       key=lambda x: -int(x.get("count") or 0)):
        name = clean_term(cand.get("name"))
        if not name or len(name) < 2 or NOISE_HEAD.match(name):
            continue
        ensure(name, cand.get("chunk_id") or "", cand.get("section") or "")

    # 2) 关系候选：谓词必须有映射才产边
    for rel in candidates.get("relation_candidates") or []:
        predicate = (rel.get("predicate") or "").strip()
        typ = relation_type(predicate)
        subj = clean_term(rel.get("subject"))
        obj = clean_term(rel.get("object"))
        if not typ:
            dropped.append({"reason": "谓词不在映射表", "predicate": predicate,
                            "subject": subj, "object": obj,
                            "chunk_id": rel.get("chunk_id")})
            continue
        # 主语是 it/them 这类代词时，三元组没有可指代的对象，直接丢弃
        if (not subj or not obj or len(subj) < 3 or len(obj) < 2
                or BAD_OBJECT.match(subj) or BAD_OBJECT.match(obj)
                or subj.lower() == obj.lower()):
            dropped.append({"reason": "主/宾残缺", "predicate": predicate,
                            "subject": subj, "object": obj,
                            "chunk_id": rel.get("chunk_id")})
            continue
        cid = rel.get("chunk_id") or ""
        s_node = ensure(subj, cid)
        t_node = ensure(obj, cid)
        if s_node["source_id"] != t_node["source_id"]:
            dropped.append({"reason": "跨篇关系未确认", "predicate": predicate,
                            "subject": subj, "object": obj, "chunk_id": cid})
            continue
        relations.append({
            "source": subj, "target": obj, "type": typ,
            "confidence": 0.7,
            "evidence": (rel.get("evidence") or "")[:240],
            "source_id": s_node["source_id"],
            "paragraph_id": s_node["paragraph_id"],
            "quote": (rel.get("evidence") or "")[:240],
            "extraction": "pattern",
            "predicate": predicate,
        })

    # 3) 去掉被更长实体包含的截断名：AlCoCrFeNi2 是 AlCoCrFeNi2.1 的截断，
    #    保留短的会让同一物质在图里出现两次。
    names = [e["name"] for e in entities.values()]
    for key in list(entities):
        name = entities[key]["name"]
        longer = [n for n in names
                  if n != name and len(n) > len(name) and n.lower().startswith(name.lower())]
        if longer:
            entities.pop(key, None)

    # 4) 去重：同一对 (source,target,type) 只留一条，mention 计数
    seen, uniq = set(), []
    for r in relations:
        key = (r["source"].lower(), r["target"].lower(), r["type"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(r)

    return {
        "title": candidates.get("title") or "文献知识图谱（模式驱动初稿）",
        "source": candidates.get("source") or "corpus",
        "entities": list(entities.values()),
        "relations": uniq,
        "build": {
            "mode": "pattern",
            "note": "实体类型按形态与词表归类，关系按谓词映射；每条都带 source_id/paragraph_id/quote，"
                    "可逐条回原文核对。语义判断仍需人工或模型确认。",
            "dropped": dropped[:50],
            "stats": {"entities": len(entities), "relations": len(uniq),
                      "dropped": len(dropped),
                      "types": dict(Counter(e["type"] for e in entities.values())),
                      "relation_types": dict(Counter(r["type"] for r in uniq))},
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("candidates", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--chunks", type=Path, help="chunks.json，用于补 source_id/paragraph_id 与原文")
    args = ap.parse_args()

    cand = json.loads(args.candidates.read_text(encoding="utf-8"))
    chunks = json.loads(args.chunks.read_text(encoding="utf-8")).get("chunks") if args.chunks else None
    graph_input = build(cand, chunks)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(graph_input, ensure_ascii=False, indent=2), encoding="utf-8")
    st = graph_input["build"]["stats"]
    print(f"OK: {args.output}  实体 {st['entities']} / 关系 {st['relations']} / 丢弃 {st['dropped']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
