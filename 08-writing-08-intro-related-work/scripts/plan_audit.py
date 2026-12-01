#!/usr/bin/env python3
"""Audit a move plan before the draft is built.

``validate_draft.py`` checks the draft against the plan; this script checks the
plan against the four review criteria the task states explicitly:

  分得清  Related Work 是否按技术路线分组、组内是否有共同比较维度
  说得实  研究空白是否由**前文已引**的工作推出（gap_from ⊂ 前文 evidence）
  对得上  每条贡献是否有本文证据或图表锚点，引用的数字能否回到原文
  元数据  references 里的 DOI 是否真的出现在该文献原文中

Findings use FAIL / WARN / INFO. Only FAIL blocks delivery; WARN is advisory
and is reported rather than silently dropped.

Usage:
    python plan_audit.py plan.json [--chunks chunks.json ...] \
        -o plan_audit.md --json plan_audit.json [--strict]
"""

from __future__ import annotations

import argparse
import json
import re
from collections import OrderedDict
from pathlib import Path

DOI_RE = re.compile(r"10\.\d{4,9}/[^\s,;\]。，；]+", re.I)
YEAR_RE = re.compile(r"(?:19|20)\d{2}")
NUM_RE = re.compile(r"(?<![A-Za-z0-9.])(\d+(?:[.,]\d+)?)\s*"
                    r"(%|wt%|at%|°C|K|MPa|mV|nm|μm|um|mm|mg|g|mol|M|h|min|s)?"
                    r"(?![A-Za-z0-9])")


def load_json(path: Path, default):
    if not path or not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def load_chunks(paths: list[Path]) -> dict[str, str]:
    """按引用键把原文聚成 {key: text}；无 key 的归到 _unknown。"""
    out: dict[str, list[str]] = {}
    for path in paths or []:
        data = load_json(path, {})
        default_key = data.get("key")
        for chunk in data.get("chunks", []) or []:
            key = chunk.get("key") or default_key
            if not key:
                stem = Path(str(data.get("source") or "")).stem
                key = stem.split("__")[0] if stem else "_unknown"
            out.setdefault(key, []).append(str(chunk.get("text") or ""))
    return {k: "\n".join(v) for k, v in out.items()}


def evidence_keys(item: dict) -> list[str]:
    keys = []
    for value in item.get("evidence") or []:
        if isinstance(value, str) and value.strip():
            keys.append(value.strip())
        elif isinstance(value, dict) and value.get("key"):
            keys.append(str(value["key"]).strip())
    return keys


def is_related(section: str) -> bool:
    low = (section or "").lower()
    return "related work" in low or "相关工作" in (section or "")


