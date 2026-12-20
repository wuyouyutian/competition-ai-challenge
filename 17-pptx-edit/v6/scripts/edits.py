#!/usr/bin/env python3
"""确定性编辑：只重写指定 slide 的 XML，或追加一页；其余 part 原样保留。"""
from __future__ import annotations
import io, re, zipfile

ZIP_DATE = (1980, 1, 1, 0, 0, 0)


def rewrite(deck: bytes, changes: dict[str, bytes]) -> bytes:
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts.update(changes)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(parts):
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, parts[name])
    return buf.getvalue()


def _body(xml: str):
    m = re.search(r'<p:sp>(?:(?!</p:sp>).)*?name="Body(?: 1)?".*?</p:sp>', xml, re.S)
    return m


def limit_body(xml: str, keep: int) -> str:
    """把正文形状里的段落裁到 keep 条，其余段落原样删除。"""
    m = _body(xml)
    if not m:
        return xml
    sp = m.group(0)
    paras = re.findall(r"<a:p>.*?</a:p>", sp, re.S)
    if len(paras) <= keep:
        return xml
    new_sp = sp
    for p in paras[keep:]:
        new_sp = new_sp.replace(p, "", 1)
    return xml.replace(sp, new_sp, 1)


def _set_body_paras(xml: str, paras: list[str]) -> str:
    m = _body(xml)
    if not m:
        return xml
    sp = m.group(0)
    old = re.findall(r"<a:p>.*?</a:p>", sp, re.S)
    first = old[0]
    rpr = re.search(r"<a:rPr[^>]*>.*?</a:rPr>", first, re.S)
    run_props = rpr.group(0) if rpr else '<a:rPr lang="zh-CN" sz="1400"/>'
    new_paras = "".join(
        f'<a:p><a:r>{run_props}<a:t>{t}</a:t></a:r><a:endParaRPr lang="zh-CN"/></a:p>' for t in paras)
    return xml.replace(first, new_paras, 1)


def compress_body(xml: str, max_chars: int = 36) -> str:
    """把正文压成一句：取首个分句，超长截断。"""
    m = _body(xml)
    if not m:
        return xml
    text = "".join(re.findall(r"<a:t>([^<]*)</a:t>", m.group(0)))
    clause = re.split(r"[，。；;,]", text)[0].strip()
    short = clause[:max_chars]
    return _set_body_paras(xml, [short])


def split_body_bullets(xml: str, n: int = 3) -> str:
    """把正文按标点拆成至多 n 条要点，不新增内容。"""
    m = _body(xml)
    if not m:
        return xml
    text = "".join(re.findall(r"<a:t>([^<]*)</a:t>", m.group(0)))
    parts = [x.strip() for x in re.split(r"[，；;。]", text) if x.strip()][:n]
    return _set_body_paras(xml, parts or [text])


def add_slide(deck: bytes, slide_xml: str) -> bytes:
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    nums = [int(m.group(1)) for n in parts for m in [re.search(r"slides/slide(\d+)\.xml$", n)] if m]
    k = max(nums) + 1
    parts[f"ppt/slides/slide{k}.xml"] = slide_xml.encode("utf-8")
    parts[f"ppt/slides/_rels/slide{k}.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
        '</Relationships>').encode("utf-8")
    ct = parts["[Content_Types].xml"].decode("utf-8")
    ct = ct.replace("</Types>", f'<Override PartName="/ppt/slides/slide{k}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/></Types>')
    parts["[Content_Types].xml"] = ct.encode("utf-8")
    pres = parts["ppt/presentation.xml"].decode("utf-8")
    rels_name = "ppt/_rels/presentation.xml.rels"
    rels = parts[rels_name].decode("utf-8")
    rids = [int(x) for x in re.findall(r'Id="rId(\d+)"', rels)]
    rid = max(rids) + 1
    rels = rels.replace("</Relationships>",
        f'<Relationship Id="rId{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{k}.xml"/></Relationships>')
    parts[rels_name] = rels.encode("utf-8")
    ids = [int(x) for x in re.findall(r'<p:sldId id="(\d+)"', pres)]
    sid = max(ids) + 1
    pres = pres.replace("</p:sldIdLst>", f'<p:sldId id="{sid}" r:id="rId{rid}"/></p:sldIdLst>')
    parts["ppt/presentation.xml"] = pres.encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(parts):
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, parts[name])
    return buf.getvalue()


def get_part(deck: bytes, name: str) -> bytes:
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        return z.read(name)
