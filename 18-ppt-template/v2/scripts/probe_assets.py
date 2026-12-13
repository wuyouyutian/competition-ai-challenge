#!/usr/bin/env python3
"""Probe files by extension + magic and emit image / table / chart_data assets.

Does not use field names: table shape and column value types are inferred from content.
"""
from __future__ import annotations
import csv, io, json, re, zipfile
from pathlib import Path

IMAGE_EXT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
             ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp",
             ".tif": "image/tiff", ".tiff": "image/tiff"}
TABLE_EXT = {".csv": "text/csv", ".tsv": "text/tab-separated-values",
             ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
             ".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12"}
PDF_EXT = {".pdf": "application/pdf"}


def _head(path: Path) -> bytes:
    try:
        return path.read_bytes()[:8]
    except Exception:
        return b""


def sniff(path: Path) -> str:
    h = _head(path)
    if h.startswith(b"\x89PNG\r\n\x1a\n"): return "image/png"
    if h.startswith(b"\xff\xd8\xff"): return "image/jpeg"
    if h.startswith((b"GIF87a", b"GIF89a")): return "image/gif"
    if h.startswith(b"%PDF"): return "application/pdf"
    if h.startswith(b"PK\x03\x04"): return "zip"
    ext = path.suffix.lower()
    return IMAGE_EXT.get(ext) or TABLE_EXT.get(ext) or PDF_EXT.get(ext) or "application/octet-stream"


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")


def _clean_row(row) -> list[str]:
    return ["" if x is None else str(x).strip() for x in row]


def read_table(path: Path, sheet: str | None = None) -> dict | None:
    """Read CSV/TSV/XLSX into headers + rows; returns None when not a 2-D table."""
    ext = path.suffix.lower()
    headers, rows, sheet_name = [], [], None
    if ext in (".csv", ".tsv"):
        text = _decode(path.read_bytes())
        sample = text[:4096]
        delim = "\t" if ext == ".tsv" else ","
        try:
            delim = csv.Sniffer().sniff(sample, delimiters=",\t;|").delimiter
        except Exception:
            pass
        all_rows = list(csv.reader(io.StringIO(text), delimiter=delim))
        all_rows = [r for r in all_rows if any(str(x).strip() for x in r)]
        if not all_rows:
            return None
        headers, rows = _clean_row(all_rows[0]), [_clean_row(r) for r in all_rows[1:]]
    elif ext in (".xlsx", ".xlsm"):
        try:
            import openpyxl
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb.active
            sheet_name = ws.title
            all_rows = [list(r) for r in ws.iter_rows(values_only=True)]
            all_rows = [r for r in all_rows if any(str(x).strip() if x is not None else "" for x in r)]
            if not all_rows:
                return None
            headers, rows = _clean_row(all_rows[0]), [_clean_row(r) for r in all_rows[1:]]
            wb.close()
        except Exception:
            return None
    elif ext == ".pdf":
        # Basic PDF table heuristic: contiguous pipe/tab/multi-space lines.
        try:
            from pypdf import PdfReader
            text = "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
        except Exception:
            return None
        lines = [x.strip() for x in text.splitlines() if x.strip()]
        parsed = []
        for line in lines:
            cells = re.split(r"\s*\|\s*|\t|\s{2,}", line)
            if len(cells) >= 2:
                parsed.append(cells)
        if len(parsed) < 2:
            return None
        headers, rows = parsed[0], parsed[1:]
    else:
        return None
    headers = [h for h in headers]
    if len(headers) < 2 or not any(headers):
        return None
    width = max([len(headers)] + [len(r) for r in rows])
    if width < 2 or len(rows) < 1:
        return None
    headers = headers + [""] * (width - len(headers))
    rows = [r + [""] * (width - len(r)) for r in rows]
    return {"headers": headers, "rows": rows, "row_count": len(rows),
            "col_count": width, "sheet": sheet_name}


def _num(x: str) -> bool:
    try:
        float(str(x).replace(",", "").replace("%", ""))
        return True
    except Exception:
        return False


