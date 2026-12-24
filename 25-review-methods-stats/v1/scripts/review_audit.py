#!/usr/bin/env python3
"""Deterministic methods/statistics manuscript auditor for challenge-9e7302fd.

Usage:
    review_audit.py <case.json> <task.md> <output_dir>
    review_audit.py <input_dir> <output_dir>

The script never uses the network and never invents source text or statistics.
Every finding is anchored to a sentence or table cell extracted from the input
materials. Missing/unreadable material becomes a pending-review item, not a
fabricated defect.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET


CHALLENGE_ID = "challenge-9e7302fd"
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_RULES_PATH = SCRIPT_DIR.parent / "rules" / "review_rules.json"

SEVERITY_ORDER = {"critical": 4, "major": 3, "moderate": 2, "minor": 1, "suggestion": 0}
DEFECT_ORDER = {"error": 3, "norm_issue": 2, "insufficient_evidence": 1, "suggestion": 0}


# ---------------------------------------------------------------------------
# Basic helpers
# ---------------------------------------------------------------------------

def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value if value is not None else "")).lower()
    text = text.replace("μ", "u").replace("µ", "u")
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text)


def _norm_ws(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value if value is not None else ""))
    text = text.replace("μ", "u").replace("µ", "u").replace("−", "-").replace("–", "-")
    return re.sub(r"\s+", " ", text).strip().lower()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        out = float(value)
        return out if math.isfinite(out) else None
    text = str(value).strip().replace(",", "").replace("−", "-")
    if not text:
        return None
    match = re.search(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", text)
    if not match:
        return None
    try:
        out = float(match.group(0))
    except Exception:
        return None
    return out if math.isfinite(out) else None


def _detect_language(text: str) -> str:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return "zh" if cjk >= max(12, latin * 0.18) else "en"


def _pick_lang(mapping: dict[str, str] | str | None, lang: str) -> str:
    if mapping is None:
        return ""
    if isinstance(mapping, str):
        return mapping
    return str(mapping.get(lang) or mapping.get("en") or mapping.get("zh") or "")


def _flatten_json(value: Any, prefix: str = "", out: dict[str, Any] | None = None) -> dict[str, Any]:
    if out is None:
        out = {}
    if isinstance(value, dict):
        for key, item in value.items():
            nk = _norm(key)
            full = prefix + nk
            out[full] = item
            if isinstance(item, dict):
                _flatten_json(item, full, out)
    return out


def _find_flat(flat: dict[str, Any], aliases: list[str] | tuple[str, ...]) -> Any:
    for alias in aliases:
        key = _norm(alias)
        if key in flat and flat[key] is not None:
            return flat[key]
    return None


def _safe_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    try:
        return json.dumps(value, ensure_ascii=False)
    except Exception:
        return str(value)


# ---------------------------------------------------------------------------
# Source parsing
# ---------------------------------------------------------------------------

def _looks_like_heading(line: str) -> bool:
    text = line.strip()
    if not text:
        return False
    if re.match(r"^#{1,6}\s+\S", text):
        return True
    if re.match(r"^\d+(?:\.\d+)*[.)]?\s+[A-ZA-Z\u4e00-\u9fff][^.!?。！？]{1,70}$", text):
        return True
    low = text.lower().strip("*_ ")
    known = {
        "abstract", "summary", "introduction", "background", "methods", "method",
        "materials and methods", "materials", "study design", "participants",
        "statistical analysis", "statistics", "results", "discussion", "conclusion",
        "conclusions", "limitations", "references", "reference", "bibliography",
        "supplementary", "supplementary material", "ethics statement", "funding",
        "data availability", "摘要", "引言", "背景", "方法", "材料与方法", "研究对象与方法",
        "统计分析", "结果", "讨论", "结论", "局限", "局限性", "参考文献", "伦理",
    }
    if low in known:
        return True
    if len(text) <= 80 and text.isupper() and len(re.findall(r"[A-Z]", text)) >= 3:
        return True
    # Chinese numbered section headings.
    if re.match(r"^(?:第?[一二三四五六七八九十]+[章节]|[（(]?[一二三四五六七八九十]+[）)])、?\s*\S{2,30}$", text):
        return True
    return False


def _clean_heading(line: str) -> str:
    text = line.strip().strip("*_ ")
    text = re.sub(r"^#{1,6}\s*", "", text)
    return text.strip(" #")


def _sentence_split(paragraph: str) -> list[str]:
    """Split into sentence-like exact substrings while keeping source spans."""
    text = str(paragraph).strip()
    if not text:
        return []
    # Protect common abbreviations from a naive period split.
    protected = text
    # Protect decimals (0.012) and common abbreviations from sentence splitting.
    protected = re.sub(r"(\d)\.(\d)", lambda m: m.group(1) + "\u0001" + m.group(2), protected)
    for abbr in ("et al.", "e.g.", "i.e.", "Fig.", "Figs.", "Table.", "No.", "vs.", "Dr.", "Prof."):
        protected = protected.replace(abbr, abbr.replace(".", "\u0001"))
    pieces = []
    start = 0
    # ASCII sentence punctuation requires whitespace (or end) before a new sentence;
    # Chinese full stops can directly precede Chinese characters.
    boundary = re.compile(r"(?:[!?]+(?=\s+[A-Z\u4e00-\u9fff0-9(（]|\s*$)|\.(?=\s+[A-Z\u4e00-\u9fff0-9(（]|\s*$)|[。！？]+)")
    for match in boundary.finditer(protected):
        end = match.end()
        chunk = protected[start:end]
        if chunk.strip():
            pieces.append(chunk.replace("\u0001", ".").strip())
        start = end
    tail = protected[start:]
    if tail.strip():
        pieces.append(tail.replace("\u0001", ".").strip())
    # Very long chunks without punctuation are split at newlines/semicolons.
    out: list[str] = []
    for piece in pieces:
        if len(piece) > 800:
            for sub in re.split(r"(?<=[;；])\s+|\n+", piece):
                if sub.strip():
                    out.append(sub.strip())
        else:
            out.append(piece)
    return out


def _parse_tables_in_text(lines: list[str]) -> list[dict[str, Any]]:
    tables = []
    i = 0
    while i < len(lines):
        if "|" in lines[i] and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1] or ""):
            header_cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
            rows = []
            j = i + 2
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                if len(cells) >= 2:
                    rows.append(cells)
                j += 1
            if rows:
                tables.append({"header": header_cells, "rows": rows})
            i = j
        else:
            i += 1
    return tables


def _blocks_from_text(text: str, source_id: str, rel_path: str,
                      page: int | None = None, page_offset: int = 0) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse text into blocks and sentence-level spans with stable locators."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    tables = _parse_tables_in_text(lines)
    blocks: list[dict[str, Any]] = []
    section = ""
    paragraph_no = 0
    table_captions: dict[int, str] = {}
    current_table_rows: list[list[str]] = []
    current_table_header: list[str] = []
    line_idx = 0
    while line_idx < len(lines):
        line = lines[line_idx]
        stripped = line.strip()
        if not stripped:
            line_idx += 1
            continue
        if _looks_like_heading(stripped):
            section = _clean_heading(stripped)
            paragraph_no = 0
            blocks.append({
                "type": "heading", "text": stripped, "source": source_id,
                "file": rel_path, "page": page, "section": section,
                "paragraph": None, "line": page_offset + line_idx + 1,
            })
            line_idx += 1
            continue
        # Markdown pipe table block: keep row-level spans for table audits.
        if "|" in stripped and line_idx + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}", lines[line_idx + 1] or ""):
            header = [c.strip() for c in stripped.strip().strip("|").split("|")]
            rows = []
            j = line_idx + 2
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                if len(cells) >= 2:
                    rows.append(cells)
                j += 1
            table_id = f"table_{len([b for b in blocks if b.get('type') == 'table']) + 1}"
            # Attach a preceding caption if it names a table.
            caption = None
            for prev in reversed(blocks[-3:]):
                m = re.search(r"(?i)\bTable\s*([0-9]+[A-Za-z]?)\b|表\s*([0-9]+)", prev.get("text", ""))
                if m:
                    caption = m.group(0)
                    table_id = f"Table {m.group(1) or m.group(2)}"
                    break
            blocks.append({
                "type": "table", "text": "\n".join([" | ".join(header)] + [" | ".join(r) for r in rows]),
                "source": source_id, "file": rel_path, "page": page, "section": section,
                "paragraph": None, "line": page_offset + line_idx + 1,
                "table_id": table_id, "caption": caption, "header": header, "rows": rows,
            })
            line_idx = j
            continue
        # Accumulate a paragraph until blank line, heading, or markdown table.
        para_lines = []
        start_line = line_idx
        while line_idx < len(lines):
            cur = lines[line_idx]
            if not cur.strip():
                break
            if para_lines and _looks_like_heading(cur.strip()):
                break
            if "|" in cur and line_idx + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}", lines[line_idx + 1] or ""):
                break
            para_lines.append(cur.strip())
            line_idx += 1
        paragraph_no += 1
        para_text = " ".join(para_lines).strip()
        if not para_text:
            continue
        block = {
            "type": "paragraph", "text": para_text, "source": source_id,
            "file": rel_path, "page": page, "section": section,
            "paragraph": paragraph_no, "line": page_offset + start_line + 1,
        }
        blocks.append(block)
    return blocks, tables


def _extract_pdf_pages(path: Path) -> tuple[list[str] | None, str, list[str]]:
    notes: list[str] = []
    # 1) PyMuPDF
    try:
        import fitz  # type: ignore
        doc = fitz.open(str(path))
        pages = [page.get_text("text") or "" for page in doc]
        if any(p.strip() for p in pages):
            return pages, "pymupdf", notes
        notes.append("pymupdf returned no text layer")
    except Exception as exc:
        notes.append(f"pymupdf unavailable/failed: {type(exc).__name__}")
    # 2) pdfplumber
    try:
        import pdfplumber  # type: ignore
        pages = []
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                pages.append(page.extract_text() or "")
        if any(p.strip() for p in pages):
            return pages, "pdfplumber", notes
        notes.append("pdfplumber returned no text layer")
    except Exception as exc:
        notes.append(f"pdfplumber unavailable/failed: {type(exc).__name__}")
    # 3) pypdf
    try:
        from pypdf import PdfReader  # type: ignore
        reader = PdfReader(str(path))
        pages = [(page.extract_text() or "") for page in reader.pages]
        if any(p.strip() for p in pages):
            return pages, "pypdf", notes
        notes.append("pypdf returned no text layer")
    except Exception as exc:
        notes.append(f"pypdf unavailable/failed: {type(exc).__name__}")
    # 4) pdftotext binary
    exe = shutil.which("pdftotext")
    if exe:
        try:
            proc = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True, text=True, timeout=60)
            if proc.returncode == 0 and proc.stdout.strip():
                pages = proc.stdout.split("\f")
                return pages, "pdftotext", notes
            notes.append("pdftotext returned no text")
        except Exception as exc:
            notes.append(f"pdftotext failed: {type(exc).__name__}")
    return None, "unreadable", notes


def _extract_docx_blocks(path: Path, source_id: str, rel: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str, list[str]]:
    notes: list[str] = []
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml")
        root = ET.fromstring(xml)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paras = []
        for p in root.findall(".//w:p", ns):
            texts = [t.text or "" for t in p.findall(".//w:t", ns)]
            if texts:
                paras.append("".join(texts))
        blocks, tables = _blocks_from_text("\n\n".join(paras), source_id, rel, page=None)
        return blocks, tables, "docx-xml", notes
    except Exception as exc:
        notes.append(f"docx parse failed: {type(exc).__name__}")
        return [], [], "unreadable", notes


def _extract_text_file(path: Path) -> tuple[str | None, str]:
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=encoding), encoding
        except Exception:
            continue
    return None, "unreadable"


def _collect_inline_materials(case_data: Any) -> list[tuple[str, str]]:
    """Collect long manuscript-like strings embedded directly in case.json."""
    out: list[tuple[str, str]] = []
    skip_keys = {"task", "instruction", "instructions", "output_contract", "contract", "rubric", "prompt"}
    def walk(obj: Any, key_path: str = ""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                nk = _norm(k)
                if nk in skip_keys:
                    continue
                walk(v, f"{key_path}.{k}" if key_path else str(k))
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, f"{key_path}[{i}]")
        elif isinstance(obj, str):
            low = _norm(key_path)
            text = obj.strip()
            if len(text) >= 250 and any(tok in low for tok in (
                    "text", "content", "manuscript", "paper", "article", "abstract",
                    "methods", "results", "discussion", "body", "fulltext", "full_text", "正文", "论文", "手稿")):
                # Looks like a path rather than manuscript text.
                if not re.fullmatch(r"[^\n]{1,260}\.(pdf|txt|md|docx|tex|json|csv)", text, flags=re.I):
                    out.append((key_path, text))
    walk(case_data)
    return out


def _resolve_candidate_files(case_data: Any, input_dir: Path, ignore: set[Path],
                                ignore_dirs: set[Path] | None = None) -> list[Path]:
    files: list[Path] = []
    seen: set[str] = set()
    supported = {".pdf", ".txt", ".md", ".markdown", ".tex", ".docx", ".json", ".csv", ".tsv"}
    ignore_dirs = ignore_dirs or set()

    def add(path: Path):
        try:
            resolved = path.resolve()
        except Exception:
            resolved = path
        if resolved in ignore or not resolved.exists() or not resolved.is_file():
            return
        if any(resolved == d or resolved.is_relative_to(d) for d in ignore_dirs):
            return
        if resolved.suffix.lower() not in supported:
            return
        key = str(resolved)
        if key not in seen:
            seen.add(key)
            files.append(resolved)

    for p in sorted(input_dir.rglob("*")):
        if any(part.startswith(".") for part in p.parts):
            continue
        add(p)

    def walk(obj: Any):
        if isinstance(obj, dict):
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
        elif isinstance(obj, str):
            text = obj.strip()
            if 3 <= len(text) <= 400 and re.search(r"\.(pdf|txt|md|markdown|tex|docx|json|csv|tsv)$", text, flags=re.I):
                candidate = (input_dir / text)
                if candidate.exists():
                    add(candidate)
                else:
                    candidate = (input_dir.parent / text)
                    if candidate.exists():
                        add(candidate)
    walk(case_data)
    return files


def _load_sources(case_data: Any, case_path: Path, task_path: Path,
                  out_dir: Path | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Return (source documents with blocks/sentences, source records, notes)."""
    input_dir = case_path.parent
    ignore = {case_path.resolve(), task_path.resolve() if task_path.exists() else Path("/__none__")}
    ignore_dirs: set[Path] = set()
    if out_dir is not None:
        try:
            ignore_dirs.add(out_dir.resolve())
        except Exception:
            pass
    # Never ingest a previously produced output directory if it sits under input_dir.
    try:
        for sub in input_dir.iterdir():
            if not sub.is_dir():
                continue
            low = sub.name.lower()
            if low in ("out", "output") or (sub / "result.json").exists():
                ignore_dirs.add(sub.resolve())
    except Exception:
        pass
    source_records: list[dict[str, Any]] = []
    documents: list[dict[str, Any]] = []
    notes: list[str] = []
    doc_counter = 0

    def add_document(source_id: str, rel: str, path: Path | None, blocks: list[dict[str, Any]],
                     method: str, status: str, extra: dict[str, Any] | None = None):
        nonlocal doc_counter
        doc_counter += 1
        # Build sentence spans.
        sentences = []
        for block in blocks:
            if block.get("type") != "paragraph":
                continue
            for s_idx, sentence in enumerate(_sentence_split(block["text"]), start=1):
                sentences.append({
                    "source": source_id,
                    "file": block.get("file", rel),
                    "page": block.get("page"),
                    "section": block.get("section", ""),
                    "paragraph": block.get("paragraph"),
                    "sentence": s_idx,
                    "line": block.get("line"),
                    "text": sentence,
                    "norm": _norm_ws(sentence),
                    "key": f"{source_id}:p{block.get('page')}:b{block.get('paragraph')}:l{block.get('line')}:s{s_idx}",
                })
        doc = {
            "id": source_id, "rel": rel, "path": str(path) if path else None,
            "blocks": blocks, "sentences": sentences, "method": method, "status": status,
            "chars": sum(len(b.get("text", "")) for b in blocks),
            "tables": [b for b in blocks if b.get("type") == "table"],
        }
        if extra:
            doc.update(extra)
        documents.append(doc)
        rec = {
            "file": rel,
            "path": str(path) if path else None,
            "kind": "document",
            "method": method,
            "status": status,
            "blocks": len(blocks),
            "sentences": len(sentences),
            "chars": doc["chars"],
        }
        if path and path.exists():
            rec["sha256"] = _sha256(path)
        source_records.append(rec)

    # Inline manuscript-like text from case.json.
    for idx, (key_path, text) in enumerate(_collect_inline_materials(case_data), start=1):
        blocks, _ = _blocks_from_text(text, f"inline_{idx}", f"case.json:{key_path}")
        add_document(f"inline_{idx}", f"case.json:{key_path}", None, blocks, "case-inline", "readable",
                     {"inline_key": key_path})

    files = _resolve_candidate_files(case_data, input_dir, ignore, ignore_dirs)
    for file_index, path in enumerate(files, start=1):
        rel = str(path.relative_to(input_dir)) if path.is_relative_to(input_dir) else path.name
        suffix = path.suffix.lower()
        source_id = f"doc_{file_index}"
        if suffix == ".pdf":
            pages, method, pdf_notes = _extract_pdf_pages(path)
            if pages is None or not any(p.strip() for p in pages):
                add_document(source_id, rel, path, [], method, "unreadable", {"notes": pdf_notes})
                notes.append(f"{rel}: PDF text layer unreadable or scanned; OCR not available in this script")
            else:
                blocks: list[dict[str, Any]] = []
                for p_idx, page_text in enumerate(pages, start=1):
                    page_blocks, _ = _blocks_from_text(page_text, source_id, rel, page=p_idx, page_offset=0)
                    blocks.extend(page_blocks)
                add_document(source_id, rel, path, blocks, method, "readable",
                             {"pages": len(pages), "notes": pdf_notes})
        elif suffix == ".docx":
            blocks, _tables, method, docx_notes = _extract_docx_blocks(path, source_id, rel)
            add_document(source_id, rel, path, blocks, method, "readable" if blocks else "unreadable",
                         {"notes": docx_notes})
            if not blocks:
                notes.append(f"{rel}: DOCX text extraction failed")
        else:
            text, encoding = _extract_text_file(path)
            if text is None:
                add_document(source_id, rel, path, [], "unreadable", "unreadable")
                notes.append(f"{rel}: text could not be decoded")
            elif suffix == ".json":
                # JSON attachments can hold tables or supplementary text.
                try:
                    obj = json.loads(text)
                    texts: list[str] = []
                    def collect(o: Any):
                        if isinstance(o, str) and len(o.strip()) > 20:
                            texts.append(o)
                        elif isinstance(o, dict):
                            for vv in o.values():
                                collect(vv)
                        elif isinstance(o, list):
                            for vv in o:
                                collect(vv)
                    collect(obj)
                    joined = "\n\n".join(texts) if texts else text
                except Exception:
                    joined = text
                blocks, _ = _blocks_from_text(joined, source_id, rel)
                add_document(source_id, rel, path, blocks, "json-text", "readable" if joined.strip() else "unreadable",
                             {"encoding": encoding})
            else:
                blocks, _ = _blocks_from_text(text, source_id, rel)
                add_document(source_id, rel, path, blocks, "text", "readable" if text.strip() else "unreadable",
                             {"encoding": encoding, "length": len(text)})
    return documents, source_records, notes


