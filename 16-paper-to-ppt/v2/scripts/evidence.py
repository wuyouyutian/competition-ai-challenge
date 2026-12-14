#!/usr/bin/env python3
"""Evidence tokenisation and claim↔figure/table/section support checks."""
from __future__ import annotations
import re

CJK_STOP = {"的", "了", "在", "是", "为", "和", "与", "及", "对", "中", "后", "可", "被", "将", "并", "其", "有", "或", "等", "我们", "本文", "一种", "一个"}


def tokens(text: str) -> set[str]:
    text = (text or "").lower()
    out = set()
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) == 1:
            if run not in CJK_STOP:
                out.add(run)
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in CJK_STOP:
                out.add(bg)
    out.update(re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text))
    return out


def overlap(a: str, b: str) -> int:
    return len(tokens(a) & tokens(b))


def section_at(paper: dict, line: int) -> dict | None:
    secs = sorted(paper.get("sections", []), key=lambda x: x["line"])
    cur = None
    for s in secs:
        if s["line"] <= line:
            cur = s
        else:
            break
    if cur is None:
        return None
    end = next((s["line"] - 1 for s in secs if s["line"] > cur["line"]), 10 ** 9)
    return {"title": cur["title"], "line": cur["line"], "end": end}


def ref_section(paper: dict, line: int) -> dict | None:
    sec = section_at(paper, line)
    if sec is None:
        return None
    return {"type": "section", "id": f"S{sec['line']}", "line": sec["line"],
            "quote": sec["title"]}


def ref_item(item: dict, typ: str) -> dict:
    return {"type": typ, "id": f"{'F' if typ == 'figure' else 'T'}{item['id']}",
            "line": item["line"], "quote": item["caption"]}


def item_lookup(paper: dict, ref: dict):
    if ref.get("type") == "figure":
        return next((f for f in paper.get("figures", [])
                     if f"F{f['id']}" == ref.get("id")), None)
    if ref.get("type") == "table":
        return next((t for t in paper.get("tables", [])
                     if f"T{t['id']}" == ref.get("id")), None)
    return None


def supports_claim(sentence: str, claim_line: int, ref: dict, paper: dict,
                   line_tol: int = 2) -> tuple[bool, float, str]:
    """A ref supports a claim only by section membership, caption overlap, or locality.

    No fixed slot or index is accepted here.
    """
    if ref.get("type") == "section":
        sec = section_at(paper, claim_line)
        if sec and ref.get("line") == sec["line"] and ref.get("id") == f"S{sec['line']}":
            return True, 1.0, "section"
        return False, 0.0, "section_mismatch"
    item = item_lookup(paper, ref)
    if item is None:
        return False, 0.0, "missing"
    score = float(overlap(sentence, item.get("caption", "")))
    csec = section_at(paper, claim_line)
    same_sec = bool(csec and item.get("section") == csec.get("title"))
    if score >= 1:
        return True, score, "caption_overlap"
    if same_sec and abs(claim_line - item["line"]) <= line_tol:
        return True, 0.0, "same_section_locality"
    return False, score, "no_caption_or_locality"
