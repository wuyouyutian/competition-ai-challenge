#!/usr/bin/env python3
"""Fill the L2 note fields with the paper's own sentences instead of leaving them blank.

Usage (as a library):
    from draft_fields import build
    filled = build(chunks)          # -> {"tldr":…, "structured":…, "provenance":…, "uncertainty":…}
    python draft_fields.py chunks.json -o draft_fields.json      # 单独查看抽取结果

Why extraction and not generation:
  结构化笔记里最容易出事的是「研究问题/方法/结论」这三格——留空则笔记没用，编一句则是假证据。
  这里的第三条路是**只选原文句子**：每个字段都是论文里真实存在的一句或几句，带页码与块号，
  标注 `extraction: "sentence-select"`。这样

    * 没有模型参与时，笔记也有内容（不是空壳）；
    * 每句话都能回到原文核对，不存在编造；
    * 模型后续可以改写这些句子，但改写必须保留 evidence。

  抽不到就是抽不到：字段留 null 并写进 uncertainty，不拿模板句凑数。
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

# ---- 章节识别 ---------------------------------------------------------------
# 论文的小节标题写法差异极大（"2.1 Materials and Methods"、"3) Results"、"实验方法"），
# 这里只做宽松匹配；匹配不到就退化为"全文找"，并在 provenance 里注明退化。
SECTION_PATTERNS = {
    "abstract": re.compile(r"abstract|摘\s*要|summary", re.I),
    "introduction": re.compile(r"introduction|引\s*言|前\s*言|background|绪\s*论", re.I),
    "method": re.compile(r"method|experimental|materials?\s+and\s+methods|procedure|"
                         r"materials|setup|protocol|方\s*法|实验|材料|制备|测试", re.I),
    "results": re.compile(r"result|findings|结\s*果|观察", re.I),
    "discussion": re.compile(r"discussion|讨\s*论", re.I),
    "conclusion": re.compile(r"conclusion|summary|结\s*论|总\s*结|展望", re.I),
}

# ---- 字段与选句规则 ---------------------------------------------------------
FIELDS = {
    "research_question": {
        "label": "研究问题",
        "sections": ("abstract", "introduction"),
        "keywords": (r"\baim\b|\bgoal\b|\bobjective\b|\bpurpose\b|here\s+we|we\s+report|"
                     r"we\s+investigate|we\s+study|this\s+(?:work|study|paper)\s+"
                     r"(?:reports?|investigates?|presents?|proposes?)|"
                     r"本研究|本文|我们|旨在|目的是|拟解决|考察"),
        "want_number": False,
        "n": 2,
    },
    "method": {
        "label": "方法",
        "sections": ("method",),
        "keywords": (r"we\s+(?:used|prepared|synthesi[sz]ed|fabricated|measured|performed|"
                     r"carried\s+out|characteri[sz]ed)|was\s+(?:prepared|measured|performed|"
                     r"carried\s+out)|samples?\s+were|采用|制备|合成|测试|表征|实验方法|"
                     r"使用|生长|退火|熔炼"),
        "want_number": False,
        "n": 3,
        "fallback_sections": ("abstract", "introduction"),
    },
    "findings": {
        "label": "关键发现",
        "sections": ("results", "discussion", "conclusion"),
        "keywords": (r"increase|decrease|reduc|improve|enhanc|higher|lower|greater|"
                     r"outperform|significant|correlat|indicat|suggest|"
                     r"提高|降低|增强|减少|显著|优于|表明|说明|相关"),
        "want_number": True,
        "n": 5,
    },
    "contributions": {
        "label": "贡献",
        "sections": ("abstract", "introduction", "conclusion"),
        "keywords": (r"contribut|novel|first\s+time|we\s+(?:propose|present|develop)|"
                     r"for\s+the\s+first\s+time|创新|首次|贡献|提出"),
        "want_number": False,
        "n": 3,
    },
    "limitations": {
        "label": "局限与未来工作",
        "sections": ("discussion", "conclusion"),
        "keywords": (r"limitation|future\s+work|further\s+(?:work|study|research)|"
                     r"remains?\s+(?:unclear|unknown|open)|not\s+yet|"
                     r"局限|不足|未来|进一步|尚需|有待"),
        "want_number": False,
        "n": 3,
    },
}

# 切句：英文句号后接空白与大写/括号；中文标点后直接切。
SENT_SPLIT = re.compile(r"(?<=[。！？；])|(?<=[.!?])(?=\s+[A-Z(\[])|(?<=[.!?])(?=\s*[\u4e00-\u9fff])")
NUMBER_RE = re.compile(r"\d")
UNIT_RE = re.compile(r"\d\s*(?:%|％|nm|μm|µm|mm|cm|m\b|MPa|GPa|kPa|K\b|°C|℃|"
                     r"h\b|min|s\b|wt\.?%|at\.?%|mV|V\b|mA|A\b|times|倍|秒|分钟|小时|天)")
# 明显不是正文句子的东西
NOISE = re.compile(r"^(?:fig(?:ure)?\.?\s*\d+|table\s*\d+|\[\d+\]|doi\b|https?://|"
                   r"received|accepted|published|copyright|©|keywords?\b)", re.I)
# 参考文献条目特征：一堆作者名 + 年份 + 期刊 —— 选进笔记会很难看
REF_LIKE = re.compile(r"(?:et\s+al\.|doi:|\bvol\.\s*\d|\bpp\.\s*\d|\b\d{4};\s*\d+)", re.I)


def sentences_of(text: str) -> list[str]:
    """切句并清洗：去引用标记、压缩空白；保留原始用词与数值。"""
    out = []
    for raw in SENT_SPLIT.split(text or ""):
        s = (raw or "").strip()
        s = re.sub(r"\s+", " ", s)
        s = re.sub(r"\[\s*\d+(?:\s*[,–-]\s*\d+)*\s*\]", "", s)   # [12] / [3-5] 引用标记
        s = re.sub(r"\s+([,.;:])", r"\1", s).strip()
        if len(s) < 25 or len(s) > 420:
            continue
        if NOISE.match(s) or REF_LIKE.search(s):
            continue
        if not re.search(r"[A-Za-z\u4e00-\u9fff]{3}", s):
            continue
        out.append(s)
    return out


def section_kind(name: str) -> str | None:
    for kind, pat in SECTION_PATTERNS.items():
        if pat.search(name or ""):
            return kind
    return None


def _score(sent: str, kw: re.Pattern, want_number: bool, rank: int) -> int:
    score = 0
    if kw.search(sent):
        score += 4
    if want_number:
        if UNIT_RE.search(sent):
            score += 4
        elif NUMBER_RE.search(sent):
            score += 1
    if 60 <= len(sent) <= 260:          # 太短没信息量，太长读不动
        score += 2
    if rank < 3:                        # 章节开头通常是主题句
        score += 1
    return score


def _candidates(chunks: list[dict], kinds: tuple[str, ...], fallback: tuple[str, ...] = ()):
    """按章节取候选句；章节一个都没命中时退化为全文，并记下退化原因。"""
    picked, degraded = [], False
    for c in chunks:
        kind = section_kind(c.get("section", ""))
        if kind in kinds:
            picked.append((c, kind))
    if not picked and fallback:
        for c in chunks:
            kind = section_kind(c.get("section", ""))
            if kind in fallback:
                picked.append((c, kind))
        degraded = True
    if not picked:
        picked = [(c, section_kind(c.get("section", "")) or "") for c in chunks]
        degraded = True
    return picked, degraded


def pick_field(chunks: list[dict], spec: dict, exclude: set | None = None) -> tuple[list[dict], bool]:
    """返回 [(句子, 块号, 页码, 章节)]，以及是否发生了章节退化。"""
    kw = re.compile(spec["keywords"], re.I)
    pool, degraded = _candidates(chunks, spec["sections"], spec.get("fallback_sections", ()))
    scored = []
    for chunk, kind in pool:
        for rank, sent in enumerate(sentences_of(chunk.get("text", ""))):
            s = _score(sent, kw, spec["want_number"], rank)
            if s <= 2:        # 关键词一个没中且过短：不要
                continue
            scored.append((s, sent, chunk, kind))
    scored.sort(key=lambda x: -x[0])
    out, seen = [], set(exclude or ())
    for s, sent, chunk, kind in scored:
        key = sent[:60].lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({"quote": sent, "chunk": chunk.get("id"),
                    "page": chunk.get("page"), "section": chunk.get("section") or kind})
        if len(out) >= spec["n"]:
            break
    return out, degraded


def _one_liner(chunks: list[dict]) -> dict | None:
    """一句话速览：优先摘要首句，其次引言首句。原文照录，超长才截断并注明。"""
    for kinds in (("abstract",), ("introduction",)):
        for c in chunks:
            if section_kind(c.get("section", "")) not in kinds:
                continue
            for sent in sentences_of(c.get("text", "")):
                if len(sent) < 40:
                    continue
                text = sent
                if len(text) > 140:
                    text = text[:140].rstrip() + "…（截断，原文见 p.%s）" % (c.get("page") or "?")
                return {"quote": text, "chunk": c.get("id"), "page": c.get("page")}
    return None


def build(chunks: list[dict]) -> dict:
    """把 chunks 变成可用的 L2 字段 + 证据来源。抽不到就是 None，不编。"""
    provenance: dict = {}
    structured: dict = {
        "research_question": None, "method": None, "findings": [],
        "metrics": [], "figures_tables": [], "contributions": [],
        "limitations": [], "open_questions": [],
    }
    uncertainty: list[dict] = []
    missing: list[str] = []

    # 顺序有讲究：先定"问题"，再定"贡献"，方法/局限尽量不复用同一句；
    # findings 允许与前面重叠——摘要里的结论本来就是发现。
    used: set = set()
    for name in ("research_question", "contributions", "method", "limitations", "findings"):
        spec = FIELDS[name]
        quotes, degraded = pick_field(chunks, spec,
                                      exclude=set() if name == "findings" else used)
        if not quotes:
            missing.append(spec["label"])
            uncertainty.append({"kind": "missing_field",
                                "detail": f"未抽到{spec['label']}：论文里没有匹配到候选句，"
                                          f"需人工补写（工具不生成该字段）"})
            provenance[name] = {"extraction": "none", "quotes": []}
            continue
        if name != "findings":
            used.update(q["quote"][:60].lower() for q in quotes)
        provenance[name] = {
            "extraction": "sentence-select",
            "degraded": degraded,
            "note": "字段内容是原文句子的直接摘录，未经改写" + (
                "；章节未识别，已退化为全文检索" if degraded else ""),
            "quotes": quotes,
        }
        if name == "findings":
            structured["findings"] = [
                {"claim": q["quote"], "evidence": q["quote"],
                 "locator": {"chunk": q["chunk"], "page": q["page"]},
                 "extraction": "sentence-select"}
                for q in quotes
            ]
        elif name in ("contributions", "limitations"):
            structured[name] = [q["quote"] for q in quotes]
            if name == "limitations":
                # 未来工作句单独抽出来当开放问题（同样是原文，不改写）
                fw = re.compile(r"future\s+work|further\s+(?:work|study|research)|"
                                r"未来|进一步|尚需|有待", re.I)
                structured["open_questions"] = [q["quote"] for q in quotes if fw.search(q["quote"])]
        else:
            structured[name] = " ".join(q["quote"] for q in quotes)

    one = _one_liner(chunks)
    tldr = {
        "one_liner": one["quote"] if one else None,
        "key_findings": [
            {"claim": f["claim"], "locator": f["locator"]}
            for f in structured["findings"][:3]
        ],
    }
    if one:
        provenance["one_liner"] = {"extraction": "sentence-select", "quotes": [one]}
    else:
        missing.append("一句话速览")
        uncertainty.append({"kind": "missing_field",
                            "detail": "未抽到一句话速览：摘要与引言都没有可用句，需人工补写"})

    return {"tldr": tldr, "structured": structured, "provenance": provenance,
            "uncertainty": uncertainty, "missing": missing}


def coverage_report(filled: dict) -> dict:
    """字段填充情况一眼可见：抽到几句、来自哪一节、哪几页。"""
    prov = filled.get("provenance") or {}
    rows = []
    for name, spec in FIELDS.items():
        p = prov.get(name) or {}
        quotes = p.get("quotes") or []
        pages = sorted({q.get("page") for q in quotes if q.get("page")})
        sections = sorted({q.get("section") for q in quotes if q.get("section")})
        rows.append({"field": name, "label": spec["label"], "quotes": len(quotes),
                     "pages": pages, "sections": sections,
                     "degraded": bool(p.get("degraded"))})
    return {"fields": rows,
            "filled": sum(1 for r in rows if r["quotes"]),
            "total": len(rows),
            "missing": filled.get("missing") or []}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("chunks", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    args = ap.parse_args()
    data = json.loads(args.chunks.read_text(encoding="utf-8"))
    filled = build(data.get("chunks") or [])
    filled["coverage"] = coverage_report(filled)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(filled, ensure_ascii=False, indent=2), encoding="utf-8")
    cov = filled["coverage"]
    print(f"OK: {args.output}  字段 {cov['filled']}/{cov['total']} 有内容，"
          f"缺 {len(cov['missing'])} 项")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