def column_profile(table: dict) -> tuple[list[dict], list[int], list[int]]:
    headers, rows = table["headers"], table["rows"]
    profiles, numeric, categorical = [], [], []
    for i, h in enumerate(headers):
        vals = [r[i] for r in rows if r[i] != ""]
        n_num = sum(1 for v in vals if _num(v))
        ratio = n_num / len(vals) if vals else 0
        kind = "numeric" if ratio >= 0.8 and vals else "categorical"
        profiles.append({"name": h, "kind": kind, "numeric_ratio": round(ratio, 3),
                         "sample": vals[:3]})
        (numeric if kind == "numeric" else categorical).append(i)
    return profiles, numeric, categorical


def chart_data(table: dict) -> dict | None:
    profiles, numeric, categorical = column_profile(table)
    if not numeric or not categorical or table["row_count"] < 2:
        return None
    cat = categorical[0]
    val = numeric[0]
    labels = [r[cat] for r in table["rows"]]
    values = []
    for r in table["rows"]:
        v = r[val].replace(",", "").replace("%", "")
        values.append(float(v))
    return {"kind": "chart_data", "labels": labels, "values": values,
            "category_column": table["headers"][cat],
            "value_columns": [table["headers"][i] for i in numeric],
            "columns": table["headers"], "row_count": table["row_count"],
            "profiles": profiles}


def _asset_id(path: Path, kind: str, used: set[str]) -> str:
    base = re.sub(r"[^A-Za-z0-9_.-]+", "-", path.stem).strip("-") or "asset"
    aid = f"{base}-{kind}"
    n = 1
    while aid in used:
        n += 1
        aid = f"{base}-{kind}-{n}"
    used.add(aid)
    return aid


def probe(path: Path, base: Path) -> list[dict]:
    mime = sniff(path)
    ext = path.suffix.lower()
    loc = str(path.relative_to(base)) if path.is_relative_to(base) else str(path)
    if mime.startswith("image/"):
        try:
            from PIL import Image
            with Image.open(path) as im:
                w, h = im.size
                fmt = im.format
        except Exception:
            return []
        return [{"asset_id": _asset_id(path, "image", set()), "kind": "image",
                 "path": str(path), "mime": mime, "source_locator": f"file:{loc}",
                 "confidence": 0.98, "basis": ["extension", "magic:image", "PIL.decode"],
                 "width": w, "height": h, "format": fmt}]
    table = read_table(path) if (mime.startswith("text/") or ext in TABLE_EXT or mime == "application/pdf" or mime == "zip") else None
    if table is None:
        return []
    used = set()
    out = [{"asset_id": _asset_id(path, "table", used), "kind": "table",
            "path": str(path), "mime": mime, "source_locator": f"file:{loc}",
            "confidence": 0.94, "basis": ["extension" if ext else "magic", "header+rows", "2-D shape"],
            "columns": table["headers"], "row_count": table["row_count"],
            "col_count": table["col_count"], "sheet": table.get("sheet"),
            "preview_rows": table["rows"][:3],
            "table": {"headers": table["headers"], "rows": table["rows"]}}]
    cd = chart_data(table)
    if cd:
        cd.update({"asset_id": _asset_id(path, "chart", used), "path": str(path),
                   "mime": mime, "source_locator": f"file:{loc}",
                   "confidence": 0.88,
                   "basis": ["column-type probe", "categorical+numeric", ">=2 data rows"]})
        out.append(cd)
    return out


def scan(roots: list[str | Path]) -> dict:
    roots = [Path(r).resolve() for r in roots if Path(r).exists()]
    seen, assets = set(), []
    for root in roots:
        for p in sorted(root.rglob("*")):
            if not p.is_file() or p.name.startswith(".") or "__pycache__" in p.parts:
                continue
            if p.suffix.lower() not in set(IMAGE_EXT) | set(TABLE_EXT) | set(PDF_EXT):
                continue
            rp = p.resolve()
            if rp in seen:
                continue
            seen.add(rp)
            assets.extend(probe(rp, root))
    return {"schema": "assets-probe/v1", "roots": [str(r) for r in roots], "assets": assets}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", action="append", default=[])
    ap.add_argument("--case", default="")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    roots = list(a.input)
    if a.case:
        roots.append(a.case)
    if not roots:
        roots = ["/input"]
    result = scan(roots)
    Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"roots": result["roots"], "assets": len(result["assets"]),
                      "kinds": [x["kind"] for x in result["assets"]]}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
