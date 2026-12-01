#!/usr/bin/env python3
"""Build a before/after polishing report with metrics, typed edit log and guard result.

Usage:
    python build_report.py --before before.json --after polished_report.json \
        --changelog changelog.json -o 润色报告.md [--html 润色报告.html] \
        [--glossary glossary.json] [--guard guard.json] \
        [--original draft.txt --polished 润色稿.txt]

Sections
  1 overview       language, issue counts, edits by modification type
  2 issue diff     before/after issue counts by severity and category
  3 text metrics   sentence length, passive ratio
  4 glossary       term families and the canonical form chosen from the draft
  5 edit log       #, type, location (paragraph / offset), before, after, reason
  6 context        surrounding text for each edit, so a reviewer can judge it
  7 guard          protected-change findings (numbers, citations, hedges, negation)
  8 bilingual      paragraph-aligned original vs polished text (when both given)
  9 failures       edits that could not be applied
 10 notes
"""

from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path


def md_escape(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def clip(text: str, limit: int = 90) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--before", type=Path, required=True)
    ap.add_argument("--after", type=Path, required=True)
    ap.add_argument("--changelog", type=Path, required=True)
    ap.add_argument("--glossary", type=Path)
    ap.add_argument("--guard", type=Path)
    ap.add_argument("--original", type=Path, help="original draft, for the bilingual section")
    ap.add_argument("--polished", type=Path, help="polished text, for the bilingual section")
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--html", type=Path)
    args = ap.parse_args()

    before = json.loads(args.before.read_text(encoding="utf-8"))
    after = json.loads(args.after.read_text(encoding="utf-8"))
    changelog = json.loads(args.changelog.read_text(encoding="utf-8"))
    glossary = json.loads(args.glossary.read_text(encoding="utf-8")) if args.glossary and args.glossary.exists() else None
    guard = json.loads(args.guard.read_text(encoding="utf-8")) if args.guard and args.guard.exists() else None
    if guard is None and isinstance(changelog.get("guard"), dict):
        guard = {"summary": changelog["guard"], "edits": []}

    b, a = before["summary"], after["summary"]
    changes = changelog.get("changes", [])
    keys = sorted(set(b.get("by_severity", {})) | set(a.get("by_severity", {})))
    categories = sorted(set(b.get("by_category", {})) | set(a.get("by_category", {})))
    by_type = changelog.get("by_type") or {}
    guard_summary = (guard or {}).get("summary", {}) if guard else {}

    lines = [
        "# 学术语言润色报告", "",
        f"语言：{before.get('lang', 'unknown')} ｜ 原文问题 {b.get('total', 0)} 项 → 润色后 {a.get('total', 0)} 项 ｜ "
        f"修改 {changelog.get('applied', 0)}/{changelog.get('requested', 0)} 条 ｜ "
        f"语义守卫 {guard_summary.get('FAIL', 0)} FAIL / {guard_summary.get('WARN', 0)} WARN",
        "",
    ]
    if by_type:
        lines += ["修改类型分布：" + "、".join(f"{k} {v}" for k, v in sorted(by_type.items(), key=lambda kv: -kv[1])), ""]

    lines += ["## 1. 问题数量对比", "", "| 级别 | 润色前 | 润色后 | 变化 |", "|---|---:|---:|---:|"]
    for key in keys:
        bv, av = b.get("by_severity", {}).get(key, 0), a.get("by_severity", {}).get(key, 0)
        lines.append(f"| {key} | {bv} | {av} | {av - bv:+d} |")
    lines += ["", "| 类别 | 润色前 | 润色后 |", "|---|---:|---:|"]
    for cat in categories:
        lines.append(f"| {cat} | {b.get('by_category', {}).get(cat, 0)} | {a.get('by_category', {}).get(cat, 0)} |")

    metric_keys = ["avg_sentence_words", "avg_sentence_chars", "passive_ratio", "sentences"]
    lines += ["", "## 2. 文本指标", "", "| 指标 | 润色前 | 润色后 |", "|---|---:|---:|"]
    for key in metric_keys:
        if key in b or key in a:
            lines.append(f"| {key} | {b.get(key, '-')} | {a.get(key, '-')} |")

    if glossary and glossary.get("terms"):
        lines += ["", "## 3. 术语表", "",
                  f"共 {glossary.get('stats', {}).get('terms', len(glossary['terms']))} 条术语，"
                  f"其中 {glossary.get('stats', {}).get('with_variants', 0)} 条存在多种写法。", "",
                  "| 概念 | 类型 | 规范写法 | 其他写法（次数） | 处理原则 |", "|---|---|---|---|---|"]
        for term in glossary["terms"]:
            variants = "、".join(f"{v.get('form')}×{v.get('count')}" for v in term.get("variants", [])) or "—"
            lines.append(f"| {md_escape(term.get('concept', ''))} | {md_escape(term.get('kind', ''))} | "
                         f"{md_escape(term.get('canonical', ''))} | {md_escape(variants)} | "
                         f"{md_escape(term.get('note', ''))} |")
        section = 4
    else:
        section = 3

    lines += ["", f"## {section}. 修改清单", "",
              f"共请求 {changelog.get('requested', 0)} 项，成功应用 {changelog.get('applied', 0)} 项，"
              f"失败 {changelog.get('failed', 0)} 项。", "",
              "| # | 类型 | 位置 | 修改前 | 修改后 | 理由 |", "|---|---|---|---|---|---|"]
    for idx, change in enumerate(changes, start=1):
        loc = f"段{change.get('paragraph', '?')}·偏移{change.get('offset', '?')}"
        lines.append(
            f"| {idx} | {md_escape(change.get('type') or '未标注')} | {loc} | "
            f"{md_escape(clip(change.get('old', '')))} | {md_escape(clip(change.get('new', '')))} | "
            f"{md_escape(change.get('reason', ''))} |"
        )

    if changes:
        lines += ["", f"## {section + 1}. 上下文对照", ""]
        for idx, change in enumerate(changes, start=1):
            lines.append(f"**{idx}. {md_escape(change.get('id', ''))}**")
            lines.append(f"- 修改前：{md_escape(clip(change.get('before_context', ''), 160))}")
            lines.append(f"- 修改后：{md_escape(clip(change.get('after_context', ''), 160))}")
            lines.append("")
        section += 1

    if guard:
        lines += ["", f"## {section + 1}. 语义守卫（数值/单位/引文/图表指向/限定强度/否定范围）", ""]
        if not guard.get("edits"):
            lines.append(f"守卫汇总：{guard_summary.get('FAIL', 0)} FAIL / {guard_summary.get('WARN', 0)} WARN。")
        else:
            lines += ["| 编辑 | 级别 | 类别 | 说明 |", "|---|---|---|---|"]
            for item in guard.get("edits", []):
                for finding in item.get("findings", []):
                    lines.append(f"| {md_escape(item.get('id', ''))} | {finding.get('severity')} | "
                                 f"{finding.get('class')} | {md_escape(finding.get('detail', ''))} |")
            if not any(i.get("findings") for i in guard.get("edits", [])):
                lines.append("| — | PASS | 全部 | 未发现受保护的语义变更 |")
        section += 1

    bilingual = None
    if args.original and args.polished and args.original.exists() and args.polished.exists():
        src = paragraphs(args.original.read_text(encoding="utf-8", errors="replace"))
        dst = paragraphs(args.polished.read_text(encoding="utf-8", errors="replace"))
        if src and len(src) == len(dst):
            bilingual = list(zip(src, dst))
            lines += ["", f"## {section + 1}. 双语/逐段对照", "", "| 段 | 原文 | 润色后 |", "|---|---|---|"]
            for i, (s, d) in enumerate(bilingual, start=1):
                lines.append(f"| {i} | {md_escape(clip(s, 120))} | {md_escape(clip(d, 120))} |")
            section += 1

    if changelog.get("failures"):
        lines += ["", f"## {section + 1}. 未应用的修改", ""]
        for fail in changelog["failures"]:
            lines.append(f"- `{md_escape(clip(fail.get('old', '')))}`：{md_escape(fail.get('error', ''))}")
        section += 1

    lines += [
        "", f"## {section + 1}. 口径说明", "",
        "- 自动检测覆盖句式长度、冗词、语体、逻辑连接、术语一致性与格式；语义准确性仍需人工复核。",
        "- 指标变化只是辅助证据，报告结论以修改清单、上下文与语义守卫结果为准。",
        "- 位置为段落序号与原文字符偏移，可据此回到原文核对该处是否该改。",
    ]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    print(f"Polish report -> {args.output}")

    if args.html:
        parts = [
            "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>",
            "<meta name='viewport' content='width=device-width,initial-scale=1'><title>学术语言润色报告</title>",
            "<style>body{font-family:-apple-system,'Segoe UI','Microsoft YaHei',sans-serif;max-width:960px;margin:0 auto;padding:30px;color:#1f2937;line-height:1.8;background:#fbfcfe}"
            "h1{border-bottom:3px solid #2563eb;padding-bottom:10px}h2{margin-top:32px;color:#1d4ed8}"
            "table{border-collapse:collapse;width:100%;font-size:14px}td,th{border:1px solid #dbe3ef;padding:7px 10px;text-align:left;vertical-align:top}th{background:#eff6ff}"
            ".ok{color:#059669}.warn{color:#d97706}.fail{color:#dc2626;font-weight:600}</style></head><body>",
            f"<h1>学术语言润色报告</h1><p>语言：{html.escape(before.get('lang',''))} ｜ 问题 {b.get('total',0)} → {a.get('total',0)} ｜ "
            f"修改 {changelog.get('applied',0)}/{changelog.get('requested',0)} ｜ 守卫 "
            f"<span class='fail'>{guard_summary.get('FAIL',0)} FAIL</span> / {guard_summary.get('WARN',0)} WARN</p>",
            "<h2>问题数量对比</h2><table><tr><th>级别</th><th>前</th><th>后</th><th>变化</th></tr>",
        ]
        for key in keys:
            bv, av = b.get("by_severity", {}).get(key, 0), a.get("by_severity", {}).get(key, 0)
            parts.append(f"<tr><td>{html.escape(key)}</td><td>{bv}</td><td>{av}</td>"
                         f"<td class='{'ok' if av<bv else 'warn'}'>{av-bv:+d}</td></tr>")
        parts.append("</table><h2>修改清单</h2><table><tr><th>#</th><th>类型</th><th>位置</th><th>修改前</th><th>修改后</th><th>理由</th></tr>")
        for idx, change in enumerate(changes, start=1):
            loc = f"段{change.get('paragraph','?')}·偏移{change.get('offset','?')}"
            parts.append("<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
                idx, html.escape(str(change.get("type") or "未标注")), html.escape(loc),
                html.escape(clip(change.get("old", ""))), html.escape(clip(change.get("new", ""))),
                html.escape(str(change.get("reason", "")))))
        parts.append("</table>")
        if guard and guard.get("edits"):
            parts.append("<h2>语义守卫</h2><table><tr><th>编辑</th><th>级别</th><th>类别</th><th>说明</th></tr>")
            for item in guard.get("edits", []):
                for finding in item.get("findings", []):
                    cls = "fail" if finding.get("severity") == "FAIL" else "warn"
                    parts.append(f"<tr><td>{html.escape(str(item.get('id','')))}</td>"
                                 f"<td class='{cls}'>{html.escape(finding.get('severity',''))}</td>"
                                 f"<td>{html.escape(finding.get('class',''))}</td>"
                                 f"<td>{html.escape(finding.get('detail',''))}</td></tr>")
            parts.append("</table>")
        parts.append("</body></html>")
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text("\n".join(parts), encoding="utf-8")
        print(f"Polish HTML -> {args.html}")


if __name__ == "__main__":
    main()