# ---------------------------------------------------------------------------
# Document index and matching
# ---------------------------------------------------------------------------

class Index:
    def __init__(self, docs: list[dict[str, Any]], rules: dict[str, Any]):
        self.docs = docs
        self.rules = rules
        self.terms: dict[str, list[str]] = rules.get("terms", {})
        self.sentences: list[dict[str, Any]] = []
        self.blocks: list[dict[str, Any]] = []
        for d in docs:
            self.blocks.extend(d.get("blocks", []))
            for s in d.get("sentences", []):
                s["_doc"] = d
                self.sentences.append(s)
        self.tables = [b for b in self.blocks if b.get("type") == "table"]
        self.all_text = "\n".join(s["text"] for s in self.sentences)
        self.norm_all = _norm_ws(self.all_text)
        self.readable_docs = [d for d in docs if d.get("sentences")]
        self.has_text = any(s["text"].strip() for s in self.sentences)

    def group_terms(self, group: str) -> list[str]:
        if group in self.terms:
            return [str(x) for x in self.terms[group]]
        virtual = {
            "multiple_adjustment": ["bonferroni", "holm", "tukey", "false discovery", "fdr", "multiple comparison correction", "multiple testing correction", "多重比较校正", "多重检验校正", "bonferroni", "fdr", "holm"],
            "repeated_model": ["mixed model", "mixed-effects", "mixed effects", "repeated measures anova", "repeated-measure anova", "generalized estimating equation", "gee", "paired t-test", "paired t test", "linear mixed", "混合模型", "重复测量方差分析", "广义估计方程", "配对t检验"],
            "test_statistic": ["t(", "t (", "f(", "f (", "χ2", "χ²", "chi-square =", "chi square =", "r =", "r=", "or =", "or=", "rr =", "rr=", "hr =", "hr=", "β =", "beta =", "coefficient", "test statistic", "degrees of freedom", "df =", "统计量", "自由度", "系数"],
            "abstract": ["abstract", "摘要"],
            "p_value": [],
            "inexact_p": [],
        }
        return virtual.get(group, [])

    def has_group(self, group: str, text: str | None = None) -> bool:
        source = self.norm_all if text is None else _norm_ws(text)
        if group == "p_value":
            return bool(re.search(r"(?<![a-z0-9])p\s*(?:[=<>≤≥]|value)\s*[-+]?\d*\.?\d+", source) or re.search(r"p\s*[<>=]\s*0?\.\d+", source) or "p值" in source)
        if group == "inexact_p":
            return bool(re.search(r"(?<![a-z0-9])p\s*[<>≤≥]\s*0?\.0*5\b", source) or re.search(r"p\s*[<>]\s*0?\.01\b", source))
        terms = self.group_terms(group)
        for term in terms:
            nt = _norm_ws(term)
            if not nt:
                continue
            if re.search(r"[\u4e00-\u9fff]", nt):
                if nt in source:
                    return True
            else:
                left = r"(?<![a-z0-9])" if nt[:1].isalnum() else ""
                right = r"(?![a-z0-9])" if nt[-1:].isalnum() else ""
                if re.search(left + re.escape(nt) + right, source):
                    return True
        return False

    def find_sentences(self, groups: list[str] | str, limit: int | None = None,
                       sections: tuple[str, ...] | None = None,
                       exclude_sections: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        if isinstance(groups, str):
            groups = [groups]
        out = []
        for s in self.sentences:
            sec = _norm_ws(s.get("section", ""))
            if sections and not any(sec_term in sec for sec_term in sections):
                continue
            if exclude_sections and any(sec_term in sec for sec_term in exclude_sections):
                continue
            if any(self.has_group(g, s["text"]) for g in groups):
                out.append(s)
                if limit and len(out) >= limit:
                    break
        return out

    def first_sentence(self, groups: list[str] | str, prefer: tuple[str, ...] = ()) -> dict[str, Any] | None:
        matches = self.find_sentences(groups)
        if not matches:
            return None
        if prefer:
            for s in matches:
                sec = _norm_ws(s.get("section", ""))
                if any(p in sec for p in prefer):
                    return s
        return matches[0]

    def section_sentences(self, section_terms: tuple[str, ...]) -> list[dict[str, Any]]:
        return [s for s in self.sentences if any(t in _norm_ws(s.get("section", "")) for t in section_terms)]

    def paper_sentence(self, groups: list[str] | str) -> dict[str, Any] | None:
        return self.first_sentence(groups, prefer=("abstract", "summary", "methods", "method", "results", "discussion", "conclusion", "摘要", "方法", "结果", "讨论", "结论"))


# ---------------------------------------------------------------------------
# Findings and numeric verification
# ---------------------------------------------------------------------------

class Auditor:
    def __init__(self, idx: Index, lang: str):
        self.idx = idx
        self.lang = lang
        self.findings: list[dict[str, Any]] = []
        self.pending: list[dict[str, Any]] = []
        self._seen: set[tuple[str, str, str]] = set()
        self.additional_notes: list[str] = []

    def t(self, zh: str, en: str) -> str:
        return zh if self.lang == "zh" else en

    def _loc(self, s: dict[str, Any], quote: str) -> dict[str, Any]:
        return {
            "file": s.get("file"),
            "page": s.get("page"),
            "section": s.get("section") or None,
            "paragraph": s.get("paragraph"),
            "sentence": s.get("sentence"),
            "line": s.get("line"),
            "quote": quote,
        }

    def add(self, rule_id: str, check_facet: str, review_facet: str,
            defect_type: str, severity: str, sentence: dict[str, Any] | None,
            title: str, description: str, recommendation: str,
            quote: str | None = None, evidence_sentences: list[dict[str, Any]] | None = None,
            status: str = "confirmed", confidence: str = "medium",
            extra: dict[str, Any] | None = None) -> dict[str, Any] | None:
        if sentence is None:
            return None
        quote_text = (quote if quote is not None else sentence.get("text", "")).strip()
        if not quote_text:
            return None
        # Ensure the quote is genuinely present in its source sentence.
        if _norm_ws(quote_text) not in _norm_ws(sentence.get("text", "")):
            # Fall back to the exact source sentence; never emit an invented quote.
            quote_text = sentence.get("text", "").strip()
        key = (rule_id, str(sentence.get("key")), _norm_ws(quote_text)[:120])
        if key in self._seen:
            return None
        self._seen.add(key)
        evidence = []
        for ev in (evidence_sentences or [])[:4]:
            ev_quote = ev.get("text", "").strip()
            if ev_quote:
                evidence.append({"location": self._loc(ev, ev_quote), "quote": ev_quote})
        # Include the primary source as evidence when explicit extra evidence is absent.
        if not evidence:
            evidence.append({"location": self._loc(sentence, quote_text), "quote": quote_text})
        finding = {
            "id": f"F{len(self.findings) + 1:03d}",
            "rule_id": rule_id,
            "check_facet": check_facet,
            "review_facet": review_facet,
            "check_dimension": check_facet,
            "review_dimension": review_facet,
            "defect_type": defect_type,
            "type": defect_type,
            "severity": severity,
            "title": title,
            "description": description,
            "location": self._loc(sentence, quote_text),
            "quote": quote_text,
            "evidence": evidence,
            "rationale": description,
            "recommendation": recommendation,
            "confidence": confidence,
            "status": status,
            "needs_review": status == "needs_review",
        }
        if extra:
            finding.update(extra)
        self.findings.append(finding)
        return finding

    def pending_item(self, reason: str, kind: str = "pending_review",
                     sentence: dict[str, Any] | None = None,
                     detail: str | None = None) -> None:
        item = {"type": kind, "reason": reason, "detail": detail or reason}
        if sentence is not None:
            item["location"] = self._loc(sentence, sentence.get("text", "").strip())
            item["quote"] = sentence.get("text", "").strip()
        self.pending.append(item)


def _extract_numeric_mentions(idx: Index) -> dict[str, Any]:
    """Collect p values, CI, fractions/percentages, total-N statements, tables."""
    p_values = []
    ci_values = []
    fractions = []
    total_n = []
    numeric_sentences = []
    for s in idx.sentences:
        text = s["text"]
        if not re.search(r"\d", text):
            continue
        numeric_sentences.append(s)
        for m in re.finditer(r"(?i)(?<![a-z0-9])p\s*([=<>≤≥])\s*(\d*\.?\d+(?:[eE][-+]?\d+)?)", text):
            op, val = m.group(1), _num(m.group(2))
            if val is not None:
                p_values.append({"sentence": s, "op": op, "value": val, "raw": m.group(0)})
        for m in re.finditer(r"(?i)(?:95\s*%\s*)?CI\s*[:=]?\s*[\[\(]?\s*(-?\d+(?:\.\d+)?)\s*(?:to|,|–|-|~)\s*(-?\d+(?:\.\d+)?)", text):
            lo, hi = _num(m.group(1)), _num(m.group(2))
            if lo is not None and hi is not None:
                ci_values.append({"sentence": s, "low": lo, "high": hi, "raw": m.group(0)})
        for m in re.finditer(r"(\d+(?:\.\d+)?)\s*/\s*(\d+)\s*[\(（]\s*(\d+(?:\.\d+)?)\s*%\s*[\)）]", text):
            a, b, pct = _num(m.group(1)), _num(m.group(2)), _num(m.group(3))
            if a is not None and b and pct is not None:
                fractions.append({"sentence": s, "num": a, "den": b, "pct": pct, "raw": m.group(0)})
        for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%\s*[\(（]\s*(\d+)\s*/\s*(\d+)\s*[\)）]", text):
            pct, a, b = _num(m.group(1)), _num(m.group(2)), _num(m.group(3))
            if a is not None and b and pct is not None:
                fractions.append({"sentence": s, "num": a, "den": b, "pct": pct, "raw": m.group(0)})
        # Explicit total N statements (English and Chinese).
        patterns = [
            r"(?i)(?:total\s+of|a\s+total\s+of|in\s+total|finally|ultimately|enrolled|included|recruited|analy[sz]ed)\s+(\d+)\s+(?:participants|patients|subjects|volunteers|women|men|children|adults|individuals|cases|samples|mice|rats|animals)\b",
            r"(?i)(\d+)\s+(?:participants|patients|subjects|volunteers|women|men|children|adults|individuals|cases|samples|mice|rats|animals)\s+(?:were|was)\s+(?:enrolled|included|recruited|analy[sz]ed|randomi[sz]ed|assigned)\b",
            r"(?:共|总共|合计|最终|实际)?纳入\s*(\d+)\s*(?:例|名|位|只|份)?",
            r"(\d+)\s*(?:例|名|位)\s*(?:患者|受试者|参与者|志愿者|研究对象|病例)",
        ]
        for pattern in patterns:
            for m in re.finditer(pattern, text):
                val = _num(m.group(1))
                if val is not None:
                    low = _norm_ws(text)
                    role = "actual"
                    if any(k in low for k in ("planned", "target", "required", "estimated", "计划", "预计", "目标", "需要")):
                        role = "planned"
                    if any(k in low for k in ("lost", "excluded", "dropped", "withdrawal", "失访", "剔除", "脱落", "退出")):
                        role = "excluded"
                    total_n.append({"sentence": s, "value": int(round(val)), "raw": m.group(0), "role": role})
                    break
    return {
        "p_values": p_values, "ci_values": ci_values, "fractions": fractions,
        "total_n": total_n, "numeric_sentences": numeric_sentences,
    }


def _check_numeric(au: Auditor, nums: dict[str, Any]) -> None:
    lang = au.lang
    idx = au.idx
    # Invalid p values.
    for item in nums["p_values"]:
        val = item["value"]
        if val < 0 or val > 1 or item["raw"].lower().replace(" ", "") in ("p=0.000", "p=0.0000"):
            au.add(
                "stats_p_invalid", "results_reporting", "statistical_reporting",
                "error", "major", item["sentence"],
                au.t("报告了不可能的 p 值", "Impossible p-value reported"),
                au.t(f"报告值“{item['raw']}”超出 p 值范围 [0,1] 或写法无效。",
                     f"Reported value “{item['raw']}” is outside [0,1] or is not a valid p-value."),
                au.t("核对原始统计输出并更正 p 值；极小 p 值建议写为 p<0.001，不要把 0.000 当作精确值。",
                     "Check the original statistical output and correct the p-value; report very small values as p<0.001 rather than 0.000."),
                quote=item["raw"], confidence="high",
            )
    # Confidence interval inversion.
    for item in nums["ci_values"]:
        if item["low"] >= item["high"]:
            au.add(
                "stats_ci_invalid", "results_reporting", "statistical_reporting",
                "error", "major", item["sentence"],
                au.t("置信区间上下界倒置", "Confidence interval bounds inverted"),
                au.t(f"报告置信区间下限 {item['low']} 不小于上限 {item['high']}，区间无效。",
                     f"The reported confidence interval lower bound {item['low']} is not below the upper bound {item['high']}."),
                au.t("核对点估计和置信区间的计算/排版顺序，确认置信水平与方法后更正。",
                     "Verify the point estimate, confidence level, and calculation/order of the interval and correct it."),
                quote=item["raw"], confidence="high",
            )
    # Ratio/percentage mismatches.
    for item in nums["fractions"]:
        expected = 100.0 * item["num"] / item["den"] if item["den"] else None
        if expected is not None and abs(expected - item["pct"]) > 0.6:
            au.add(
                "fact_fraction_percent_mismatch", "results_reporting", "fact_check",
                "error", "moderate", item["sentence"],
                au.t("比例与百分比计算不一致", "Count ratio and percentage disagree"),
                au.t(f"原文写“{item['raw']}”，按 {item['num']}/{item['den']} 计算应为 {expected:.1f}%，与报告百分比 {item['pct']}% 不一致。",
                     f"The text reports “{item['raw']}”; {item['num']}/{item['den']} evaluates to {expected:.1f}%, not {item['pct']}%."),
                au.t("核对分子、分母和百分比是否取整或分组口径不同；统一口径并更正数值。",
                     "Check the numerator, denominator, rounding, and subgroup definition; harmonize and correct the values."),
                quote=item["raw"], confidence="high",
            )
    # Actual total-N contradictions across sections.
    actual_n = [n for n in nums["total_n"] if n["role"] == "actual"]
    if len(actual_n) >= 2:
        values = sorted({n["value"] for n in actual_n})
        if len(values) >= 2:
            # Compare abstract-like sentence to results/methods sentence.
            first = actual_n[0]
            other = next((n for n in actual_n[1:] if n["value"] != first["value"]), None)
            if other is not None:
                # Ignore a clearly explained exclusion/attrition sentence.
                context = " ".join(_norm_ws(s["text"]) for s in idx.sentences if any(k in _norm_ws(s["text"]) for k in ("excluded", "lost", "dropout", "失访", "剔除", "脱落", "退出")))
                if not context:
                    au.add(
                        "fact_total_n_inconsistent", "sample_size_power", "fact_check",
                        "error", "major", first["sentence"],
                        au.t("总样本量在不同位置不一致", "Total sample size inconsistent across the manuscript"),
                        au.t(f"同一稿件中出现不同总样本量：一处为 {first['value']}（“{first['raw']}”），另一处为 {other['value']}（“{other['raw']}”），未见排除/失访解释。",
                             f"Different total sample sizes appear ({first['value']} vs {other['value']}) without an exclusion/attrition explanation."),
                        au.t("核对最终分析样本、随机/纳入样本和失访/剔除人数，在摘要、方法、结果、流程图中统一报告。",
                             "Reconcile randomized/enrolled/analyzed samples and attrition across abstract, methods, results, and flow diagram."),
                        quote=first["raw"], evidence_sentences=[first["sentence"], other["sentence"]], confidence="high",
                    )
    # Planned vs actual sample size: flag only a clear mismatch without attrition.
    planned = [n for n in nums["total_n"] if n["role"] == "planned"]
    if planned and actual_n:
        p = planned[0]
        a = actual_n[0]
        if p["value"] != a["value"] and not any(k in idx.norm_all for k in ("lost", "dropout", "withdrew", "attrition", "失访", "脱落", "退出", "剔除")):
            au.add(
                "sample_size_planned_actual_mismatch", "sample_size_power", "methods_reporting" if False else "statistical_reporting",
                "insufficient_evidence", "major", p["sentence"],
                au.t("计划样本量与实际样本量不一致且未说明原因", "Planned and actual sample sizes differ without explanation"),
                au.t(f"计划样本量为 {p['value']}，实际报告样本量为 {a['value']}，未找到失访、剔除或方案变更说明。",
                     f"Planned sample size is {p['value']} while the actual sample is {a['value']}, with no attrition, exclusion, or protocol-change explanation."),
                au.t("说明计划与实际样本差异的原因、失访/排除人数及对检验效能的影响。",
                     "Explain the gap between planned and actual sample sizes, exclusions/attrition, and impact on power."),
                quote=p["raw"], evidence_sentences=[p["sentence"], a["sentence"]],
            )
    # Table total-row arithmetic.
    for table in idx.tables:
        header = table.get("header") or []
        rows = table.get("rows") or []
        if len(rows) < 2 or len(header) < 2:
            continue
        total_rows = [r for r in rows if r and any(k in _norm_ws(r[0]) for k in ("total", "合计", "总计"))]
        if not total_rows:
            continue
        total_row = total_rows[0]
        for col in range(1, min(len(header), len(total_row))):
            total_val = _num(total_row[col])
            if total_val is None:
                continue
            group_vals = []
            for row in rows:
                if row is total_row:
                    continue
                v = _num(row[col]) if col < len(row) else None
                if v is not None:
                    group_vals.append(v)
            if len(group_vals) >= 2 and abs(sum(group_vals) - total_val) > 0.5:
                # Use the table block's first sentence/row as a source anchor.
                dummy_sentence = {
                    "source": table.get("source"), "file": table.get("file"), "page": table.get("page"),
                    "section": table.get("section"), "paragraph": table.get("paragraph"),
                    "sentence": 1, "line": table.get("line"),
                    "text": " | ".join(total_row),
                    "key": f"{table.get('source')}:table:{table.get('table_id')}:total",
                }
                au.add(
                    "fact_table_total_mismatch", "results_reporting", "fact_check",
                    "error", "major", dummy_sentence,
                    au.t("表格合计行与分组数值不一致", "Table total row does not equal the sum of group values"),
                    au.t(f"表 {table.get('table_id', '')} 的“{total_row[0]}”列合计为 {total_val}，分组值之和为 {sum(group_vals):g}，存在数值不一致。",
                         f"In {table.get('table_id', 'the table')}, the total row is {total_val} but group values sum to {sum(group_vals):g}."),
                    au.t("核对表格分组人数/数值、合计行及舍入方式，修正表格并在正文同步更新。",
                         "Check group values, the total row, and rounding; correct the table and synchronize the text."),
                    quote=" | ".join(total_row), extra={"table_id": table.get("table_id")},
                )
    # Simple abstract-vs-results positive/negative contradiction.
    abstract_sents = idx.section_sentences(("abstract", "摘要"))
    results_sents = idx.section_sentences(("result", "结果"))
    if not abstract_sents:
        abstract_sents = idx.sentences[:3]
    strong_pos = ("effective", "improved", "superior", "beneficial", "显著改善", "有效", "优于", "促进", "明显改善")
    strong_neg = ("no significant", "not significant", "no difference", "did not differ", "无显著差异", "未见显著差异", "无差异", "未见差异")
    pos_s = next((s for s in abstract_sents if any(k in _norm_ws(s["text"]) for k in strong_pos)), None)
    neg_s = next((s for s in results_sents if any(k in _norm_ws(s["text"]) for k in strong_neg)), None)
    if pos_s and neg_s:
        au.add(
            "argument_positive_abstract_vs_null_result", "results_reporting", "argument_chain",
            "error", "major", pos_s,
            au.t("摘要阳性表述与结果中的无显著差异不一致", "Positive abstract claim conflicts with a null result"),
            au.t("摘要使用“有效/改善/优于”等阳性表述，但结果部分报告无显著差异；需要核对是否为不同结局或过度解读。",
                 "The abstract makes a positive effectiveness claim while the results report no significant difference; check whether these refer to different outcomes or reflect overinterpretation."),
            au.t("将摘要表述限定到有统计支持的主要结局；若结果为阴性，应同步修改摘要和结论。",
                 "Restrict the abstract claim to statistically supported primary outcomes; if null, revise abstract and conclusion."),
            quote=pos_s["text"], evidence_sentences=[pos_s, neg_s], confidence="medium",
        )


def _check_citations(au: Auditor) -> None:
    idx = au.idx
    # Identify reference section and reference entries.
    ref_sents = [s for s in idx.sentences if any(k in _norm_ws(s.get("section", "")) for k in ("reference", "bibliography", "参考文献"))]
    ref_blocks = [b for b in idx.blocks if any(k in _norm_ws(b.get("section", "")) for k in ("reference", "bibliography", "参考文献"))]
    body_sents = [s for s in idx.sentences if not any(k in _norm_ws(s.get("section", "")) for k in ("reference", "bibliography", "参考文献"))]
    body_text = "\n".join(s["text"] for s in body_sents)
    ref_text = "\n".join(b.get("text", "") for b in ref_blocks) + "\n" + "\n".join(s["text"] for s in ref_sents)
    # Numeric citations [1], [1,2], [1-3].
    cited_numbers: set[int] = set()
    citation_sentences: list[dict[str, Any]] = []
    for s in body_sents:
        found = []
        for m in re.finditer(r"\[([0-9]+(?:\s*[,;]\s*[0-9]+|\s*[-–]\s*[0-9]+)*)\]", s["text"]):
            token = m.group(1)
            found.append(m.group(0))
            for part in re.split(r"[,;]", token):
                part = part.strip()
                r = re.match(r"(\d+)\s*[-–]\s*(\d+)", part)
                if r:
                    a, b = int(r.group(1)), int(r.group(2))
                    if 0 < b - a <= 100:
                        cited_numbers.update(range(a, b + 1))
                elif re.match(r"^\d+$", part):
                    cited_numbers.add(int(part))
        if found:
            citation_sentences.append(s)
    ref_numbers: set[int] = set()
    for m in re.finditer(r"(?m)^\s*\[?(\d+)[\]\.)]\s+", ref_text):
        ref_numbers.add(int(m.group(1)))
    # Also capture numeric entries when references are collapsed into one sentence.
    for m in re.finditer(r"(?:^|\s)\[(\d+)\]\s*", ref_text):
        ref_numbers.add(int(m.group(1)))
    if citation_sentences:
        if not ref_blocks and not ref_numbers:
            au.add(
                "citation_no_reference_list", "results_reporting", "citation_support",
                "norm_issue", "moderate", citation_sentences[0],
                au.t("正文有引用标记但未找到参考文献表", "In-text citations found without a reference list"),
                au.t("正文出现方括号引用标记，但稿件中未找到 References/参考文献 部分或可解析的条目，引用无法核对。",
                     "The body contains bracketed citation markers but no References section or parseable entries, so citations cannot be verified."),
                au.t("补充完整的参考文献表，使正文编号/作者年份与条目一一对应；若使用模板占位引用，请替换为真实来源。",
                     "Add a complete reference list matching in-text numbers/author-year entries; replace placeholder citations with real sources."),
                quote=citation_sentences[0]["text"][:300], confidence="high",
            )
        if ref_numbers:
            missing = sorted(n for n in cited_numbers if n not in ref_numbers)
            if missing:
                au.add(
                    "citation_missing_reference_entry", "results_reporting", "citation_support",
                    "error", "moderate", citation_sentences[0],
                    au.t("正文引用编号在参考文献表中不存在", "In-text citation number missing from reference list"),
                    au.t(f"正文引用编号 {missing} 在参考文献表中找不到对应条目，存在引用-条目错位或漏列。",
                         f"Cited number(s) {missing} do not match any reference entry, indicating citation/reference misalignment."),
                    au.t("逐条核对引用编号与参考文献表，修正错号并补齐缺失条目；不要保留未引用或虚构条目。",
                         "Match every citation number to its reference entry, correct misnumbering, and add missing entries; do not retain uncited or fabricated references."),
                    quote=citation_sentences[0]["text"][:300], confidence="high",
                )
    # Author-year citations: check first-author surnames when possible.
    author_year = []
    for s in body_sents:
        for m in re.finditer(r"\(([A-Z][A-Za-z\-]{2,}(?:\s+et\s+al\.?)?)[,\s]+((?:19|20)\d{2})[a-z]?\)", s["text"]):
            author_year.append((m.group(1).split()[0], m.group(2), s, m.group(0)))
    if author_year and ref_text:
        ref_norm = _norm_ws(ref_text)
        missing_auth = []
        for surname, year, s, raw in author_year:
            if _norm_ws(surname) not in ref_norm:
                missing_auth.append((surname, year, s, raw))
        if missing_auth:
            surname, year, s, raw = missing_auth[0]
            au.add(
                "citation_author_year_missing", "results_reporting", "citation_support",
                "error", "moderate", s,
                au.t("作者-年份引用在参考文献表中找不到对应作者", "Author-year citation not found in reference list"),
                au.t(f"正文引用“{raw}”的作者姓氏 {surname} 未在参考文献表中出现，可能存在引用-条目错配或漏列。",
                     f"The author-year citation “{raw}” has surname {surname}, which is not found in the reference list."),
                au.t("核对作者姓氏、年份和条目；补充缺失文献或修正正文引用。",
                     "Check surname, year, and reference entry; add the missing reference or correct the citation."),
                quote=raw, confidence="medium",
            )
    if not citation_sentences and not ref_blocks and idx.has_text:
        # Only flag when a research-like manuscript has no citations at all.
        if any(k in idx.norm_all for k in ("introduction", "discussion", "引言", "讨论")) or len(idx.sentences) > 12:
            anchor = idx.sentences[0]
            au.add(
                "citation_no_citations", "results_reporting", "citation_support",
                "norm_issue", "minor", anchor,
                au.t("全文未见引用标记或参考文献表", "No citations or reference list found"),
                au.t("稿件包含引言/讨论或较长正文，但未检测到正文引用标记和参考文献表；无法判断背景与讨论是否有文献支持。",
                     "The manuscript has an introduction/discussion or substantial body but no in-text citations or reference list were detected; literature support cannot be verified."),
                au.t("为背景、方法依据和讨论中的外部观点补充真实可核查的引用及参考文献表。",
                     "Add verifiable citations and a reference list for background, methodological basis, and discussion claims."),
                quote=anchor["text"], confidence="medium",
            )


def _check_causal_overclaim(au: Auditor) -> None:
    idx = au.idx
    trial = idx.has_group("trial")
    observational = idx.has_group("observational")
    if trial or not observational:
        return
    causal_terms = ["causes", "cause", "caused", "leads to", "lead to", "results in", "result in", "due to", "drives", "proves", "prove", "demonstrates that", "导致", "引起", "造成", "证明", "决定", "因果关系"]
    conclusion_secs = ("abstract", "摘要", "conclusion", "结论", "discussion", "讨论")
    candidates = [s for s in idx.sentences if any(sec in _norm_ws(s.get("section", "")) for sec in conclusion_secs) and any(term in _norm_ws(s["text"]) for term in causal_terms)]
    if not candidates:
        return
    s = candidates[0]
    design_s = idx.first_sentence("observational") or idx.first_sentence(["cross-sectional", "cohort", "case-control", "横断面", "队列", "病例对照"])
    au.add(
        "argument_causal_overclaim_observational", "research_design", "argument_chain",
        "error", "major", s,
        au.t("观察性研究使用因果性结论措辞", "Causal conclusion wording in an observational study"),
        au.t("稿件按观察性设计描述（队列/病例对照/横断面等），但摘要/结论使用“导致/引起/证明/因果”等因果表述；观察性关联本身不能支持因果结论。",
             "The study is described with an observational design but the abstract/conclusion uses causal wording (causes/leads to/proves); observational associations alone do not establish causation."),
        au.t("将因果动词改为关联性表述（相关、关联、伴随），并在讨论中明确残余混杂、时序和反事实限制；若需因果结论，应补充设计或分析依据。",
             "Replace causal verbs with association wording, state residual confounding/temporality limits, and provide design/analysis justification if causal claims are intended."),
        quote=s["text"], evidence_sentences=[s] + ([design_s] if design_s else []), confidence="medium",
    )


def _check_case_requirements(au: Auditor, task_text: str, case_data: Any) -> None:
    """Record explicit facets/requirements from task.md without inventing findings."""
    # We keep requirements as metadata in result; actual findings require source evidence.
    req_terms = ["研究设计", "变量定义", "统计方法", "样本量", "结果报告", "研究设计审查", "统计报告", "学术规范"]
    found = [t for t in req_terms if t in task_text]
    if found:
        au.additional_notes.append("task.md explicitly mentions review facets: " + "、".join(found))


# ---------------------------------------------------------------------------
# Main rule runner / output contract adapter
# ---------------------------------------------------------------------------

def _run_rules(au: Auditor, rules: dict[str, Any]) -> None:
    idx = au.idx
    # Generic absence rules from the vocabulary file.
    for rule in rules.get("absence_rules", []):
        rid = rule.get("id")
        # Scope condition.
        scope = rule.get("scope") or []
        scope_ok = True
        if scope:
            if rid in ("design_attrition_missing", "academic_ethics_missing"):
                scope_ok = any(idx.has_group(g) for g in scope)
            elif rid == "design_followup_missing":
                # Cross-sectional studies are not expected to report follow-up duration.
                cross = any(k in idx.norm_all for k in ("cross-sectional", "cross sectional", "横断面"))
                scope_ok = idx.has_group("observational") and not cross
            else:
                scope_ok = all(idx.has_group(g) for g in scope)
        if not scope_ok:
            continue
        present = rule.get("present") or []
        if present and not any(idx.has_group(g) for g in present):
            continue
        if rule.get("needs_p_value") and not idx.has_group("p_value"):
            continue
        if rule.get("needs_multiple_cue"):
            if not (idx.has_group("multiple_cues") or len([s for s in idx.sentences if idx.has_group("p_value", s["text"])]) >= 3):
                continue
        if rule.get("needs_inexact_p"):
            has_inexact = idx.has_group("inexact_p")
            has_exact_eq = bool(re.search(r"(?i)(?<![a-z0-9])p\s*=\s*0?\.\d+", idx.norm_all))
            if not has_inexact or has_exact_eq:
                continue
        absent = rule.get("absent") or []
        if any(idx.has_group(g) for g in absent):
            continue
        evidence_groups = rule.get("evidence_terms") or present or scope
        evidence_s = None
        for g in evidence_groups:
            evidence_s = idx.first_sentence(g)
            if evidence_s:
                break
        if evidence_s is None:
            evidence_s = idx.sentences[0] if idx.sentences else None
        if evidence_s is None:
            continue
        title = _pick_lang(rule.get("title"), au.lang)
        desc = _pick_lang(rule.get("description"), au.lang)
        rec = _pick_lang(rule.get("recommendation"), au.lang)
        au.add(
            rid, rule.get("check_facet", "results_reporting"), rule.get("review_facet", "statistical_reporting"),
            rule.get("defect_type", "insufficient_evidence"), rule.get("severity", "moderate"),
            evidence_s, title, desc, rec,
            quote=evidence_s["text"], confidence="medium",
        )

    # Custom rules not expressible by simple absence vocabulary.
    # 1) Cut-off mentioned but no numeric threshold nearby.
    for s in idx.find_sentences("cutoff"):
        if not re.search(r"\d", s["text"]):
            au.add("variable_cutoff_missing", "variable_definitions", "statistical_reporting",
                   "insufficient_evidence", "moderate", s,
                   au.t("分类/截断变量未给出具体切点", "Cut-off/category variable lacks a numeric threshold"),
                   au.t("方法提到截断、二分类或分组界值，但该句未给出具体数值切点及依据。",
                        "The methods mention a cut-off/dichotomy/category threshold but give no numeric cut-point or justification."),
                   au.t("给出截断值、单位、来源（指南/数据驱动）及敏感性分析；避免仅凭统计显著性选切点。",
                        "Report the cut-off, unit, source (guideline/data-driven), and sensitivity analysis; avoid significance-based cut-offs."),
                   quote=s["text"], confidence="medium")
            break
    # 2) Binary/categorical outcome analyzed only with linear/t-test methods.
    cat_s = idx.first_sentence("categorical_outcome")
    lin_s = idx.first_sentence("linear_test")
    if cat_s and lin_s and not idx.has_group("logistic_model"):
        au.add("variable_model_mismatch", "statistical_methods", "statistical_reporting",
               "error", "major", cat_s,
               au.t("二分类/分类结局与线性检验方法不匹配", "Categorical outcome appears paired with linear tests"),
               au.t("稿件提到二分类/分类结局，但统计方法使用 t 检验/方差分析/线性回归且未见 logistic 或相应分类模型；模型类型与变量类型不匹配。",
                    "A binary/categorical outcome is described while the statistical methods use t-test/ANOVA/linear regression with no logistic or appropriate categorical model."),
               au.t("核对结局定义；二分类结局应使用 logistic 回归/log-binomial 等，或说明线性模型用于连续评分而非二分类结局。",
                    "Check the outcome definition; use logistic/log-binomial models for binary outcomes, or clarify that linear models apply to a continuous score."),
               quote=cat_s["text"], evidence_sentences=[cat_s, lin_s], confidence="medium")
    # 3) Sample size/planned vs actual is inside numeric check.
    nums = _extract_numeric_mentions(idx)
    _check_numeric(au, nums)
    _check_citations(au)
    _check_causal_overclaim(au)


def _coverage(idx: Index, rules: dict[str, Any], findings: list[dict[str, Any]]) -> dict[str, Any]:
    check_facets = rules.get("check_facets", {})
    review_facets = rules.get("review_facets", {})
    lang_note = "checked" if idx.has_text else "no readable scientific text"
    def facet_status(facet: str, field: str) -> dict[str, Any]:
        relevant = [f for f in findings if f.get(field) == facet]
        substantive = [f for f in relevant if f.get("severity") != "suggestion"]
        if not idx.has_text:
            status = "not_checked"
        elif substantive:
            if all(f.get("defect_type") == "insufficient_evidence" for f in substantive):
                status = "insufficient_evidence"
            else:
                status = "issue_found"
        else:
            status = "checked_pass"
        return {
            "status": status,
            "finding_ids": [f["id"] for f in relevant],
            "count": len(relevant),
            "note": lang_note if idx.has_text else "no readable text",
        }
    check_cov = {k: {**v, **facet_status(k, "check_facet")} for k, v in check_facets.items()}
    review_cov = {k: {**v, **facet_status(k, "review_facet")} for k, v in review_facets.items()}
    matrix = []
    for k, v in check_cov.items():
        matrix.append({"axis": "check", "facet": k, "label": v.get("en"), "status": v["status"], "count": v["count"]})
    for k, v in review_cov.items():
        matrix.append({"axis": "review", "facet": k, "label": v.get("en"), "status": v["status"], "count": v["count"]})
    return {"check_facets": check_cov, "review_facets": review_cov, "matrix": matrix}


# ---------------------------------------------------------------------------
# Output contract adapter
# ---------------------------------------------------------------------------

CONTRACT_META_KEYS = {"type", "description", "title", "properties", "required", "fields", "requiredfields",
                      "expectedfields", "schema", "version", "additionalproperties", "$schema", "outputcontract",
                      "instructions", "instruction", "requiredoutputs", "outputs", "format", "filename", "file",
                      "files", "deliverables", "deliverable"}


def _collect_contract_fields(contract: Any) -> list[str]:
    names: list[str] = []
    def add(name: Any):
        if isinstance(name, str) and name.strip():
            name = name.strip()
            if name not in names:
                names.append(name)
    def walk(obj: Any, top: bool = False):
        if isinstance(obj, dict):
            for key, val in obj.items():
                nk = _norm(key)
                if nk in ("properties", "fields", "requiredfields", "expectedfields", "outputfields") and isinstance(val, (dict, list)):
                    if isinstance(val, dict):
                        for k in val:
                            add(k)
                    else:
                        for k in val:
                            add(k if isinstance(k, str) else (k.get("name") if isinstance(k, dict) else None))
                elif nk == "required" and isinstance(val, list):
                    for k in val:
                        add(k)
                elif nk == "schema":
                    walk(val)
                elif top and nk not in CONTRACT_META_KEYS:
                    # A contract may itself map field names to type/spec.
                    if isinstance(val, dict) or isinstance(val, (str, list, int, float, bool)):
                        add(key)
        elif isinstance(obj, list):
            for item in obj:
                walk(item, top=False)
    if isinstance(contract, dict):
        walk(contract, top=True)
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                add(item)
            elif isinstance(item, dict):
                add(item.get("name") or item.get("field") or item.get("key"))
    elif isinstance(contract, str):
        # If a JSON block is embedded as text, parse it first.
        text = contract.strip()
        if text.startswith("{") or text.startswith("["):
            try:
                return _collect_contract_fields(json.loads(text))
            except Exception:
                pass
        # Natural-language list such as "case_id, status, findings and coverage".
        stop = {"string", "array", "object", "required", "fields", "type", "description",
                "json", "output", "return", "with", "and", "the", "must", "include", "including"}
        for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text):
            low = token.lower()
            if len(token) >= 3 and low not in stop:
                # Prefer snake_case / camelCase tokens and known result names.
                if "_" in token or any(ch.isupper() for ch in token[1:]) or low in {
                    "caseid", "status", "summary", "findings", "coverage", "issues",
                    "recommendations", "uncertainty", "sources", "pending", "checks",
                }:
                    add(token)
    return names


