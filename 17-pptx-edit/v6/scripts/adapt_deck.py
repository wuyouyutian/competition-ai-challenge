#!/usr/bin/env python3
"""Adapt an existing starting deck while preserving pages and assets.

The presentation.xml p:sldIdLst order is authoritative (not slide filenames).
Titles/bodies are edited with the requested audience plan, notes are retained,
native tables and cached charts are retained/rebuilt, and conflicts or
unretainable assets are recorded in dropped_content.
"""
from __future__ import annotations
import io
import json
import posixpath
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from parse_paper import read_source_text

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
        typ = rel.get("Type", "")
        if tgt.startswith("/"):
            path = posixpath.normpath(tgt.lstrip("/"))
        else:
            path = posixpath.normpath(posixpath.join(d, tgt))
        out[rid] = (typ, path)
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
    title, body, free = "", [], []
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
            out.append({"asset_id": f"old-p{page_no}-{len(out) + 1}", "bytes": parts[target],
                        "part": target, "source_locator": f"old-slide:{page_no}:{target}"})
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
        page = {"page": i, "title": title or f"第 {i} 页", "body": body, "notes": notes,
                "role": "result" if images else "method", "old_slide_part": slide_part,
                "source_locator": f"old-slide:{i}", "evidence_refs": [], "free_text_shapes": free}
        if tables:
            page["table"] = tables[0]; page["asset_kind"] = "table"; page["asset_id"] = f"old-p{i}-table"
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
            page["asset_id"] = images[0]["asset_id"]; page["asset_kind"] = "image"
            for extra in images[1:]:
                dropped.append({"page": i, "type": "image", "count": 1,
                                "reason": "only first image attached to page picture placeholder"})
            if charts:
                dropped.append({"page": i, "type": "chart", "count": len(charts),
                                "reason": "page retained picture; chart not attached to same page"})
        elif charts:
            page["chart"] = charts[0]; page["asset_kind"] = "chart_data"; page["asset_id"] = f"old-p{i}-chart"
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
    return read_deck_pages(old)[0]


def _infer_role(page: dict) -> str:
    title = str(page.get("title", ""))
    prefix = title.split("｜")[0].split("|")[0].split(":")[0].split("：")[0].strip()
    text = " ".join([title] + [str(x) for x in page.get("body", [])])
    for role, keys in {
        "question": ("问题", "背景", "question", "未知"),
        "method": ("方法", "设计", "method", "样本"),
        "result": ("关键结果", "结果", "result", "数据"),
        "boundary": ("边界", "局限", "boundary", "限制"),
        "conclusion": ("结论", "总结", "conclusion", "下一步"),
    }.items():
        if any(k.lower() in prefix.lower() for k in keys):
            return role
    for role, keys in {
        "question": ("问题", "背景", "question", "未知"),
        "method": ("方法", "设计", "method", "样本"),
        "result": ("关键结果", "结果", "result", "数据"),
        "boundary": ("边界", "局限", "boundary", "限制"),
        "conclusion": ("结论", "总结", "conclusion", "下一步"),
    }.items():
        if any(k.lower() in text.lower() for k in keys):
            return role
    return ""


def _bind_old_page(page: dict, lines: list[str], source_text: str) -> dict:
    """Fallback target page from old slide text, grounding claim/body in source."""
    from evidence_audit import _locate, _number_tokens
    old_claim = page.get("body")[0] if page.get("body") else page.get("title", "")
    line, quote = _locate(str(old_claim), lines)
    if not line:
        # pick first sentence-like line containing numbers or letters
        for i, ln in enumerate(lines, 1):
            if len(ln.strip()) >= 8 and not ln.lstrip().startswith("#"):
                line, quote = i, ln.strip()
                break
    claim = quote or str(old_claim)
    body = []
    for text in [claim] + list(page.get("body") or []):
        l, q = _locate(str(text), lines, line)
        if l and q and q not in body:
            body.append(q)
    if not body:
        body = [claim]
    return {"page": page["page"], "role": _infer_role(page) or page.get("role", "method"),
            "title": page.get("title", ""), "claim": claim,
            "one_sentence_claim": claim, "body": body,
            "evidence_refs": [], "source_locator": f"line:{line}",
            "notes": page.get("notes", ""), "selected_points": [], "dropped_points": []}


