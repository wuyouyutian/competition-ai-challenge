#!/usr/bin/env python3
"""Write a change record for one case run.

The runtime contract asks every result to carry "honest status, sources,
uncertainty and change records". This script produces that last part: what the
input material was, what the pipeline did to it, whether the delivered .tex
differs from an input .tex, and how the static check / compile ended.

Usage:
    python make_change_report.py --source draft.md --tex work/main.tex \
        --lint work/lint.json --compile work/compile.json -o work/change_report.md
    # 修稿场景：给出原始 .tex，额外输出 unified diff
    python make_change_report.py --source old/main.tex --baseline old/main.tex \
        --tex work/main.tex -o work/change_report.md
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path


def sha256_of(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except Exception:
        return None


def load_json(path: Path | None, default):
    if not path or not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def tex_stats(text: str) -> dict:
    return {
        "sections": len(re.findall(r"\\section\*?\{", text)),
        "citations": len(re.findall(r"\\cite[a-zA-Z]*\{", text)),
        "cite_keys": sorted({k.strip() for m in re.findall(r"\\cite[a-zA-Z]*\{([^}]*)\}", text)
                             for k in m.split(",") if k.strip()}),
        "tables": len(re.findall(r"\\begin\{tabular\}", text)),
        "figures": len(re.findall(r"\\includegraphics", text)),
        "equations": len(re.findall(r"\\begin\{(?:equation|align)\}", text)),
        "chars": len(text),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, required=True, help="案例输入材料")
    ap.add_argument("--tex", type=Path, help="交付的 .tex")
    ap.add_argument("--baseline", type=Path, help="修稿前的原始 .tex（给出则输出 diff）")
    ap.add_argument("--lint", type=Path)
    ap.add_argument("--compile", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    args = ap.parse_args()

    src = args.source
    lines = ["# 修改记录", ""]
    lines += [f"- 生成时间：{datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')}",
              f"- 输入材料：`{src.name}`（{src.stat().st_size} 字节，sha256 `{sha256_of(src)}`）"]
    if args.tex and args.tex.exists():
        lines.append(f"- 交付源码：`{args.tex.name}`（sha256 `{sha256_of(args.tex)}`）")
    lines.append("")

    # ---- 1. 改了什么 ----
    lines += ["## 1. 改了什么", ""]
    if args.baseline and args.tex and args.baseline.exists():
        old = args.baseline.read_text(encoding="utf-8", errors="replace").splitlines()
        new = args.tex.read_text(encoding="utf-8", errors="replace").splitlines()
        diff = list(difflib.unified_diff(old, new, fromfile=args.baseline.name,
                                         tofile=args.tex.name, lineterm=""))
        added = sum(1 for d in diff if d.startswith("+") and not d.startswith("+++"))
        removed = sum(1 for d in diff if d.startswith("-") and not d.startswith("---"))
        if not diff:
            lines += ["正文与原始 `.tex` 完全一致：本次未改动内容，只做了检查与编译。", ""]
        else:
            lines += [f"相对原始 `.tex`：新增 {added} 行、删除 {removed} 行。", "",
                      "```diff", *diff[:200], "```", ""]
    elif args.tex and args.tex.exists():
        stats = tex_stats(args.tex.read_text(encoding="utf-8", errors="replace"))
        lines += ["输入是 Markdown/PDF/DOCX 草稿，正文由转换器生成，因此不提供逐句 diff；"
                  "结构层面的对应关系如下：", "",
                  "| 项 | 数量 |", "|---|---|",
                  f"| 章节 `\\section` | {stats['sections']} |",
                  f"| 引用 `\\cite` | {stats['citations']}（键：{', '.join(stats['cite_keys']) or '无'}） |",
                  f"| 表格 `tabular` | {stats['tables']} |",
                  f"| 图 `\\includegraphics` | {stats['figures']} |",
                  f"| 公式环境 | {stats['equations']} |",
                  f"| 正文字符数 | {stats['chars']} |", "",
                  "转换规则见 `references/conversion_rules.md`：标题层级、`[@key]`→`\\cite`、"
                  "Markdown 表格→`tabular`+`booktabs`、特殊字符转义。"]
    else:
        lines += ["未生成 `.tex`，本次没有可记录的源码改动。", ""]

    # ---- 2. 检查结果 ----
    lint = load_json(args.lint, None)
    comp = load_json(args.compile, None)
    lines += ["## 2. 检查与编译结果", ""]
    if lint:
        lines += [f"- 静态检查：{lint.get('fail', 0)} FAIL / {lint.get('warn', 0)} WARN；"
                  f"引用键 {lint.get('cite_keys', 0)} 个、label {lint.get('labels', 0)} 个、"
                  f"图片 {lint.get('figures', 0)} 张"]
        for f in (lint.get("findings") or [])[:20]:
            lines.append(f"  - {f.get('severity')}｜{f.get('category')}：{f.get('message')}")
    else:
        lines.append("- 静态检查：未运行")
    if comp:
        lines += [f"- 编译：`{comp.get('state')}`（引擎 {comp.get('engine') or '无'}，"
                  f"文献工具 {comp.get('bib_tool') or '未用'}，遍数 {comp.get('passes', 0)}，"
                  f"PDF {'有' if comp.get('pdf') else '无'}）"]
        if comp.get("undefined_citations"):
            lines.append(f"  - 未解析引用：{', '.join(comp['undefined_citations'])}")
        if comp.get("undefined_refs"):
            lines.append(f"  - 未定义交叉引用：{', '.join(comp['undefined_refs'])}")
    else:
        lines.append("- 编译：未运行")
    lines += ["", "## 3. 人工确认项", ""]
    needs = []
    if lint and lint.get("fail"):
        needs.append(f"{lint['fail']} 项静态检查 FAIL 需修")
    if comp and comp.get("undefined_citations"):
        needs.append("未解析引用需补 `.bib` 条目")
    if comp and comp.get("state") in ("ENGINE_NOT_FOUND", "FAILED", "PARTIAL"):
        needs.append("编译未达 SUCCESS，需在有 TeX 引擎的环境复编并核对版式")
    lines += ([f"- {n}" for n in needs] or ["- 无需人工确认项（静态检查 0 FAIL 且编译 SUCCESS）"])
    lines.append("")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    print(f"Change report -> {args.output}")


if __name__ == "__main__":
    main()