def _contract_spec_for(contract: Any, field_name: str) -> dict[str, Any]:
    if isinstance(contract, dict):
        for key in ("properties", "fields"):
            sub = contract.get(key)
            if isinstance(sub, dict) and field_name in sub:
                val = sub[field_name]
                if isinstance(val, dict):
                    return val
                if isinstance(val, str):
                    return {"type": val}
        if field_name in contract and isinstance(contract[field_name], dict):
            return contract[field_name]
        # nested schema
        if isinstance(contract.get("schema"), dict):
            return _contract_spec_for(contract["schema"], field_name)
    return {}


def _neutral_for_spec(spec: dict[str, Any]) -> Any:
    typ = str(spec.get("type", "")).lower()
    if "array" in typ or typ in ("list", "[]"):
        return []
    if "object" in typ or typ in ("dict", "{}"):
        return {}
    if "integer" in typ or "number" in typ or typ in ("int", "float"):
        return None
    if "boolean" in typ or typ == "bool":
        return False
    if "string" in typ or typ == "str":
        return None
    return None


def _is_known_contract_field(field: str) -> bool:
    key = _norm(field)
    known = {
        "caseid", "id", "status", "reviewstatus", "reviewsummary", "summary",
        "overallassessment", "overallconclusion", "conclusion", "findings",
        "issues", "reviewfindings", "problems", "comments", "reviewcomments",
        "coverage", "coveragematrix", "completeness", "pendingreview",
        "needsreview", "pending", "unchecked", "uncheckeditems", "uncertainty",
        "uncertainties", "limitations", "sources", "sourcefiles", "materials",
        "changerecords", "changelog", "changes", "checks", "validation",
        "reviewreport", "report", "reviewresult", "auditresult", "auditreport",
        "reviewnotes", "statusreason", "language", "checkfacets", "reviewfacets",
        "outputcontract", "taskid", "casename",
    }
    if key in known:
        return True
    for k in known:
        if k in ("id", "status") and key not in ("caseid", "status"):
            continue
        if k in key or key in k:
            return True
    return False