def audit(plan: dict, corpus: dict[str, str]) -> dict:
    findings: list[dict] = []

    def add(sev: str, cat: str, msg: str) -> None:
        findings.append({"severity": sev, "category": cat, "message": msg})

    blocks = []
    for b in (plan.get("blocks") or plan.get("claims") or []):
        if not isinstance(b, dict) or not b.get("claim"):
            continue
        b = dict(b)
        if not b.get("section") and b.get("move") == "M0_related_work":
            b["section"] = "Related Work"
        blocks.append(b)
    refs = [r for r in (plan.get("references") or []) if isinstance(r, dict)]
    ref_keys = {str(r.get("key") or "").strip() for r in refs if r.get("key")}

    # ---- 1. 相关工作分组（分得清） ----
    related = [b for b in blocks if is_related(str(b.get("section") or ""))]
    groups: "OrderedDict[str, list[dict]]" = OrderedDict()
    for b in related:
        groups.setdefault(str(b.get("group") or "").strip() or "（未分组）", []).append(b)

    if not related:
        add("WARN", "分组", "没有 Related Work 章节的声明，相关工作无法按路线比较")
    else:
        if list(groups) == ["（未分组）"]:
            add("WARN", "分组", "Related Work 未分组：逐篇罗列无法体现不同技术路线的取舍，"
                                "请给每条声明填 group（技术路线）")
        elif len(groups) == 1:
            add("WARN", "分组", f"Related Work 只有一条路线「{list(groups)[0]}」，"
                                "无法做横向比较，建议至少两条")
        for name, items in groups.items():
            if name == "（未分组）" or len(groups) == 1:
                continue
            keys = {k for b in items for k in evidence_keys(b)}
            if len(keys) < 2:
                add("INFO", "分组", f"分组「{name}」只引了 {len(keys)} 篇文献，"
                                    "组内横向比较会偏薄（小规模案例可接受）")
            if not any(str(b.get("compare") or "").strip() for b in items):
                add("WARN", "分组", f"分组「{name}」没有比较维度（compare），"
                                    "读者看不出这一组是按什么标准放在一起的")

    # ---- 2. 研究空白推导链（说得实） ----
    seen: set[str] = set()
    gap_units: list[dict] = []
    for b in blocks:
        move = str(b.get("move") or "")
        keys = evidence_keys(b)
        if move == "M2_gap":
            gap_keys = [k for k in (b.get("gap_from") or []) if isinstance(k, str)] or keys
            prior = [k for k in gap_keys if k in seen]
            missing = [k for k in gap_keys if k not in seen]
            if not gap_keys:
                add("WARN", "空白", f"空白声明没有任何文献依据：{str(b.get('claim'))[:40]}")
            elif missing:
                add("INFO", "空白", "空白声明引用的文献在前文尚未出现 "
                                    f"{missing}：若这条空白是针对前文工作的缺口，应先在正文引用它")
            gap_units.append({"claim": str(b.get("claim"))[:120], "keys": gap_keys,
                              "supported_by_prior": [k for k in prior],
                              "unsupported": missing})
        seen.update(keys)
        seen.update(k for k in (b.get("gap_from") or []) if isinstance(k, str))

    if gap_units:
        distinct = {k for u in gap_units for k in u["keys"]}
        if len(distinct) < 2:
            sev = "WARN" if len(refs) >= 3 else "INFO"
            add(sev, "空白", f"全部空白声明只由 {len(distinct)} 篇文献推出，"
                             "说服力偏弱，建议补充相互冲突或共同受限的工作")

    # ---- 3. 贡献—证据对齐（对得上） ----
    items = [c for c in (plan.get("contributions") or []) if isinstance(c, dict)]
    contrib_rows = []
    if not items:
        add("WARN", "贡献", "plan 没有 contributions：贡献表述无法逐条核对到证据/图表，"
                            "建议补 [{text, evidence|anchor}]")
    for i, c in enumerate(items, 1):
        text = str(c.get("text") or "").strip()
        keys = evidence_keys(c)
        anchor = str(c.get("anchor") or "").strip()
        row = {"text": text[:120], "evidence": keys, "anchor": anchor, "status": "ok"}
        if not text:
            add("FAIL", "贡献", f"第 {i} 条贡献没有文字")
            row["status"] = "empty"
        elif not keys and not anchor:
            add("FAIL", "贡献", f"第 {i} 条贡献既无引用也无图表锚点：「{text[:40]}」")
            row["status"] = "unanchored"
        unknown = [k for k in keys if ref_keys and k not in ref_keys]
        if unknown:
            add("FAIL", "贡献", f"第 {i} 条贡献引用了未定义的键 {unknown}")
            row["status"] = "undefined_key"
        # 贡献里出现的数字要能在正文/原文找到
        if corpus:
            blob = "\n".join(corpus.values())
            nums = [n for n, _u in NUM_RE.findall(text.replace(",", "."))]
            missing_nums = [n for n in nums if not re.search(r"(?<![\d.])" + re.escape(n) + r"(?![\d])", blob)]
            if missing_nums:
                add("FAIL", "贡献", f"第 {i} 条贡献的数字在材料中找不到：{missing_nums}")
                row["status"] = "unsupported_number"
        contrib_rows.append(row)

    # ---- 4. 引用元数据（DOI 必须在原文出现） ----
    meta_rows = []
    for r in refs:
        key = str(r.get("key") or "").strip()
        text = str(r.get("text") or "").strip()
        if not key or not text:
            continue
        row = {"key": key, "doi": None, "year": None, "checked": bool(corpus.get(key))}
        doi = DOI_RE.search(text)
        if doi:
            row["doi"] = doi.group(0).rstrip(".")
            if corpus.get(key):
                body = corpus[key].lower()
                if row["doi"].lower() not in body:
                    add("WARN", "元数据", f"{key} 的 DOI {row['doi']} 在该文献原文中未出现，"
                                          "疑似来自外部记忆，请核对")
        year = YEAR_RE.search(text)
        if year:
            row["year"] = year.group(0)
            if corpus.get(key) and row["year"] not in corpus[key]:
                add("INFO", "元数据", f"{key} 的年份 {row['year']} 未在正文出现（可能只出现在页眉），"
                                      "如无法核对请人工确认")
        meta_rows.append(row)

    stats = {
        "fail": sum(1 for f in findings if f["severity"] == "FAIL"),
        "warn": sum(1 for f in findings if f["severity"] == "WARN"),
        "info": sum(1 for f in findings if f["severity"] == "INFO"),
        "blocks": len(blocks),
        "groups": len([g for g in groups if g != "（未分组）"]),
        "gap_claims": len(gap_units),
        "contributions": len(items),
        "references": len(refs),
    }
    return {"stats": stats, "findings": findings,
            "grouping": {"groups": [{"name": k, "claims": len(v)} for k, v in groups.items()]},
            "gap_chain": gap_units, "contributions": contrib_rows, "metadata": meta_rows}


