#!/usr/bin/env python3
"""Adapt an existing deck to a new template while preserving real content.

v5 extraction is page-order based (presentation.xml sldIdLst via rels), not
slide-number filename order.  It preserves title/body text, notes, images,
native table cells and cached chart data; anything the target template or
builder cannot retain is emitted in dropped_content with an explicit reason.
"""
from __future__ import annotations
import io
import json
import posixpath
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
NS = {"a": A, "p": P, "r": R, "c": C}


def _parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in sorted(z.namelist())}


def _rels(parts: dict[str, bytes], part: str) -> dict[str, tuple[str, str]]:
    d, f = posixpath.split(part)
    rp = posixpath.join(d, "_rels", f + ".rels")
    if rp not in parts:
        return {}
    out = {}
    for rel in ET.fromstring(parts[rp]):
        rid = rel.get("Id")
        tgt = rel.get("Target", "")
        t = rel.get("Type", "")
        if tgt.startswith("/"):
            path = posixpath.normpath(tgt.lstrip("/"))
        else:
            path = posixpath.normpath(posixpath.join(d, tgt))
        out[rid] = (t, path)
    return out


def _slide_order(parts: dict[str, bytes]) -> list[str]:
    pres = ET.fromstring(parts["ppt/presentation.xml"])
    rels = _rels(parts, "ppt/presentation.xml")
    out = []
    for sld in pres.findall(".//p:sldId", NS):
        rid = sld.get(f"{{{R}}}id")
        if rid in rels:
            target = rels[rid][1]
            if target in parts:
                out.append(target)
    if out:
        return out
    nums = sorted(int(m.group(1)) for n in parts
                  for m in [re.search(r"ppt/slides/slide(\d+)\.xml$", n)] if m)
    return [f"ppt/slides/slide{k}.xml" for k in nums]


def _shape_records(slide_root) -> tuple[str, list[str], list[dict]]:
    title = ""
    body: list[str] = []
    free: list[dict] = []
    for sp in slide_root.findall(".//p:sp", NS):
        ph = sp.find("p:nvSpPr/p:nvPr/p:ph", NS)
        typ = ph.get("type", "body") if ph is not None else ""
        paras = []
        for p in sp.findall("./p:txBody/a:p", NS):
            txt = "".join(t.text or "" for t in p.findall(".//a:t", NS)).strip()
            if txt:
                paras.append(txt)
        text = "".join(t.text or "" for t in sp.findall(".//a:t", NS)).strip()
        if not text:
            continue
        if typ in ("title", "ctrTitle"):
            if not title:
                title = text
        elif typ in ("body", "subTitle", "obj"):
            body.extend(paras or [text])
        else:
            n = sp.find("p:nvSpPr/p:cNvPr", NS)
            free.append({"name": n.get("name", "") if n is not None else "",
                         "text": text, "ph_type": typ})
    if not title and free:
        title = free[0]["text"]
        free = free[1:]
    # Free text shapes are preserved as body paragraphs (not silently lost).
    body.extend(x["text"] for x in free if x["text"])
    return title, body, free


def _notes_text(parts: dict[str, bytes], slide_part: str) -> str:
    for _, target in _rels(parts, slide_part).values():
        if "notesSlide" in target and target in parts:
            root = ET.fromstring(parts[target])
            texts = [t.text or "" for t in root.findall(".//a:t", NS)]
            return " ".join(x.strip() for x in texts if x.strip())
    return ""


def _tables(slide_root) -> list[dict]:
    out = []
    for tbl in slide_root.findall(".//a:tbl", NS):
        rows = []
        for tr in tbl.findall("./a:tr", NS):
            cells = []
            for tc in tr.findall("./a:tc", NS):
                cells.append("".join(t.text or "" for t in tc.findall(".//a:t", NS)).strip())
            if any(cells):
                rows.append(cells)
        if len(rows) >= 2:
            ncol = max(len(r) for r in rows)
            rows = [r + [""] * (ncol - len(r)) for r in rows]
            out.append({"headers": rows[0], "rows": rows[1:]})
        elif rows:
            # one-row table: keep it as a header-only table so nothing vanishes
            out.append({"headers": rows[0], "rows": []})
    return out


