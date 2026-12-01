#!/usr/bin/env python3
"""Turn a structured move plan into an outline and a citation-safe draft.

Usage:
    python build_outline.py plan.json -o outline.md --draft draft.md

plan.json format:
{
  "title": "...", "language": "zh"|"en",
  "research_question": "...", "contribution": "...",
  "references": [{"key":"wei2022","text":"Wei & Qin, ..."}],
  "blocks": [
    {"section":"Introduction","move":"M2_gap","claim":"...","evidence":["wei2022"],"note":"..."}
  ]
}
"""

from __future__ import annotations

import argparse
import json
from collections import OrderedDict
from pathlib import Path

MOVE_LABELS = {
    "M0_related_work": "相关工作",
    "M1_territory": "建立领域",
    "M2_gap": "指出空白",
    "M3_purpose": "本文目的",
    "M4_method": "研究方法",
    "M5_finding": "主要发现",
    "M6_contribution": "贡献意义",
}


def normalize_evidence(evidence) -> list[str]:
    """evidence 允许 ["wei2022"] 或 [{"key": "wei2022", "text": "..."}]。"""
    keys: list[str] = []
    for item in evidence or []:
        if isinstance(item, str) and item.strip():
            keys.append(item.strip())
        elif isinstance(item, dict) and item.get("key"):
            keys.append(str(item["key"]).strip())
    return keys


def citation_suffix(evidence: list[str]) -> str:
    keys = normalize_evidence(evidence)
    if not keys:
        return ""
    return " " + " ".join(f"[@{k}]" for k in keys)


def normalize_blocks(plan: dict) -> list[dict]:
    """兼容 blocks[] 与 claims[] 两种写法，并给缺 section 的块按 move 归类。"""
    raw = plan.get("blocks") or plan.get("claims") or []
    blocks = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        block = dict(item)
        block["evidence"] = normalize_evidence(item.get("evidence"))
        if not block.get("section"):
            block["section"] = ("Related Work" if block.get("move") == "M0_related_work"
                                else "Introduction")
        if block.get("claim"):
            blocks.append(block)
    return blocks


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True, help="outline markdown")
    ap.add_argument("--draft", type=Path, help="draft markdown")
    args = ap.parse_args()

    plan = json.loads(args.input.read_text(encoding="utf-8"))
    blocks = normalize_blocks(plan)
    grouped: OrderedDict[str, list[dict]] = OrderedDict()
    for b in blocks:
        grouped.setdefault(b.get("section", "Introduction"), []).append(b)

    lines = [
        f"# {plan.get('title', '引言与相关工作大纲')}",
        "",
        f"- 研究问题：{plan.get('research_question', '（未填写）')}",
        f"- 核心贡献：{plan.get('contribution', '（未填写）')}",
        "",
    ]
    for section, items in grouped.items():
        lines += [f"## {section}", ""]
        for i, b in enumerate(items, 1):
            label = MOVE_LABELS.get(b.get("move", ""), b.get("move", ""))
            cites = ", ".join(f"[@{k}]" for k in b.get("evidence", [])) or "—"
            lines.append(f"{i}. **{label}**｜{b.get('claim', '')}")
            if b.get("note"):
                lines.append(f"   - 写作备注：{b['note']}")
            lines.append(f"   - 证据：{cites}")
        lines.append("")

    lines += ["## 声明—证据对照表", "", "| # | 章节 | 修辞移动 | 声明 | 证据 |", "|---|---|---|---|---|"]
    n = 0
    for section, items in grouped.items():
        for b in items:
            n += 1
            claim = str(b.get("claim", "")).replace("|", "\\|")
            cites = ", ".join(f"[@{k}]" for k in b.get("evidence", [])) or "—"
            label = MOVE_LABELS.get(b.get("move", ""), b.get("move", ""))
            lines.append(f"| {n} | {section} | {label} | {claim} | {cites} |")

    refs = plan.get("references", [])
    if refs:
        lines += ["", "## 参考文献键位", "", "| key | 文献 |", "|---|---|"]
        for r in refs:
            lines.append(f"| {r['key']} | {str(r.get('text','')).replace('|','\\|')} |")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote outline -> {args.output}")

    if args.draft:
        draft = [f"# {plan.get('title', '引言与相关工作')}", ""]
        for section, items in grouped.items():
            draft += [f"## {section}", ""]
            for b in items:
                text = str(b.get("claim", "")).strip()
                if not text:
                    continue
                cites = citation_suffix(b.get("evidence", []))
                if text.endswith(("。", ".", "；", ";", "!")):
                    text = text[:-1] + cites + text[-1]
                else:
                    text = text + cites + "。"
                draft.append(text)
                draft.append("")
        args.draft.parent.mkdir(parents=True, exist_ok=True)
        args.draft.write_text("\n".join(draft), encoding="utf-8")
        print(f"Wrote draft -> {args.draft}")


if __name__ == "__main__":
    main()
