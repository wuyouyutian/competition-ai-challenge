#!/usr/bin/env python3
"""按模板 layout 实例化页面；支持从零填充与改造已有 deck。"""
from __future__ import annotations
import io, re, zipfile
from xml.sax.saxutils import escape

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
DATE = (1980, 1, 1, 0, 0, 0)
TITLE_TYPES = ("title", "ctrTitle")
BODY_TYPES = ("body", "subTitle", "obj")


def parts_of(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in sorted(z.namelist())}


def zip_parts(parts: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(parts):
            info = zipfile.ZipInfo(n, date_time=DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, parts[n])
    return buf.getvalue()


def layout_index(tpl: dict[str, bytes], template: bytes | None = None) -> dict[str, dict]:
    """layout part → entry. Never key by a bare name: two masters may both have "Content"."""
    out = {}
    if template is not None:
        try:
            from parse_template import parse
            spec = parse(template, "layout-index")
            for lay in spec["layouts"]:
                phs = []
                for ph in lay.get("placeholders", []):
                    g = ph.get("geom") or {}
                    if not g:
                        continue
                    phs.append({"type": ph["type"], "idx": ph["idx"],
                                "geom": (g["x"], g["y"], g["cx"], g["cy"]),
                                "font_pt": ph.get("font_pt") or (32.0 if ph["type"] in TITLE_TYPES else 20.0),
                                "color": ph.get("color_scheme") or "tx1"})
                out[lay["part"]] = {"part": lay["part"], "name": lay["name"],
                                    "master": lay.get("master", 1), "ph": phs}
            return out
        except Exception:
            pass
    for n in sorted(tpl):
        if not re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n):
            continue
        xml = tpl[n].decode("utf-8")
        name = re.search(r'<p:cSld name="([^"]*)"', xml)
        phs = []
        for sp in re.findall(r"<p:sp>.*?</p:sp>|<p:graphicFrame>.*?</p:graphicFrame>", xml, re.S):
            m = re.search(r'<p:ph type="([^"]+)"(?: idx="(\d+)")?', sp)
            if not m:
                continue
            off = re.search(r'<a:off x="(\d+)" y="(\d+)"/>', sp)
            ext = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"/>', sp)
            sz = re.search(r'<a:defRPr sz="(\d+)"', sp)
            col = re.search(r"<a:schemeClr val=\"([^\"]+)\"", sp)
            phs.append({"type": m.group(1), "idx": int(m.group(2) or 0),
                        "geom": (int(off.group(1)), int(off.group(2)), int(ext.group(1)), int(ext.group(2)))
                        if off and ext else (838200, 1825625, 10515600, 3000000),
                        "font_pt": int(sz.group(1)) / 100 if sz else 20.0,
                        "color": col.group(1) if col else "tx1"})
        out[n] = {"part": n, "name": name.group(1) if name else n, "master": 0, "ph": phs}
    return out

def _para(text: str, size: float, color: str, font: str) -> str:
    return (f'<a:p><a:r><a:rPr lang="zh-CN" sz="{int(size * 100)}"><a:solidFill>'
            f'<a:schemeClr val="{color}"/></a:solidFill><a:latin typeface="{font}"/>'
            f'<a:ea typeface="{font}"/></a:rPr><a:t>{escape(text)}</a:t></a:r>'
            '<a:endParaRPr lang="zh-CN"/></a:p>')


def _empty_pic(ph: dict, sid: int) -> str:
    x, y, cx, cy = ph["geom"]
    return (f'<p:pic><p:nvPicPr><p:cNvPr id="{sid}" name="Picture {ph["idx"]}"/>'
            f'<p:cNvPicPr><a:picLocks noGrp="1"/></p:cNvPicPr>'
            f'<p:nvPr><p:ph type="pic" idx="{ph["idx"]}"/></p:nvPr></p:nvPicPr>'
            f'<p:blipFill><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')