def _chart_data(parts: dict[str, bytes], slide_root, slide_part: str) -> tuple[list[dict], list[dict]]:
    charts, dropped = [], []
    rels = _rels(parts, slide_part)
    for chart_ref in slide_root.findall(".//c:chart", NS):
        rid = chart_ref.get(f"{{{R}}}id")
        chart_part = rels.get(rid, ("", ""))[1]
        if not chart_part or chart_part not in parts:
            dropped.append({"type": "chart", "reason": "chart_part_missing", "target": chart_part})
            continue
        try:
            root = ET.fromstring(parts[chart_part])
            ser = root.find(".//c:ser", NS)
            if ser is None:
                dropped.append({"type": "chart", "reason": "chart_has_no_series"})
                continue
            labels = []
            cat = ser.find("c:cat", NS)
            if cat is not None:
                labels = [v.text or "" for v in cat.findall(".//c:strCache/c:pt/c:v", NS)]
                if not labels:
                    labels = [v.text or "" for v in cat.findall(".//c:numCache/c:pt/c:v", NS)]
            vals = [v.text or "" for v in ser.findall(".//c:val//c:numCache/c:pt/c:v", NS)]
            if not vals:
                vals = [v.text or "" for v in ser.findall(".//c:val//c:numCache/c:pt/c:v", NS)]
            values = []
            for v in vals:
                try:
                    values.append(float(v))
                except Exception:
                    pass
            if not values:
                dropped.append({"type": "chart", "reason": "chart_cached_values_unreadable"})
                continue
            if len(labels) < len(values):
                labels += [str(i + 1) for i in range(len(labels), len(values))]
            title = ""
            tref = root.find(".//c:title", NS)
            if tref is not None:
                title = "".join(t.text or "" for t in tref.findall(".//a:t", NS))
            charts.append({"labels": labels[:len(values)], "values": values,
                           "title": title or "Chart", "source_chart_part": chart_part})
        except Exception as exc:
            dropped.append({"type": "chart", "reason": "chart_parse_error", "detail": str(exc)[:200]})
    return charts, dropped


def _images(parts: dict[str, bytes], slide_part: str, page_no: int) -> list[dict]:
    out = []
    for _, target in _rels(parts, slide_part).values():
        if target.startswith("ppt/media/") and target in parts:
            b = parts[target]
            out.append({"asset_id": f"old-p{page_no}-{len(out) + 1}",
                        "bytes": b, "part": target,
                        "source_locator": f"old-slide:{page_no}:{target}"})
    return out