def prepare(old: bytes, template: bytes, source_path: str | Path | None = None,
            case: dict | None = None, case_path: str | Path | None = None,
            audience: str | None = None, language: str | None = None):
    """Return (story, images, dropped_content, meta) for a starting deck.

    The target audience plan is mapped by page role; fallback keeps old page
    count/order and binds old text to source.  Existing notes are preserved.
    """
    pages, meta = read_deck_pages(old)
    case = case or {}
    lines = []
    source_text = ""
    if source_path and Path(source_path).exists():
        source_text = read_source_text(str(source_path))
        lines = source_text.splitlines()
    plot = None
    target_pages = []
    if case_path and Path(case_path).exists() and source_path and Path(source_path).exists():
        try:
            import plan_deck
            plot = plan_deck.plan(str(case_path), audience, language)
            if len(plot.get("pages", [])) == len(pages):
                target_pages = plot["pages"]
        except Exception:
            target_pages = []
    target_by_role: dict[str, list[dict]] = {}
    for tp in target_pages:
        target_by_role.setdefault(str(tp.get("role", "")), []).append(tp)
    used_idx = set()
    out_pages = []
    for i, old_p in enumerate(pages, 1):
        role = _infer_role(old_p)
        target = None
        q = target_by_role.get(role) or []
        if q:
            target = q.pop(0)
        elif i - 1 < len(target_pages):
            target = target_pages[i - 1]
        if target is None:
            target = _bind_old_page(old_p, lines, source_text)
        p = dict(target)
        p["page"] = i
        p["title"] = str(p.get("title", "")).strip()
        p["role"] = p.get("role") or role or old_p.get("role") or "method"
        p["old_slide_part"] = old_p.get("old_slide_part", "")
        p["old_title"] = old_p.get("title", "")
        p["old_body"] = old_p.get("body", [])
        p["old_notes"] = old_p.get("notes", "")
        for k in ("title", "claim", "one_sentence_claim", "claim_core", "body", "evidence_refs",
                  "source_locator", "selected_points", "dropped_points", "selection", "seconds",
                  "claim_source_locator", "claim_focus", "claim_points", "claim_point_id"):
            if k in target:
                p[k] = target[k]
        # Preserve old notes; only fill when old deck lacked notes.
        if old_p.get("notes"):
            p["notes"] = old_p["notes"]
        elif not p.get("notes"):
            p["notes"] = (p.get("claim") or old_p.get("title") or "") + "（来源旧 deck 无 notes）"
        for k in ("table", "chart", "asset_kind", "asset_id", "free_text_shapes"):
            if k in old_p:
                p[k] = old_p[k]
        out_pages.append(p)
    constraints = dict(case.get("constraints") or {})
    constraints["slide_limit"] = len(pages)
    story = {
        "case_id": case.get("case_id", "starting-deck"),
        "title": case.get("title") or (pages[0]["title"] if pages else "Starting deck"),
        "audience": case.get("audience", {"profile": "defense"}),
        "constraints": constraints, "page_count": len(pages),
        "status": "planned", "input_mode": "starting_deck",
        "source_file": str(source_path) if source_path else "",
        "language": language or "zh", "source_terms": [],
        "pages": out_pages, "asset_meta": meta,
    }
    if plot:
        for k in ("language", "language_status", "profile", "audience_key", "source_terms", "source_file"):
            if k in plot:
                story[k] = plot[k]
    # images for retained image assets
    images = {}
    old_parts = _parts(old)
    order = _slide_order(old_parts)
    for p in out_pages:
        if p.get("asset_kind") == "image" and p.get("asset_id"):
            pno = int(p.get("page", 0))
            if 1 <= pno <= len(order):
                for _, target in _rels(old_parts, order[pno - 1]).values():
                    if target.startswith("ppt/media/") and target in old_parts:
                        images[p["asset_id"]] = old_parts[target]
                        break
    return story, images, meta.get("dropped_content", []), meta
