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


# ---- 表格列数 ----------------------------------------------------------------

def count_columns(decl: str) -> int:
    """把 `tabular` 的列声明折算成列数。

    处理 `|c|c|`、`p{2cm}`、`m{1em}`、`@{}`、`>{\\bfseries}`、`*{3}{c}`。
    认不出的一律不计，宁可少报也不误报。
    """
    s = decl
    # *{3}{c} -> ccc
    for _ in range(4):
        s2 = re.sub(r"\*\{(\d+)\}\{([^{}]*)\}", lambda m: m.group(2) * int(m.group(1)), s)
        if s2 == s:
            break
        s = s2
    # 去掉参数型修饰：p{...} m{...} b{...} @{...} >{...} <{...}
    s = re.sub(r"[pmb]\s*\{[^{}]*\}", "C", s)
    s = re.sub(r"[@<>!]\s*\{[^{}]*\}", "", s)
    s = s.replace("|", "").replace(" ", "")
    return sum(1 for ch in s if ch in "lcrLCRXSP")


def check_tables(text: str) -> list[tuple[str, str]]:
    """表格每行的 `&` 数必须与列声明一致，否则编译报 "Extra alignment tab"。"""
    out: list[tuple[str, str]] = []
    for m in re.finditer(r"\\begin\{(tabular\*?|tabularx|longtable|array)\}", text):
        env = m.group(1)
        pos = m.end()
        # 可选位置参数 [t]/[b]
        if re.match(r"\s*\[[^\]]*\]", text[pos:]):
            pos += re.match(r"\s*\[[^\]]*\]", text[pos:]).end()
        args = []
        need = 2 if env == "tabularx" else 1
        for _ in range(need):
            mm = re.match(r"\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", text[pos:])
            if not mm:
                break
            args.append(mm.group(1))
            pos += mm.end()
        if len(args) < need:
            continue
        decl = args[-1]
        cols = count_columns(decl)
        if cols <= 0:
            continue
        end = text.find("\\end{%s}" % env, pos)
        if end < 0:
            continue
        body = text[pos:end]
        line_no = text[:pos].count("\n") + 1
        rows = re.split(r"\\\\(?:\s*\[[^\]]*\])?", body)
        for k, row in enumerate(rows):
            clean = re.sub(r"\\(?:multicolumn|multirow)\s*\{[^{}]*\}\s*\{[^{}]*\}\s*\{[^{}]*\}", "", row)
            clean = clean.replace("\\&", "").replace("\\\\", "")
            if not clean.strip():
                continue
            if re.search(r"\\(?:hline|toprule|midrule|bottomrule|cline|cmidrule|addlinespace)", clean):
                continue
            amp = clean.count("&")
            if amp == 0 and k == 0:
                continue  # 表头前的说明行
            if amp != cols - 1:
                snippet = " ".join(clean.split())[:48]
                out.append(("FAIL", "表格列数",
                            f"第 {line_no} 行起的 {env} 声明 {cols} 列，某行有 {amp} 个 `&`"
                            f"（应为 {cols - 1} 个）：`{snippet}`"))
                break
    return out


# ---- 公式编号与宏包顺序 ------------------------------------------------------

MATH_ENVS = ("equation", "equation*", "align", "align*", "gather", "gather*",
             "multline", "multline*", "eqnarray", "eqnarray*")


def check_math_labels(text: str) -> list[tuple[str, str]]:
    """带编号的公式最好有 \\label，否则无法被 \\eqref 引用（写论文时是硬伤）。"""
    out = []
    for env in MATH_ENVS:
        if env.endswith("*"):
            continue  # 带星号的不编号
        for m in re.finditer(r"\\begin\{%s\}(.*?)\\end\{%s\}" % (re.escape(env), re.escape(env)),
                             text, re.S):
            line_no = text[:m.start()].count("\n") + 1
            if "\\label{" not in m.group(1):
                out.append(("WARN", "公式编号",
                            f"第 {line_no} 行的 {env} 环境没有 \\label，正文无法用 \\eqref 引用它"))
    return out


def check_preamble_order(text: str) -> list[tuple[str, str]]:
    """题面点名的"宏包选择与加载顺序"：hyperref 太靠前、ctex 与 inputenc 同用都会真出错。"""
    out = []
    pkgs = [(m.group(1), m.start()) for m in
            re.finditer(r"\\usepackage(?:\[[^\]]*\])?\{([^}]*)\}", text)]
    names = [p for p, _ in pkgs for p in p.strip().split(",")]
    if "ctex" in names and "inputenc" in names:
        out.append(("FAIL", "宏包",
                    "ctex 与 inputenc 同时加载：XeLaTeX 下会报选项冲突，去掉 inputenc"))
    if "hyperref" in names:
        after = [n for n in names[names.index("hyperref") + 1:] if n in
                 ("cleveref", "glossaries", "bookmark")]
        strict_after = [n for n in names[names.index("hyperref") + 1:]
                        if n not in ("cleveref", "glossaries")]
        if strict_after:
            out.append(("WARN", "宏包",
                        f"hyperref 之后又加载了 {strict_after[:3]}：hyperref 一般应最后加载，"
                        "否则交叉引用可能失效"))
        if after:
            out.append(("WARN", "宏包",
                        f"{after[:3]} 需在 hyperref 之后加载，当前顺序正确"))
    if "fontspec" in names and "ctex" in names:
        if names.index("ctex") < names.index("fontspec"):
            out.append(("WARN", "宏包",
                        "ctex 在 fontspec 之前加载：字体设置可能被覆盖，建议 ctex 在后或统一用 ctex 的字体接口"))
    return out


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

    # 「改得对」相关的结构检查：表格列数、公式编号、宏包顺序
    for sev, cat, msg in check_tables(text):
        add(sev, cat, msg)
    for sev, cat, msg in check_math_labels(text):
        add(sev, cat, msg)
    for sev, cat, msg in check_preamble_order(text):
        add(sev, cat, msg)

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
