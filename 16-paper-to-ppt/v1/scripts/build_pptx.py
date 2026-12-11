#!/usr/bin/env python3
"""storyline.json → 最小可播放 pptx（纯 zip+OOXML，确定性字节输出）。"""
from __future__ import annotations

import json
import os
import re
import zipfile
from xml.sax.saxutils import escape

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
EMU_W, EMU_H = 12192000, 6858000
DEFAULT_SPEC = {"colors": {"primary": "1F4E79", "text": "1F2937", "accent": "2F6DB3",
                           "background": "FFFFFF"},
                "fonts": {"latin": "Noto Sans CJK SC", "ea": "Noto Sans CJK SC"}}
ZIP_DATE = (1980, 1, 1, 0, 0, 0)


def load_template_spec(case_dir: str) -> dict:
    """运行时若给了 .pptx 模板，读 theme 的配色与字体；否则用默认 spec。"""
    spec = json.loads(json.dumps(DEFAULT_SPEC))
    tpl = None
    if case_dir and os.path.isdir(case_dir):
        for f in sorted(os.listdir(case_dir)):
            if f.lower().endswith((".pptx", ".potx")):
                tpl = os.path.join(case_dir, f)
                break
    if not tpl:
        return spec
    try:
        with zipfile.ZipFile(tpl) as z:
            theme = next(n for n in sorted(z.namelist()) if n.startswith("ppt/theme/theme"))
            xml = z.read(theme).decode("utf-8")
        for key, tag in (("primary", "accent1"), ("text", "dk1"), ("background", "lt1")):
            m = re.search(rf'<a:{tag}>.*?val="([0-9A-Fa-f]{{6}})"', xml, re.S)
            if m:
                spec["colors"][key] = m.group(1).upper()
        # 占位符坐标：取第一个同时含 title/body 的 layout
        layout = None
        for n in sorted(z.namelist()):
            if n.startswith("ppt/slideLayouts/slideLayout") and n.endswith(".xml"):
                xml = z.read(n).decode("utf-8")
                if 'type="title"' in xml and 'type="body"' in xml:
                    layout = xml
                    break
        if layout:
            coords = {}
            for sp in re.findall(r"<p:sp>.*?</p:sp>", layout, re.S):
                m = re.search(r'<p:ph type="(title|body)"[^>]*/>', sp)
                if not m:
                    continue
                off = re.search(r'<a:off x="(\d+)" y="(\d+)"/>', sp)
                ext = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"/>', sp)
                if off and ext:
                    coords[m.group(1)] = {"x": int(off.group(1)), "y": int(off.group(2)),
                                          "cx": int(ext.group(1)), "cy": int(ext.group(2))}
            if coords:
                spec["layout"] = coords
        for key, tag in (("latin", "majorFont"), ("ea", "ea")):
            m = re.search(rf'<a:{tag}>.*?typeface="([^"]+)"', xml, re.S)
            if m and m.group(1):
                spec["fonts"]["latin"] = m.group(1)
                spec["fonts"]["ea"] = m.group(1)
    except Exception:
        return spec
    return spec


def tx_shape(sid: int, name: str, x: int, y: int, cx: int, cy: int, paras: list[str],
             size: int, bold: bool, color: str, font: str) -> str:
    body = []
    for text in paras:
        body.append(
            f'<a:p><a:r><a:rPr lang="zh-CN" sz="{size}" b="{1 if bold else 0}">'
            f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
            f'<a:latin typeface="{font}"/><a:ea typeface="{font}"/></a:rPr>'
            f'<a:t>{escape(text)}</a:t></a:r><a:endParaRPr lang="zh-CN"/></a:p>')
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvSpPr txBox="1"/><p:nvPr/>'
            f'</p:nvSpPr><p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/>'
            f'</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
            f'<p:txBody><a:bodyPr wrap="square"><a:normAutofit/></a:bodyPr><a:lstStyle/>'
            f'{"".join(body)}</p:txBody></p:sp>')


