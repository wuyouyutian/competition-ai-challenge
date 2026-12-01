#!/usr/bin/env python3
"""Assemble agent-produced translations into aligned bilingual Markdown and HTML.

Usage:
    python build_bilingual.py --source chunks.json --translations translations.json \
        [--glossary glossary.json] -o bilingual.md [--html bilingual.html]

translations.json format:
    [{"chunk_id": "c001", "zh": "...", "notes": ["optional translator note"]}]
"""

from __future__ import annotations

import argparse
import html
import json
from collections import OrderedDict
from pathlib import Path


def md_cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, required=True)
    ap.add_argument("--translations", type=Path, required=True)
    ap.add_argument("--glossary", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--html", type=Path, help="Also write a standalone HTML version")
    args = ap.parse_args()

    data = json.loads(args.source.read_text(encoding="utf-8"))
    translations = json.loads(args.translations.read_text(encoding="utf-8"))
    by_id = {item["chunk_id"]: item for item in translations}
    glossary = {}
    if args.glossary:
        glossary = json.loads(args.glossary.read_text(encoding="utf-8"))

    grouped: OrderedDict[str, list[dict]] = OrderedDict()
    for chunk in data["chunks"]:
        grouped.setdefault(chunk["section"], []).append(chunk)

    title = data.get("title") or "文献翻译"
    lines = [
        f"# 文献翻译｜{title}",
        "",
        f"> 来源：`{data.get('source', '')}`  ",
        f"> 共 {len(data['chunks'])} 个翻译单元，已完成 {len(by_id)} 个。",
        "",
        "## 术语表",
        "",
        "| English | 中文 | 类型 | 备注 |",
        "|---|---|---|---|",
    ]
    for term in glossary.get("terms", []):
        zh = term.get("zh") or "（待补）"
        lines.append(f"| {md_cell(term['en'])} | {md_cell(zh)} | {md_cell(term.get('type',''))} | {md_cell(term.get('note',''))} |")
    lines += ["", "## 正文", ""]

    html_parts = [
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>文献翻译｜{html.escape(title)}</title>",
        "<style>body{font-family:-apple-system,'Segoe UI','Microsoft YaHei',sans-serif;max-width:980px;margin:0 auto;padding:32px;color:#1f2937;line-height:1.8;background:#fbfcfe}"
        "h1{font-size:26px;border-bottom:3px solid #2563eb;padding-bottom:10px}h2{margin-top:36px;color:#1d4ed8}"
        ".chunk{border:1px solid #dbe3ef;border-radius:10px;padding:16px 20px;margin:16px 0;background:#fff}"
        ".en{color:#64748b;font-size:14px;border-left:3px solid #cbd5e1;padding-left:12px;margin:8px 0}"
        ".zh{font-size:16px}.note{color:#b45309;font-size:13px;margin-top:10px}"
        "table{border-collapse:collapse;width:100%;font-size:14px}td,th{border:1px solid #dbe3ef;padding:6px 10px;text-align:left}"
        "th{background:#eff6ff}.meta{color:#64748b;font-size:13px}</style></head><body>",
        f"<h1>文献翻译｜{html.escape(title)}</h1>",
        f"<p class='meta'>来源：{html.escape(str(data.get('source','')))} ｜ 翻译单元 {len(data['chunks'])} 个</p>",
        "<h2>术语表</h2><table><tr><th>English</th><th>中文</th><th>类型</th><th>备注</th></tr>",
    ]
    for term in glossary.get("terms", []):
        html_parts.append(
            "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
                html.escape(str(term.get("en", ""))), html.escape(str(term.get("zh") or "（待补）")),
                html.escape(str(term.get("type", ""))), html.escape(str(term.get("note", ""))),
            )
        )
    html_parts.append("</table><h2>正文</h2>")

    for section, chunks in grouped.items():
        lines += [f"### {section}", ""]
        html_parts.append(f"<h2>{html.escape(section)}</h2>")
        for chunk in chunks:
            item = by_id.get(chunk["id"])
            if not item:
                lines += [f"#### {chunk['id']}（未翻译）", "", f"> {chunk['text']}", ""]
                html_parts.append(f"<div class='chunk'><b>{chunk['id']}（未翻译）</b><div class='en'>{html.escape(chunk['text'])}</div></div>")
                continue
            lines += [f"#### {chunk['id']}", "", "**原文**", "", f"> {chunk['text']}", "", "**译文**", "", item["zh"], ""]
            for note in item.get("notes", []):
                lines.append(f"> 译注：{note}")
            if item.get("notes"):
                lines.append("")
            notes_html = "".join(f"<div class='note'>译注：{html.escape(n)}</div>" for n in item.get("notes", []))
            html_parts.append(
                f"<div class='chunk'><b>{chunk['id']}</b><div class='en'>{html.escape(chunk['text'])}</div>"
                f"<div class='zh'>{html.escape(item['zh']).replace(chr(10), '<br>')}</div>{notes_html}</div>"
            )
    html_parts.append("</body></html>")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote bilingual Markdown -> {args.output}")
    if args.html:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text("\n".join(html_parts), encoding="utf-8")
        print(f"Wrote bilingual HTML -> {args.html}")


if __name__ == "__main__":
    main()
