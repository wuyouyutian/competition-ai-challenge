#!/usr/bin/env python3
"""Validate an introduction/related-work draft against its plan and references.

Usage:
    python validate_draft.py draft.md --plan plan.json --keys keys.json -o report.md

Checks: required sections, all planned claims present, citation key integrity,
unsupported result claims, overlong sentences, uncited related-work paragraphs,
and repetitive sentence starters.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

CITE_RE = re.compile(r"\[@([A-Za-z0-9_-]+)\]")
# 中文标点后直接切；英文标点只在后接空白或中文时切（避免 0.25 / e.g. 这类点被误切）
SENT_SPLIT = re.compile(r"(?<=[。！？；])|(?<=[!?;])(?=\s)|(?<=\.)(?=\s)|(?<=\.)(?=[\u4e00-\u9fff])")


def load_keys(path: Path | None) -> set[str]:
    if not path:
        return set()
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("keys", list(data.get("references", [])))
        keys = []
        for item in data:
            keys.append(item if isinstance(item, str) else item.get("key", ""))
        return {k for k in keys if k}
    return set(re.findall(r"@\w+\{([^,\s]+)\s*,", text))


def sentences(text: str) -> list[str]:
    # 标题行先剥掉，否则首个「句子」会把 ## 标题和正文首句粘在一起，被误判为长句
    text = re.sub(r"^\s{0,3}#{1,6}\s+.*$", "", text, flags=re.M)
    text = re.sub(r"\s+", " ", text)
    return [s.strip() for s in SENT_SPLIT.split(text) if len(s.strip()) > 15]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("draft", type=Path)
    ap.add_argument("--plan", type=Path)
    ap.add_argument("--keys", type=Path, help="JSON list of keys or a .bib file")
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--chunks", type=Path, nargs="+",
                    help="原文 chunks.json（可多个）：给出后逐条核对声明能否在原文定位")
    ap.add_argument("--ground-json", type=Path, help="事实性核对结果（机器可读）")
    ap.add_argument("--json", type=Path, help="校验摘要（机器可读）")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    draft = args.draft.read_text(encoding="utf-8")
    findings: list[tuple[str, str, str]] = []

    def add(sev: str, cat: str, msg: str) -> None:
        findings.append((sev, cat, msg))

    headings = re.findall(r"^##\s+(.+)$", draft, re.M)
    heading_text = " ".join(headings).lower()
    if not any(k in heading_text for k in ("introduction", "引言")):
        add("FAIL", "结构", "缺少 Introduction / 引言 章节")
    if not any(k in heading_text for k in ("related work", "相关工作")):
        add("FAIL", "结构", "缺少 Related Work / 相关工作 章节")

    plan = None
    if args.plan:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        # 兼容 blocks[] 与 claims[] 两种写法；缺 section 的 M0 视为相关工作
        raw_blocks = [b for b in (plan.get("blocks") or plan.get("claims") or [])
                      if isinstance(b, dict)]
        for b in raw_blocks:
            if not b.get("section") and b.get("move") == "M0_related_work":
                b["section"] = "Related Work"
        claims = [str(b.get("claim", "")).strip() for b in raw_blocks if b.get("claim")]
        missing = [c[:50] for c in claims if c not in draft]
        if missing:
            add("FAIL", "完整性", f"计划中的声明未出现在草稿：{missing[:5]}")
        # 四要素：研究背景 / 相关工作 / 研究空白 / 贡献
        moves = {str(b.get("move", "")) for b in raw_blocks}
        has_rw_section = any((b.get("section") or "").lower().startswith(("related work", "相关工作"))
                             for b in raw_blocks)
        missing_parts = []
        if not moves & {"M1_territory"}:
            missing_parts.append("研究背景（M1_territory）")
        if not ({"M0_related_work"} & moves or has_rw_section or any(
                "related work" in h.lower() or "相关工作" in h for h in headings)):
            missing_parts.append("相关工作（M0_related_work / Related Work 章节）")
        if "M2_gap" not in moves:
            missing_parts.append("研究空白（M2_gap）")
        if not ({"M6_contribution", "M3_purpose"} & moves or str(plan.get("contribution") or "").strip()):
            missing_parts.append("贡献（M6_contribution 或 plan.contribution）")
        if missing_parts:
            add("FAIL", "完整性", "四要素缺失：" + "、".join(missing_parts))
        planned_keys = {r.get("key", "") for r in plan.get("references", [])}
        defined = load_keys(args.keys) | {k for k in planned_keys if k}
    else:
        defined = load_keys(args.keys)

    # 事实性核对：把草稿里的 [@key] 声明逐条对回原文
    if args.chunks:
        try:
            from ground_check import check as _ground, load_chunks, sentences_with_citations
            grounded = _ground(sentences_with_citations(draft), load_chunks(args.chunks))
            for unit in grounded["units"]:
                if unit["verdict"] == "FAIL":
                    add("FAIL", "事实性", f"{unit['why']}｜{unit['claim'][:60]}")
                elif unit["verdict"] == "WEAK":
                    add("WARN", "事实性", f"{unit['why']}｜{unit['claim'][:60]}")
            if args.ground_json:
                args.ground_json.parent.mkdir(parents=True, exist_ok=True)
                args.ground_json.write_text(
                    json.dumps(grounded, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:      # 核对本身失败要如实说，不能静默跳过
            add("WARN", "事实性", f"事实性核对未完成：{exc}")
    else:
        add("WARN", "事实性", "未提供原文 chunks.json，无法核对声明是否有出处")

    used = set(CITE_RE.findall(draft))
    undefined = sorted(used - defined) if defined else []
    if undefined:
        add("FAIL", "引用", f"引用键未定义：{undefined[:12]}")
    unused = sorted(defined - used) if defined else []
    if unused:
        add("WARN", "引用", f"参考文献键未被使用：{unused[:12]}")

    sents = sentences(draft)
    for s in sents:
        if re.search(r"\b(showed|demonstrated|found|revealed|indicated)\b|表明|发现|报道", s, re.I) and "[@" not in s:
            add("WARN", "证据", f"结果性声明缺少引用：{s[:60]}")
        words = len(re.findall(r"[A-Za-z]+", s))
        chars = len(re.findall(r"[\u4e00-\u9fff]", s))
        if words > 45 or chars > 80:
            add("WARN", "可读性", f"长句（{words} 词 / {chars} 字）：{s[:50]}")

    starter_list = []
    for s in sents:
        m = re.match(r"[\w\u4e00-\u9fff]{1,6}", s)
        if m:
            starter_list.append(m.group(0))
    starters = Counter(starter_list)
    repeated = [w for w, c in starters.items() if c >= 3 and len(w) >= 2]
    if repeated:
        add("WARN", "可读性", f"句首重复：{repeated[:6]}")

    sections = re.split(r"^##\s+", draft, flags=re.M)[1:]
    for sec in sections:
        name = sec.splitlines()[0].lower()
        if "related work" in name or "相关工作" in name:
            # 分组小标题（### xxx）单独成块，不算正文段落
            paras = [p for p in sec.split("\n\n")
                     if p.strip() and not p.lstrip().startswith("#")]
            for para in paras[1:]:
                if "[@" not in para:
                    add("WARN", "引用", f"相关工作段落缺少引用：{para.strip()[:50]}")

    counts = Counter(sev for sev, _, _ in findings)
    lines = [
        "# 引言与相关工作草稿校验报告",
        "",
        f"结论：**{counts.get('FAIL', 0)} FAIL / {counts.get('WARN', 0)} WARN**",
        "",
        "| 级别 | 检查项 | 说明 |", "|---|---|---|",
    ]
    for sev, cat, msg in findings:
        lines.append(f"| {sev} | {cat} | {msg} |")
    if not findings:
        lines.append("| PASS | 全部 | 未发现问题 |")
    lines += ["", f"- 草稿句数：{len(sents)}；引用键：{len(used)} 个已用 / {len(defined)} 个已定义。"]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    if args.json:
        summary = {
            "draft": str(args.draft),
            "fail": counts.get("FAIL", 0),
            "warn": counts.get("WARN", 0),
            "findings": [{"severity": a, "category": b, "message": c} for a, b, c in findings],
            "sentences": len(sents),
            "citations": sorted(used),
            "citations_defined": len(defined),
        }
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Validation -> {args.output} ({counts.get('FAIL',0)} FAIL / {counts.get('WARN',0)} WARN)")
    if args.strict and counts.get("FAIL", 0):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
