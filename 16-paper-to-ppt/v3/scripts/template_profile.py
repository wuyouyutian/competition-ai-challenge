#!/usr/bin/env python3
"""Read the actual PPTX template: layouts, placeholders, theme, type scale, footer."""
from __future__ import annotations

import hashlib
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pptx
from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER

A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"


def _theme(path: str) -> dict:
    with zipfile.ZipFile(path) as z:
        theme_name = next(n for n in sorted(z.namelist())
                          if n.startswith("ppt/theme/theme") and n.endswith(".xml"))
        xml = z.read(theme_name).decode("utf-8")
    root = ET.fromstring(xml)
    scheme = root.find(f".//{{{A_NS}}}clrScheme")
    colors = {}
    if scheme is not None:
        for child in scheme:
            tag = child.tag.split("}")[-1]
            srgb = child.find(f".//{{{A_NS}}}srgbClr")
            sys = child.find(f".//{{{A_NS}}}sysClr")
            if srgb is not None:
                colors[tag] = srgb.get("val", "").upper()
            elif sys is not None:
                colors[tag] = (sys.get("lastClr") or sys.get("val") or "").upper()
    fonts = {}
    for tag in ("majorFont", "minorFont"):
        node = root.find(f".//{{{A_NS}}}{tag}")
        if node is None:
            continue
        latin = node.find(f"{{{A_NS}}}latin")
        ea = node.find(f"{{{A_NS}}}ea")
        fonts[tag] = {"latin": latin.get("typeface", "") if latin is not None else "",
                      "ea": ea.get("typeface", "") if ea is not None else ""}
    return {"colors": colors, "fonts": fonts}

def _master_styles(master) -> dict:
    """Effective title/body/other sizes from the master txStyles."""
    root = ET.fromstring(ET.tostring(master._element))
    out = {}
    for key, tag in (("title", "titleStyle"), ("body", "bodyStyle"), ("other", "otherStyle")):
        node = root.find(f".//{{{P_NS}}}{tag}")
        size = None
        if node is not None:
            for el in node.iter():
                if el.tag.endswith("}defRPr") and el.get("sz"):
                    size = int(el.get("sz")) / 100.0
                    break
        out[key] = size
    return out


def _template_font_faces(path: str) -> list[str]:
    """All typefaces declared in theme/master/layouts (incl. bullet fonts)."""
    faces = set()
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if not n.endswith(".xml"):
                continue
            if not (n.startswith("ppt/theme/") or n.startswith("ppt/slideMasters/")
                    or n.startswith("ppt/slideLayouts/")):
                continue
            xml = z.read(n).decode("utf-8", "ignore")
            for m in re.finditer(r'typeface="([^"]+)"', xml):
                t = m.group(1).strip()
                if t and not t.startswith("+"):
                    faces.add(t)
    return sorted(faces)


def _layout_placeholder_size(ph, styles: dict) -> float | None:
    xml = ET.tostring(ph._element).decode()
    m = re.search(r'sz="(\d+)"', xml)
    if m:
        return int(m.group(1)) / 100.0
    typ = str(ph.placeholder_format.type)
    if "SUBTITLE" in typ:
        return styles.get("body")
    if "TITLE" in typ:
        return styles.get("title")
    if "BODY" in typ or "OBJECT" in typ:
        return styles.get("body")
    return styles.get("other")


def read_template(path: str) -> dict:
    path = str(Path(path))
    prs = Presentation(path)
    styles = _master_styles(prs.slide_masters[0])
    allowed_fonts = _template_font_faces(path)
    layouts = []
    for layout in prs.slide_layouts:
        phs = []
        for ph in layout.placeholders:
            phs.append({
                "idx": ph.placeholder_format.idx,
                "type": str(ph.placeholder_format.type),
                "name": ph.name,
                "font_pt": _layout_placeholder_size(ph, styles),
                "geometry": {"x": ph.left, "y": ph.top,
                             "cx": ph.width, "cy": ph.height},
            })
        layouts.append({"name": layout.name, "placeholders": phs})
    master = prs.slide_masters[0]
    footer = None
    footer_font = None
    for ph in master.placeholders:
        if ph.placeholder_format.type == PP_PLACEHOLDER.FOOTER:
            footer = ph.text_frame.text
            m = re.search(r'sz="(\d+)"', ET.tostring(ph._element).decode())
            footer_font = int(m.group(1)) / 100.0 if m else None
    return {
        "template": str(Path(path).resolve()),
        "template_sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
        "python_pptx_version": pptx.__version__,
        "slide_size_emu": [prs.slide_width, prs.slide_height],
        "layouts": layouts,
        "master_placeholders": [
            {"idx": ph.placeholder_format.idx, "type": str(ph.placeholder_format.type),
             "name": ph.name} for ph in master.placeholders
        ],
        "theme": _theme(path),
        "allowed_fonts": allowed_fonts,
        "type_scale_pt": styles,
        "footer_font_pt": footer_font,
        "footer_text": footer or "",
        "slide_count_in_template": len(prs.slides),
    }