def read_deck_pages(old: bytes) -> tuple[list[dict], dict]:
    parts = _parts(old)
    order = _slide_order(parts)
    pages, dropped, notes_filled = [], [], []
    for i, slide_part in enumerate(order, 1):
        root = ET.fromstring(parts[slide_part])
        title, body, free = _shape_records(root)
        notes = _notes_text(parts, slide_part)
        tables = _tables(root)
        charts, chart_dropped = _chart_data(parts, root, slide_part)
        images = _images(parts, slide_part, i)
        page = {"page": i, "title": title or f"第 {i} 页", "body": body,
                "notes": notes, "role": "result" if images else "method",
                "source_locator": f"old-slide:{i}", "evidence_refs": [],
                "free_text_shapes": free, "old_slide_part": slide_part}
        # One page has one primary asset in the current builder.  Keep the
        # strongest available representation and explicitly drop the rest.
        if tables:
            page["table"] = tables[0]
            page["asset_kind"] = "table"
            page["asset_id"] = f"old-p{i}-table"
            for extra in tables[1:]:
                dropped.append({"page": i, "type": "table", "count": 1,
                                "rows": len(extra.get("rows", [])),
                                "reason": "multiple tables on one slide; only first retained"})
            if images:
                dropped.append({"page": i, "type": "image", "count": len(images),
                                "reason": "page retained native table; picture not attached to same page"})
            if charts:
                dropped.append({"page": i, "type": "chart", "count": len(charts),
                                "reason": "page retained native table; chart not attached to same page"})
        elif images:
            page["asset_id"] = images[0]["asset_id"]
            page["asset_kind"] = "image"
            for extra in images[1:]:
                dropped.append({"page": i, "type": "image", "count": 1,
                                "reason": "only first image attached to page picture placeholder"})
            if charts:
                dropped.append({"page": i, "type": "chart", "count": len(charts),
                                "reason": "page retained picture; chart not attached to same page"})
        elif charts:
            page["chart"] = charts[0]
            page["asset_kind"] = "chart_data"
            page["asset_id"] = f"old-p{i}-chart"
            for extra in charts[1:]:
                dropped.append({"page": i, "type": "chart", "count": 1,
                                "reason": "multiple charts on one slide; only first retained"})
        for d in chart_dropped:
            dropped.append({"page": i, **d})
        if not notes:
            notes = f"{page['title']}（旧 deck 未提供 notes）"
            page["notes"] = notes
            notes_filled.append({"page": i, "reason": "old slide had no notes; generated minimal note"})
        pages.append(page)
    meta = {"old_pages": len(pages), "old_notes": sum(1 for p in pages if p.get("notes")),
            "old_images": sum(1 for p in pages if p.get("asset_kind") == "image"),
            "old_tables": sum(1 for p in pages if p.get("asset_kind") == "table"),
            "old_charts": sum(1 for p in pages if p.get("asset_kind") == "chart_data"),
            "dropped_content": dropped, "notes_filled": notes_filled}
    return pages, meta


def read_deck(old: bytes) -> list[dict]:
    """Backward-compatible helper: list of per-page content records."""
    return read_deck_pages(old)[0]


def prepare(old: bytes, template: bytes, source_path: str | None = None,
            case: dict | None = None) -> tuple[dict, dict[str, bytes], list[dict], dict]:
    pages, meta = read_deck_pages(old)
    case = case or {}
    constraints = dict(case.get("constraints") or {})
    # Preserve the starting deck's page count/order; this is the hard contract.
    constraints["slide_limit"] = len(pages)
    story = {
        "case_id": case.get("case_id", "starting-deck"),
        "title": case.get("title") or (pages[0]["title"] if pages else "Starting deck"),
        "audience": case.get("audience", {"profile": "defense"}),
        "constraints": constraints,
        "page_count": len(pages),
        "status": "planned", "input_mode": "starting_deck",
        "source_path": str(source_path) if source_path else "",
        "pages": pages,
        "asset_meta": meta,
    }
    images = {}
    parts = _parts(old)
    order = _slide_order(parts)
    for p in pages:
        if p.get("asset_kind") == "image" and p.get("asset_id"):
            pno = int(p.get("page", 0))
            if 1 <= pno <= len(order):
                for _, target in _rels(parts, order[pno - 1]).values():
                    if target.startswith("ppt/media/") and target in parts:
                        images[p["asset_id"]] = parts[target]
                        break
    return story, images, meta.get("dropped_content", []), meta


def adapt(old: bytes, template: bytes) -> tuple[bytes, dict, dict]:
    """CLI/back-compat entry: adapt a deck with no source evidence binding."""
    story, images, dropped, meta = prepare(old, template)
    import build_v2
    deck, build_meta = build_v2.build(story, template, images)
    build_meta.update(meta)
    build_meta["old_pages"] = len(story["pages"])
    build_meta["dropped_content"] = dropped
    summary = {"pages": len(story["pages"]), "notes": meta.get("old_notes", 0),
               "assets": meta.get("old_images", 0) + meta.get("old_tables", 0) + meta.get("old_charts", 0),
               "dropped": dropped}
    return deck, build_meta, summary


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True); ap.add_argument("--template", required=True)
    ap.add_argument("--out", required=True); ap.add_argument("--meta", default="")
    a = ap.parse_args()
    deck, meta, summary = adapt(Path(a.old).read_bytes(), Path(a.template).read_bytes())
    Path(a.out).write_bytes(deck)
    if a.meta:
        Path(a.meta).write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
