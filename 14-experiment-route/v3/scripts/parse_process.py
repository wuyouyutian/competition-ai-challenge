#!/usr/bin/env python3
"""工艺描述 → 步骤结构（process_spec.json）。

只认材料写了的步骤与编号；关系不清就记 missing，不补连接、不补次数。
"""
from __future__ import annotations

import json
import re
import sys

from source_contract import attach_source_hash

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
PATTERNS = [
    (re.compile(r"^\s*([①-⑳])\s*(.+)$"), "circled"),
    (re.compile(r"^\s*(?:Step|STEP)\s*(\d+)\s*[:：.]?\s*(.+)$"), "step_en"),
    (re.compile(r"^\s*步骤\s*(\d+)\s*[:：.]?\s*(.+)$"), "step_zh"),
    (re.compile(r"^\s*(\d+)\s*[.、)]\s*(.+)$"), "arabic"),
]
PARALLEL = ("同时", "分别", "并行")
LOOP = ("重复", "直至", "返回第", "循环")
TERMINAL = ("达到", "完成", "结束", "终止")


def detect_kind(text: str) -> str:
    if any(w in text for w in LOOP):
        return "loop"
    if any(w in text for w in TERMINAL):
        return "terminal"
    if any(w in text for w in PARALLEL):
        return "parallel"
    return "normal"


def split_steps(text: str):
    lines = text.splitlines()
    steps, cur = [], None
    for i, raw in enumerate(lines, 1):
        m = None
        for pat, style in PATTERNS:
            m = pat.match(raw)
            if m:
                number, body, style_hit = m.group(1), m.group(2), style
                break
        if m:
            if cur:
                steps.append(cur)
            cur = {"number": number, "number_style": style_hit,
                   "text": body.strip(), "evidence": {"line": i, "quote": raw.strip()},
                   "lines": [i]}
        elif cur is not None and raw.strip():
            cur["text"] += " " + raw.strip()
            cur["evidence"]["quote"] += " " + raw.strip()
            cur["lines"].append(i)
    if cur:
        steps.append(cur)
    return steps


def build(text: str, case_id: str = "case") -> dict:
    steps = split_steps(text)
    lines = text.splitlines()
    for idx, s in enumerate(steps, 1):
        s["id"] = f"S{idx}"
        s["order"] = idx
        s["kind"] = detect_kind(s["text"])
        s["loop_count"] = None
        m = re.search(r"重复\s*(\d+)\s*次", s["text"])
        if m:
            s["loop_count"] = int(m.group(1))
        m = re.search(r"返回第\s*(\d+)\s*步", s["text"])
        s["loop_back_to"] = int(m.group(1)) if m else None

    def relation(a: dict, b: dict, kind: str) -> tuple[bool, str, int]:
        """Whether edge is explicit, full relation quote, and the line it belongs to."""
        if kind == "loop_back":
            return ("返回" in a["text"] or "循环" in a["text"] or "重复" in a["text"],
                    a["evidence"]["quote"], a["evidence"]["line"])
        if kind == "terminate":
            return (any(w in b["text"] for w in TERMINAL), b["evidence"]["quote"],
                    b["evidence"]["line"])
        if kind == "parallel":
            return (any(w in a["text"] for w in PARALLEL), a["evidence"]["quote"],
                    a["evidence"]["line"])
        connectors = ("然后", "随后", "接着", "之后", "再", "转入", "进入", "流入",
                      "送至")
        explicit = any(w in a["text"] or w in b["text"] for w in connectors)
        return (explicit, b["evidence"]["quote"], b["evidence"]["line"])

    edges = []
    for a, b in zip(steps, steps[1:]):
        if a["kind"] == "parallel" and b["kind"] == "parallel":
            continue                      # 并行成员之间不连线，各自连到汇合点
        kind = "parallel" if a["kind"] == "parallel" else "next"
        if b["kind"] == "terminal":
            kind = "terminate"
        explicit, quote, qline = relation(a, b, kind)
        edges.append({"from": a["id"], "to": b["id"], "kind": kind,
                      "explicit": explicit, "relation_quote": quote,
                      "source_span": {"line": qline, "quote": quote},
                      "evidence": {"line": qline, "quote": quote}})
    for i, s in enumerate(steps):
        if s["kind"] != "parallel":
            continue
        j = i
        while j < len(steps) and steps[j]["kind"] == "parallel":
            j += 1
        if j < len(steps):
            merge = steps[j]
            if not any(e["from"] == s["id"] and e["to"] == merge["id"] for e in edges):
                explicit, quote, qline = relation(s, merge, "parallel")
                edges.append({"from": s["id"], "to": merge["id"], "kind": "parallel",
                              "explicit": explicit, "relation_quote": quote,
                              "source_span": {"line": qline, "quote": quote},
                              "evidence": {"line": qline, "quote": quote}})
    for s in steps:
        if s["kind"] == "loop" and s["loop_back_to"]:
            target = next((t for t in steps if t["order"] == s["loop_back_to"]), None)
            if target:
                explicit, quote, qline = relation(s, target, "loop_back")
                edges.append({"from": s["id"], "to": target["id"], "kind": "loop_back",
                              "explicit": explicit, "relation_quote": quote,
                              "source_span": {"line": qline, "quote": quote},
                              "evidence": {"line": qline, "quote": quote}})

    missing = []
    if not steps:
        missing.append({"field": "steps", "reason": "未识别到编号步骤"})
    for s in steps:
        if s["kind"] == "loop" and s["loop_count"] is None and not s["loop_back_to"]:
            missing.append({"field": f"loop_count:{s['id']}", "reason": "写了循环但未给次数与返回目标"})
        if s["kind"] == "loop" and s["loop_back_to"] and not any(
                t["order"] == s["loop_back_to"] for t in steps):
            missing.append({"field": f"loop_target:{s['id']}",
                            "reason": f"返回第 {s['loop_back_to']} 步在材料中不存在"})
        if s["kind"] == "parallel" and s["order"] == len(steps):
            missing.append({"field": f"merge:{s['id']}", "reason": "并行步骤后未写汇合步骤"})
    for s in steps:
        s.setdefault("source_span", dict(s.get("evidence", {})))
        attach_source_hash(s)
    for e in edges:
        e.setdefault("source_span", dict(e.get("evidence", {})))
        attach_source_hash(e)
    spec = {
        "case_id": case_id,
        "source": {"chars": len(text), "lines": len(lines)},
        "steps": steps,
        "edges": edges,
        "missing": missing,
        "numbering": [{"id": s["id"], "number": s["number"], "style": s["number_style"]} for s in steps],
    }
    return spec


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("material")
    ap.add_argument("--out", default="process_spec.json")
    ap.add_argument("--case-id", default="case")
    a = ap.parse_args()
    spec = build(open(a.material, encoding="utf-8").read(), a.case_id)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=1)
    print(json.dumps({"steps": len(spec["steps"]), "edges": len(spec["edges"]),
                      "missing": len(spec["missing"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
