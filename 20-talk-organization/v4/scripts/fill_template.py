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


class TemplateConflict(RuntimeError):
    """真实模板缺少可用的 title/body placeholder。"""


def layout_index(tpl: dict[str, bytes]) -> dict[str, dict]:
    """layout 名 → part、占位符（geom/font/color/type/idx）。"""
    out = {}
    for n in sorted(tpl):
        if not re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n):
            continue
        xml = tpl[n].decode("utf-8")
        name = re.search(r'<p:cSld\s+name="([^"]*)"', xml)
        phs = []
        for sp in re.findall(r"<p:sp(?:\s[^>]*)?>.*?</p:sp>", xml, re.S):
            m = re.search(r'<p:ph\b([^>]*)/?>', sp)
            if not m:
                continue
            attrs = m.group(1)
            mt = re.search(r'type="([^"]+)"', attrs)
            mi = re.search(r'idx="(\d+)"', attrs)
            if not mt:
                continue
            off = re.search(r'<a:off x="(\d+)" y="(\d+)"/>', sp)
            ext = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"/>', sp)
            sz = re.search(r'<a:defRPr sz="(\d+)"', sp)
            col = re.search(r"<a:schemeClr val=\"([^\"]+)\"", sp)
            phs.append({"type": mt.group(1), "idx": int(mi.group(1) if mi else 0),
                        "geom": (int(off.group(1)), int(off.group(2)), int(ext.group(1)), int(ext.group(2)))
                        if off and ext else (838200, 1825625, 10515600, 3000000),
                        "font_pt": int(sz.group(1)) / 100 if sz else 20.0,
                        "color": col.group(1) if col else "tx1"})
        lname = name.group(1) if name else n
        key = lname if lname not in out else n
        out[key] = {"part": n, "name": lname, "type": re.search(r'<p:sldLayout[^>]*type="([^"]+)"', xml).group(1)
                    if re.search(r'<p:sldLayout[^>]*type="([^"]+)"', xml) else None,
                    "ph": phs}
    return out


def _has_ph(entry: dict, role: str) -> bool:
    if role == "title":
        return any(p["type"] in TITLE_TYPES for p in entry.get("ph", []))
    return any(p["type"] in BODY_TYPES for p in entry.get("ph", []))


def choose_content_layout(idx: dict[str, dict], preferred: str | None = None) -> tuple[str, dict]:
    """按 placeholder 结构选内容页 layout，不按 layout 名称或文件排序取第一个。"""
    if preferred and preferred in idx and _has_ph(idx[preferred], "title") and _has_ph(idx[preferred], "body"):
        return preferred, idx[preferred]
    candidates = []
    for key, entry in idx.items():
        if not (_has_ph(entry, "title") and _has_ph(entry, "body")):
            continue
        name = (entry.get("name") or key).lower()
        body_count = sum(1 for p in entry.get("ph", []) if p["type"] in ("body", "obj"))
        sub_count = sum(1 for p in entry.get("ph", []) if p["type"] == "subTitle")
        content_hint = 2 if any(x in name for x in ("content", "body", "正文", "内容", "标题和内容")) else 0
        title_hint = 1 if entry.get("type") in ("obj", "titleOnly") else 0
        # 先区分“正文占位符”与“标题页副标题”，再按结构/名称评分；
        # 不盲取第一个 layout。
        candidates.append(((1 if body_count else 0), content_hint + title_hint,
                           body_count, -sub_count, -len(name), key, entry))
    if not candidates:
        raise TemplateConflict(
            "template_conflict: 模板中没有同时含 title/ctrTitle 与 body/subTitle/obj placeholder 的 layout；"
            f"layouts={[{'key': k, 'name': e.get('name'), 'ph': [p['type'] for p in e.get('ph', [])]} for k, e in idx.items()]}")
    candidates.sort(reverse=True)
    _, _, _, _, _, key, entry = candidates[0]
    return key, entry


def _para(text: str, size: float, color: str, font: str) -> str:
    return (f'<a:p><a:r><a:rPr lang="zh-CN" sz="{int(size * 100)}"><a:solidFill>'
            f'<a:schemeClr val="{color}"/></a:solidFill><a:latin typeface="{font}"/>'
            f'<a:ea typeface="{font}"/></a:rPr><a:t>{escape(text)}</a:t></a:r>'
            '<a:endParaRPr lang="zh-CN"/></a:p>')


def slide_xml(phs: list[dict], title: str, body: list[str], font: str) -> tuple[str, list[dict]]:
    shapes, unused = [], []
    for i, ph in enumerate(phs, 2):
        if ph["type"] not in TITLE_TYPES + BODY_TYPES:
            x, y, cx, cy = ph["geom"]
            shapes.append(
                f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{ph["type"]}"/><p:cNvSpPr/><p:nvPr>'
                f'<p:ph type="{ph["type"]}" idx="{ph["idx"]}"/></p:nvPr></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
                f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="zh-CN"/></a:p></p:txBody></p:sp>')
            unused.append({"type": ph["type"], "idx": ph["idx"],
                           "geom": {"x": x, "y": y, "cx": cx, "cy": cy},
                           "reason": "chart placeholder content supplied upstream"})
            continue
        if ph["type"] in TITLE_TYPES:
            paras = [_para(title, ph["font_pt"], ph["color"], font)]
            name = "Title"
        elif ph["type"] in BODY_TYPES:
            paras = [_para(t, ph["font_pt"], ph["color"], font) for t in body] or [_para("", ph["font_pt"], ph["color"], font)]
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
    idx = layout_index(tpl)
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
        preferred = page.get("layout")
        key, entry = choose_content_layout(idx, preferred)
        if preferred and key != preferred:
            fallback.append({"page": i, "reason": f"layout {preferred!r} 不可用，按 placeholder 结构选 {entry.get('name') or key!r}"})
        phs = entry["ph"]
        sx, unused = slide_xml(phs, page.get("title", ""), page.get("body", []), font)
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


def adapt_deck(old: bytes, template: bytes | None = None, storyboard: dict | None = None,
               **kwargs) -> tuple[bytes, dict, int]:
    """v4：不再把旧 deck 压成标题/正文后重建。

    有 storyboard 时走 deck_edit.edit_starting_deck，保留页序、notes、图片、
    表格、图表与未修改页；没有 storyboard 时保留 old 原样。
    """
    from deck_edit import adapt_deck as edit_adapt
    return edit_adapt(old, template, storyboard, **kwargs)
