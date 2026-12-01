#!/usr/bin/env python3
"""Extract readable blocks (sections, paragraphs, tables, formulas) from PDF/MD/TXT.

Usage:
    python doc_extract.py INPUT [-o blocks.json] [--max-chars 0] [--quiet]

PDF text extraction uses the first available backend:
    1) workbuddy-pdf CLI (md format)
    2) pdftotext -layout
    3) pypdf, if installed

No third-party package is required when a CLI backend is present.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CN_SECTION = (r"摘要|提要|关键词|引\s*言|前\s*言|绪\s*论|"
              r"材料与方法|材料和方法|实验(?:部分|方法)?|方\s*法|试验方法|"
              r"结\s*果(?:与分析)?|结果与讨论|分析与讨论|讨\s*论|结\s*论(?:与展望)?|"
              r"参考文献|致\s*谢|附\s*录|基金项目|作者简介")
EN_SECTION = (r"Abstract|Keywords|References|Acknowledg\w*|Appendix|Supplementary|"
              r"Conclusions?|Introduction|Background|Related\s+Work|"
              r"Materials?(?:\s+and\s+Methods?)?|Methods?|Methodology|Experiments?|"
              r"Results?(?:\s+and\s+Discussion)?|Discussion|Limitations?|Future\s+Work")
HEADING_RE = re.compile(
    r"^\s*(?:#{1,6}\s+"                                   # Markdown 标题
    r"|(?:\d+(?:\.\d+)*\.?|[一二三四五六七八九十]+[、.])\s*"   # 1 / 1.2 / 一、
    r"(?=[A-Z][A-Za-z]|[" + "\u4e00-\u9fff" + r"])"          # 后接英文或中文
    r"|(?:" + EN_SECTION + r")\s*[:：]?\s*$"                 # 纯英文节名
    r"|(?:" + CN_SECTION + r")\s*[:：]?\s*$"                 # 纯中文节名
    r"|(?:[A-Z][A-Z \-]{4,40})\s*$"                          # 全大写节名
    r")"
)
NOISE_RE = re.compile(
    r"(?:Contents lists available at|journal homepage|https?://doi\.org|"
    r"Received \d|\brxiv\b|©\s*\d{4}|All rights are reserved|J\.\s*\w+\s+et al\.|"
    r"N\.\s*\w+\s+et al\.\s*/|Corrosion Science(?: \d+)?$|Computer Coupling of Phase Diagrams)"
)
CAPTION_RE = re.compile(r"^\s*(?:Fig\.|Figure|Table\s*\d|[A-Z][a-z]+\.\s+\d)")
FORMULA_RE = re.compile(r"^[^\w]{0,4}[A-Za-z_εΦμ∂∇\u03c9][^A-Za-z]{0,40}=.{1,80}$")
SECTION_SKIP = {"references", "acknowledgements", "acknowledgments", "appendix", "supplementary"}


def run_cmd(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed ({proc.returncode}): {proc.stderr.strip()[:300]}")
    return proc.stdout


def pdf_to_text(pdf: Path) -> str:
    pdf_cli = shutil.which("workbuddy-pdf")
    if pdf_cli:
        for prefix in ([pdf_cli], ["sh", pdf_cli]):
            try:
                with tempfile.TemporaryDirectory() as td:
                    out = Path(td) / "doc.md"
                    run_cmd(prefix + [str(pdf), str(out), "-f", "md", "-q"])
                    return out.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "doc.txt"
            run_cmd([pdftotext, "-layout", str(pdf), str(out)])
            return out.read_text(encoding="utf-8", errors="replace")
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError:
        raise SystemExit(
            "PDF backend unavailable. Install one of: workbuddy-pdf CLI, pdftotext, pypdf."
        )
    reader = PdfReader(str(pdf))
    return "\n\n".join(page.extract_text() or "" for page in reader.pages)


def clean_line(line: str) -> str:
    line = line.replace("\u00a0", " ")
    line = re.sub(r"\\\[", "[", line).replace("\\]", "]")
    line = line.replace("\\*", "")
    line = re.sub(r"\s+", " ", line).strip()
    return line


def flush_paragraph(buf: list[str], blocks: list[dict], section: str, counter: list[int]) -> None:
    if not buf:
        return
    text = " ".join(buf).strip()
    # Repair words split by PDF column breaks: "compo sition" -> "composition"
    # is intentionally not attempted; the translator agent handles context-based repair.
    text = re.sub(r"(?<=\w)- (?=[a-z])", "-", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    if not text:
        return
    counter[0] += 1
    blocks.append(
        {"id": f"b{counter[0]:03d}", "type": "paragraph", "section": section, "text": text}
    )
    buf.clear()


def parse_text(text: str, start_page: int = 1) -> list[dict]:
    """把纯文本切成 blocks；block 带 page（按 \\f 分页计数，从 start_page 起）。"""
    blocks: list[dict] = []
    buf: list[str] = []
    section = "Front matter"
    counter = [0]
    pages = text.split("\f")
    for page_no, page_text in enumerate(pages, start=start_page):
        blocks_page = _parse_page(page_text, blocks, buf, section, counter, page_no)
        section = blocks_page
    return blocks


def _parse_page(page_text, blocks, buf, section, counter, page_no):
    for raw in page_text.splitlines():
        line = clean_line(raw)
        if not line:
            flush_paragraph(buf, blocks, section, counter)
            continue
        if line.startswith("<!--") or NOISE_RE.search(line) or re.fullmatch(r"\d{1,3}", line):
            flush_paragraph(buf, blocks, section, counter)
            continue
        heading_match = HEADING_RE.match(line)
        md_heading = line.startswith("#")
        author_like = (line.count(",") >= 2 or len(line) > 95 or line.rstrip().endswith(","))
        if heading_match and not (md_heading and author_like):
            flush_paragraph(buf, blocks, section, counter)
            heading = re.sub(r"^#{1,6}\s*", "", line).strip().rstrip(".")
            if heading:
                section = heading
                counter[0] += 1
                blocks.append(
                    {"id": f"b{counter[0]:03d}", "type": "heading", "section": section, "text": heading}
                )
            continue
        if md_heading and author_like:
            flush_paragraph(buf, blocks, section, counter)
            continue
        if section.split() and section.lower().split()[0] in SECTION_SKIP:
            continue
        if line.count("|") >= 2 or re.match(r"^\w[\w ]{1,30}\s+[\d.±]+\s+[\d.±]+", line):
            flush_paragraph(buf, blocks, section, counter)
            counter[0] += 1
            blocks.append({"id": f"b{counter[0]:03d}", "type": "table", "section": section, "text": line})
            continue
        if (CAPTION_RE.match(line) or FORMULA_RE.match(line)) and len(line) < 260:
            flush_paragraph(buf, blocks, section, counter)
            counter[0] += 1
            btype = "caption" if CAPTION_RE.match(line) else "formula"
            blocks.append({"id": f"b{counter[0]:03d}", "type": btype, "section": section, "text": line})
            continue
        buf.append(line)
    flush_paragraph(buf, blocks, section, counter)
    for b in blocks:
        b.setdefault("page", page_no)
    return section


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path)
    ap.add_argument("--max-chars", type=int, default=0, help="Truncate source text (0 = no limit)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    inp = args.input
    if not inp.exists():
        raise SystemExit(f"Input not found: {inp}")
    if inp.suffix.lower() in {".pdf"}:
        text = pdf_to_text(inp)
    else:
        text = inp.read_text(encoding="utf-8", errors="replace")
    if args.max_chars:
        text = text[: args.max_chars]
    blocks = parse_text(text)
    title = next((b["text"] for b in blocks if b["type"] == "heading"), inp.stem)
    result = {
        "source": str(inp.resolve()),
        "title": title,
        "blocks": blocks,
        "stats": {
            "blocks": len(blocks),
            "characters": sum(len(b["text"]) for b in blocks),
            "sections": len({b["section"] for b in blocks}),
        },
    }
    out = args.output or inp.with_suffix(".blocks.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.quiet:
        print(f"Extracted {len(blocks)} blocks / {result['stats']['characters']} chars -> {out}")


if __name__ == "__main__":
    main()
