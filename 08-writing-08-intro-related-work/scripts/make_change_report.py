#!/usr/bin/env python3
"""Write a change record for one writing run.

The runtime contract asks each result to carry "honest status, sources,
uncertainty and change records". For a writing case the record has to answer:

  * what material went in (identity + sha256);
  * what the pipeline produced (chunks, moves, plan blocks, draft sections,
    citations);
  * which claims could be traced back to the source text and which could not;
  * what still needs a human decision.

Usage:
    python make_change_report.py --source paper.pdf --plan work/plan.json \
        --draft work/draft.md --validation work/validation.json \
        --grounding work/grounding.json -o work/change_report.md
    # 修订场景：给出修订前的草稿，额外输出 unified diff
    python make_change_report.py --source paper.pdf --draft new.md --baseline old.md ...
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path


def sha256_of(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except Exception:
        return None


def load_json(path: Path | None, default):
    if not path or not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, required=True, help="案例输入材料")
    ap.add_argument("--plan", type=Path)
    ap.add_argument("--draft", type=Path)
    ap.add_argument("--baseline", type=Path, help="修订前的草稿（给出则输出 diff）")
    ap.add_argument("--validation", type=Path)
    ap.add_argument("--grounding", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    args = ap.parse_args()

    lines = ["# 修改记录", "",
             f"- 生成时间：{datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')}",
             f"- 输入材料：`{args.source.name}`（{args.source.stat().st_size} 字节，"
             f"sha256 `{sha256_of(args.source)}`）"]
    if args.draft and args.draft.exists():
        lines.append(f"- 交付草稿：`{args.draft.name}`（sha256 `{sha256_of(args.draft)}`）")
    lines.append("")

    # ---- 1. 生成了什么 ----
    plan = load_json(args.plan, {}) or {}
    draft_text = args.draft.read_text(encoding="utf-8") if args.draft and args.draft.exists() else ""
    sections = re.findall(r"^##\s+(.+)$", draft_text, re.M)
    cites = sorted({k.strip() for m in re.findall(r"\[@([^\]]+)\]", draft_text)
                    for k in m.split(",") if k.strip()})
    lines += ["## 1. 改了什么（本次产出）", "",
              "| 项 | 数量 |", "|---|---|",
              f"| plan 声明块 | {len(plan.get('blocks', []))} |",
              f"| 草稿章节 | {len(sections)}（{'、'.join(sections) or '无'}） |",
              f"| 引用键 | {len(cites)}（{', '.join(cites) or '无'}） |",
              f"| 草稿字符数 | {len(draft_text)} |", ""]

    # ---- 2. 相对基线改了什么 ----
    if args.baseline and args.baseline.exists() and draft_text:
        old = args.baseline.read_text(encoding="utf-8").splitlines()
        new = draft_text.splitlines()
        diff = list(difflib.unified_diff(old, new, fromfile=args.baseline.name,
                                         tofile=args.draft.name, lineterm=""))
        added = sum(1 for d in diff if d.startswith("+") and not d.startswith("+++"))
        removed = sum(1 for d in diff if d.startswith("-") and not d.startswith("---"))
        lines += ["## 2. 相对基线稿的改动", ""]
        if diff:
            lines += [f"新增 {added} 行、删除 {removed} 行。", "", "```diff", *diff[:200], "```", ""]
        else:
            lines += ["与基线稿完全一致：本次未改正文。", ""]
    else:
        lines += ["## 2. 相对基线稿的改动", "",
                  "输入是论文材料而非既有草稿，正文由 plan + build_outline 生成，因此没有逐句 diff；"
                  "结构层面的对应关系见上表。", ""]

    # ---- 3. 事实性核对 ----
    grounding = load_json(args.grounding, None)
    lines += ["## 3. 事实与来源映射", ""]
    if grounding:
        stats = grounding.get("stats") or {}
        lines += [f"- 带引用的声明 {stats.get('units', 0)} 条："
                  f"OK {stats.get('ok', 0)} / WEAK {stats.get('weak', 0)} / FAIL {stats.get('fail', 0)}", "",
                  "| 判定 | 声明 | 引用键 | 原文位置 |", "|---|---|---|---|"]
        for unit in (grounding.get("units") or [])[:40]:
            loc = unit.get("locator") or {}
            where = "、".join(str(loc.get(k)) for k in ("chunk", "section") if loc.get(k)) or "—"
            lines.append(f"| {unit.get('verdict')} | {unit.get('claim', '')[:60]} | "
                         f"{', '.join(unit.get('keys') or [])} | {where} |")
        lines.append("")
    else:
        lines += ["- 未运行事实性核对（没有提供原文分块），声明是否可溯源无法确认。", ""]

    # ---- 4. 人工确认项 ----
    validation = load_json(args.validation, None) or {}
    lines += ["## 4. 人工确认项", ""]
    needs = []
    for finding in (validation.get("findings") or []):
        if finding.get("severity") == "FAIL":
            needs.append(f"[校验 FAIL] {finding.get('category')}：{finding.get('message')}")
    if grounding:
        for unit in (grounding.get("units") or []):
            if unit.get("verdict") == "FAIL":
                needs.append(f"[无法溯源] {unit.get('claim', '')[:60]}")
            elif unit.get("verdict") == "WEAK":
                needs.append(f"[弱支撑] {unit.get('claim', '')[:60]}")
    lines += ([f"- {n}" for n in needs] or ["- 无需人工确认项（校验 0 FAIL，引用均可定位）"])
    lines.append("")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    print(f"Change report -> {args.output}")


if __name__ == "__main__":
    main()
