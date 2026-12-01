#!/usr/bin/env python3
"""Render a lightweight HTML preview of the Markdown source.

Usage:
    python render_preview.py draft.md -o preview.html

This is not a LaTeX substitute; it lets authors inspect structure before a TeX
engine is available.
"""

from __future__ import annotations

import argparse
import html
import re
from pathlib import Path


def inline(text: str) -> str:
    text = html.escape(text)
    text = re.sub(r"\[@([^\]]+)\]", r"<span class='cite'>[@\1]</span>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    args = ap.parse_args()

    blocks = []
    for line in args.input.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("### "):
            blocks.append(f"<h4>{inline(line[4:])}</h4>")
        elif line.startswith("## "):
            blocks.append(f"<h3>{inline(line[3:])}</h3>")
        elif line.startswith("# "):
            blocks.append(f"<h2>{inline(line[2:])}</h2>")
        elif line.startswith("- "):
            blocks.append(f"<li>{inline(line[2:])}</li>")
        else:
            blocks.append(f"<p>{inline(line)}</p>")

    doc = "\n".join([
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<title>LaTeX 写作预览</title><style>",
        "body{font-family:-apple-system,'Segoe UI','Microsoft YaHei',sans-serif;max-width:900px;margin:0 auto;padding:32px;color:#1f2937;background:#fbfcfe;line-height:1.8}",
        "h2{border-bottom:3px solid #2563eb;padding-bottom:8px}h3{color:#1d4ed8;margin-top:32px}",
        ".cite{background:#dbeafe;color:#1e40af;padding:1px 5px;border-radius:4px;font-size:13px}",
        "code{background:#eef2f7;padding:1px 4px;border-radius:3px}</style></head><body>",
        *blocks, "</body></html>",
    ])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(doc, encoding="utf-8")
    print(f"Preview -> {args.output}")


if __name__ == "__main__":
    main()
