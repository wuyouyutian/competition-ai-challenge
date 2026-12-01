#!/usr/bin/env python3
"""Validate graph.json structure and evidence quality; write a Markdown report.

New checks for the two-paper corpus:
  - FAIL if a substantive node/edge lacks source_id or paragraph_id.
  - WARN if a substantive node/edge lacks an original quote.
  - WARN if a node carries sources from two papers but no merge_basis.
  - PASS/WARN over cross-paper over-merge heuristics (same generic term mapped
    to one node across two papers with no merge_basis).

Usage:
    python validate_graph.py graph.json -o validation.md [--strict]
Exit code 1 with --strict when any FAIL is present.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

VALID_TYPES = {
    "材料", "方法", "现象", "性能", "指标", "概念", "作者", "文献", "机构",
    "任务", "结论", "其他",
}
VALID_RELATIONS = {
    "使用", "表征", "导致", "提升", "降低", "关联", "组成", "测量", "提出",
    "比较", "适用于", "优于", "支持", "矛盾",
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--json", type=Path, help="同时写一份机器可读的校验摘要")
    args = ap.parse_args()
    graph = json.loads(args.input.read_text(encoding="utf-8"))
    nodes, edges = graph.get("nodes", []), graph.get("edges", [])
    ids = {n.get("id") for n in nodes}
    findings: list[tuple[str, str, str]] = []

    def add(sev: str, check: str, detail: str) -> None:
        findings.append((sev, check, detail))

    if not nodes:
        add("FAIL", "规模", "图谱为空：没有节点")
    if not edges:
        add("FAIL", "规模", "图谱为空：没有关系")
    bad_type = [n.get("name") for n in nodes if n.get("type") not in VALID_TYPES]
    if bad_type:
        add("WARN", "节点类型", f"非标准类型：{bad_type[:10]}")
    bad_rel = [e.get("type") for e in edges if e.get("type") not in VALID_RELATIONS]
    if bad_rel:
        add("WARN", "关系类型", f"非标准类型：{sorted(set(bad_rel))[:10]}")
    dangling = [e.get("id") for e in edges if e.get("source") not in ids or e.get("target") not in ids]
    if dangling:
        add("FAIL", "结构", f"悬空关系：{dangling[:10]}")
    missing_name = [n.get("id") for n in nodes if not n.get("name")]
    if missing_name:
        add("FAIL", "结构", f"节点缺少名称：{missing_name[:10]}")

    # --- evidence locator checks (source_id / paragraph_id / quote) ---
    no_src = [n.get("id") for n in nodes if n.get("sources") and not all(s.get("source_id") for s in n["sources"])]
    if no_src:
        add("FAIL", "来源定位", f"节点缺少 source_id：{no_src[:10]}")
    no_pid = [n.get("id") for n in nodes if n.get("sources") and not all(s.get("paragraph_id") for s in n["sources"])]
    if no_pid:
        add("FAIL", "来源定位", f"节点缺少 paragraph_id：{no_pid[:10]}")
    no_quote = [n.get("id") for n in nodes if n.get("sources") and not all(s.get("quote") for s in n["sources"])]
    if no_quote:
        add("WARN", "来源定位", f"节点缺少原文短引：{no_quote[:10]}")

    edge_no_src = [e.get("id") for e in edges if not e.get("source_id")]
    if edge_no_src:
        add("FAIL", "来源定位", f"关系缺少 source_id：{edge_no_src[:10]}")
    edge_no_pid = [e.get("id") for e in edges if not e.get("paragraph_id")]
    if edge_no_pid:
        add("FAIL", "来源定位", f"关系缺少 paragraph_id：{edge_no_pid[:10]}")
    edge_no_quote = [e.get("id") for e in edges if not (e.get("quote") or e.get("evidence"))]
    if edge_no_quote:
        add("WARN", "来源定位", f"关系缺少原文短引：{edge_no_quote[:10]}")

    # --- cross-paper merge checks ---
    cross_paper_no_basis = []
    for n in nodes:
        doc_ids = {s.get("source_id") for s in n.get("sources", []) if s.get("source_id")}
        if len(doc_ids) >= 2 and not (n.get("merge_basis") or n.get("merged_from")):
            cross_paper_no_basis.append(n.get("name"))
    if cross_paper_no_basis:
        add("WARN", "跨篇合并", f"跨两篇来源但未记录合并依据：{cross_paper_no_basis[:10]}")

    no_evidence = [e.get("id") for e in edges if not e.get("evidence")]
    if no_evidence:
        add("WARN", "证据", f"{len(no_evidence)}/{len(edges)} 条关系无原文证据")
    low_conf = [e.get("id") for e in edges if float(e.get("confidence", 0)) < 0.5]
    if low_conf:
        add("WARN", "置信度", f"{len(low_conf)} 条关系置信度低于 0.5")
    isolated = [n.get("name") for n in nodes if not n.get("degree", 0)]
    if isolated:
        add("WARN", "连通性", f"孤立节点（建议删除或补充关系）：{isolated[:10]}")
    duplicates = [name for name, c in Counter(n.get("name") for n in nodes).items() if c > 1]
    if duplicates:
        add("FAIL", "去重", f"重复节点名：{duplicates[:10]}")
    pair_counts = Counter((e.get("source"), e.get("target"), e.get("type")) for e in edges)
    dup_edges = [k for k, c in pair_counts.items() if c > 1]
    if dup_edges:
        add("WARN", "去重", f"重复关系 {len(dup_edges)} 组")

    counts = Counter(sev for sev, _, _ in findings)
    lines = [
        "# 知识图谱校验报告", "",
        f"节点 {len(nodes)} 个，关系 {len(edges)} 条。",
        f"结论：**{counts.get('FAIL', 0)} FAIL / {counts.get('WARN', 0)} WARN**", "",
        "| 级别 | 检查项 | 说明 |", "|---|---|---|",
    ]
    if not findings:
        lines.append("| PASS | 全部 | 结构、证据与跨篇合并检查通过 |")
    for sev, check, detail in findings:
        lines.append(f"| {sev} | {check} | {detail.replace('|', '\\|')} |")
    lines += ["", "统计：", f"- 节点类型：{graph.get('stats', {}).get('node_types', {})}",
              f"- 关系类型：{graph.get('stats', {}).get('relation_types', {})}"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    print(f"Validation -> {args.output} ({counts.get('FAIL',0)} FAIL / {counts.get('WARN',0)} WARN)")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({
            "nodes": len(nodes), "edges": len(edges),
            "fail": counts.get("FAIL", 0), "warn": counts.get("WARN", 0),
            "findings": [{"severity": sev, "check": chk, "detail": det}
                         for sev, chk, det in findings],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.strict and counts.get("FAIL", 0):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
