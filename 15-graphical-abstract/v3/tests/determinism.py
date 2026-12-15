#!/usr/bin/env python3
"""三份材料各跑两遍：pass 数、SVG 字节级一致性、是否触发缩放。"""
from __future__ import annotations
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from build_ga import build  # noqa: E402
from parse_ga import parse  # noqa: E402
from verify_ga import check  # noqa: E402

CASES = ["full", "missing_conclusion", "ambiguous_unit"]


def main() -> int:
    rows, fails = [], 0
    for name in CASES:
        text = open(os.path.join(ROOT, "examples", f"{name}.txt"), encoding="utf-8").read()
        spec = parse(text, name)
        a = build(spec)
        b = build(spec)
        identical = a["svg"] == b["svg"]
        chk = check(spec, a["svg"], a["meta"], text, b["svg"])
        npass = sum(1 for c in chk if c["status"] == "pass")
        nfail = len(chk) - npass
        fails += 0 if nfail == 0 else 1
        rows.append((name, npass, nfail, identical, a["meta"]["scale"]))
        os.makedirs(os.path.join(ROOT, "examples", "out"), exist_ok=True)
        open(os.path.join(ROOT, "examples", "out", f"{name}.svg"), "w", encoding="utf-8").write(a["svg"])
        open(os.path.join(ROOT, "examples", "out", f"{name}.md"), "w", encoding="utf-8").write(
            "\n".join(f"| {c['id']} | {c['status']} | {c['detail']} |" for c in chk))

    lines = ["# 图形摘要渲染与确定性自测", "",
             "| 材料 | 通过 | FAIL | 两次 SVG 一致 | 缩放 |", "|---|---|---|---|---|"]
    for name, p, f, ident, scale in rows:
        lines.append(f"| {name} | {p} | {f} | {'是' if ident else '否'} | {scale} |")
    lines += ["", f"结论：**{'PASS' if fails == 0 else 'FAIL'}**", ""]
    open(os.path.join(HERE, "determinism.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
