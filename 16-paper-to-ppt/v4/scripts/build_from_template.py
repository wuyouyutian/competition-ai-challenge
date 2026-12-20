#!/usr/bin/env python3
"""Fill a real PPTX template through its placeholders; keep template theme/master."""
from __future__ import annotations

import hashlib
import io
import json
import math
import platform
import sys
import zipfile
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Pt

from template_profile import read_template

ZIP_DATE = (1980, 1, 1, 0, 0, 0)
TITLE_SIZES = [40, 36, 32, 28, 24]
BODY_SIZES = [28, 24, 20, 18, 16, 14]


def _remove_slides(prs) -> None:
    """Keep template masters/layouts/theme; remove sample slides only."""
    sld_ids = prs.slides._sldIdLst
    for sld in list(prs.slides):
        for sld_id in list(sld_ids):
            if int(sld_id.id) == int(sld.slide_id):
                r_id = sld_id.rId
                sld_ids.remove(sld_id)
                prs.part.drop_rel(r_id)
                break


def _text_units(text: str) -> float:
    return sum(1.0 if ord(ch) > 127 else 0.55 for ch in text)


def _lines(text: str, width_in: float, font_pt: float) -> int:
    char_in = max(0.08, font_pt / 72.0)
    per_line = max(1, int(width_in / char_in))
    total = 0
    for line in text.splitlines() or [""]:
        total += max(1, math.ceil(_text_units(line) / per_line))
    return total


def _fits(text: str, shape, font_pt: float) -> bool:
    width_in = max(0.5, shape.width / 914400.0)
    height_in = max(0.4, shape.height / 914400.0)
    return _lines(text, width_in, font_pt) * font_pt * 1.2 <= height_in * 72.0


def _set_font_size(shape, size_pt: float) -> None:
    for para in shape.text_frame.paragraphs:
        for run in para.runs:
            run.font.size = Pt(size_pt)
        para.font.size = Pt(size_pt)


def _split_chunks(text: str, shape, font_pt: float) -> list[str]:
    width_in = max(0.5, shape.width / 914400.0)
    height_in = max(0.4, shape.height / 914400.0)
    max_lines = max(1, int(height_in * 72.0 / (font_pt * 1.2)))
    per_line = max(1, int(width_in / max(0.08, font_pt / 72.0)))
    max_units = max(1.0, max_lines * per_line)
    chunks, buf, units = [], "", 0.0
    for ch in text:
        u = 1.0 if ord(ch) > 127 else 0.55
        if buf and units + u > max_units:
            chunks.append(buf)
            buf, units = "", 0.0
        buf += ch
        units += u
    if buf:
        chunks.append(buf)
    return chunks or [""]


def _fit_placeholder(shape, text: str, default_pt: float, sizes: list[float],
                     page: int, label: str, actions: list[dict],
                     allow_split: bool) -> list[str]:
    if _fits(text, shape, default_pt):
        return [text]
    for size in sizes:
        if size >= default_pt:
            continue
        if _fits(text, shape, size):
            _set_font_size(shape, size)
            actions.append({"page": page, "kind": "shrink", "target": label,
                            "from_pt": default_pt, "to_pt": size})
            return [text]
    min_pt = min(sizes)
    _set_font_size(shape, min_pt)
    if not allow_split:
        actions.append({"page": page, "kind": "overflow", "target": label,
                        "to_pt": min_pt, "detail": "title still exceeds placeholder at min size"})
        return [text]
    chunks = _split_chunks(text, shape, min_pt)
    actions.append({"page": page, "kind": "split", "target": label,
                    "to_pt": min_pt, "chunks": len(chunks)})
    return chunks


def _placeholder(slide, kinds):
    for ph in slide.placeholders:
        if any(k in str(ph.placeholder_format.type) for k in kinds):
            return ph
    return None


def _select_layouts(prs):
    """Select title/content layouts by placeholder roles, not only by name.

    Real institutional templates often rename 'Title Slide' or omit a subtitle;
    the actual master/layout constraints still matter, so never invent a layout.
    """
    layouts = list(prs.slide_layouts)
    title_layout = None
    content_layout = None
    for layout in layouts:
        types = [str(ph.placeholder_format.type) for ph in layout.placeholders]
        has_title = any(("TITLE" in t or "CENTER_TITLE" in t) for t in types)
        has_sub = any("SUBTITLE" in t for t in types)
        has_body = any(("BODY" in t or "OBJECT" in t) for t in types)
        if title_layout is None and has_title and (has_sub or has_body):
            title_layout = layout
        if content_layout is None and has_title and has_body:
            content_layout = layout
    if content_layout is None:
        return title_layout, None
    if title_layout is None:
        title_layout = content_layout
    return title_layout, content_layout


