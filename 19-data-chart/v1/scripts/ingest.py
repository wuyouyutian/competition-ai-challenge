#!/usr/bin/env python3
"""L1 输入路由：扩展名 + magic bytes + 首行特征；CSV/XLSX/PDF 文本/图像。"""
from __future__ import annotations
import csv, os, re

MAGIC = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg",
         b"%PDF": "application/pdf", b"PK\x03\x04": "application/zip"}


def probe(path: str) -> dict:
    with open(path, "rb") as f:
        head = f.read(8)
    kind = next((v for k, v in MAGIC.items() if head.startswith(k)), None)
    ext = os.path.splitext(path)[1].lower()
    if kind == "application/zip" and ext in (".xlsx", ".xlsm"):
        fmt = "xlsx"
    elif kind == "application/pdf" or ext == ".pdf":
        fmt = "pdf"
    elif kind in ("image/png", "image/jpeg") or ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff"):
        fmt = "image"
    else:
        fmt = "csv"
    first = ""
    if fmt == "csv":
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            first = f.readline().strip()
    return {"format": fmt, "magic": kind or "text", "ext": ext, "first_line": first[:120]}


def read_csv(path: str):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    return [h.strip() for h in rows[0]], rows[1:], {"status": "ok"}


def read_xlsx(path: str, spec: dict):
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True, read_only=False)
    wbf = load_workbook(path, data_only=False, read_only=False)
    sheets = wb.sheetnames
    name = spec.get("sheet") or sheets[0]
    ws = wb[name]
    merged = []
    fill = {}
    merged_fill = []
    for rng in ws.merged_cells.ranges:
        tl = ws.cell(row=rng.min_row, column=rng.min_col).value
        merged.append({"range": str(rng), "top_left": tl})
        for r in range(rng.min_row, rng.max_row + 1):
            for c in range(rng.min_col, rng.max_col + 1):
                if (r, c) != (rng.min_row, rng.min_col):
                    merged_fill.append(f"{r},{c}")
        for r in range(rng.min_row, rng.max_row + 1):
            for c in range(rng.min_col, rng.max_col + 1):
                if (r, c) != (rng.min_row, rng.min_col):
                    fill[(r, c)] = None
    formula_missing = 0
    for r in range(1, ws.max_row + 1):
        for c in range(1, ws.max_column + 1):
            fv = wbf[name].cell(row=r, column=c).value
            if isinstance(fv, str) and fv.startswith("=") and ws.cell(row=r, column=c).value is None:
                formula_missing += 1
    rows = []
    for r in range(1, ws.max_row + 1):
        row = []
        for c in range(1, ws.max_column + 1):
            if (r, c) in fill:
                row.append(fill[(r, c)])
            else:
                row.append(ws.cell(row=r, column=c).value)
        rows.append(row)
    rows = [[v for v in row] for row in rows]
    # 去掉全空行
    rows = [r for r in rows if any(v not in (None, "") for v in r)]
    if not rows:
        return [], [], {"format": "xlsx", "sheet_used": name, "sheets": sheets,
                        "merged_ranges": merged, "status": "table_unavailable",
                        "reason": "工作表为空"}
    headers = [str(v).strip() if v is not None else f"col{i}" for i, v in enumerate(rows[0], 1)]
    body = []
    for row in rows[1:]:
        body.append(list(row))
    meta = {"format": "xlsx", "sheet_used": name, "sheets": sheets,
            "merged_ranges": merged, "merged_fill": merged_fill, "status": "ok",
            "formula_cache_missing": formula_missing}
    return headers, body, meta


def _pdf_plumber(path: str, spec: dict):
    import pdfplumber
    rows, pages_used, tables_found = [], [], 0
    with pdfplumber.open(path) as pdf:
        pages = [spec["page"] - 1] if spec.get("page") else list(range(len(pdf.pages)))
        for i in pages:
            if not (0 <= i < len(pdf.pages)):
                continue
            for t in pdf.pages[i].extract_tables() or []:
                tables_found += 1
                clean = [["" if v is None else str(v).strip() for v in row] for row in t if row]
                if len(clean) >= 2 and max(len(r) for r in clean) >= 2:
                    rows = clean
                    pages_used.append(i + 1)
                    break
            if rows:
                break
    if not rows:
        return [], [], {"engine": "pdfplumber", "tables_found": tables_found}
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    return rows[0], rows[1:], {"engine": "pdfplumber", "tables_found": tables_found,
                               "page_used": pages_used}


def _pdf_pypdf(path: str, spec: dict):
    from pypdf import PdfReader
    r = PdfReader(path)
    pages = [spec["page"] - 1] if spec.get("page") else list(range(len(r.pages)))
    lines = []
    for i in pages:
        if 0 <= i < len(r.pages):
            lines += [ln.strip() for ln in (r.pages[i].extract_text() or "").splitlines() if ln.strip()]
    if len(lines) < 2:
        return [], [], {"engine": "pypdf", "reason": "PDF 无文本层或文本不足，无法切表；未做 OCR"}
    split = re.compile(r"\s{2,}|\t+")
    rows = [split.split(ln) for ln in lines if split.search(ln)]
    if len(rows) < 2:
        rows = [ln.split() for ln in lines]
    width = max(len(x) for x in rows)
    if width < 2:
        return [], [], {"engine": "pypdf", "reason": "PDF 文本只有单列，无法恢复表格结构"}
    rows = [x + [""] * (width - len(x)) for x in rows]
    return rows[0], rows[1:], {"engine": "pypdf", "text_lines": len(lines)}


def read_pdf(path: str, spec: dict, engine: str = "auto"):
    meta = {"format": "pdf"}
    if engine in ("auto", "pdfplumber"):
        try:
            h, b, m = _pdf_plumber(path, spec)
            if h:
                return h, b, {**meta, **m, "status": "ok"}
            meta["pdfplumber_reason"] = "未检出表格边框/对齐"
        except Exception as exc:
            meta["pdfplumber_reason"] = f"pdfplumber 失败: {type(exc).__name__}"
    if engine == "pdfplumber":
        return [], [], {**meta, "status": "table_unavailable",
                        "reason": meta.get("pdfplumber_reason", "pdfplumber 未检出表格")}
    h, b, m = _pdf_pypdf(path, spec)
    if not h:
        return [], [], {**meta, **m, "status": "table_unavailable", "reason": m.get("reason")}
    return h, b, {**meta, **m, "status": "ok", "fallback_from": "pdfplumber" if engine == "auto" else None}


def read_image(path: str, spec: dict):
    return [], [], {"format": "image", "status": "table_unavailable",
                    "reason": "图像源需人工读数；OCR 已禁用（错值比缺失严重）",
                    "needs_manual_review": True}


def read_table(path: str, spec: dict):
    p = probe(path)
    fmt = spec.get("format") or p["format"]
    if fmt == "xlsx":
        h, b, m = read_xlsx(path, spec)
    elif fmt == "pdf":
        h, b, m = read_pdf(path, spec, spec.get("pdf_engine", "auto"))
    elif fmt == "image":
        h, b, m = read_image(path, spec)
    else:
        h, b, m = read_csv(path)
    m = {**p, **m}
    return h, b, m