def slide_xml(page: dict, spec: dict) -> str:
    c = spec["colors"]
    f = spec["fonts"]
    refs_text = "；".join(r["id"] + " " + r["quote"] for r in page["evidence_refs"])
    footer = "来源：" + (refs_text if refs_text else f"原文 L{page.get('claim_line', 0)}")
    lt = spec.get("layout", {}).get("title", {"x": 609600, "y": 457200, "cx": 10972800, "cy": 1005840})
    lb = spec.get("layout", {}).get("body", {"x": 609600, "y": 1600200, "cx": 10972800, "cy": 4206240})
    shapes = [tx_shape(2, "Title 1", lt["x"], lt["y"], lt["cx"], lt["cy"],
                       [page["title"]], 2800, True, c["primary"], f["ea"]),
              tx_shape(3, "Body 1", lb["x"], lb["y"], lb["cx"], lb["cy"],
                       page["bullets"], 1400, False, c["text"], f["ea"]),
              tx_shape(4, "Footer 1", 609600, 6248400, 10972800, 365760,
                       [footer], 1000, False, c["text"], f["ea"])]
    return (f'<p:sld {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
            f'<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm>'
            f'</p:grpSpPr>{"".join(shapes)}</p:spTree></p:cSld>'
            f'<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')


def theme_xml(spec: dict) -> str:
    c = spec["colors"]
    f = spec["fonts"]
    return (f'<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="GATheme">'
            f'<a:themeElements><a:clrScheme name="GA"><a:dk1><a:srgbClr val="{c["text"]}"/></a:dk1>'
            f'<a:lt1><a:srgbClr val="{c["background"]}"/></a:lt1><a:dk2><a:srgbClr val="{c["primary"]}"/></a:dk2>'
            f'<a:lt2><a:srgbClr val="EEEEEE"/></a:lt2><a:accent1><a:srgbClr val="{c["accent"]}"/></a:accent1>'
            f'<a:accent2><a:srgbClr val="{c["primary"]}"/></a:accent2><a:accent3><a:srgbClr val="6B7280"/></a:accent3>'
            f'<a:accent4><a:srgbClr val="B45309"/></a:accent4><a:accent5><a:srgbClr val="0F766E"/></a:accent5>'
            f'<a:accent6><a:srgbClr val="7C3AED"/></a:accent6><a:hlink><a:srgbClr val="2F6DB3"/></a:hlink>'
            f'<a:folHlink><a:srgbClr val="6B7280"/></a:folHlink></a:clrScheme>'
            f'<a:fontScheme name="GAFont"><a:majorFont><a:latin typeface="{f["latin"]}"/>'
            f'<a:ea typeface="{f["ea"]}"/><a:cs typeface=""/></a:majorFont>'
            f'<a:minorFont><a:latin typeface="{f["latin"]}"/><a:ea typeface="{f["ea"]}"/>'
            f'<a:cs typeface=""/></a:minorFont></a:fontScheme>'
            f'<a:fmtScheme name="GAFmt"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
            f'<a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
            f'</a:fillStyleLst><a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
            f'<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
            f'<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
            f'<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle>'
            f'<a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
            f'<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
            f'<a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
            f'</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>')


def notes_xml(page: dict, spec: dict) -> str:
    f = spec["fonts"]
    text = page.get("notes", "")
    return (f'<p:notes {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
            f'<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm>'
            f'</p:grpSpPr><p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder 1"/>'
            f'<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr>'
            f'</p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="zh-CN" sz="1200">'
            f'<a:latin typeface="{f["latin"]}"/><a:ea typeface="{f["ea"]}"/></a:rPr>'
            f'<a:t>{escape(text)}</a:t></a:r><a:endParaRPr lang="zh-CN"/></a:p></p:txBody></p:sp>'
            f'</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>')


