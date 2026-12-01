#!/usr/bin/env python3
"""Static-check a LaTeX project before compiling.

Usage:
    python lint_tex.py main.tex --bib refs.bib -o lint_report.md [--strict]

Checks brace/environment balance, citation keys, labels/refs, figure files,
and required preamble commands.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path


def bib_keys(text: str) -> set[str]:
    return set(re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", text))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tex", type=Path)
    ap.add_argument("--bib", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--json", type=Path, help="同时写一份机器可读的检查摘要")
    args = ap.parse_args()

    text = args.tex.read_text(encoding="utf-8")
    root = args.tex.parent
    findings: list[tuple[str, str, str]] = []

    def add(sev: str, cat: str, msg: str) -> None:
        findings.append((sev, cat, msg))

    # braces, ignoring escaped ones
    depth = 0
    i = 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            i += 2
            continue
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth < 0:
                add("FAIL", "括号", "存在多余的右花括号")
                break
        i += 1
    if depth > 0:
        add("FAIL", "括号", f"花括号未闭合，差额 {depth}")

    begins = Counter(re.findall(r"\\begin\{([^}]+)\}", text))
    ends = Counter(re.findall(r"\\end\{([^}]+)\}", text))
    for env in sorted(set(begins) | set(ends)):
        if begins[env] != ends[env]:
            add("FAIL", "环境", f"环境 {env} 的 begin/end 数量不一致：{begins[env]}/{ends[env]}")

    for cmd in ("\\documentclass", "\\begin{document}", "\\end{document}"):
        if cmd not in text:
            add("FAIL", "结构", f"缺少 {cmd}")

    cite_keys: set[str] = set()
    for raw in re.findall(r"\\cite(?:\[[^\]]*\])*\{([^}]*)\}", text):
        cite_keys.update(k.strip() for k in raw.split(",") if k.strip())
    defined = bib_keys(args.bib.read_text(encoding="utf-8")) if args.bib and args.bib.exists() else set()
    if defined:
        missing = sorted(cite_keys - defined)
        if missing:
            add("FAIL", "引用", f"\\cite 的键未在 bib 中定义：{missing[:10]}")
        unused = sorted(defined - cite_keys)
        if unused:
            add("WARN", "引用", f"bib 条目未被引用：{unused[:10]}")
    elif cite_keys:
        if args.bib and args.bib.exists():
            add("WARN", "引用", f"bib 文件为空，无法校验 {len(cite_keys)} 个引用键")
        else:
            add("WARN", "引用", f"未提供 bib 文件，无法校验 {len(cite_keys)} 个引用键")

    labels = re.findall(r"\\label\{([^}]+)\}", text)
    refs = re.findall(r"\\(?:ref|eqref|pageref)\{([^}]+)\}", text)
    dup = [k for k, c in Counter(labels).items() if c > 1]
    if dup:
        add("FAIL", "交叉引用", f"重复 label：{dup[:8]}")
    dangling = sorted(set(refs) - set(labels))
    if dangling:
        add("FAIL", "交叉引用", f"\\ref 指向不存在的 label：{dangling[:8]}")

    figures = re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", text)
    missing_figs = [f for f in figures if not (root / f).exists()]
    if missing_figs:
        add("FAIL", "图片", f"图片文件不存在：{missing_figs[:8]}")

    if "\\bibliography{" not in text or "\\bibliographystyle{" not in text:
        add("WARN", "参考文献", "缺少 \\bibliography 或 \\bibliographystyle")

    counts = Counter(sev for sev, _, _ in findings)
    lines = [
        "# LaTeX 静态检查报告", "",
        f"文件：`{args.tex}`", "",
        f"结论：**{counts.get('FAIL', 0)} FAIL / {counts.get('WARN', 0)} WARN**", "",
        "| 级别 | 检查项 | 说明 |", "|---|---|---|",
    ]
    for sev, cat, msg in findings:
        lines.append(f"| {sev} | {cat} | {msg} |")
    if not findings:
        lines.append("| PASS | 全部 | 未发现问题 |")
    lines += ["", f"- 引用键：{len(cite_keys)} 个；label：{len(labels)} 个；图片：{len(figures)} 张。"]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    if args.json:
        summary = {
            "tex": str(args.tex),
            "bib": str(args.bib) if args.bib else None,
            "fail": counts.get("FAIL", 0),
            "warn": counts.get("WARN", 0),
            "findings": [{"severity": s_, "category": c_, "message": m_}
                         for s_, c_, m_ in findings],
            "cite_keys": len(cite_keys),
            "labels": len(labels),
            "figures": len(figures),
        }
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Lint -> {args.output} ({counts.get('FAIL',0)} FAIL / {counts.get('WARN',0)} WARN)")
    if args.strict and counts.get("FAIL", 0):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
