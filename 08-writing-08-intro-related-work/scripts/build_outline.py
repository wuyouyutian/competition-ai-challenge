#!/usr/bin/env python3
"""Turn a structured move plan into an outline and a citation-safe draft.

Usage:
    python build_outline.py plan.json -o outline.md --draft draft.md

plan.json format:
{
  "title": "...", "language": "zh"|"en",
  "research_question": "...", "contribution": "...",
  "contributions": [{"text": "...", "evidence": ["key"], "anchor": "Fig.3"}],
  "references": [{"key":"wei2022","text":"Wei & Qin, ..."}],
  "blocks": [
    {"section":"Introduction","move":"M2_gap","claim":"...","evidence":["wei2022"],
     "gap_from":["wei2022","wang2026mic"],"note":"..."},
    {"section":"Related Work","move":"M0_related_work","claim":"...","evidence":["wei2022"],
     "group":"微电偶腐蚀机制","compare":"相组成与电偶对"}
  ]
}

草稿按段落组织：同一小节内，Introduction 按修辞移动分段、Related Work 按
``group``（技术路线）分段，段内句子直接相连。这样产出的是可继续编辑的段落文本，
而不是一行一句的骨架；Related Work 有多个 ``group`` 时另加三级小标题。
"""

from __future__ import annotations

import argparse
import json
import re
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

CJK_RE = re.compile(r"[\u4e00-\u9fff]")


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
        block["group"] = str(block.get("group") or "").strip()
        block["compare"] = str(block.get("compare") or "").strip()
        if block.get("claim"):
            blocks.append(block)
    return blocks


def is_related(section: str) -> bool:
    low = section.lower()
    return "related work" in low or "相关工作" in section


def is_cjk_plan(plan: dict, blocks: list[dict]) -> bool:
    lang = str(plan.get("language") or "").strip().lower()
    if lang.startswith(("zh", "cn", "chinese", "中")):
        return True
    if lang.startswith(("en", "english")):
        return False
    text = " ".join(str(b.get("claim") or "") for b in blocks)
    return len(CJK_RE.findall(text)) > len(re.findall(r"[A-Za-z]+", text))


def sentence_of(block: dict) -> str:
    """把一条声明变成带引用、带句末标点的句子。"""
    text = str(block.get("claim") or "").strip()
    if not text:
        return ""
    cites = citation_suffix(block.get("evidence"))
    if text.endswith(("。", ".", "；", ";", "!", "！")):
        return text[:-1] + cites + text[-1]
    return text + cites + "。"


def segments(blocks: list[dict], related: bool) -> list[tuple[str, list[dict]]]:
    """把连续同类的块合成一段：相关工作按 group，其余按修辞移动。"""
    out: list[tuple[str, list[dict]]] = []
    cur: list[dict] = []
    cur_key: str | None = None
    for b in blocks:
        key = (b.get("group") or "") if (related and b.get("group")) else str(b.get("move") or "")
        if cur and key != cur_key:
            out.append((cur_key or "", cur))
            cur = []
        cur.append(b)
        cur_key = key
    if cur:
        out.append((cur_key or "", cur))
    return out


def paragraph(seg: list[dict], cjk: bool) -> str:
    parts = [s for s in (sentence_of(b) for b in seg) if s]
    if not parts:
        return ""
    joiner = "" if cjk else " "
    return joiner.join(parts)


def group_table(blocks: list[dict]) -> list[str]:
    """相关工作分组对照表：分组 / 比较维度 / 文献 / 声明数。"""
    related = [b for b in blocks if is_related(str(b.get("section") or ""))]
    grouped: "OrderedDict[str, list[dict]]" = OrderedDict()
    for b in related:
        grouped.setdefault(b.get("group") or "（未分组）", []).append(b)
    if not grouped:
        return []
    lines = ["## 相关工作分组对照表", "",
             "| 分组（技术路线） | 比较维度 | 文献 | 声明数 |", "|---|---|---|---|"]
    for name, items in grouped.items():
        dims = sorted({b.get("compare") for b in items if b.get("compare")})
        keys = sorted({k for b in items for k in b.get("evidence") or []})
        lines.append(f"| {name} | {'；'.join(dims) or '—'} | "
                     f"{', '.join(f'[@{k}]' for k in keys) or '—'} | {len(items)} |")
    return lines + [""]


def contribution_table(plan: dict) -> list[str]:
    items = plan.get("contributions")
    if not isinstance(items, list) or not items:
        return []
    lines = ["## 贡献—证据对照表", "",
             "| # | 贡献表述 | 本文证据 | 对应正文/图表 |", "|---|---|---|---|"]
    for i, item in enumerate(items, 1):
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").replace("|", "\\|")
        keys = normalize_evidence(item.get("evidence"))
        anchor = str(item.get("anchor") or "").strip() or "—"
        lines.append(f"| {i} | {text} | "
                     f"{', '.join(f'[@{k}]' for k in keys) or '—（本文结果）'} | {anchor} |")
    return lines + [""]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True, help="outline markdown")
    ap.add_argument("--draft", type=Path, help="draft markdown")
    args = ap.parse_args()

    plan = json.loads(args.input.read_text(encoding="utf-8"))
    blocks = normalize_blocks(plan)
    cjk = is_cjk_plan(plan, blocks)
    grouped: "OrderedDict[str, list[dict]]" = OrderedDict()
    for b in blocks:
        grouped.setdefault(b.get("section") or "Introduction", []).append(b)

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
            if b.get("group"):
                label = f"{b['group']}｜{label}"
            cites = ", ".join(f"[@{k}]" for k in b.get("evidence", [])) or "—"
            lines.append(f"{i}. **{label}**｜{b.get('claim', '')}")
            if b.get("compare"):
                lines.append(f"   - 比较维度：{b['compare']}")
            if b.get("gap_from"):
                lines.append("   - 空白依据："
                             + ", ".join(f"[@{k}]" for k in normalize_evidence(b["gap_from"])))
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
    lines.append("")

    lines += group_table(blocks)
    lines += contribution_table(plan)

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
            related = is_related(section)
            groups = list(OrderedDict.fromkeys(b["group"] for b in items if b.get("group")))
            if related and groups:
                # 按技术路线分小标题，组内成段；没有 group 的块并入最后一段
                for g in groups:
                    sub = [b for b in items if b.get("group") == g]
                    if len(groups) > 1:
                        draft += [f"### {g}", ""]
                    for _key, seg in segments(sub, True):
                        para = paragraph(seg, cjk)
                        if para:
                            draft += [para, ""]
                rest = [b for b in items if not b.get("group")]
                for _key, seg in segments(rest, False):
                    para = paragraph(seg, cjk)
                    if para:
                        draft += [para, ""]
            else:
                for _key, seg in segments(items, False):
                    para = paragraph(seg, cjk)
                    if para:
                        draft += [para, ""]
        args.draft.parent.mkdir(parents=True, exist_ok=True)
        args.draft.write_text("\n".join(draft).rstrip() + "\n", encoding="utf-8")
        print(f"Wrote draft -> {args.draft}")


if __name__ == "__main__":
    main()