def _empty_picture_placeholder(ph: dict, sid: int) -> str:
    """Keep an empty placeholder in XML without LibreOffice drawing a blue
    object-placeholder glyph.  Empty p:pic placeholders are invisible in PDF;
    empty p:graphicFrame table/chart placeholders are not (LibreOffice draws a
    blue marker for an empty table placeholder)."""
    x, y, cx, cy = ph["geom"]
    typ = ph["type"]
    name = {"pic": "Picture", "tbl": "Table", "chart": "Chart"}.get(typ, typ)
    return (f'<p:pic><p:nvPicPr><p:cNvPr id="{sid}" name="{name} {ph["idx"]}"/>'
            f'<p:cNvPicPr><a:picLocks noGrp="1"/></p:cNvPicPr>'
            f'<p:nvPr><p:ph type="{typ}" idx="{ph["idx"]}"/></p:nvPr></p:nvPicPr>'
            f'<p:blipFill><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')


def _empty_other(ph: dict, sid: int) -> str:
    x, y, cx, cy = ph["geom"]
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{ph["type"]} {ph["idx"]}"/><p:cNvSpPr/>'
            f'<p:nvPr><p:ph type="{ph["type"]}" idx="{ph["idx"]}"/></p:nvPr></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
            f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="zh-CN"/></a:p></p:txBody></p:sp>')


def slide_xml(phs: list[dict], title: str, body: list[str], font: str, picture: bool = False,
              title_size: float | None = None, body_size: float | None = None,
              table: bool = False, chart: bool = False) -> tuple[str, list[dict]]:
    shapes, unused = [], []
    for i, ph in enumerate(phs, 2):
        # pic: real <p:pic> placeholder on every page; only skip when the caller
        # will add an actual picture with the same ph idx on this page.
        if ph["type"] == "pic":
            if picture:
                continue
            x, y, cx, cy = ph["geom"]
            shapes.append(_empty_pic(ph, i))
            unused.append({"type": "pic", "idx": ph["idx"],
                           "geom": {"x": x, "y": y, "cx": cx, "cy": cy},
                           "reason": "empty_picture_placeholder"})
            continue
        # table: actual native <a:tbl> replaces the empty placeholder only on table pages.
        if ph["type"] == "tbl" and table:
            continue
        if ph["type"] not in TITLE_TYPES + BODY_TYPES:
            x, y, cx, cy = ph["geom"]
            if ph["type"] in ("tbl", "chart"):
                shapes.append(_empty_picture_placeholder(ph, i))
                reason = "empty_table_placeholder" if ph["type"] == "tbl" else "empty_chart_placeholder"
            else:
                shapes.append(_empty_other(ph, i))
                reason = "empty_other_placeholder"
            unused.append({"type": ph["type"], "idx": ph["idx"],
                           "geom": {"x": x, "y": y, "cx": cx, "cy": cy},
                           "reason": reason})
            continue
        if ph["type"] in TITLE_TYPES:
            size = title_size or ph["font_pt"]
            paras = [_para(title, size, ph["color"], font)]
            name = "Title"
        elif ph["type"] in BODY_TYPES:
            size = body_size or ph["font_pt"]
            paras = [_para(t, size, ph["color"], font) for t in body] or [_para("", size, ph["color"], font)]
            name = "Body"
        else:
            continue
        x, y, cx, cy = ph["geom"]
        shapes.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{name}"/><p:cNvSpPr/><p:nvPr>'
            f'<p:ph type="{ph["type"]}" idx="{ph["idx"]}"/></p:nvPr></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
            f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>{"".join(paras)}</p:txBody></p:sp>')
    xml = (f'<p:sld {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/>'
           f'<p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
           f'<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>{"".join(shapes)}'
           f'</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')
    return xml, unused


