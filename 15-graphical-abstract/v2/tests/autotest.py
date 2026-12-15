#!/usr/bin/env python3
"""三份材料逐条比对：四要素顺序、missing、数值状态、逐字证据、确定性。"""
from __future__ import annotations
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from parse_ga import parse  # noqa: E402

CASES = ["full", "missing_conclusion", "ambiguous_unit"]


def main() -> int:
    rows, fails = [], 0
    for name in CASES:
        text = open(os.path.join(ROOT, "examples", f"{name}.txt"), encoding="utf-8").read()
        truth = json.load(open(os.path.join(ROOT, "examples", "truth", f"{name}.json"), encoding="utf-8"))
        spec = parse(text, name)
        issues = []
        roles = [p["role"] for p in spec["panels"]]
        if roles != truth["panels"]:
            issues.append(f"面板顺序 {roles}")
        got_missing = [m["field"] for m in spec["missing"]]
        if got_missing != truth["missing"]:
            issues.append(f"missing {got_missing}")
        for p in spec["panels"]:
            if p["missing"]:
                continue
            if p["point"] not in text:
                issues.append(f"{p['id']} 要点非原文")
            for v in p["values"]:
                if v["raw"] not in text:
                    issues.append(f"{p['id']} 数值 {v['raw']} 不在原文")
        fvals = next(p for p in spec["panels"] if p["role"] == "finding")["values"]
        got_vals = [[str(v["value"]).rstrip("0").rstrip(".") if v["value"] % 1 else str(int(v["value"])),
                     v["unit"], v["status"]] for v in fvals]
        want = truth["values"]["finding"]
        if len(got_vals) != len(want):
            issues.append(f"finding 数值数 {len(got_vals)} != {len(want)}")
        else:
            for g, w in zip(got_vals, want):
                if g[0] != w[0] or g[1] != w[1] or g[2] != w[2]:
                    issues.append(f"数值 {g} != {w}")
        again = parse(text, name)
        if json.dumps(spec, ensure_ascii=False, sort_keys=True) != json.dumps(again, ensure_ascii=False, sort_keys=True):
            issues.append("两次解析结果不一致")
        ok = not issues
        fails += 0 if ok else 1
        rows.append((name, len(spec["panels"]), "✓" if ok else "✗", issues))

    lines = ["# 图形摘要解析层自测", "",
             "| 材料 | 面板 | 判定 | 问题 |", "|---|---|---|---|"]
    for name, np_, mark, issues in rows:
        lines.append(f"| {name} | {np_} | {mark} | {'；'.join(issues) if issues else '—'} |")
    lines += ["", f"结论：**{'PASS' if fails == 0 else 'FAIL'}**（{fails} 份未通过）", ""]
    open(os.path.join(HERE, "autotest.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
