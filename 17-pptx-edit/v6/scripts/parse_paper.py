#!/usr/bin/env python3
"""论文材料（Markdown/TXT/PDF/DOCX）→ paper.json：贡献句、章节、图/表编号与标题、带单位数值。"""
from __future__ import annotations
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

FIG_RE = re.compile(r"^\s*(?:图|Figure|Fig\.?)\s*(\d+)\s*[：:.\-]?\s*(.+)$")
TAB_RE = re.compile(r"^\s*(?:表|Table)\s*(\d+)\s*[：:.\-]?\s*(.+)$")
HEAD_RE = re.compile(r"^\s*#{1,4}\s*(.+)$")
PLAIN_HEAD_RE = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*[\.、)]?\s*)?"
    r"(摘要|Abstract|引言|Introduction|背景|Background|材料与方法|Materials?\s+and\s+Methods?|"
    r"方法|Methods?|结果|Results?|讨论|Discussion|结论|Conclusions?|局限|Limitations?|参考文献|References?)"
    r"\s*[：:\-]?\s*(.{0,60})$", re.I)
NUM_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(%|％|μmol/L|mmol/L|mg/kg|mg/L|μg/mL|μg|mg|ng|mL|μL|nm|μm|mm|cm|kg|g|倍|℃|个月|周|天|h|min|d|年)")
CONTRIB_WORDS = ("提出", "旨在", "我们", "本文", "限制", "亟需", "we ", "We ", "propose")
METHOD_WORDS = ("采用", "构建", "通过", "方法", "合成", "制备", "粒径")
RESULT_WORDS = ("结果", "显示", "提高", "降低", "表明", "达到", "延长", "减少", "提示", "生存")


def sentences(line: str):
    # 英文句点只在后接空白时切句，避免把 68.4% 拆成 68. / 4%
    return [s.strip() for s in re.split(r"(?<=[。；;!?])\s*|(?<=\.)\s+", line) if s.strip()]


def _plain_heading(raw: str) -> str | None:
    """Recognise plain PDF/Word section headings without adding source markers."""
    line = raw.strip()
    if not line or len(line) > 90:
        return None
    if line[-1] in "。；;，,？?！!:":
        return None
    m = PLAIN_HEAD_RE.match(line)
    if not m:
        return None
    title = (m.group(1) + (" " + m.group(2).strip() if m.group(2).strip() else "")).strip()
    return title or None


def parse(text: str, case_id: str = "case") -> dict:
    lines = text.splitlines()
    title = next((ln.lstrip("# ").strip() for ln in lines if ln.startswith("#")), "")
    sections, figures, tables, claims, values = [], [], [], [], []
    cur = None
    for i, raw in enumerate(lines, 1):
        h = HEAD_RE.match(raw)
        if h:
            cur = h.group(1).strip()
            sections.append({"title": cur, "line": i})
            continue
        ph = _plain_heading(raw)
        if ph:
            cur = ph
            sections.append({"title": cur, "line": i})
            continue
        f = FIG_RE.match(raw)
        if f:
            figures.append({"id": int(f.group(1)), "caption": f.group(2).strip(), "line": i,
                            "section": cur})
            continue
        t = TAB_RE.match(raw)
        if t:
            tables.append({"id": int(t.group(1)), "caption": t.group(2).strip(), "line": i,
                           "section": cur})
            continue
        for s in sentences(raw):
            for m in NUM_RE.finditer(s):
                values.append({"raw": m.group(0), "value": float(m.group(1)),
                               "unit": m.group(2), "line": i, "quote": s})
            if any(w in s for w in CONTRIB_WORDS) or any(w in s for w in METHOD_WORDS) or \
               any(w in s for w in RESULT_WORDS):
                claims.append({"sentence": s, "line": i, "section": cur})
    if not sections:
        first_line = next(((n, ln.strip()) for n, ln in enumerate(lines, 1) if ln.strip()),
                          (1, "正文"))
        sections.append({"title": first_line[1][:80] or "正文", "line": first_line[0]})
        if not title:
            title = first_line[1][:120]
    return {"case_id": case_id, "title": title, "sections": sections,
            "figures": figures, "tables": tables, "claims": claims,
            "values": values, "chars": len(text), "lines": len(lines)}


def read_source_text(path: str) -> str:
    """Read Markdown/text, or extract actual PDF/DOCX source deterministically."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".pdf":
        try:
            r = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(p), "-"],
                               capture_output=True, text=True, timeout=120)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.replace("\f", "\n")
        except Exception:
            pass
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(p))
            text = "\n\n".join((page.extract_text() or "") for page in reader.pages)
            if text.strip():
                return text
        except Exception:
            pass
        raise RuntimeError("PDF text extraction failed (pdftotext/pypdf)")
    if suffix == ".docx":
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        try:
            with zipfile.ZipFile(p) as z:
                root = ET.fromstring(z.read("word/document.xml"))
            paras = []
            for para in root.iter(ns + "p"):
                line = "".join((t.text or "") for t in para.iter(ns + "t")).strip()
                if line:
                    paras.append(line)
            if paras:
                return "\n".join(paras)
        except Exception:
            pass
        raise RuntimeError("DOCX text extraction failed")
    return p.read_text(encoding="utf-8")


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("paper")
    ap.add_argument("--out", default="paper.json")
    ap.add_argument("--case-id", default="case")
    a = ap.parse_args()
    spec = parse(read_source_text(a.paper), a.case_id)
    json.dump(spec, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps({"sections": len(spec["sections"]), "figures": len(spec["figures"]),
                      "tables": len(spec["tables"]), "claims": len(spec["claims"]),
                      "values": len(spec["values"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