def _resolve_contract_value(field: str, ctx: dict[str, Any], spec: dict[str, Any]) -> Any:
    key = _norm(field)
    aliases = {
        "caseid": ctx["case_id"],
        "id": ctx["case_id"],
        "status": ctx["status"],
        "reviewstatus": ctx["status"],
        "reviewsummary": ctx["review_summary"],
        "summary": ctx["review_summary"],
        "overallassessment": ctx["review_summary"],
        "overallconclusion": ctx["review_summary"],
        "conclusion": ctx["review_summary"],
        "findings": ctx["findings"],
        "issues": ctx["findings"],
        "reviewfindings": ctx["findings"],
        "problems": ctx["findings"],
        "comments": ctx["findings"],
        "reviewcomments": ctx["findings"],
        "coverage": ctx["coverage"],
        "coveragematrix": ctx["coverage"],
        "completeness": ctx["coverage"],
        "pendingreview": ctx["pending_review"],
        "needsreview": ctx["pending_review"],
        "pending": ctx["pending_review"],
        "unchecked": ctx["unchecked"],
        "uncheckeditems": ctx["unchecked"],
        "uncertainty": ctx["uncertainty"],
        "uncertainties": ctx["uncertainty"],
        "limitations": ctx["uncertainty"],
        "sources": ctx["sources"],
        "sourcefiles": ctx["sources"],
        "materials": ctx["sources"],
        "changerecords": ctx["change_records"],
        "changelog": ctx["change_records"],
        "changes": ctx["change_records"],
        "checks": ctx["checks"],
        "validation": ctx["checks"],
        "reviewreport": ctx["review_report"],
        "reviewresult": ctx["review_report"],
        "auditresult": ctx["review_report"],
        "auditreport": ctx["review_report"],
        "report": ctx["review_report"],
        "reviewnotes": ctx["review_summary"],
        "statusreason": ctx["review_summary"],
        "language": ctx["language"],
        "checkfacets": ctx["coverage"].get("check_facets"),
        "reviewfacets": ctx["coverage"].get("review_facets"),
        "outputcontract": ctx["output_contract"],
        "taskid": ctx["case_id"],
        "casename": ctx["case_id"],
    }
    if key in aliases:
        val = aliases[key]
        # Respect a declared scalar type for summary-like fields where possible.
        typ = str(spec.get("type", "")).lower()
        if key in ("reviewsummary", "summary", "overallassessment", "overallconclusion", "conclusion"):
            if "object" in typ:
                return {"text": val, "counts": ctx.get("counts", {})}
            return val
        return val
    # Try common suffix/word aliases.
    for known_key, val in aliases.items():
        if known_key in key or key in known_key:
            if known_key in ("id", "status") and key not in ("caseid", "status"):
                continue
            return val
    return _neutral_for_spec(spec)


