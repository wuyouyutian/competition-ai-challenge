#!/usr/bin/env python3
"""Case input adapter.

The evaluator hands the Skill /input/case.json.  The exact auxiliary file
layout is case-dependent, so this module resolves a small set of explicit
forms instead of assuming one filename:

* material_path / material / source_path: text, Markdown, or PDF
* content / text / material_text: inline text
* files[]: first .txt/.md/.pdf file next to case.json
* a case directory containing one .txt/.md/.pdf

PDF text is extracted with pdftotext when available, then with pypdf.  A
missing extraction tool is reported, never silently treated as empty text.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

TEXT_EXT = {".txt", ".md", ".markdown", ".rst", ".csv", ".tsv"}
PDF_EXT = {".pdf"}


class CaseInputError(RuntimeError):
    pass


def _read_text_file(path: Path) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def _pdf_text(path: Path) -> tuple[str, str]:
    """Return (text, extractor).  Raise if both extractors fail."""
    errors = []
    try:
        cp = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            check=False, capture_output=True, text=True, timeout=60,
        )
        if cp.returncode == 0 and cp.stdout.strip():
            return cp.stdout, "pdftotext"
        errors.append(f"pdftotext rc={cp.returncode}: {cp.stderr[:160]}")
    except (OSError, subprocess.SubprocessError) as exc:
        errors.append(f"pdftotext: {type(exc).__name__}: {exc}")
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        if text.strip():
            return text, "pypdf"
        errors.append("pypdf: no text layer")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"pypdf: {type(exc).__name__}: {exc}")
    raise CaseInputError("PDF text extraction failed: " + " | ".join(errors))


def _resolve_file(raw: str, base: Path) -> Path:
    p = Path(raw)
    if not p.is_absolute():
        p = base / p
    return p.resolve()


def _pick_material_file(base: Path) -> Path | None:
    for ext in (".txt", ".md", ".markdown", ".pdf"):
        hit = sorted(base.glob(f"*{ext}"))
        if len(hit) == 1:
            return hit[0]
    return None


def load_case(case_path: str | os.PathLike) -> dict[str, Any]:
    """Load a case JSON or a material file.

    Returns a normalized dict with at least case_id, title, text, source and
    raw case metadata.  It does not create any output or call an LLM.
    """
    p = Path(case_path).resolve()
    if not p.exists():
        raise CaseInputError(f"case not found: {p}")
    base = p.parent
    raw: dict[str, Any] = {}
    if p.suffix.lower() == ".json":
        raw = json.loads(_read_text_file(p))
        if not isinstance(raw, dict):
            raise CaseInputError("case JSON must be an object")
        case_id = str(raw.get("case_id") or raw.get("id") or p.stem)
        title = str(raw.get("title") or raw.get("name") or "")
    else:
        case_id = p.stem
        title = ""

    text = ""
    source = ""
    source_path = ""
    material = None
    for key in ("material_path", "source_path", "material", "file"):
        if isinstance(raw.get(key), str) and raw[key].strip():
            material = raw[key]
            break
    inline_keys = ("content", "text", "material_text", "source_text")
    for key in inline_keys:
        if isinstance(raw.get(key), str) and raw[key].strip():
            text = raw[key]
            source = f"inline:{key}"
            break

    if not text and material:
        mp = _resolve_file(material, base)
        source_path = str(mp)
        if not mp.exists():
            raise CaseInputError(f"material_path not found: {mp}")
        if mp.suffix.lower() in PDF_EXT:
            text, source = _pdf_text(mp)
        else:
            text = _read_text_file(mp)
            source = "text"
    elif not text and isinstance(raw.get("files"), list):
        for item in raw["files"]:
            if not isinstance(item, str):
                continue
            fp = _resolve_file(item, base)
            if fp.suffix.lower() in TEXT_EXT | PDF_EXT:
                source_path = str(fp)
                text, source = (_pdf_text(fp) if fp.suffix.lower() in PDF_EXT
                                else (_read_text_file(fp), "text"))
                break

    if not text and not raw.get("entities"):
        fp = _pick_material_file(base)
        if fp:
            source_path = str(fp)
            text, source = (_pdf_text(fp) if fp.suffix.lower() in PDF_EXT
                            else (_read_text_file(fp), "text"))

    if not title:
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        title = first[:120] or case_id
    if not text and not raw.get("entities"):
        raise CaseInputError(
            f"no readable material in {p}; expected material_path/content/files "
            "or one .txt/.md/.pdf beside the case"
        )
    raw["_normalized"] = {
        "case_id": case_id, "title": title, "text": text,
        "source": source, "source_path": source_path,
    }
    return raw


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Resolve /input/case.json to text")
    ap.add_argument("case")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    try:
        raw = load_case(a.case)
    except CaseInputError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1
    norm = raw["_normalized"]
    out = a.out or ""
    if out:
        Path(out).write_text(norm["text"], encoding="utf-8")
    print(json.dumps({k: norm[k] for k in ("case_id", "title", "source", "source_path")}
                     | {"chars": len(norm["text"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