def _footer_shape(slide, text: str, profile: dict) -> None:
    # python-pptx skips footer placeholders when cloning layout placeholders;
    # clone the actual layout footer so it remains a template placeholder.
    layout = slide.slide_layout
    fph = next((ph for ph in layout.placeholders
                if "FOOTER" in str(ph.placeholder_format.type)), None)
    if fph is not None:
        slide.shapes.clone_placeholder(fph)
        ph = next((p for p in slide.placeholders
                   if "FOOTER" in str(p.placeholder_format.type)), None)
        if ph is not None:
            ph.text_frame.text = text
            ph.text_frame.word_wrap = True
            return
    # Fallback: template master has footer geometry/text style but no layout
    # placeholder to clone; use a textbox at the template master geometry.
    master = slide.part.package.presentation_part.presentation.slide_masters[0]
    fph = next((ph for ph in master.placeholders
                if "FOOTER" in str(ph.placeholder_format.type)), None)
    if fph is None:
        return
    box = slide.shapes.add_textbox(fph.left, fph.top, fph.width, fph.height)
    tf = box.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.text = text
    size = profile.get("footer_font_pt") or profile["type_scale_pt"].get("other") or 12
    color = profile["theme"]["colors"].get("accent1", "2D6A4F")
    for para in tf.paragraphs:
        for run in para.runs:
            run.font.size = Pt(size)
            run.font.color.rgb = RGBColor.from_string(color)
    box.name = "Template Footer"

def _normalize_zip(data: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(parts):
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, parts[name])
    return out.getvalue()


def build(storyboard: dict, template_path: str) -> tuple[bytes, dict]:
    profile = read_template(template_path)
    prs = Presentation(template_path)
    _remove_slides(prs)
    title_layout, content_layout = _select_layouts(prs)
    if content_layout is None:
        raise RuntimeError("template_missing_content_layout")

    actions: list[dict] = []
    filled = []
    requested = storyboard["pages"]
    for page in requested:
        is_title = page.get("kind") == "title" and title_layout is not None
        layout = title_layout if is_title else content_layout
        slide = prs.slides.add_slide(layout)
        title_ph = _placeholder(slide, ("TITLE", "CENTER_TITLE"))
        body_ph = _placeholder(slide, ("SUBTITLE", "BODY", "OBJECT") if is_title
                               else ("BODY", "OBJECT"))
        if title_ph is None or body_ph is None:
            raise RuntimeError(f"template_placeholder_missing: page {page['page']}")
        title_text = page["title"]
        body_text = page["claim"] if page.get("kind") == "title" else "\n".join(
            page.get("bullets", [page["claim"]]))
        title_ph.text_frame.text = title_text
        body_ph.text_frame.text = body_text
        for ph in (title_ph, body_ph):
            ph.text_frame.word_wrap = True
            ph.text_frame.auto_size = MSO_AUTO_SIZE.NONE
        title_chunks = _fit_placeholder(
            title_ph, title_text, profile["type_scale_pt"].get("title") or 44,
            TITLE_SIZES, page["page"], "title", actions, allow_split=False)
        body_chunks = _fit_placeholder(
            body_ph, body_text, profile["type_scale_pt"].get("body") or 32,
            BODY_SIZES, page["page"], "body", actions, allow_split=True)
        title_ph.text_frame.text = title_chunks[0]
        body_ph.text_frame.text = body_chunks[0]
        # _fit_placeholder may have set run sizes before text reset; reapply if
        # the placeholder contains explicit sizes recorded for this page.
        for act in reversed(actions):
            if act["page"] != page["page"]:
                continue
            if act["target"] == "title" and act["kind"] == "shrink":
                _set_font_size(title_ph, act["to_pt"])
            if act["target"] == "body" and act["kind"] in ("shrink", "split"):
                _set_font_size(body_ph, act["to_pt"])
        slide.notes_slide.notes_text_frame.text = page.get("notes", "")
        _footer_shape(slide, f"{profile.get('footer_text','')}  |  {page['page']}/{len(requested)}", profile)
        footer_ph = next((ph for ph in slide.placeholders
                          if "FOOTER" in str(ph.placeholder_format.type)), None)
        filled.append({"page": page["page"], "layout": layout.name,
                       "title_placeholder": title_ph.name,
                       "body_placeholder": body_ph.name,
                       "footer_placeholder": footer_ph.name if footer_ph else None})
        # Explicit split continuation pages; never clip silently.
        for ci, chunk in enumerate(body_chunks[1:], 1):
            cont = prs.slides.add_slide(content_layout)
            ctitle = _placeholder(cont, ("TITLE", "CENTER_TITLE"))
            cbody = _placeholder(cont, ("BODY", "OBJECT"))
            ctitle.text_frame.text = f"{page['title']}（续 {ci}）"
            cbody.text_frame.text = chunk
            for ph in (ctitle, cbody):
                ph.text_frame.word_wrap = True
                ph.text_frame.auto_size = MSO_AUTO_SIZE.NONE
            cbody.text_frame.auto_size = MSO_AUTO_SIZE.NONE
            _set_font_size(cbody, body_chunks[0] and (actions[-1].get("to_pt") or 14))
            cont.notes_slide.notes_text_frame.text = page.get("notes", "")
            _footer_shape(cont, f"{profile.get('footer_text','')}  |  {page['page']}/{len(requested)}", profile)
    tmp = io.BytesIO()
    prs.save(tmp)
    data = _normalize_zip(tmp.getvalue())
    meta = {
        "template": profile["template"],
        "template_sha256": profile["template_sha256"],
        "python_pptx_version": profile["python_pptx_version"],
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "slide_size_emu": profile["slide_size_emu"],
        "theme": profile["theme"],
        "type_scale_pt": profile["type_scale_pt"],
        "footer_font_pt": profile["footer_font_pt"],
        "footer_text": profile["footer_text"],
        "requested_pages": len(requested),
        "filled_pages": len(filled),
        "slide_count": len(prs.slides),
        "placeholders": filled,
        "degrade_actions": actions,
        "degrade_count": len(actions),
        "output_sha256": hashlib.sha256(data).hexdigest(),
    }
    return data, meta