# ---------------------------------------------------------------------------
# Main audit pipeline
# ---------------------------------------------------------------------------

def _extract_task_contract(task_text: str) -> Any:
    # Look for a fenced JSON block mentioning output_contract.
    for match in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", task_text, flags=re.S):
        try:
            obj = json.loads(match.group(1))
            if isinstance(obj, dict) and ("output_contract" in obj or "case_id" in obj):
                return obj
        except Exception:
            continue
    return None


def run_audit(case_path: Path, task_path: Path, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    result_path = out_dir / "result.json"
    case_data: Any = {}
    task_text = ""
    errors: list[str] = []
    try:
        case_data = _read_json(case_path)
    except Exception as exc:
        errors.append(f"case.json could not be read: {exc}")
    try:
        task_text = task_path.read_text(encoding="utf-8-sig") if task_path.exists() else ""
    except Exception as exc:
        errors.append(f"task.md could not be read: {exc}")

    flat_case = _flatten_json(case_data) if isinstance(case_data, dict) else {}
    case_id = ""
    # Prefer literal top-level metadata keys, then nested non-contract metadata,
    # so a schema property named "case_id" cannot override the actual case id.
    if isinstance(case_data, dict):
        for alias in ("case_id", "caseId", "caseID", "id", "task_id", "taskId"):
            for key in (alias,):
                if key in case_data and isinstance(case_data[key], (str, int)) and str(case_data[key]).strip():
                    case_id = str(case_data[key]).strip()
                    break
            if case_id:
                break
    if not case_id:
        for alias in ("case_id", "caseid", "caseId", "id", "task_id", "taskid", "name"):
            val = _find_flat(flat_case, [alias])
            if isinstance(val, (str, int)) and str(val).strip():
                case_id = str(val).strip()
                break
    case_id_missing = False
    if not case_id:
        case_id = case_path.parent.name or case_path.stem or "unknown_case"
        case_id_missing = True

    contract = _find_flat(flat_case, [
        "output_contract", "outputcontract", "output_contract_schema",
        "output_schema", "contract", "expected_output_contract",
    ])
    if contract is None:
        task_contract = _extract_task_contract(task_text)
        if isinstance(task_contract, dict):
            contract = task_contract.get("output_contract", task_contract)
    if isinstance(contract, str):
        try:
            contract = json.loads(contract)
        except Exception:
            pass

    # Load rule file; fallback minimal built-in vocabulary if missing.
    rules_path = DEFAULT_RULES_PATH
    try:
        rules = _read_json(rules_path)
    except Exception as exc:
        rules = {}
        errors.append(f"rules file could not be read: {exc}")

    docs, source_records, parse_notes = _load_sources(case_data, case_path, task_path, out_dir)
    # Include case/task metadata in sources (they are evidence for input identity, not manuscript).
    for label, path in (("case.json", case_path), ("task.md", task_path)):
        if path.exists():
            source_records.append({
                "file": label, "path": str(path), "kind": "input_metadata",
                "method": "json/text", "status": "readable",
                "sha256": _sha256(path), "chars": len(_safe_text(path.read_text(encoding="utf-8", errors="replace") if label == "task.md" else "")),
            })
    lang = _detect_language(task_text + "\n" + "\n".join(b.get("text", "") for d in docs for b in d.get("blocks", [])))
    idx = Index(docs, rules)
    au = Auditor(idx, lang)
    for note in parse_notes:
        au.additional_notes.append(note)
    if case_id_missing:
        au.pending_item("case.json has no case_id/id field; directory name used as fallback", "missing_input_field",
                        detail="case_id missing from input metadata")
    if not task_path.exists():
        au.pending_item("task.md is missing; generic review rules were used", "missing_input_file",
                        detail="task.md not found")
    _check_case_requirements(au, task_text, case_data)
    if idx.has_text:
        _run_rules(au, rules)
    else:
        au.pending_item("no readable scientific text could be extracted from the supplied materials", "unreadable_material",
                        detail="; ".join(parse_notes) or "no material text")

    # Build coverage.
    coverage = _coverage(idx, rules, au.findings)

    # Pending review entries: unreadable sources, needs_review findings, missing contract.
    for rec in source_records:
        if rec.get("status") == "unreadable":
            au.pending_item(f"material unreadable: {rec.get('file')}", "unreadable_material",
                            detail="PDF/text extraction returned no readable scientific text")
    for f in au.findings:
        if f.get("needs_review"):
            au.pending_item(f"finding requires manual verification: {f['id']}", "needs_review", detail=f["title"])
    contract_fields = _collect_contract_fields(contract) if contract is not None else []
    if contract is None:
        au.pending_item("case.json has no output_contract; generic structured output was used", "contract_absent")
    # dedupe pending items.
    seen_pending = set()
    pending_unique = []
    for item in au.pending:
        key = (item.get("type"), item.get("reason"), item.get("quote"))
        if key not in seen_pending:
            seen_pending.add(key)
            pending_unique.append(item)

    findings = sorted(
        au.findings,
        key=lambda f: (-SEVERITY_ORDER.get(f["severity"], 0), -DEFECT_ORDER.get(f["defect_type"], 0), f["id"]),
    )
    for i, f in enumerate(findings, start=1):
        f["id"] = f"F{i:03d}"
    # Rebuild coverage after final IDs so finding_ids refer to the sorted IDs.
    coverage = _coverage(idx, rules, findings)

    counts = {
        "total": len(findings),
        "by_severity": {k: sum(1 for f in findings if f["severity"] == k) for k in ("critical", "major", "moderate", "minor", "suggestion")},
        "by_defect_type": {k: sum(1 for f in findings if f["defect_type"] == k) for k in ("error", "insufficient_evidence", "norm_issue", "suggestion")},
        "by_check_facet": {k: sum(1 for f in findings if f["check_facet"] == k) for k in (rules.get("check_facets") or {})},
    }
    major_count = counts["by_severity"].get("critical", 0) + counts["by_severity"].get("major", 0)
    status = "completed"
    if not idx.has_text:
        status = "failed" if not any(d.get("sentences") for d in docs) else "partial"
    elif any(rec.get("status") == "unreadable" for rec in source_records) or any(
            item.get("type") in ("unreadable_material", "needs_review", "contract_absent") for item in pending_unique):
        status = "partial"
    # A clean, fully readable manuscript with a contract is completed even if it has no findings.

    if findings:
        summary_text = au.t(
            f"共形成 {len(findings)} 条审查意见，其中主要/严重 {major_count} 条；覆盖 {sum(1 for x in coverage['check_facets'].values() if x['status'] in ('issue_found','insufficient_evidence','checked_pass'))}/{len(coverage['check_facets'])} 个检查面。",
            f"{len(findings)} findings were recorded, including {major_count} major/critical; coverage status was recorded for {sum(1 for x in coverage['check_facets'].values() if x['status'] in ('issue_found','insufficient_evidence','checked_pass'))}/{len(coverage['check_facets'])} check facets."
        )
    else:
        summary_text = au.t(
            "未发现需要列为缺陷的可核验问题；已按可读材料完成检查面/审查面覆盖记录。",
            "No verifiable defect finding was identified; the readable material was checked and coverage status is recorded."
        )
    if not idx.has_text:
        summary_text = au.t("未能从输入材料中提取可读的科学正文，审查未完成；缺失内容已列入待复核。",
                            "No readable scientific text could be extracted; the audit is incomplete and missing material is listed for pending review.")
    if status == "partial":
        summary_text += au.t(" 存在材料不可读、字段缺失或待人工复核项，请查看 pending_review/uncertainty。",
                             " Some material is unreadable, fields are missing, or items need manual review; see pending_review/uncertainty.")
    review_report = {
        "summary": summary_text,
        "counts": counts,
        "findings": findings,
        "coverage": coverage,
        "pending_review": pending_unique,
    }
    uncertainty = []
    for item in pending_unique:
        if item.get("reason"):
            uncertainty.append(item["reason"])
    if not contract_fields and contract is not None:
        uncertainty.append("output_contract present but no field names could be parsed")
    if parse_notes:
        uncertainty.extend(parse_notes)
    if not uncertainty:
        uncertainty = []
    change_records = [
        {"step": "read_inputs", "description": "Read case.json, task.md, and all readable input materials; preserved source files and hashes."},
        {"step": "parse_materials", "description": f"Parsed {len(docs)} material source(s); readable text blocks/sentences indexed."},
        {"step": "rule_audit", "description": "Applied deterministic check rules, numeric consistency checks, citation checks, and argument-chain checks."},
        {"step": "compose_output", "description": "Mapped results into output_contract fields and wrote result.json."},
    ]
    checks = {
        "all_finding_quotes_in_sources": all(
            any(_norm_ws(f.get("quote", "")) in _norm_ws(s["text"]) for s in idx.sentences)
            or any(_norm_ws(f.get("quote", "")) in _norm_ws(b.get("text", "")) for b in idx.blocks)
            for f in findings
        ) if findings else True,
        "findings_have_locations": all(bool(f.get("location")) for f in findings),
        "output_contract_present": contract is not None,
        "output_contract_fields": contract_fields,
        "readable_material_count": len(idx.readable_docs),
        "unreadable_material_count": sum(1 for r in source_records if r.get("status") == "unreadable"),
        "sentence_count": len(idx.sentences),
        "table_count": len(idx.tables),
    }

    ctx = {
        "case_id": case_id, "status": status, "review_summary": summary_text,
        "findings": findings, "coverage": coverage, "pending_review": pending_unique,
        "unchecked": [k for k, v in coverage["check_facets"].items() if v["status"] == "not_checked"],
        "uncertainty": uncertainty, "sources": source_records, "change_records": change_records,
        "checks": checks, "review_report": review_report, "language": lang,
        "output_contract": contract if contract is not None else {}, "counts": counts,
    }
    result: dict[str, Any] = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "status": status,
        "language": lang,
        "review_summary": summary_text,
        "summary": summary_text,
        "counts": counts,
        "review_report": review_report,
        "findings": findings,
        "coverage": coverage,
        "pending_review": pending_unique,
        "unchecked": ctx["unchecked"],
        "uncertainty": uncertainty,
        "sources": source_records,
        "change_records": change_records,
        "checks": checks,
        "output_contract": contract if contract is not None else {},
        "contract_fields_applied": contract_fields,
    }
    # Mirror every contract field at top level, preserving exact field names.
    unresolved_contract_fields: list[str] = []
    for field in contract_fields:
        spec = _contract_spec_for(contract, field)
        value = _resolve_contract_value(field, ctx, spec)
        result[field] = value
        if field not in {"case_id", "status"} and value is None:
            unresolved_contract_fields.append(field)
            uncertainty.append(f"output_contract field {field!r} had no direct adapter; neutral/null value used")
            if not _is_known_contract_field(field):
                pending_unique.append({
                    "type": "contract_field_unresolved",
                    "reason": f"output_contract field {field!r} could not be mapped to a concrete review value",
                    "detail": "neutral/null value written; manual fill required",
                })
    if unresolved_contract_fields:
        # A contract field we could not resolve makes the run explicitly partial,
        # even though the field key exists in the output for schema completeness.
        if result["status"] == "completed":
            result["status"] = "partial"
        result["status"] = result["status"]
        result["review_summary"] = result["review_summary"] + au.t(
            " 部分输出契约字段未能自动填入具体值，已列入 pending_review/uncertainty。",
            " Some output_contract fields could not be populated with concrete values; see pending_review/uncertainty."
        )
        result["summary"] = result["review_summary"]
        result["review_report"]["summary"] = result["review_summary"]
    if "output_contract_fields_missing" not in result:
        result["output_contract_fields_missing"] = [
            f for f in contract_fields if f not in result
        ]
    # Update uncertainty/checks after contract adaptation.
    result["uncertainty"] = uncertainty
    result["checks"]["contract_fields_present"] = all(f in result for f in contract_fields)
    result["checks"]["contract_fields_missing"] = [f for f in contract_fields if f not in result]
    result["checks"]["contract_fields_unresolved"] = unresolved_contract_fields
    if not result["checks"]["contract_fields_present"]:
        result["status"] = "partial" if result["status"] == "completed" else result["status"]
        pending_unique.append({"type": "contract_missing_fields", "reason": "some output_contract fields could not be populated", "detail": str(result["checks"]["contract_fields_missing"])})
    result["pending_review"] = pending_unique
    # Keep the composed report and summary consistent with the final pending list/status.
    result["review_report"]["pending_review"] = pending_unique
    result["checks"]["all_finding_quotes_in_sources"] = result["checks"].get("all_finding_quotes_in_sources", True)

    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if status in ("completed", "partial") else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", help="case.json task.md output_dir (or input_dir output_dir)")
    parser.add_argument("--case", default=None)
    parser.add_argument("--task", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    case_path = Path(args.case) if args.case else None
    task_path = Path(args.task) if args.task else None
    out_dir = Path(args.out) if args.out else None
    if args.paths:
        if len(args.paths) == 1:
            p = Path(args.paths[0])
            if p.is_dir():
                case_path = case_path or p / "case.json"
                task_path = task_path or p / "task.md"
                out_dir = out_dir or Path("/app/output")
            else:
                case_path = case_path or p
        elif len(args.paths) == 2:
            p0, p1 = Path(args.paths[0]), Path(args.paths[1])
            if p0.is_dir():
                case_path = case_path or p0 / "case.json"
                task_path = task_path or p0 / "task.md"
                out_dir = out_dir or p1
            else:
                case_path = case_path or p0
                out_dir = out_dir or p1
                if task_path is None:
                    task_path = case_path.parent / "task.md"
        else:
            case_path = case_path or Path(args.paths[0])
            task_path = task_path or Path(args.paths[1])
            out_dir = out_dir or Path(args.paths[2])
    case_path = case_path or Path("/input/case.json")
    task_path = task_path or Path("/input/task.md")
    out_dir = out_dir or Path("/app/output")
    return run_audit(case_path, task_path, out_dir)


if __name__ == "__main__":
    raise SystemExit(main())
