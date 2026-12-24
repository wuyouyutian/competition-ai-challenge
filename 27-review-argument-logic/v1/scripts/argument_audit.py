#!/usr/bin/env python3
"""Deterministic argument and cross-section consistency auditor for challenge-16d4414d.

Usage:
    argument_audit.py <case.json> <task.md> <output_dir>
    argument_audit.py <input_dir> <output_dir>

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


CHALLENGE_ID = "challenge-16d4414d"
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_RULES_PATH = SCRIPT_DIR.parent / "rules" / "argument_rules.json"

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
    # Detect explicit truncation/excerpt signals without guessing missing content.
    signal_text = (task_text + "\n" + _safe_text(case_data)).lower()
    if any(x in signal_text for x in ("truncated", "truncation", "截断", "only the first", "partial text", "excerpt only")):
        au.pending_item("input signals that the paper was truncated or only an excerpt was provided; cross-section coverage may be incomplete",
                        "truncated_material", detail="truncated/excerpt signal found in task.md or case.json")
    # Record missing major sections only when the parser saw multiple headings;
    # a plain unheaded manuscript is not automatically treated as missing sections.
    if idx.has_text:
        head_kinds = {_arg_sec({"section": b.get("section", "")}) for b in idx.blocks if b.get("type") == "heading"}
        head_kinds = {k for k in head_kinds if k not in ("other", "references", "table")}
        if len(head_kinds) >= 2:
            missing_secs = [k for k in ("abstract", "methods", "results") if k not in head_kinds]
            for mk in missing_secs:
                au.pending_item(f"major section not found in readable headings: {mk}", "missing_section",
                                detail="missing section may prevent full cross-section consistency review")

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

    claims = getattr(au, "claims", [])
    core_claims = [c for c in claims if c.get("core")]
    claim_matrix = getattr(au, "claim_evidence_matrix", [])
    cross_findings = [f for f in findings if f.get("check_facet") == "cross_section_consistency"]
    reasoning_findings = [f for f in findings if f.get("check_facet") == "reasoning_chain"]
    evidence_findings = [f for f in findings if f.get("check_facet") == "evidence_support"]
    revision_suggestions = [
        {"finding_id": f["id"], "severity": f.get("severity"), "rule_id": f.get("rule_id"),
         "target_sentence": f.get("target_sentence"), "suggestion": f.get("suggested_revision"),
         "location": f.get("location")}
        for f in findings
    ]
    severity_rationales = [
        {"finding_id": f["id"], "severity": f.get("severity"), "basis": f.get("severity_basis"),
         "target_rule": f.get("rule_id"), "target_sentence": f.get("target_sentence")}
        for f in findings
    ]
    counts = {
        "total": len(findings),
        "by_severity": {k: sum(1 for f in findings if f["severity"] == k) for k in ("critical", "major", "moderate", "minor", "suggestion")},
        "by_defect_type": {k: sum(1 for f in findings if f["defect_type"] == k) for k in ("error", "insufficient_evidence", "norm_issue", "suggestion")},
        "by_check_facet": {k: sum(1 for f in findings if f["check_facet"] == k) for k in (rules.get("check_facets") or {})},
        "by_review_facet": {k: sum(1 for f in findings if f["review_facet"] == k) for k in (rules.get("review_facets") or {})},
        "claims": len(claims),
        "core_claims": len(core_claims),
        "claim_evidence_rows": len(claim_matrix),
        "claim_types": {k: sum(1 for c in claims if c.get("claim_type") == k) for k in ("author_claim", "cited_claim", "hypothesis", "background")},
    }
    major_count = counts["by_severity"].get("critical", 0) + counts["by_severity"].get("major", 0)
    status = "completed"
    if not idx.has_text:
        status = "failed" if not any(d.get("sentences") for d in docs) else "partial"
    elif any(rec.get("status") == "unreadable" for rec in source_records) or any(
            item.get("type") in ("unreadable_material", "needs_review", "contract_absent", "truncated_material",
                                 "missing_section", "contract_field_unresolved") for item in pending_unique):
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
        "claims": claims,
        "claim_evidence_matrix": claim_matrix,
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
        {"step": "rule_audit", "description": "Extracted claims, aligned claims with same-paper evidence and cited references, checked reasoning chains and cross-section consistency; recorded severity basis and sentence-level revisions."},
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
        "claims_extracted": len(claims),
        "core_claims_extracted": len(core_claims),
        "claim_evidence_rows": len(claim_matrix),
        "all_findings_have_severity_basis": all(bool(f.get("severity_basis")) for f in findings) if findings else True,
        "all_findings_have_revision_suggestion": all(bool(f.get("suggested_revision")) for f in findings) if findings else True,
    }

    ctx = {
        "case_id": case_id, "status": status, "review_summary": summary_text,
        "findings": findings, "coverage": coverage, "pending_review": pending_unique,
        "unchecked": [k for k, v in coverage["check_facets"].items() if v["status"] == "not_checked"],
        "uncertainty": uncertainty, "sources": source_records, "change_records": change_records,
        "checks": checks, "review_report": review_report, "language": lang,
        "output_contract": contract if contract is not None else {}, "counts": counts,
        "claims": claims, "core_claims": core_claims, "claim_evidence_matrix": claim_matrix,
        "cross_section_checks": cross_findings, "reasoning_checks": reasoning_findings,
        "evidence_checks": evidence_findings, "revision_suggestions": revision_suggestions,
        "severity_rationales": severity_rationales,
        "severity_guidelines": rules.get("severity_levels", {}),
        "severity_summary": counts["by_severity"],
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
        "logic_issues": findings,
        "claims": claims,
        "claim_inventory": claims,
        "core_claims": core_claims,
        "claim_evidence_matrix": claim_matrix,
        "evidence_matrix": claim_matrix,
        "cross_section_checks": cross_findings,
        "consistency_checks": cross_findings,
        "reasoning_checks": reasoning_findings,
        "evidence_checks": evidence_findings,
        "revision_suggestions": revision_suggestions,
        "severity_guidelines": rules.get("severity_levels", {}),
        "severity_summary": counts["by_severity"],
        "severity_rationales": severity_rationales,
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


# ---------------------------------------------------------------------------
# Argument and cross-section consistency checks (challenge-16d4414d)
# Every check is source-anchored. Guard terms keep cited claims, hypotheses,
# explicitly labeled assumptions and named controls out of defect findings.
# ---------------------------------------------------------------------------

ARG_REF_RE = re.compile(r"\[([0-9]+(?:\s*[,;]\s*[0-9]+|\s*[-–]\s*[0-9]+)*)\]")
ARG_AUTHOR_RE = re.compile(r"\(([A-Z][A-Za-z\-]{2,}(?:\s+et\s+al\.?)?)[,\s]+((?:19|20)\d{2})[a-z]?\)")


def _arg_has(text: str, terms: list[str] | tuple[str, ...]) -> list[str]:
    found = []
    src = _norm_ws(text)
    for term in terms:
        nt = _norm_ws(term)
        if not nt:
            continue
        if re.search(r"[\u4e00-\u9fff]", nt):
            ok = nt in src
        else:
            left = r"(?<![a-z0-9])" if nt[:1].isalnum() else ""
            right = r"(?![a-z0-9])" if nt[-1:].isalnum() else ""
            ok = bool(re.search(left + re.escape(nt) + right, src))
        if ok:
            found.append(term)
    return found


def _arg_sec(sentence: dict[str, Any]) -> str:
    sec = _norm_ws(sentence.get("section", ""))
    if any(x in sec for x in ("abstract", "summary", "摘要")):
        return "abstract"
    if any(x in sec for x in ("introduction", "background", "引言", "背景")):
        return "introduction"
    if any(x in sec for x in ("method", "materials", "方法", "材料")):
        return "methods"
    if any(x in sec for x in ("result", "结果")):
        return "results"
    if any(x in sec for x in ("discussion", "讨论")):
        return "discussion"
    if any(x in sec for x in ("conclusion", "结论")):
        return "conclusion"
    if any(x in sec for x in ("reference", "bibliography", "参考文献")):
        return "references"
    if any(x in sec for x in ("table", "figure", "图", "表")):
        return "table"
    return "other"


def _arg_loc(sentence: dict[str, Any], quote: str | None = None) -> dict[str, Any]:
    q = (quote if quote is not None else sentence.get("text", "")).strip()
    return {
        "file": sentence.get("file"),
        "page": sentence.get("page"),
        "section": sentence.get("section") or None,
        "paragraph": sentence.get("paragraph"),
        "sentence": sentence.get("sentence"),
        "line": sentence.get("line"),
        "quote": q,
    }


def _arg_citations(text: str) -> dict[str, Any]:
    numbers: list[int] = []
    for m in ARG_REF_RE.finditer(text):
        token = m.group(1)
        for part in re.split(r"[,;]", token):
            part = part.strip()
            r = re.match(r"(\d+)\s*[-–]\s*(\d+)", part)
            if r:
                a, b = int(r.group(1)), int(r.group(2))
                if 0 < b - a <= 100:
                    numbers.extend(range(a, b + 1))
            elif re.fullmatch(r"\d+", part):
                numbers.append(int(part))
    authors = [(m.group(1).split()[0], m.group(2), m.group(0)) for m in ARG_AUTHOR_RE.finditer(text)]
    return {"numbers": sorted(set(numbers)), "authors": authors,
            "markers": [m.group(0) for m in ARG_REF_RE.finditer(text)] + [a[2] for a in authors]}


def _arg_content_tokens(text: str) -> list[str]:
    raw = str(text).lower()
    toks = re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", raw)
    # Chinese has no spaces; fixed-length chunks create misaligned comparisons
    # ("睡眠时长" vs "睡眠时长与"). Use character bigrams for robust overlap.
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", raw):
        if len(run) <= 4:
            toks.append(run)
        for i in range(len(run) - 1):
            toks.append(run[i:i + 2])
    stop = set("""the and for with from that this these those study studies result results effect effects show shows shown found using used among between into were was are is of in on to a an by as at or not no we our their they them has have had been being during after before than then also more most less least can could may might will would should about over under within without across per versus vs compared comparison group groups patient patients participant participants significant significantly difference differences association associated correlation correlated increase increased decreases decreased higher lower""".split())
    cjk_stop = {"研究", "结果", "表明", "显示", "患者", "受试者", "主要", "显著", "差异", "相关", "关联", "以及", "所有", "并且", "没有", "支持", "结论", "发现", "我们", "本文", "本研究"}
    out = []
    for t in toks:
        if t in stop or t in cjk_stop or len(t) < 2:
            continue
        out.append(t)
    # stable unique
    seen = set()
    uniq = []
    for t in out:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    return uniq


def _arg_overlap(a: str, b: str) -> list[str]:
    ta = set(_arg_content_tokens(a))
    tb = set(_arg_content_tokens(b))
    # allow simple 5-char prefix matching for morphology (reduce/reduced).
    hit = []
    for x in ta:
        if x in tb:
            hit.append(x)
        elif len(x) >= 5 and any(x[:5] == y[:5] for y in tb):
            hit.append(x)
    return sorted(hit)


def _arg_refs(idx: "Index") -> dict[str, Any]:
    ref_blocks = [b for b in idx.blocks if _arg_sec({"section": b.get("section", "")}) == "references"]
    ref_sents = [s for s in idx.sentences if _arg_sec(s) == "references"]
    pieces: list[str] = []
    for b in ref_blocks:
        if b.get("type") == "reference":
            continue
        txt = str(b.get("text", "")).strip()
        if txt:
            pieces.append(txt)
    for s in ref_sents:
        txt = str(s.get("text", "")).strip()
        if txt and not any(txt in p for p in pieces):
            pieces.append(txt)
    raw = "\n".join(pieces)
    # Split by numeric markers first; otherwise line/sentence chunks.
    entries: list[dict[str, Any]] = []
    chunks: list[str] = []
    if re.search(r"\[\d+\]", raw):
        for m in re.finditer(r"\[(\d+)\]", raw):
            start = m.start()
            nxt = re.search(r"\[\d+\]", raw[m.end():])
            end = m.end() + nxt.start() if nxt else len(raw)
            txt = raw[start:end].strip()
            if txt:
                chunks.append(txt)
        # A leading block without [n] may still be a reference line.
        pre = raw[:re.search(r"\[\d+\]", raw).start()].strip() if re.search(r"\[\d+\]", raw) else ""
        if len(pre) > 30:
            chunks.insert(0, pre)
    else:
        simple_sents = [s["text"].strip() for s in ref_sents if len(s["text"].strip()) > 20]
        if simple_sents:
            # Merge consecutive short reference lines within one block only if needed.
            chunks = simple_sents
        else:
            chunks = [x.strip() for x in re.split(r"\n+|(?<=\.)\s+(?=[A-Z])", raw) if len(x.strip()) > 20]
    for i, txt in enumerate(chunks):
        num = None
        m = re.match(r"\s*\[(\d+)\]", txt)
        if m:
            num = int(m.group(1))
        year_m = re.search(r"\b(19|20)\d{2}\b", txt)
        title = ""
        # Remove leading [n] and approximate authors/year prefix; use the full entry for matching.
        clean = re.sub(r"^\s*\[\d+\]\s*", "", txt)
        # Title is often after authors and year; take the longest sentence fragment.
        parts = re.split(r"(?<=[.!?])\s+", clean)
        if parts:
            title = max(parts, key=len)
        entries.append({
            "id": f"R{num if num is not None else i + 1}",
            "number": num,
            "text": clean,
            "title": title,
            "year": year_m.group(0) if year_m else None,
            "raw": txt,
        })
    by_num = {e["number"]: e for e in entries if e["number"] is not None}
    return {"entries": entries, "by_number": by_num, "raw": raw}


def _arg_evidence_result_sentences(idx: "Index", claim: dict[str, Any], exclude_key: str | None = None) -> list[dict[str, Any]]:
    candidates = []
    for s in idx.sentences:
        if s.get("key") == exclude_key:
            continue
        sec = _arg_sec(s)
        if sec not in ("results", "discussion", "conclusion", "abstract"):
            continue
        # Do not use a cited background/discussion sentence as same-paper evidence.
        if sec == "discussion" and _arg_citations(s["text"])["markers"]:
            continue
        if s["text"].strip() == claim["quote"].strip():
            continue
        overlap = _arg_overlap(claim["quote"], s["text"])
        # Numeric/result cues strengthen the candidate.
        cue = 2 if any(t in s["text"].lower() for t in ("result", "we found", "we observed", "showed", "p =", "p<", "p <", "ci", "table", "figure", "结果", "发现", "表", "图")) else 0
        if sec == "results":
            cue += 2
        if sec == "abstract":
            cue += 0
        if overlap or cue:
            candidates.append((len(overlap) * 3 + cue, s, overlap))
    candidates.sort(key=lambda x: (-x[0], x[1].get("order", 0)))
    out = []
    seen = set()
    for score, s, overlap in candidates:
        if s["key"] in seen:
            continue
        seen.add(s["key"])
        if score <= 0:
            continue
        out.append({"sentence": s, "overlap": overlap, "score": score})
        if len(out) >= 3:
            break
    return out


def _arg_reference_for_sentence(refs: dict[str, Any], sentence: dict[str, Any]) -> list[dict[str, Any]]:
    cites = _arg_citations(sentence["text"])
    matched = []
    for n in cites["numbers"]:
        if n in refs.get("by_number", {}):
            matched.append(refs["by_number"][n])
    raw = refs.get("raw", "")
    raw_norm = _norm_ws(raw)
    for surname, year, _ in cites["authors"]:
        for e in refs.get("entries", []):
            if _norm_ws(surname) in _norm_ws(e.get("text", "")):
                matched.append(e)
                break
        else:
            # Author-year citation with no matching surname in the reference section.
            pass
    # Deduplicate by id.
    out = []
    seen = set()
    for e in matched:
        if e.get("id") not in seen:
            seen.add(e.get("id"))
            out.append(e)
    return out


def _arg_extract_claims(idx: "Index", rules: dict[str, Any]) -> list[dict[str, Any]]:
    terms = rules.get("terms", {})
    claims: list[dict[str, Any]] = []
    for s in idx.sentences:
        sec = _arg_sec(s)
        if sec in ("references", "table", "methods", "other"):
            continue
        text = s["text"].strip()
        if len(text) < 18:
            continue
        norm = _norm_ws(text)
        citations = _arg_citations(text)
        has_cit = bool(citations["markers"])
        first_person = bool(re.search(r"(?i)\b(we|our)\b|本研究|我们|本文", text))
        author_cue = first_person and (_arg_has(text, terms.get("claim_cues", [])) or bool(re.search(r"(?i)\b(we|our)\b.{0,25}\b(show|find|found|report|conclude|demonstrate|argue|propose|observed|examined|assessed|enrolled|conducted)\b", text)))
        cited_cue = has_cit or _arg_has(text, terms.get("cited_cues", []))
        hyp_cue = _arg_has(text, terms.get("hypothesis_cues", []))
        conditional_hyp = bool(re.search(r"(?i)^\s*if\b|\bif\s+[^.]{0,90}\b(would|were|should|had)\b|^\s*若|如果", text))
        if conditional_hyp:
            hyp_cue = list(hyp_cue) + ["conditional"]
        strong = _arg_has(text, terms.get("strong_claim", []))
        cautious = _arg_has(text, terms.get("cautious", []))
        # Classification priority: a clearly marked hypothesis, then a cited view,
        # then an author claim; a sentence with "we found" is an author claim even
        # if it also contains a citation.
        if hyp_cue and not (author_cue and not _arg_has(text, ["hypothesis", "hypothesized", "假设", "预期"])):
            ctype = "hypothesis"
        elif cited_cue and not author_cue:
            ctype = "cited_claim"
        elif author_cue or strong or cautious or sec in ("abstract", "conclusion", "discussion", "introduction"):
            ctype = "author_claim"
        else:
            ctype = "background"
        # In abstract/conclusion, effect words without "we" still express author claims.
        if ctype == "background" and sec in ("abstract", "conclusion", "discussion") and (strong or cautious):
            ctype = "author_claim"
        # Background/introduction sentences with only cautious wording and no citation
        # remain background unless they make a directional author assertion.
        if ctype == "author_claim" and not (author_cue or strong or (sec in ("abstract", "conclusion") and cautious)):
            ctype = "background"
        strength = "strong" if strong and not cautious else ("cautious" if cautious else ("moderate" if strong else "neutral"))
        if strong and cautious:
            strength = "moderate"
        qualifiers = []
        for t in cautious:
            qualifiers.append(t)
        for m in re.finditer(r"(?i)\b(?:among|in|for|within|under|across|after|before)\s+[^,.;]{2,48}", text):
            phrase = m.group(0).strip()
            if len(phrase) > 3 and phrase not in qualifiers:
                qualifiers.append(phrase)
        for m in re.finditer(r"(?:在|对于|仅限|针对)[^，。；]{2,30}", text):
            phrase = m.group(0).strip()
            if phrase not in qualifiers:
                qualifiers.append(phrase)
        core = ctype == "author_claim" and sec in ("abstract", "introduction", "discussion", "conclusion")
        rec = {
            "claim_id": f"C{len(claims) + 1:03d}",
            "id": f"C{len(claims) + 1:03d}",
            "sentence_key": s.get("key"),
            "section": sec,
            "claim_type": ctype,
            "claim_type_label": {"author_claim": "作者主张", "cited_claim": "引用他人观点", "hypothesis": "假设情形", "background": "背景陈述"}.get(ctype, ctype),
            "strength": strength,
            "qualifiers": qualifiers[:8],
            "has_citation": has_cit,
            "citation_markers": citations["markers"],
            "core": core,
            "quote": text,
            "location": _arg_loc(s, text),
            "source_sentence": s,
        }
        claims.append(rec)
    return claims


def _arg_classify_text(text: str, rules: dict[str, Any]) -> dict[str, Any]:
    terms = rules.get("terms", {})
    citations = _arg_citations(text)
    cit = bool(citations["markers"])
    return {
        "citations": citations,
        "has_citation": cit,
        "strong": _arg_has(text, terms.get("strong_claim", [])),
        "cautious": _arg_has(text, terms.get("cautious", [])),
        "null": _arg_has(text, terms.get("no_effect", [])),
        "cited_cue": cit or bool(_arg_has(text, terms.get("cited_cues", []))),
        "hypothesis": bool(_arg_has(text, terms.get("hypothesis_cues", []))),
        "observational": bool(_arg_has(text, terms.get("observational", []))),
        "trial": bool(_arg_has(text, terms.get("trial", []))),
        "causal": _arg_has(text, terms.get("causal_cues", [])),
        "limitation": _arg_has(text, terms.get("limitation_cues", [])),
    }


def _arg_add_finding(au: "Auditor", rule_id: str, check_facet: str, review_facet: str,
                     defect_type: str, severity: str, sentence: dict[str, Any],
                     title: str, description: str, recommendation: str,
                     quote: str | None = None,
                     evidence_sentences: list[dict[str, Any]] | None = None,
                     confidence: str = "medium",
                     affects_main: bool = True, fixable: bool = True,
                     affects_repro: bool = False,
                     target_sentence: str | None = None,
                     suggested_revision: str | None = None,
                     extra: dict[str, Any] | None = None) -> dict[str, Any] | None:
    f = au.add(rule_id, check_facet, review_facet, defect_type, severity, sentence,
               title, description, recommendation, quote=quote,
               evidence_sentences=evidence_sentences, confidence=confidence,
               extra=extra)
    if f is None:
        return None
    rationale = {
        "affects_main_conclusion": bool(affects_main),
        "fixable_by_text_revision": bool(fixable),
        "affects_reproducibility": bool(affects_repro),
        "rationale": au.t(
            f"严重度={severity}：影响主结论={bool(affects_main)}，可通过文本修改={bool(fixable)}，影响可复现性={bool(affects_repro)}。",
            f"Severity={severity}: affects main conclusion={bool(affects_main)}, fixable by text revision={bool(fixable)}, affects reproducibility={bool(affects_repro)}."
        ),
    }
    f["severity_basis"] = rationale
    f["severity_rationale"] = rationale["rationale"]
    f["target_sentence"] = target_sentence or f.get("quote", "")
    f["suggested_revision"] = suggested_revision or recommendation
    if extra:
        for k, v in extra.items():
            if k not in f:
                f[k] = v
    return f


def _run_rules(au: "Auditor", rules: dict[str, Any]) -> None:
    idx = au.idx
    terms = rules.get("terms", {})
    refs = _arg_refs(idx)
    claims = _arg_extract_claims(idx, rules)
    matrix: list[dict[str, Any]] = []
    au.claims = claims
    au.references = refs
    au.claim_evidence_matrix = matrix

    # Identify design-level context once; used for guarded reasoning checks.
    all_text_join = "\n".join(s["text"] for s in idx.sentences)
    design_text = "\n".join(
        s["text"] for s in idx.sentences
        if _arg_sec(s) in ("methods", "abstract") and not _arg_citations(s["text"])["markers"]
    )
    has_observational = bool(_arg_has(design_text, terms.get("observational", [])))
    has_trial = bool(_arg_has(design_text, terms.get("trial", [])))
    limitation_anywhere = any(
        _arg_has(s["text"], terms.get("limitation_cues", []))
        and not re.search(r"(?i)no\s+limitations?|not\s+a\s+limitation|without\s+limitations?|无局限|没有局限", s["text"])
        for s in idx.sentences
    )

    # Build evidence alignment for every extracted claim.
    for claim in claims:
        s = claim["source_sentence"]
        result_ev = _arg_evidence_result_sentences(idx, claim, exclude_key=s.get("key"))
        ref_ev = []
        if claim["has_citation"]:
            ref_ev = _arg_reference_for_sentence(refs, s)
        # Keep only same-paper result evidence whose overlap is meaningful or whose section is results.
        result_ev = [x for x in result_ev if x["overlap"] or _arg_sec(x["sentence"]) == "results"][:3]
        ev_items = []
        for x in result_ev:
            ev_items.append({"type": "same_paper_result", "sentence_key": x["sentence"].get("key"),
                             "quote": x["sentence"]["text"], "location": _arg_loc(x["sentence"]),
                             "overlap_terms": x["overlap"], "score": x["score"]})
        for e in ref_ev:
            ev_items.append({"type": "cited_reference", "reference_id": e.get("id"),
                             "quote": e.get("raw") or e.get("text"), "title": e.get("title"),
                             "location": {"file": "references", "section": "References"}})
        ev_texts = [x["quote"] for x in ev_items if x.get("type") == "same_paper_result"]
        null_ev = [x for x in result_ev if _arg_classify_text(x["sentence"]["text"], rules)["null"]]
        positive_ev = [x for x in result_ev if _arg_classify_text(x["sentence"]["text"], rules)["strong"] or
                       re.search(r"(?i)(?<![a-z0-9])p\s*[<=≤]\s*0?\.0[0-4]\b|significant(?:ly)?\s+(?:increase|decrease|improve|reduce|lower|higher)", x["sentence"]["text"])]
        if claim["claim_type"] == "hypothesis":
            status = "hypothesis_only"
        elif claim["claim_type"] == "cited_claim":
            status = "cited_reference" if ref_ev else ("citation_missing_reference" if claim["has_citation"] else "background_claim")
        elif null_ev and claim["strength"] in ("strong", "moderate") and claim["claim_type"] == "author_claim":
            status = "contradicted_by_results"
        elif claim["claim_type"] == "author_claim" and claim["strength"] == "strong" and result_ev and not positive_ev and has_observational:
            status = "weak_or_association_evidence"
        elif result_ev:
            status = "same_paper_result"
        elif ref_ev:
            status = "cited_reference"
        elif claim["claim_type"] == "author_claim" and claim["core"]:
            status = "no_evidence_located"
        else:
            status = "not_checkable"
        rec = {
            "claim_id": claim["claim_id"],
            "claim_type": claim["claim_type"],
            "strength": claim["strength"],
            "core": claim["core"],
            "claim_quote": claim["quote"],
            "claim_location": claim["location"],
            "qualifiers": claim["qualifiers"],
            "has_citation": claim["has_citation"],
            "citation_markers": claim["citation_markers"],
            "evidence": ev_items,
            "evidence_count": len(ev_items),
            "same_paper_result_count": len(result_ev),
            "cited_reference_count": len(ref_ev),
            "support_status": status,
            "support_verdict": {
                "supported": "由本文结果或所引文献提供可定位证据",
                "contradicted_by_results": "本文结果与主张方向/显著性冲突或不足以支撑该强度",
                "weak_or_association_evidence": "仅有相关性/观察性证据，不能支撑强因果或效果结论",
                "no_evidence_located": "未找到可定位的本文结果或所引文献证据",
                "cited_reference": "证据来自所引文献（需核对文献是否真正支持该句）",
                "citation_missing_reference": "正文有引用标记但未找到对应参考文献",
                "hypothesis_only": "假设情形，不是作者对结果的断言",
                "background_claim": "背景陈述，不作为作者主结论",
                "not_checkable": "证据不足或为背景/推测，待复核",
            }.get(status, status),
        }
        matrix.append(rec)

        # 2. Evidence overreach: strong author claim contradicted by a null result.
        if claim["claim_type"] == "author_claim" and claim["strength"] in ("strong", "moderate") and null_ev:
            ev = null_ev[0]["sentence"]
            # Require at least one overlapping outcome/content term so a null result
            # for a different outcome is not reported as a contradiction.
            if not null_ev[0]["overlap"]:
                continue
            title = au.t("结论强度超出数据：结果报告无显著差异但主张仍作强表述",
                         "Claim exceeds the data: strong claim while results report no significant difference")
            desc = au.t(
                f"主张句为“{claim['quote'][:180]}”，但结果句“{ev['text'][:180]}”报告无显著差异/无效应；当前表述没有把结论限制到数据能支持的范围。",
                f"The claim “{claim['quote'][:180]}” is strong, while the result “{ev['text'][:180]}” reports no significant difference/effect; the wording is not limited to what the data support.")
            rec_text = au.t(
                f"把“{claim['quote'][:160]}”中的强效果/因果动词降为关联性或限定性表述，并补上结果中的效应量与置信区间；若结果阴性，摘要/结论同步改为“未观察到显著差异”。",
                f"Replace the strong effect/causal verb in “{claim['quote'][:160]}” with association/qualified wording, add the effect estimate and CI from the result, and align the abstract/conclusion with the null result.")
            rec["support_status"] = "contradicted_by_results"
            rec["support_verdict"] = "本文结果与主张方向/显著性冲突或不足以支撑该强度"
            _arg_add_finding(au, "claim_overreach_null_result", "evidence_support", "argument_chain",
                             "error", "major", s, title, desc, rec_text,
                             quote=claim["quote"], evidence_sentences=[s, ev],
                             confidence="high", affects_main=True, fixable=True, affects_repro=False,
                             suggested_revision=rec_text,
                             extra={"claim_id": claim["claim_id"], "evidence_sentence_key": ev.get("key"),
                                    "evidence_quote": ev["text"], "support_status": status})
            continue

        # 3. Core author claim with no located evidence.
        if claim["claim_type"] == "author_claim" and claim["core"] and claim["strength"] in ("strong", "moderate") \
                and not result_ev and not ref_ev and not claim["has_citation"]:
            # A sentence explicitly flagged as limitation/future is not a claim of support.
            if _arg_classify_text(claim["quote"], rules)["limitation"]:
                continue
            title = au.t("核心主张缺少可定位证据", "Core claim lacks locatable supporting evidence")
            desc = au.t("该核心主张未找到本文结果句或所引文献条目，无法确认其证据来源；不能把未引用当作已支持。",
                        "No same-paper result sentence or cited reference entry was located for this core claim; absence of a citation is not support.")
            rec_text = au.t(f"在结果或讨论中补充与“{claim['quote'][:150]}”对应的证据句、数据位置或引用，或删除/显著弱化该主张。",
                            f"Add the result sentence/data location or citation supporting “{claim['quote'][:150]}”, or remove/soften the claim.")
            _arg_add_finding(au, "claim_no_evidence", "evidence_support", "fact_check",
                             "insufficient_evidence", "major", s, title, desc, rec_text,
                             quote=claim["quote"], confidence="medium", affects_main=True, fixable=False, affects_repro=False,
                             suggested_revision=rec_text,
                             extra={"claim_id": claim["claim_id"], "support_status": status})
            continue

    # 4. Citation support / reference alignment.
    # Missing reference entries for numeric or author-year citations.
    cited_sents = [c for c in claims if c["has_citation"] and c["claim_type"] not in ("hypothesis",)]
    if cited_sents:
        if not refs.get("entries") and refs.get("raw", "").strip() == "":
            s = cited_sents[0]["source_sentence"]
            _arg_add_finding(au, "citation_reference_missing", "evidence_support", "citation_support",
                             "norm_issue", "moderate", s,
                             au.t("正文引用标记未找到参考文献表", "Citations present but no reference list found"),
                             au.t("正文出现引用标记，但稿件中未找到 References/参考文献部分或可解析条目，引用无法逐条核对。",
                                  "The body has citation markers but no References section or parseable entries, so citations cannot be verified."),
                             au.t("补充完整参考文献表，使每个引用编号/作者年份都有条目对应。",
                                  "Add a complete reference list mapping every numeric/author-year citation to an entry."),
                             quote=s["text"], confidence="high", affects_main=False, fixable=True, affects_repro=True,
                             suggested_revision=au.t("在文末补齐与正文引用一一对应的 References 条目。", "Add a complete References list matching all in-text citations."),
                             extra={"claim_id": cited_sents[0]["claim_id"]})
        # Numeric marker missing from parsed entries.
        numeric_missing = []
        for c in cited_sents:
            for n in c["citation_markers"] and _arg_citations(c["quote"])["numbers"] or []:
                if n not in refs.get("by_number", {}) and n not in numeric_missing:
                    numeric_missing.append(n)
        if numeric_missing and refs.get("entries"):
            c0 = next((c for c in cited_sents if any(n in numeric_missing for n in _arg_citations(c["quote"])["numbers"])), cited_sents[0])
            s = c0["source_sentence"]
            _arg_add_finding(au, "citation_number_missing", "evidence_support", "citation_support",
                             "error", "moderate", s,
                             au.t("正文引用编号在参考文献表中没有对应条目", "In-text citation number has no reference entry"),
                             au.t(f"正文引用编号 {numeric_missing} 未能与参考文献表中的条目对应，可能是错号、漏列或引用表不完整。",
                                  f"Cited number(s) {numeric_missing} do not match a reference entry; this may be a wrong number, omitted entry, or incomplete reference list."),
                             au.t("逐条核对编号与条目，修正错号并补齐缺失文献；不要写未实际引用的占位条目。",
                                  "Check every number against the reference list, correct misnumbering, and add missing entries; do not add placeholder references."),
                             quote=s["text"], evidence_sentences=[s], confidence="high",
                             affects_main=False, fixable=True, affects_repro=True,
                             suggested_revision=au.t(f"把正文编号改为与 References 中实际条目一致的编号，或补上缺失条目。",
                                                     f"Correct the in-text number(s) to match the actual References entry, or add the missing entry."),
                             extra={"claim_id": c0["claim_id"], "missing_reference_numbers": numeric_missing})
        # Citation design/support mismatch for matched reference entries.
        for c in cited_sents:
            s = c["source_sentence"]
            ref_ev = _arg_reference_for_sentence(refs, s)
            if not ref_ev:
                continue
            ref_all = " ".join(_norm_ws((e.get("title", "") + " " + e.get("text", ""))) for e in ref_ev)
            ref_raw = " ".join(e.get("text", "") for e in ref_ev)
            sentence_low = _norm_ws(c["quote"])
            ref_text = _norm_ws(ref_raw)
            # Design mismatch: claim says RCT/trial, reference is protocol/comment/
            # pilot/animal/in-vitro, etc.
            design_problem = None
            trial_wording = any(t in sentence_low for t in ("randomized controlled trial", "randomised controlled trial", "rct", "clinical trial", "随机对照试验"))
            if trial_wording or c.get("strength") == "strong":
                for cue in terms.get("protocol_article", []) + terms.get("secondary_or_low", []) + terms.get("design_invitro", []):
                    if _arg_has(ref_text, [cue]):
                        design_problem = cue
                        break
            if design_problem:
                title = au.t("引用文献类型不支持正文的试验性/因果性表述", "Cited reference design does not support the trial/causal claim")
                desc = au.t(f"正文把引用文献描述为随机/临床试验并据此下结论，但对应参考文献条目包含“{design_problem}”特征；该文献不足以支撑该强度的试验性表述。",
                            f"The sentence presents the cited source as a randomized/clinical trial, but the matching reference entry has the marker “{design_problem}”; it does not support that trial-level claim.")
                rec_text = au.t(f"核对参考文献全文与设计：若引用的是方案/评论/预试验/动物或体外研究，改写“{c['quote'][:140]}”为相应设计（如“方案/预试验/动物研究提示”），并补充能直接支持该句的原始试验文献。",
                                f"Check the cited full text and design: if it is a protocol/commentary/pilot/animal/in-vitro study, rewrite “{c['quote'][:140]}” to match that design and cite a primary trial that directly supports it.")
                _arg_add_finding(au, "citation_design_mismatch", "evidence_support", "citation_support",
                                 "error", "major", s, title, desc, rec_text,
                                 quote=c["quote"], evidence_sentences=[s], confidence="high",
                                 affects_main=True, fixable=True, affects_repro=True,
                                 suggested_revision=rec_text,
                                 extra={"claim_id": c["claim_id"], "reference_id": ref_ev[0].get("id"),
                                        "reference_title": ref_ev[0].get("title"), "design_marker": design_problem})
                continue
            # Lexical mismatch: if the reference entry has meaningful content words
            # but none appear in the claim, flag a lower-confidence mismatch only
            # when the claim is strong and the reference is very short (title-like).
            # Use the sentence plus same-paragraph context for topic matching. A
            # generic sentence such as "Previous studies reported heterogeneous
            # effects [1]" should inherit the paragraph's topic and not be flagged
            # merely because the sentence itself has no topic noun.
            context_text = " ".join(
                x["text"] for x in idx.sentences
                if x.get("file") == s.get("file") and x.get("page") == s.get("page")
                and x.get("paragraph") == s.get("paragraph") and _arg_sec(x) == _arg_sec(s)
            )
            overlap = _arg_overlap(context_text, ref_raw)
            ref_tokens = _arg_content_tokens(ref_ev[0].get("text", "")) if ref_ev else []
            if ref_ev and len(ref_ev[0].get("text", "")) > 25 and not overlap and len(ref_tokens) >= 5 and len(_arg_content_tokens(c["quote"])) >= 2:
                # Also skip when the sentence is clearly a generic background/citation
                # sentence with no substantive topic words beyond "study/effect".
                generic = {"previous", "prior", "earlier", "reported", "report", "heterogeneous", "effect", "effects",
                           "study", "studies", "evidence", "findings", "finding", "associated", "association"}
                substantive_claim_tokens = [t for t in _arg_content_tokens(c["quote"]) if t not in generic]
                substantive_context_tokens = [t for t in _arg_content_tokens(context_text) if t not in generic]
                if len(substantive_claim_tokens) >= 2 or len(substantive_context_tokens) >= 2:
                    title = au.t("引用条目与所支持的主张主题不匹配", "Cited reference appears topically unrelated to the claim")
                    desc = au.t(f"正文用引用“{c['quote'][:160]}”支持主张，但匹配到的参考文献条目（{ref_ev[0].get('id')}: {ref_ev[0].get('title')}）与主张句没有可识别的主题词重合；需要核对是否引错文献。",
                                f"The claim “{c['quote'][:160]}” cites a reference entry ({ref_ev[0].get('id')}: {ref_ev[0].get('title')}) with no recognizable topic overlap; check whether the wrong reference was cited.")
                    rec_text = au.t(f"核对引用编号/作者年份与文献主题，把“{c['quote'][:140]}”改为由该文献实际支持的内容，或改引与主题匹配的原始文献。",
                                    f"Verify the citation number/authors against the reference topic; align “{c['quote'][:140]}” with what the cited study actually reports or cite a matching primary source.")
                    _arg_add_finding(au, "citation_claim_mismatch", "evidence_support", "citation_support",
                                     "error", "moderate", s, title, desc, rec_text,
                                     quote=c["quote"], evidence_sentences=[s], confidence="medium",
                                     affects_main=False, fixable=True, affects_repro=True,
                                     suggested_revision=rec_text,
                                     extra={"claim_id": c["claim_id"], "reference_id": ref_ev[0].get("id"),
                                            "reference_title": ref_ev[0].get("title")})

    # 5. Reasoning-chain checks (guarded against cited claims/hypotheses/controls).
    _alternative_added = False
    _causal_obs_added = 0
    for claim in claims:
        if claim["claim_type"] != "author_claim" or claim["strength"] not in ("strong", "moderate"):
            continue
        s = claim["source_sentence"]
        text = claim["quote"]
        cls = _arg_classify_text(text, rules)
        if cls["hypothesis"] or cls["cited_cue"]:
            continue
        if not cls["causal"]:
            continue
        # Treat explicit association wording as non-causal unless a causal verb is present.
        causal_terms = [t for t in cls["causal"] if t not in ("improves", "improved", "reduces", "reduced", "increase", "increases", "increase")]
        if not causal_terms and not any(t in _norm_ws(text) for t in ("cause", "causal", "导致", "引起", "证明", "造成")):
            continue
        # Skip explicitly negated causation.
        if re.search(r"(?i)(cannot|can not|does not|do not|not)\s+(infer|establish|prove|demonstrate|show)\s+causal|不能.{0,8}(推断|证明).{0,6}因果|不构成因果", text):
            continue
        if has_observational and not has_trial:
            design_s = next((x for x in idx.sentences if _arg_has(x["text"], terms.get("observational", []))), None)
            title = au.t("观察性设计使用因果性结论措辞", "Causal conclusion wording in an observational study")
            desc = au.t("稿件按观察性设计（横断面/队列/病例对照等）描述，但摘要/讨论/结论使用“导致/引起/证明/因果”等因果动词；观察性关联本身不能支持因果结论。",
                        "The manuscript reports an observational design (cross-sectional/cohort/case-control), but the abstract/discussion/conclusion uses causal verbs (causes/leads to/proves); observational associations alone do not establish causation.")
            rec_text = au.t(f"把“{text[:150]}”中的因果动词改为关联性表述（相关、关联、伴随），并明确残余混杂、时序和反向因果限制；若要保留因果结论，补充设计/分析依据并说明不能由当前数据推出。",
                            f"Replace causal verbs in “{text[:150]}” with association wording, state residual confounding/temporality/reverse-causation limits, and provide design/analysis justification if a causal conclusion is retained.")
            if _causal_obs_added < 2:
                _arg_add_finding(au, "reasoning_causal_observational", "reasoning_chain", "argument_chain",
                                 "error", "major", s, title, desc, rec_text,
                                 quote=text, evidence_sentences=[s] + ([design_s] if design_s else []),
                                 confidence="high", affects_main=True, fixable=True, affects_repro=False,
                                 suggested_revision=rec_text,
                                 extra={"claim_id": claim["claim_id"], "design": "observational"})
                _causal_obs_added += 1
            if not limitation_anywhere and not _alternative_added:
                _arg_add_finding(au, "reasoning_alternative_missing", "reasoning_chain", "argument_chain",
                                 "insufficient_evidence", "moderate", s,
                                 au.t("因果/强结论未处理替代解释", "Causal/strong conclusion does not address alternative explanations"),
                                 au.t("稿件使用因果/强效果表述，但讨论/限制部分没有说明混杂、反向因果、选择偏倚或其他替代解释；论证链中缺少排除替代解释的环节。",
                                      "The manuscript uses causal/strong-effect wording, but the discussion/limitations do not address confounding, reverse causation, selection bias, or other alternative explanations; the reasoning chain does not exclude alternatives."),
                                 au.t(f"在讨论中补充替代解释与排除方式（设计、调整变量、敏感性分析），并把“{text[:120]}”限定为当前设计可支持的关联。",
                                      f"Add alternative explanations and how they were excluded (design, adjustment, sensitivity analysis) to the discussion, and limit “{text[:120]}” to what the design supports."),
                                 quote=text, evidence_sentences=[s], confidence="medium",
                                 affects_main=True, fixable=True, affects_repro=False,
                                 suggested_revision=au.t("在讨论中新增一段替代解释/混杂与反向因果限制，并同步弱化结论句。", "Add a discussion paragraph on alternative explanations/confounding/reverse causation and soften the conclusion sentence."),
                                 extra={"claim_id": claim["claim_id"]})
                _alternative_added = True
            continue
        # Association-only evidence paired with causal conclusion, even if design not explicitly observational.
        if not has_trial:
            assoc_s = next((x for x in idx.sentences if _arg_sec(x) in ("results", "discussion", "abstract") and any(t in _norm_ws(x["text"]) for t in ("associated", "association", "correlation", "correlated", "相关", "关联"))), None)
            if assoc_s and any(t in _norm_ws(text) for t in ("cause", "causes", "caused", "leads to", "results in", "proves", "导致", "引起", "证明", "决定")):
                title = au.t("相关/关联证据被表述为因果关系", "Association evidence is stated as causation")
                desc = au.t(f"结果/摘要仅报告关联（“{assoc_s['text'][:150]}”），结论却使用因果动词（“{text[:150]}”）；相关设计不能直接推出因果。",
                            f"The results/abstract report an association (“{assoc_s['text'][:150]}”), but the conclusion uses causal wording (“{text[:150]}”); an association design does not establish causation.")
                rec_text = au.t(f"将“{text[:140]}”改为关联性表述，并在讨论中写明不能推出因果的理由和需要的研究设计。",
                                f"Rewrite “{text[:140]}” as an association and state in the discussion why causation cannot be inferred and what design would be needed.")
                _arg_add_finding(au, "reasoning_correlation_causal", "reasoning_chain", "argument_chain",
                                 "error", "major", s, title, desc, rec_text,
                                 quote=text, evidence_sentences=[s, assoc_s], confidence="high",
                                 affects_main=True, fixable=True, affects_repro=False,
                                 suggested_revision=rec_text,
                                 extra={"claim_id": claim["claim_id"], "evidence_sentence_key": assoc_s.get("key")})

    # 6. Cross-section consistency.
    # 6a. Abstract/conclusion positive claim vs conclusion/discussion null result or opposite direction.
    abstract_claims = [c for c in claims if c["section"] == "abstract" and c["claim_type"] == "author_claim" and c["strength"] in ("strong", "moderate")]
    conclusion_sents = [s for s in idx.sentences if _arg_sec(s) in ("conclusion", "discussion")]
    for ac in abstract_claims[:4]:
        a_cls = _arg_classify_text(ac["quote"], rules)
        if not a_cls["strong"]:
            continue
        for cs in conclusion_sents:
            c_cls = _arg_classify_text(cs["text"], rules)
            if not c_cls["null"]:
                continue
            if not _arg_overlap(ac["quote"], cs["text"]):
                continue
            title = au.t("摘要强结论与正文结论/讨论的阴性结果不一致", "Positive abstract claim conflicts with a null conclusion/discussion")
            desc = au.t(f"摘要写“{ac['quote'][:160]}”，但正文结论/讨论写“{cs['text'][:160]}”并报告无显著差异；两处对同一结果的表述方向不一致。",
                        f"The abstract states “{ac['quote'][:160]}”, but the conclusion/discussion states “{cs['text'][:160]}” and reports a null result; the two sections disagree on the same result.")
            rec_text = au.t("以结果章节的效应量和显著性为准，统一摘要与结论/讨论的表述；若为不同结局，明确写出各自结局名。",
                            "Use the effect estimate and significance in Results as the source of truth; align abstract, conclusion, and discussion, or name the distinct outcomes explicitly.")
            _arg_add_finding(au, "cross_abstract_conclusion_mismatch", "cross_section_consistency", "argument_chain",
                             "error", "major", ac["source_sentence"], title, desc, rec_text,
                             quote=ac["quote"], evidence_sentences=[ac["source_sentence"], cs],
                             confidence="high", affects_main=True, fixable=True, affects_repro=False,
                             suggested_revision=rec_text,
                             extra={"claim_id": ac["claim_id"], "evidence_sentence_key": cs.get("key"),
                                    "evidence_quote": cs["text"]})
            break

    # 6b. Introduction promises vs methods/results delivery.
    promise_sents = []
    for s in idx.sentences:
        if _arg_sec(s) != "introduction":
            continue
        text = s["text"]
        if re.search(r"(?i)\b(we|this study|this paper|we aimed to|we set out to|we sought to)\b.{0,35}\b(examine|examined|assess|assessed|evaluate|evaluated|investigate|investigated|test|tested|compare|compared|explore|explored|address|addressed|quantify|quantified|estimate|estimated)\b", text) or re.search(r"(?:本研究|本文|我们).{0,12}(考察|评估|检验|比较|分析|探讨|研究)", text):
            promise_sents.append(s)
    for ps in promise_sents[:3]:
        # Extract content tokens after the promise verb; ignore generic study words.
        tail = ps["text"]
        m = re.search(r"(?i)\b(?:examine|examined|assess|assessed|evaluate|evaluated|investigate|investigated|test|tested|compare|compared|explore|explored|address|addressed|quantify|quantified|estimate|estimated)\b(.{5,220})", tail)
        if m:
            tail = m.group(1)
        else:
            m = re.search(r"(?:本研究|本文|我们).{0,12}(?:考察|评估|检验|比较|分析|探讨|研究)(.{2,120})", tail)
            if not m:
                m = re.search(r"(?:考察|评估|检验|比较|分析|探讨|研究)(.{2,120})", tail)
            tail = m.group(1) if m else tail
        generic_promise = {"hypothesis", "hypotheses", "randomized", "randomised", "controlled", "trial",
                           "study", "paper", "article", "aim", "objective", "question", "research", "design",
                           "hypothesis", "protocol", "randomly", "assigned", "test", "testing", "whether"}
        toks = [t for t in _arg_content_tokens(tail) if t not in generic_promise]
        if len(toks) < 2:
            continue
        delivered_text = "\n".join(s2["text"] for s2 in idx.sentences if _arg_sec(s2) in ("methods", "results", "discussion", "conclusion"))
        delivered_norm = _norm_ws(delivered_text)
        missing = [t for t in toks if t not in delivered_norm and not any(t[:5] == d[:5] for d in _arg_content_tokens(delivered_text) if len(d) >= 5)]
        # Only report when a substantive technical/outcome term is absent and at least
        # two promise terms exist; keep it to the explicit promise sentence.
        _generic_cjk = {"考察", "评估", "检验", "比较", "分析", "探讨", "研究", "我们", "本文", "本研究"}
        substantive_missing = [
            t for t in missing
            if (len(t) >= 4) or (re.search(r"[\u4e00-\u9fff]", t) and len(t) == 2 and t not in _generic_cjk
                                  and not re.search(r"[和与的及等在对为]", t))
        ]
        if substantive_missing and len(toks) - len(missing) >= 1:
            title = au.t("引言承诺的问题/结局未在方法与结果中交付", "Introduction promise is not delivered in Methods/Results")
            desc = au.t(f"引言明确提出要考察“{', '.join(toks[:6])}”，但方法与结果/讨论中没有对应的可定位内容（未找到：{', '.join(substantive_missing[:4])}）。",
                        f"The introduction promises to examine “{', '.join(toks[:6])}”, but no corresponding locatable content was found in Methods/Results/Discussion (missing: {', '.join(substantive_missing[:4])}).")
            rec_text = au.t(f"要么在方法与结果中补充“{', '.join(substantive_missing[:3])}”的对应分析/结局，要么把引言承诺改写为实际交付的问题。",
                            f"Either add the corresponding analysis/outcome for “{', '.join(substantive_missing[:3])}” in Methods/Results, or rewrite the introduction promise to match what is delivered.")
            _arg_add_finding(au, "cross_intro_not_delivered", "cross_section_consistency", "argument_chain",
                             "insufficient_evidence", "moderate", ps, title, desc, rec_text,
                             quote=ps["text"], evidence_sentences=[ps], confidence="medium",
                             affects_main=True, fixable=True, affects_repro=False,
                             suggested_revision=rec_text,
                             extra={"promise_terms": toks[:8], "missing_terms": substantive_missing[:6]})
            break

    # 6b-2. Table arithmetic / table-vs-text total consistency.
    for tb in idx.tables:
        rows = tb.get("rows") or []
        if not rows:
            continue
        total_row = None
        total_val = None
        total_col = None
        for r in rows:
            if not r:
                continue
            first = _norm_ws(r[0])
            if any(t in first for t in ("total", "合计", "总计", "all")):
                for ci, cell in enumerate(r[1:], start=1):
                    n = _num(cell.replace("%", ""))
                    if n is not None:
                        total_row, total_val, total_col = r, n, ci
                        break
                if total_val is not None:
                    break
        group_vals = []
        if total_col is not None:
            for r in rows:
                if r is total_row or len(r) <= total_col:
                    continue
                n = _num(str(r[total_col]).replace("%", ""))
                if n is not None:
                    group_vals.append(n)
        if total_val is not None and len(group_vals) >= 2:
            ssum = sum(group_vals)
            if abs(ssum - total_val) > max(0.01, 0.001 * max(abs(total_val), 1.0)):
                tsent = {"text": tb.get("text", ""), "file": tb.get("file"), "page": tb.get("page"),
                         "section": tb.get("section"), "paragraph": None, "sentence": None,
                         "line": tb.get("line"), "key": f"table:{tb.get('table_id')}:{tb.get('line')}"}
                title = au.t("表格分组数值之和与 Total 行不一致", "Table group values do not sum to the Total row")
                desc = au.t(f"表格“{tb.get('table_id', 'Table')}”的 Total={total_val:g}，但同列分组值之和={ssum:g}，存在算术/转录不一致。",
                            f"In table “{tb.get('table_id', 'Table')}”, the Total row is {total_val:g}, but the group values in the same column sum to {ssum:g}; this is an arithmetic/transcription inconsistency.")
                rec_text = au.t("逐行核对表格分组数与 Total/合计，修正算术或脚注；若分组有重叠/缺失，补充说明并重新计算合计。",
                                "Recheck group values against the Total row, correct the arithmetic or footnote, and explain any overlap/missing group before recomputing the total.")
                _arg_add_finding(au, "cross_table_total_mismatch", "cross_section_consistency", "statistical_reporting",
                                 "error", "moderate", tsent, title, desc, rec_text,
                                 quote=tb.get("text", ""), confidence="high",
                                 affects_main=False, fixable=True, affects_repro=True,
                                 suggested_revision=rec_text,
                                 extra={"table_id": tb.get("table_id"), "total_row_value": total_val,
                                        "group_sum": ssum, "group_values": group_vals})
        # Compare an explicit table Total to a Results total-N statement.
        if total_val is not None:
            nums = _extract_numeric_mentions(idx)
            for x in nums.get("total_n", []):
                if _arg_sec(x["sentence"]) == "results" and x.get("role") in ("actual", "unknown"):
                    if abs(float(x["value"]) - total_val) > 0.01:
                        tsent = {"text": tb.get("text", ""), "file": tb.get("file"), "page": tb.get("page"),
                                 "section": tb.get("section"), "paragraph": None, "sentence": None,
                                 "line": tb.get("line"), "key": f"table:{tb.get('table_id')}:{tb.get('line')}"}
                        title = au.t("表格 Total 与正文报告的样本量总数不一致", "Table total conflicts with the Results sample-size total")
                        desc = au.t(f"表格“{tb.get('table_id', 'Table')}”的 Total={total_val:g}，而结果句“{x['sentence']['text'][:150]}”报告总数={x['value']}。",
                                    f"Table “{tb.get('table_id', 'Table')}” reports Total={total_val:g}, while the Results sentence “{x['sentence']['text'][:150]}” reports total={x['value']}.")
                        rec_text = au.t("统一表格与正文的样本量口径，明确分析集和缺失/排除流程，修正任何转录错误。",
                                        "Reconcile the table and Results sample-size denominators, define the analysis set and exclusions, and correct transcription errors.")
                        _arg_add_finding(au, "cross_table_text_total_mismatch", "cross_section_consistency", "statistical_reporting",
                                         "error", "moderate", tsent, title, desc, rec_text,
                                         quote=tb.get("text", ""), evidence_sentences=[x["sentence"]],
                                         confidence="high", affects_main=True, fixable=True, affects_repro=True,
                                         suggested_revision=rec_text,
                                         extra={"table_id": tb.get("table_id"), "table_total": total_val,
                                                "results_total": x["value"], "evidence_quote": x["sentence"]["text"]})
                        break

    # 6c. Methods/Results timepoint mismatch.
    def _timepoints(sec: str) -> set[str]:
        vals = set()
        for s in idx.sentences:
            if _arg_sec(s) != sec:
                continue
            txt = s["text"].lower()
            for m in re.finditer(r"(?i)(\d+(?:\.\d+)?)\s*(week|weeks|month|months|day|days|year|years|小时|天|周|月|年)", txt):
                vals.add((m.group(1), m.group(2).lower().rstrip("s")))
        return vals
    mt, rt = _timepoints("methods"), _timepoints("results")
    if mt and rt:
        mset = {f"{a} {b}" for a, b in mt}
        rset = {f"{a} {b}" for a, b in rt}
        if not (mset & rset):
            # Same numeric timepoint set but different units is also a mismatch.
            ms = next((s for s in idx.sentences if _arg_sec(s) == "methods" and re.search(r"(?i)\d+\s*(week|month|day|year|周|月|天|年)", s["text"])), None)
            rs = next((s for s in idx.sentences if _arg_sec(s) == "results" and re.search(r"(?i)\d+\s*(week|month|day|year|周|月|天|年)", s["text"])), None)
            if ms and rs:
                title = au.t("方法与结果的时间点/随访时长口径不一致", "Methods and Results use different timepoints/follow-up durations")
                desc = au.t(f"方法报告时间点“{', '.join(sorted(mset))}”，结果报告时间点“{', '.join(sorted(rset))}”，两者没有共同时间点；需要核对是否为不同结局或随访章节错位。",
                            f"Methods reports timepoint(s) “{', '.join(sorted(mset))}”, while Results reports “{', '.join(sorted(rset))}” with no shared timepoint; check for a different outcome or misplaced follow-up.")
                rec_text = au.t("核对方法与结果中的时间点/随访时长，明确主要结局对应时间点；若为不同结局，分别写明，不能把不同时间点的结果当作同一主要结果。",
                                "Reconcile timepoints/follow-up in Methods and Results and state the primary-outcome timepoint; if these are different outcomes, label them and do not treat them as the same primary result.")
                _arg_add_finding(au, "cross_methods_results_timepoint", "cross_section_consistency", "fact_check",
                                 "error", "major", ms, title, desc, rec_text,
                                 quote=ms["text"], evidence_sentences=[ms, rs], confidence="high",
                                 affects_main=True, fixable=True, affects_repro=True,
                                 suggested_revision=rec_text,
                                 extra={"methods_timepoints": sorted(mset), "results_timepoints": sorted(rset)})

    # 6d. Table total vs text total (lightweight, only when both are explicit).
    try:
        # Reuse the prior numeric extractor only for explicit total-N statements.
        nums = _extract_numeric_mentions(idx)
        totals = [x for x in nums.get("total_n", []) if x.get("role") in ("actual", "unknown")]
        # Methods vs results actual totals.
        mtot = next((x["value"] for x in totals if _arg_sec(x["sentence"]) == "methods"), None)
        rtot = next((x["value"] for x in totals if _arg_sec(x["sentence"]) == "results"), None)
        if mtot is not None and rtot is not None and mtot != rtot:
            ms = next(x["sentence"] for x in totals if _arg_sec(x["sentence"]) == "methods" and x["value"] == mtot)
            rs = next(x["sentence"] for x in totals if _arg_sec(x["sentence"]) == "results" and x["value"] == rtot)
            title = au.t("方法与结果的样本量总数不一致", "Methods and Results report different total sample sizes")
            desc = au.t(f"方法报告样本量 {mtot}，结果报告 {rtot}；若为不同分析集/失访后样本，需要明确标注分析集与流程。",
                        f"Methods reports N={mtot} while Results reports N={rtot}; if these are different analysis sets or post-attrition samples, label the sets and flow explicitly.")
            rec_text = au.t("统一方法与结果的样本量口径，明确入组、随机、失访、剔除和最终分析数（流程图/表），并说明差异原因。",
                            "Reconcile the sample-size denominators across Methods and Results; state enrolled, randomized, lost, excluded, and analyzed counts (flow diagram/table) and explain differences.")
            _arg_add_finding(au, "cross_methods_results_sample", "cross_section_consistency", "statistical_reporting",
                             "error", "major", ms, title, desc, rec_text,
                             quote=ms["text"], evidence_sentences=[ms, rs], confidence="high",
                             affects_main=True, fixable=True, affects_repro=True,
                             suggested_revision=rec_text,
                             extra={"methods_total": mtot, "results_total": rtot})
    except Exception:
        pass

    # Mark claims/matrix/audit metadata. Remove the in-memory sentence object
    # (it contains parser back-references) before JSON serialization.
    for _claim in claims:
        _claim.pop("source_sentence", None)
    au.claims = claims
    au.claim_evidence_matrix = matrix
    au.additional_notes.append(f"Extracted {len(claims)} claims; built {len(matrix)} claim-evidence alignments.")


def _coverage(idx: "Index", rules: dict[str, Any], findings: list[dict[str, Any]]) -> dict[str, Any]:
    check_facets = rules.get("check_facets", {})
    review_facets = rules.get("review_facets", {})
    lang_note = "checked" if idx.has_text else "no readable scientific text"

    def facet_status(facet: str, field: str) -> dict[str, Any]:
        relevant = [f for f in findings if f.get(field) == facet]
        substantive = [f for f in relevant if f.get("severity") != "suggestion"]
        if not idx.has_text:
            status = "not_checked"
        elif facet == "severity_revision":
            # This direction is a quality gate on findings rather than a separate
            # defect class: pass when every finding has a severity basis and a
            # sentence-level revision suggestion.
            ok = all(f.get("severity_basis") and f.get("suggested_revision") for f in findings)
            status = "checked_pass" if ok else "issue_found"
        elif substantive:
            if all(f.get("defect_type") == "insufficient_evidence" for f in substantive):
                status = "insufficient_evidence"
            else:
                status = "issue_found"
        else:
            status = "checked_pass"
        return {"status": status, "finding_ids": [f["id"] for f in relevant], "count": len(relevant), "note": lang_note}

    check_cov = {k: {**v, **facet_status(k, "check_facet")} for k, v in check_facets.items()}
    review_cov = {k: {**v, **facet_status(k, "review_facet")} for k, v in review_facets.items()}
    matrix = []
    for k, v in check_cov.items():
        matrix.append({"axis": "check", "facet": k, "label": v.get("en"), "status": v["status"], "count": v["count"]})
    for k, v in review_cov.items():
        matrix.append({"axis": "review", "facet": k, "label": v.get("en"), "status": v["status"], "count": v["count"]})
    return {"check_facets": check_cov, "review_facets": review_cov, "matrix": matrix,
            "directions": check_cov}


def _is_known_contract_field(field: str) -> bool:
    key = _norm(field)
    known = {
        "caseid", "id", "status", "reviewstatus", "reviewsummary", "summary",
        "overallassessment", "overallconclusion", "conclusion", "findings",
        "issues", "logicissues", "argumentissues", "reviewfindings", "problems", "comments", "reviewcomments",
        "claims", "claiminventory", "claimlist", "claimlist", "claimslist", "coreclaims",
        "claimevidencematrix", "claimevidence", "evidencematrix", "claimmatrix", "evidencealignment",
        "coverage", "coveragematrix", "completeness", "directions", "pendingreview",
        "needsreview", "pending", "unchecked", "uncheckeditems", "uncertainty",
        "uncertainties", "limitations", "sources", "sourcefiles", "materials",
        "changerecords", "changelog", "changes", "checks", "validation",
        "reviewreport", "report", "reviewresult", "auditresult", "auditreport",
        "reviewnotes", "statusreason", "language", "checkfacets", "reviewfacets",
        "outputcontract", "taskid", "casename",
        "crosssectionchecks", "consistencychecks", "consistency", "reasoningchecks",
        "reasoningissues", "evidencechecks", "revisionsuggestions", "recommendations",
        "severityguidelines", "severitylevels", "severitysummary", "severitycounts",
        "severityrationales", "claimcount", "claimscount", "findingcount", "findingscount",
        "logicissuecount", "claimtype", "claimtypes", "severityassessment", "severityanalysis", "revisionplan", "logicfindings", "consistencyfindings", "argumentanalysis", "claimassessment", "claimreview", "claimevidencemap", "claimevidencepairs", "evidencealignment", "overallstatus",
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
        "logicissues": ctx["findings"],
        "argumentissues": ctx["findings"],
        "reviewfindings": ctx["findings"],
        "problems": ctx["findings"],
        "comments": ctx["findings"],
        "reviewcomments": ctx["findings"],
        "claims": ctx["claims"],
        "claiminventory": ctx["claims"],
        "coreclaims": ctx.get("core_claims", []),
        "claimlist": ctx["claims"],
        "claimslist": ctx["claims"],
        "claimevidencematrix": ctx["claim_evidence_matrix"],
        "claimevidence": ctx["claim_evidence_matrix"],
        "evidencematrix": ctx["claim_evidence_matrix"],
        "claimmatrix": ctx["claim_evidence_matrix"],
        "coverage": ctx["coverage"],
        "coveragematrix": ctx["coverage"],
        "completeness": ctx["coverage"],
        "directions": ctx["coverage"].get("directions"),
        "crosssectionchecks": ctx["cross_section_checks"],
        "consistencychecks": ctx["cross_section_checks"],
        "consistency": ctx["cross_section_checks"],
        "reasoningchecks": ctx["reasoning_checks"],
        "reasoningissues": ctx["reasoning_checks"],
        "evidencechecks": ctx["evidence_checks"],
        "revisionsuggestions": ctx["revision_suggestions"],
        "recommendations": ctx["revision_suggestions"],
        "severityguidelines": ctx["severity_guidelines"],
        "severitylevels": ctx["severity_guidelines"],
        "severitysummary": ctx["severity_summary"],
        "severitycounts": ctx["severity_summary"],
        "severityrationales": ctx["severity_rationales"],
        "severityassessment": {"summary": ctx["severity_summary"], "rationales": ctx["severity_rationales"],
                               "guidelines": ctx["severity_guidelines"]},
        "severityanalysis": {"summary": ctx["severity_summary"], "rationales": ctx["severity_rationales"],
                             "guidelines": ctx["severity_guidelines"]},
        "revisionplan": ctx["revision_suggestions"],
        "logicfindings": ctx["findings"],
        "consistencyfindings": ctx["cross_section_checks"],
        "argumentanalysis": ctx["review_report"],
        "claimassessment": ctx["claims"],
        "claimreview": ctx["claims"],
        "claimevidencemap": ctx["claim_evidence_matrix"],
        "claimevidencepairs": ctx["claim_evidence_matrix"],
        "evidencealignment": ctx["claim_evidence_matrix"],
        "overallstatus": ctx["status"],
        "reviewstatus": ctx["status"],
        "claimcount": len(ctx["claims"]),
        "claimscount": len(ctx["claims"]),
        "findingcount": len(ctx["findings"]),
        "findingscount": len(ctx["findings"]),
        "logicissuecount": len(ctx["findings"]),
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
        typ = str(spec.get("type", "")).lower()
        if key in ("reviewsummary", "summary", "overallassessment", "overallconclusion", "conclusion"):
            if "object" in typ:
                return {"text": val, "counts": ctx.get("counts", {})}
            return val
        return val
    # Suffix/word fallback, but avoid mapping generic id/status fields to case_id.
    for known_key, val in aliases.items():
        if known_key in ("id", "status") and key not in ("caseid", "status"):
            continue
        if known_key in key or key in known_key:
            return val
    return _neutral_for_spec(spec)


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