def render(data: dict) -> str:
    s = data["stats"]
    lines = ["# 计划审计（分组 / 空白推导 / 贡献对齐 / 元数据）", "",
             f"结论：**{s['fail']} FAIL / {s['warn']} WARN / {s['info']} INFO**"
             f"（声明 {s['blocks']} 条，分组 {s['groups']} 个，空白 {s['gap_claims']} 条，"
             f"贡献 {s['contributions']} 条）", ""]
    if data["grouping"]["groups"]:
        lines += ["## 相关工作分组", "", "| 分组 | 声明数 |", "|---|---|"]
        for g in data["grouping"]["groups"]:
            lines.append(f"| {g['name']} | {g['claims']} |")
        lines.append("")
    if data["gap_chain"]:
        lines += ["## 空白推导链", "", "| 空白声明 | 依据文献 | 前文已引 | 未在前文出现 |",
                  "|---|---|---|---|"]
        for g in data["gap_chain"]:
            lines.append(f"| {g['claim'][:50]} | {', '.join(g['keys']) or '—'} | "
                         f"{', '.join(g['supported_by_prior']) or '—'} | "
                         f"{', '.join(g['unsupported']) or '—'} |")
        lines.append("")
    lines += ["## 审计明细", "", "| 级别 | 检查项 | 说明 |", "|---|---|---|"]
    for f in data["findings"]:
        lines.append(f"| {f['severity']} | {f['category']} | {f['message']} |")
    if not data["findings"]:
        lines.append("| PASS | 全部 | 分组、空白推导、贡献对齐、元数据均无可报问题 |")
    lines += ["", "口径：FAIL 阻断交付；WARN 需人工确认；INFO 仅提示。",
              "分组与比较维度来自 plan 的 `group` / `compare` 字段，"
              "空白推导链来自 `gap_from`（缺省用 `evidence`）。"]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("plan", type=Path)
    ap.add_argument("--chunks", type=Path, nargs="*", default=[])
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    plan = load_json(args.plan, {}) or {}
    corpus = load_chunks(args.chunks)
    data = audit(plan, corpus)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(data), encoding="utf-8")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    s = data["stats"]
    print(f"Plan audit -> {args.output} ({s['fail']} FAIL / {s['warn']} WARN / {s['info']} INFO)")
    if args.strict and s["fail"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