def build_deck(template: bytes, pages: list[dict]) -> tuple[bytes, dict]:
    """pages: [{layout, title, body[]}]；返回 deck 与 fallback 记录。"""
    tpl = parts_of(template)
    idx = layout_index(tpl, template)
    font = "Noto Sans CJK SC"
    m = re.search(rb'<a:majorFont><a:latin typeface="([^"]+)"', tpl.get("ppt/theme/theme1.xml", b""))
    if m:
        font = m.group(1).decode()
    # 清掉模板自带 slide
    for n in [n for n in tpl if re.match(r"ppt/slides/slide\d+\.xml$", n)]:
        del tpl[n]
    for n in [n for n in tpl if re.match(r"ppt/slides/_rels/slide\d+\.xml\.rels$", n)]:
        del tpl[n]
    fallback, unused_all = [], []
    for i, page in enumerate(pages, 1):
        lname = page.get("layout") or next(iter(idx))
        entry = idx.get(lname) or next((x for x in idx.values() if x["name"] == lname), None) or next(iter(idx.values()))
        phs = entry["ph"]
        need_body = bool(page.get("body"))
        if need_body and not any(p["type"] in BODY_TYPES for p in phs):
            alt = next((x for x in idx.values() if any(p["type"] in BODY_TYPES for p in x["ph"])), None)
            if alt:
                fallback.append({"page": i, "reason": f"{lname} 无 body，改用 {alt['part']}"})
                entry, phs = alt, alt["ph"]
            else:
                fallback.append({"page": i, "reason": "模板无 body 占位符，仅填标题"})
        sx, unused = slide_xml(phs, page.get("title", ""), page.get("body", []), font, page.get("picture", False),
                               page.get("title_size"), page.get("body_size"),
                               page.get("table_native", False), page.get("chart_rendered", False))
        for u in unused:
            unused_all.append({"page": i, **u})
        tpl[f"ppt/slides/slide{i}.xml"] = sx.encode("utf-8")
        tpl[f"ppt/slides/_rels/slide{i}.xml.rels"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../{entry["part"].split("ppt/")[1]}"/>'
            '</Relationships>').encode("utf-8")
    _sync_package(tpl, len(pages))
    return zip_parts(tpl), {"fallback": fallback, "unused": unused_all}


def _sync_package(parts: dict[str, bytes], n: int) -> None:
    ct = parts["[Content_Types].xml"].decode("utf-8")
    ct = re.sub(r'<Override PartName="/ppt/slides/slide\d+\.xml"[^/]*/>', "", ct)
    add = "".join(f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>' for i in range(1, n + 1))
    parts["[Content_Types].xml"] = ct.replace("</Types>", add + "</Types>").encode("utf-8")
    pres = parts["ppt/presentation.xml"].decode("utf-8")
    drop = re.findall(r'<p:sldIdLst>.*?</p:sldIdLst>', pres, re.S)
    new = "<p:sldIdLst>" + "".join(f'<p:sldId id="{255 + i}" r:id="rId{i + 1}"/>' for i in range(1, n + 1)) + "</p:sldIdLst>"
    for d in drop:
        pres = pres.replace(d, new, 1)
    parts["ppt/presentation.xml"] = pres.encode("utf-8")
    rels = parts["ppt/_rels/presentation.xml.rels"].decode("utf-8")
    rels = re.sub(r'<Relationship Id="rId\d+" Type="[^"]*/slide" Target="slides/slide\d+\.xml"/>', "", rels)
    add = "".join(f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>' for i in range(1, n + 1))
    parts["ppt/_rels/presentation.xml.rels"] = rels.replace("</Relationships>", add + "</Relationships>").encode("utf-8")


def read_deck_content(deck: bytes) -> list[dict]:
    """从旧 deck 抽每页标题与正文文本。"""
    parts = parts_of(deck)
    pages = []
    nums = sorted(int(m.group(1)) for n in parts for m in [re.search(r"slides/slide(\d+)\.xml$", n)] if m)
    for k in nums:
        xml = parts[f"ppt/slides/slide{k}.xml"].decode("utf-8")
        texts = []
        for sp in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S):
            t = "".join(re.findall(r"<a:t>([^<]*)</a:t>", sp))
            if t.strip():
                texts.append(t.strip())
        pages.append({"title": texts[0] if texts else f"第 {k} 页",
                      "body": texts[1:] if len(texts) > 1 else []})
    return pages


def adapt_deck(old: bytes, template: bytes) -> tuple[bytes, list[dict], int]:
    pages = read_deck_content(old)
    idx = layout_index(parts_of(template))
    content = next((n for n in idx if "Content" in n), next(iter(idx)))
    title_l = next((n for n in idx if "Title" in n), next(iter(idx)))
    for p in pages:
        p["layout"] = title_l if p is pages[0] else content
    deck, info = build_deck(template, pages)
    return deck, info, len(pages)
