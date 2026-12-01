#!/usr/bin/env python3
"""Validate a structured-notes document (notes.json) for coverage, evidence and consistency.

Usage:
    python validate_notes.py notes.json -o report.md [--strict]

Checks:
  1. coverage: required structured fields present.
  2. evidence: findings/metrics/relations carry evidence + locator.
  3. consistency: meta.year within sane range; metrics reference locators.
  4. red-line: uncertainty not presented as fact (heuristic keyword check).

Exit code 1 (with --strict) when any FAIL is present.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

REQUIRED_STRUCTURED = [
    "research_question", "method", "findings", "metrics",
    "figures_tables", "contributions", "limitations",
]
INFERENCE_WORDS = ("推测", "可能", "大概", "也许", "猜测", "估计", "或许", "疑似",
                   "probably", "likely", "possibly", "perhaps", "maybe", "might", "speculate")


def issue(level, cat, msg, out):
    out.append({"level": level, "category": cat, "message": msg})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("notes", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    d = json.loads(args.notes.read_text(encoding="utf-8"))
    out: list = []

    meta = d.get("meta", {})
    structured = d.get("structured", {})
    tldr = d.get("tldr", {})
    relations = d.get("relations", [])
    uncertainty = d.get("uncertainty", {})

    # 1. Coverage
    if not meta.get("title") or meta.get("title") == "unknown":
        issue("WARN", "coverage", "meta.title 缺失或为 unknown", out)
    if not meta.get("year") or meta.get("year") == "unknown":
        issue("WARN", "coverage", "meta.year 缺失或为 unknown", out)
    for field in REQUIRED_STRUCTURED:
        if field not in structured or structured[field] in (None, "", []):
            issue("FAIL", "coverage", f"structured.{field} 缺失", out)
    if not tldr.get("one_liner"):
        issue("FAIL", "coverage", "tldr.one_liner 缺失", out)
    if not tldr.get("key_findings"):
        issue("FAIL", "coverage", "tldr.key_findings 为空", out)

    # 2. Evidence completeness
    for i, f in enumerate(structured.get("findings", [])):
        if not f.get("evidence"):
            issue("FAIL", "evidence", f"findings[{i}] 缺少 evidence", out)
        if not f.get("locator"):
            issue("FAIL", "evidence", f"findings[{i}] 缺少 locator", out)
    for i, mt in enumerate(structured.get("metrics", [])):
        if not mt.get("locator"):
            issue("FAIL", "evidence", f"metrics[{i}] 缺少 locator", out)
        if "value" not in mt or mt["value"] in (None, ""):
            issue("WARN", "evidence", f"metrics[{i}] 缺少数值", out)
    for i, r in enumerate(relations):
        if not r.get("evidence"):
            issue("FAIL", "evidence", f"relations[{i}] 缺少 evidence", out)
        if not r.get("source_chunk"):
            issue("FAIL", "evidence", f"relations[{i}] 缺少 source_chunk", out)

    # 3. Consistency
    if meta.get("year"):
        try:
            y = int(str(meta["year"])[:4])
            if not (1800 <= y <= 2026):
                issue("FAIL", "consistency", f"meta.year={meta['year']} 超出合理范围", out)
        except ValueError:
            issue("FAIL", "consistency", f"meta.year={meta['year']} 无法解析", out)

    # 4. Red-line: inference words inside findings claims (should live in uncertainty).
    for i, f in enumerate(structured.get("findings", [])):
        claim = str(f.get("claim", ""))
        for w in INFERENCE_WORDS:
            if w in claim:
                issue("WARN", "red-line", f"findings[{i}] 疑似将不确定表述当作结论: \"{w}\"", out)
                break

    fails = [x for x in out if x["level"] == "FAIL"]
    warns = [x for x in out if x["level"] == "WARN"]

    lines = ["# 笔记校验报告", "",
             f"检查对象：`{args.notes.name}`",
             f"结果：**{len(fails)} 项 FAIL，{len(warns)} 项 WARN**", ""]
    if not out:
        lines.append("全部检查通过，无问题。")
    else:
        lines.append("| 级别 | 类别 | 说明 |")
        lines.append("|---|---|---|")
        for x in out:
            lines.append(f"| {x['level']} | {x['category']} | {x['message']} |")

    lines += ["", "## 检查口径", "",
              "- FAIL：影响交付的硬伤（字段缺失、证据缺失、年份异常）。",
              "- WARN：需人工确认的项（元数据缺失、疑似不确定表述、指标缺数值）。",
              "- 红线：推断、猜测应写入 `uncertainty`，不得作为正文结论。"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"OK: {args.output}  FAIL={len(fails)} WARN={len(warns)}")
    return 1 if (args.strict and fails) else 0


if __name__ == "__main__":
    raise SystemExit(main())