def notes_master_xml() -> str:
    return (f'<p:notesMaster {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
            f'<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm>'
            f'</p:grpSpPr></p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" '
            f'accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" '
            f'accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/></p:notesMaster>')


def build(storyline: dict, spec: dict) -> bytes:
    pages = storyline["pages"]
    n = len(pages)
    parts: dict[str, str] = {}
    parts["[Content_Types].xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
        + "".join(f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>' for i in range(1, n + 1))
        + "".join(f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>' for i in range(1, n + 1) if pages[i-1].get("notes"))
        + '<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/>'
        + '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
        '</Types>')
    parts["_rels/.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
        '</Relationships>')
    parts["docProps/core.xml"] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f'<dc:title>{escape(storyline.get("title", ""))}</dc:title>'
        '<dc:creator>paper-to-ppt</dc:creator><cp:lastModifiedBy>paper-to-ppt</cp:lastModifiedBy>'
        '<dcterms:created xsi:type="dcterms:W3CDTF">2020-01-01T00:00:00Z</dcterms:created>'
        '<dcterms:modified xsi:type="dcterms:W3CDTF">2020-01-01T00:00:00Z</dcterms:modified>'
        '</cp:coreProperties>')
    parts["docProps/app.xml"] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        '<Application>paper-to-ppt</Application></Properties>')
    parts["ppt/presentation.xml"] = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:presentation {NS}>'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:sldIdLst>' + "".join(f'<p:sldId id="{255 + i}" r:id="rId{i + 1}"/>' for i in range(1, n + 1)) + '</p:sldIdLst>'
        f'<p:sldSz cx="{EMU_W}" cy="{EMU_H}" type="screen16x9"/><p:notesSz cx="6858000" cy="9144000"/>'
        '</p:presentation>')
    parts["ppt/_rels/presentation.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
        + "".join(f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>' for i in range(1, n + 1))
        + '<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>'
        '</Relationships>')
    parts["ppt/slideMasters/slideMaster1.xml"] = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldMaster {NS}><p:cSld>'
        '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        '</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" '
        'accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" '
        'hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        '</p:sldMaster>')
    parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        '</Relationships>')
    parts["ppt/slideLayouts/slideLayout1.xml"] = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldLayout {NS} type="blank" preserve="1">'
        '<p:cSld name="Blank"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
        '</p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/>'
        '<a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr></p:spTree></p:cSld>'
        '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')
    parts["ppt/slideLayouts/_rels/slideLayout1.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
        '</Relationships>')
    parts["ppt/theme/theme1.xml"] = theme_xml(spec)
    for i, page in enumerate(pages, 1):
        parts[f"ppt/slides/slide{i}.xml"] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                                             + slide_xml(page, spec))
        parts[f"ppt/slides/_rels/slide{i}.xml.rels"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
            + (f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{i}.xml"/>' if page.get("notes") else "")
            + '</Relationships>')

    parts["ppt/notesMasters/notesMaster1.xml"] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                                                  + notes_master_xml())
    parts["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        '</Relationships>')
    for i, page in enumerate(pages, 1):
        if not page.get("notes"):
            continue
        parts[f"ppt/notesSlides/notesSlide{i}.xml"] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                                                       + notes_xml(page, spec))
        parts[f"ppt/notesSlides/_rels/notesSlide{i}.xml.rels"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{i}.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="../notesMasters/notesMaster1.xml"/>'
            '</Relationships>')
    parts["ppt/notesMasters/notesMaster1.xml"] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                                                  + notes_master_xml())

    import io
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(parts):
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, parts[name].encode("utf-8"))
    return buf.getvalue()


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyline", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case-dir", default="")
    a = ap.parse_args()
    s = json.load(open(a.storyline, encoding="utf-8"))
    spec = load_template_spec(a.case_dir)
    data = build(s, spec)
    open(a.out, "wb").write(data)
    print(json.dumps({"bytes": len(data), "slides": s["page_count"],
                      "colors": spec["colors"]["primary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
