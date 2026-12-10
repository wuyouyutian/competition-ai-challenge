#!/usr/bin/env python3
"""三份材料逐条比对真值：步骤编号/顺序/类型/文本、边集合、missing。"""
from __future__ import annotations
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from parse_process import build  # noqa: E402

CASES = ["linear", "parallel", "loop"]


def main() -> int:
    rows, fails = [], 0
    for name in CASES:
        mat = os.path.join(ROOT, "examples", f"{name}.txt")
        truth = json.load(open(os.path.join(ROOT, "examples", "truth", f"{name}.json"), encoding="utf-8"))
        spec = build(open(mat, encoding="utf-8").read(), name)
        issues = []
        if len(spec["steps"]) != len(truth["steps"]):
            issues.append(f"步骤数 {len(spec['steps'])} != {len(truth['steps'])}")
        for got, want in zip(spec["steps"], truth["steps"]):
            for key in ("id", "order", "number", "kind"):
                if got.get(key) != want.get(key):
                    issues.append(f"{want['id']}.{key} {got.get(key)} != {want.get(key)}")
            if want["text_contains"] not in got["text"]:
                issues.append(f"{want['id']} 文本缺 {want['text_contains']}")
            if want["text_contains"] not in got["evidence"]["quote"]:
                issues.append(f"{want['id']} 证据片段不含 {want['text_contains']}")
        got_edges = {(e["from"], e["to"], e["kind"]) for e in spec["edges"]}
        want_edges = {tuple(e) for e in truth["edges"]}
        if got_edges != want_edges:
            issues.append(f"边不一致：缺 {sorted(want_edges - got_edges)} 多 {sorted(got_edges - want_edges)}")
        got_missing = {m["field"] for m in spec["missing"]}
        if got_missing != set(truth["missing_fields"]):
            issues.append(f"missing 不一致：{sorted(got_missing)} != {sorted(truth['missing_fields'])}")
        ok = not issues
        fails += 0 if ok else 1
        rows.append((name, len(spec["steps"]), len(spec["edges"]), "✓" if ok else "✗", issues))

    lines = ["# 解析层自测（三份材料逐条比对真值）", "",
             "| 材料 | 步骤 | 边 | 判定 | 问题 |", "|---|---|---|---|---|"]
    for name, ns, ne, mark, issues in rows:
        lines.append(f"| {name} | {ns} | {ne} | {mark} | {'；'.join(issues) if issues else '—'} |")
    lines += ["", f"结论：**{'PASS' if fails == 0 else 'FAIL'}**（{fails} 份未通过）", ""]
    open(os.path.join(HERE, "autotest.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
