#!/usr/bin/env python3
"""v4 起始 deck 原地改造。

保留 presentation.xml 的 sldIdLst 顺序、未修改页的 XML、notes、图片、
原生表格和图表。只替换目标页的标题/正文占位符与 notes；其他 shape
（p:pic、p:graphicFrame、p:sp 非目标 shape）保持原 XML 不动。
"""
from __future__ import annotations
import html
import io
import os
import posixpath
import re
import zipfile
from xml.sax.saxutils import escape

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
DATE = (1980, 1, 1, 0, 0, 0)
SHAPE_RE = re.compile(r"<p:sp(?:\s[^>]*)?>.*?</p:sp>", re.S)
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


def _resolve_target(base_part: str, target: str) -> str:
    t = target.replace("\\", "/")
    if t.startswith("/"):
        return t.lstrip("/")
    return posixpath.normpath(posixpath.join(posixpath.dirname(base_part), t))


def _rels_part(part: str) -> str:
    d, b = posixpath.split(part)
    return posixpath.join(d, "_rels", b + ".rels")


def _relationship_targets(rels_xml: str, base_part: str, kind: str | None = None) -> list[tuple[str, str]]:
    out = []
    for m in re.finditer(r"<Relationship\b[^>]*>", rels_xml):
        tag = m.group(0)
        rid = re.search(r'Id="([^"]+)"', tag)
        typ = re.search(r'Type="([^"]+)"', tag)
        tgt = re.search(r'Target="([^"]+)"', tag)
        if not rid or not tgt:
            continue
        if kind and (not typ or kind not in typ.group(1)):
            continue
        out.append((rid.group(1), _resolve_target(base_part, tgt.group(1))))
    return out


def slide_order(parts: dict[str, bytes]) -> list[str]:
    """返回 presentation.xml sldIdLst 顺序的 slide part 路径。"""
    pres_b = parts.get("ppt/presentation.xml")
    if not pres_b:
        return []
    pres = pres_b.decode("utf-8", errors="replace")
    rels_b = parts.get("ppt/_rels/presentation.xml.rels", b"")
    rels = rels_b.decode("utf-8", errors="replace")
    rid_to_target = dict(_relationship_targets(rels, "ppt/presentation.xml"))
    order = []
    for m in re.finditer(r"<p:sldId\b([^>]*)/?>", pres):
        attrs = m.group(1)
        rid = re.search(r'r:id="([^"]+)"', attrs)
        if rid and rid.group(1) in rid_to_target:
            order.append(rid_to_target[rid.group(1)])
    # 只保留实际存在的 slide 部件
    order = [p for p in order if p in parts]
    existing = sorted(
        (n for n in parts if re.match(r"ppt/slides/slide\d+\.xml$", n)),
        key=lambda n: int(re.search(r"slide(\d+)\.xml$", n).group(1)))
    for p in existing:
        if p not in order:
            order.append(p)
    return order


def _shape_role(block: str) -> str | None:
    ph = re.search(r"<p:ph\b([^>]*)/?>", block)
    if ph:
        attrs = ph.group(1)
        typ = re.search(r'type="([^"]+)"', attrs)
        if typ:
            if typ.group(1) in TITLE_TYPES:
                return "title"
            if typ.group(1) in BODY_TYPES:
                return "body"
    name = re.search(r'<p:cNvPr\b[^>]*name="([^"]*)"', block)
    n = (name.group(1) if name else "").lower()
    if "title" in n or "标题" in n:
        return "title"
    if "body" in n or "content" in n or "正文" in n or "内容" in n:
        return "body"
    return None


def _shape_text(block: str) -> str:
    t = "".join(html.unescape(x) for x in re.findall(r"<a:t>([^<]*)</a:t>", block))
    return t.strip()


def _replace_shape_text(block: str, texts: list[str]) -> str:
    m = re.search(r"(<p:txBody>)(.*?)(</p:txBody>)", block, re.S)
    if not m:
        return block
    inner = m.group(2)
    bodypr = re.search(r"<a:bodyPr[^>]*/>", inner)
    bodypr_s = bodypr.group(0) if bodypr else '<a:bodyPr wrap="square"/>'
    lst = re.search(r"<a:lstStyle>.*?</a:lstStyle>", inner, re.S)
    lst_s = lst.group(0) if lst else "<a:lstStyle/>"
    rpr = re.search(r"<a:rPr\b[^>]*/>", inner)
    rpr_s = rpr.group(0) if rpr else '<a:rPr lang="zh-CN" sz="2000"/>'
    paras = []
    for text in texts:
        paras.append(
            f"<a:p><a:r>{rpr_s}<a:t>{escape(str(text))}</a:t></a:r>"
            f'<a:endParaRPr lang="zh-CN"/></a:p>')
    if not paras:
        paras = ['<a:p><a:endParaRPr lang="zh-CN"/></a:p>']
    new_inner = f"{bodypr_s}{lst_s}{''.join(paras)}"
    return block[:m.start()] + m.group(1) + new_inner + m.group(3) + block[m.end():]


def slide_texts(xml: str) -> dict:
    title, bodies, shapes = "", [], []
    for m in SHAPE_RE.finditer(xml):
        block = m.group(0)
        txt = _shape_text(block)
        if not txt:
            continue
        role = _shape_role(block)
        shapes.append({"role": role, "text": txt})
        if role == "title" and not title:
            title = txt
        elif role == "body":
            bodies.append(txt)
    return {"title": title, "body": bodies, "shapes": shapes,
            "all_text": [x["text"] for x in shapes]}


def read_deck(deck: bytes) -> dict:
    parts = parts_of(deck)
    order = slide_order(parts)
    pages = []
    for i, p in enumerate(order, start=1):
        xml = parts[p].decode("utf-8", errors="replace")
        info = slide_texts(xml)
        notes = notes_text(parts, p)
        pages.append({"page": i, "part": p, "title": info["title"],
                      "body": info["body"], "all_text": info["all_text"],
                      "notes": notes})
    return {"parts": parts, "order": order, "pages": pages}


def notes_part_for_slide(parts: dict[str, bytes], slide_part: str) -> str | None:
    rp = _rels_part(slide_part)
    if rp in parts:
        rels = parts[rp].decode("utf-8", errors="replace")
        for _, target in _relationship_targets(rels, slide_part, "notesSlide"):
            if target in parts:
                return target
    m = re.search(r"slide(\d+)\.xml$", slide_part)
    if m:
        p = f"ppt/notesSlides/notesSlide{m.group(1)}.xml"
        if p in parts:
            return p
    return None


def notes_text(parts: dict[str, bytes], slide_part: str) -> str:
    np = notes_part_for_slide(parts, slide_part)
    if not np:
        return ""
    xml = parts[np].decode("utf-8", errors="replace")
    # notesSlide 的正文是 body placeholder；取所有 a:t 拼起来。
    texts = [html.unescape(x).strip() for x in re.findall(r"<a:t>([^<]*)</a:t>", xml)
             if html.unescape(x).strip()]
    return " ".join(texts)


def _notes_xml(text: str) -> str:
    return (f'<p:notes {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
            f'<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm>'
            f'</p:grpSpPr><p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder 1"/>'
            f'<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr>'
            f'</p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="zh-CN" sz="1200">'
            f'<a:latin typeface="Noto Sans CJK SC"/><a:ea typeface="Noto Sans CJK SC"/></a:rPr>'
            f'<a:t>{escape(text)}</a:t></a:r><a:endParaRPr lang="zh-CN"/></a:p></p:txBody></p:sp>'
            f'</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>')


def _notes_master_xml() -> str:
    return (f'<p:notesMaster {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
            f'<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm>'
            f'</p:grpSpPr></p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" '
            f'accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" '
            f'accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/></p:notesMaster>')


def _ensure_notes_master(parts: dict[str, bytes]) -> str:
    mp = "ppt/notesMasters/notesMaster1.xml"
    if mp not in parts:
        parts[mp] = _notes_master_xml().encode("utf-8")
        parts["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" '
            'Target="../theme/theme1.xml"/></Relationships>').encode("utf-8")
        ct = parts["[Content_Types].xml"].decode("utf-8")
        if "notesMasters/notesMaster1.xml" not in ct:
            ct = ct.replace("</Types>",
                '<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/></Types>')
            parts["[Content_Types].xml"] = ct.encode("utf-8")
    return mp


def _set_notes_text(notes_xml: str, text: str) -> str:
    # 优先替换 notes 的 body placeholder；没有 body 时再退回第一个 placeholder/shape。
    matches = list(SHAPE_RE.finditer(notes_xml))
    chosen = None
    for m in matches:
        if _shape_role(m.group(0)) == "body":
            chosen = m
            break
    if chosen is None:
        for m in matches:
            block = m.group(0)
            if "notes" in block.lower() or "<p:ph" in block:
                chosen = m
                break
    if chosen is not None:
        block = chosen.group(0)
        return notes_xml[:chosen.start()] + _replace_shape_text(block, [text]) + notes_xml[chosen.end():]
    # 最后兜底：替换第一个 a:t，保留 notes 其他结构。
    return re.sub(r"<a:t>[^<]*</a:t>", f"<a:t>{escape(text)}</a:t>", notes_xml, count=1)


def update_notes_part(parts: dict[str, bytes], slide_part: str, text: str) -> tuple[bool, str]:
    """返回 (是否原本已有 notes, notes part 路径)。没有 notes 时创建。"""
    np = notes_part_for_slide(parts, slide_part)
    if np:
        xml = parts[np].decode("utf-8", errors="replace")
        parts[np] = _set_notes_text(xml, text).encode("utf-8")
        return True, np
    num = re.search(r"slide(\d+)\.xml$", slide_part)
    num_s = num.group(1) if num else str(len([x for x in parts if x.startswith("ppt/slides/slide")]) + 1)
    np = f"ppt/notesSlides/notesSlide{num_s}.xml"
    # 避免与已有 notes 编号冲突
    base = np[:-4]
    k = 1
    while np in parts:
        k += 1
        np = f"{base}_{k}.xml"
    parts[np] = _notes_xml(text).encode("utf-8")
    master = _ensure_notes_master(parts)
    parts[_rels_part(np)] = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
        f'Target="../slides/{posixpath.basename(slide_part)}"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" '
        f'Target="../notesMasters/{posixpath.basename(master)}"/></Relationships>').encode("utf-8")
    srp = _rels_part(slide_part)
    if srp in parts:
        rel = parts[srp].decode("utf-8", errors="replace")
    else:
        rel = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>')
    rids = [int(x) for x in re.findall(r'Id="rId(\d+)"', rel)] or [0]
    new_rid = f"rId{max(rids) + 1}"
    rel = rel.replace("</Relationships>",
        f'<Relationship Id="{new_rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" '
        f'Target="../notesSlides/{posixpath.basename(np)}"/></Relationships>')
    parts[srp] = rel.encode("utf-8")
    ct = parts["[Content_Types].xml"].decode("utf-8")
    if f"notesSlides/{posixpath.basename(np)}" not in ct:
        ct = ct.replace("</Types>",
            f'<Override PartName="/{np}" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/></Types>')
        parts["[Content_Types].xml"] = ct.encode("utf-8")
    return False, np


def _set_slide_texts(slide_xml: str, title: str, body: list[str]) -> tuple[str, dict]:
    used_title, used_body = False, False
    issues = []
    matches = list(SHAPE_RE.finditer(slide_xml))
    out, last = [], 0
    for m in matches:
        block = m.group(0)
        role = _shape_role(block)
        if role == "title" and not used_title:
            block = _replace_shape_text(block, [title])
            used_title = True
        elif role == "body" and not used_body:
            block = _replace_shape_text(block, body)
            used_body = True
        out.append(slide_xml[last:m.start()])
        out.append(block)
        last = m.end()
    out.append(slide_xml[last:])
    if not used_title:
        issues.append("title_placeholder_missing")
    if not used_body:
        issues.append("body_placeholder_missing")
    return "".join(out), {"title_updated": used_title, "body_updated": used_body, "issues": issues}


def _normalize_title(s: str) -> str:
    return re.sub(r"[\s，。；：、,.;:!?（）()\[\]【】\"'“”‘’]+", "", s or "").lower()


def _normalized_values(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [x.strip() for x in re.split(r"[,，;；\n]+", v) if x.strip()]
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    return [str(v)]


def edit_starting_deck(old_deck: bytes, storyboard: dict, *,
                       edit_pages=None, notes_pages=None, page_map=None,
                       max_pages: int | None = None,
                       case: dict | None = None) -> tuple[bytes, dict]:
    """在 old_deck 上原地修改目标页；未修改部分保持原样。

    edit_pages/notes_pages 使用 presentation 顺序的 1-based 页号。
    page_map: {old_page: storyboard_page}，两者均为 1-based；缺省按同序号。
    """
    parts = parts_of(old_deck)
    order = slide_order(parts)
    old_info = []
    for p in order:
        xml = parts[p].decode("utf-8", errors="replace")
        info = slide_texts(xml)
        old_info.append({"title": info["title"], "body": info["body"],
                         "notes": notes_text(parts, p)})

    edit_list = _normalized_values(edit_pages)
    notes_list = _normalized_values(notes_pages) if notes_pages is not None else list(edit_list)
    try:
        edit_pages_i = sorted({int(x) for x in edit_list})
    except Exception:
        edit_pages_i = []
    try:
        notes_pages_i = sorted({int(x) for x in notes_list})
    except Exception:
        notes_pages_i = []

    # 若未显式给 edit_pages，按标题精确匹配；匹配不到就不改，避免静默重写全 deck。
    matched_by_title = {}
    if not edit_pages_i:
        for oi, old in enumerate(old_info, start=1):
            ot = _normalize_title(old["title"])
            for si, spage in enumerate(storyboard.get("pages", []), start=1):
                if ot and ot == _normalize_title(spage.get("title", "")):
                    matched_by_title[oi] = si
                    break
        edit_pages_i = sorted(matched_by_title)
        # 起始 deck 的旧标题通常与 storyboard 的 claim 标题不同：
        # 没有显式 edit_pages 且标题匹配不到时，按 presentation 顺序映射前 N 页；
        # 超出 storyboard 页数的旧页保持原样。
        if not edit_pages_i and old_info and storyboard.get("pages"):
            n_map = min(len(old_info), len(storyboard.get("pages", [])))
            edit_pages_i = list(range(1, n_map + 1))
            matched_by_title = {i: i for i in edit_pages_i}
        if notes_pages is None:
            notes_pages_i = list(edit_pages_i)

    mapping = {}
    if isinstance(page_map, dict):
        for k, v in page_map.items():
            try:
                mapping[int(k)] = int(v)
            except Exception:
                continue
    for oi in edit_pages_i:
        if oi not in mapping:
            mapping[oi] = matched_by_title.get(oi, oi)

    story_pages = storyboard.get("pages", [])
    edited, preserved, notes_edited = [], [], []
    change_records, dropped, uncertainty = [], [], []
    notes_created = 0

    # 记录旧页的图片/表格/图表数量（用于结果与验收，不修改它们）
    def shape_counts(xml: str) -> dict:
        return {"pics": len(re.findall(r"<p:pic\b", xml)),
                "tables": len(re.findall(r"<a:tbl\b", xml)),
                "charts": len(re.findall(r"<c:chart\b|<p:graphicFrame\b.*?</p:graphicFrame>", xml, re.S))}

    old_shape_counts = {p: shape_counts(parts[p].decode("utf-8", errors="replace")) for p in order}
    old_notes_count = sum(1 for p in order if notes_part_for_slide(parts, p))

    for oi, part in enumerate(order, start=1):
        if oi > len(order):
            break
        old = old_info[oi - 1]
        old_xml = parts[part].decode("utf-8", errors="replace")
        changed_fields = []
        new_title, new_body, new_notes = old["title"], old["body"], old["notes"]

        if oi in edit_pages_i:
            si = mapping.get(oi)
            if not si or si < 1 or si > len(story_pages):
                uncertainty.append({"kind": "starting_deck_edit_unmapped",
                                    "target_page": oi, "storyboard_page": si})
            else:
                sp = story_pages[si - 1]
                new_title = sp.get("title", new_title)
                refs = "；".join(x["id"] for x in sp.get("evidence_refs", []))
                new_body = [sp.get("one_sentence_claim", "")]
                if refs:
                    new_body.append("证据：" + refs)
                if sp.get("audience_question"):
                    new_body.append("回答：" + sp["audience_question"])
                new_xml, upd = _set_slide_texts(old_xml, new_title, new_body)
                if upd["title_updated"] or upd["body_updated"]:
                    parts[part] = new_xml.encode("utf-8")
                    old_xml = new_xml
                if upd["issues"]:
                    uncertainty.append({"kind": "starting_deck_placeholder", "target_page": oi,
                                        "issues": upd["issues"]})
                changed_fields.append("claim")
                changed_fields.append("body")
                new_notes_from_story = sp.get("notes", "")
                if new_notes_from_story and (oi in notes_pages_i or notes_pages is None):
                    new_notes = new_notes_from_story
                # 旧正文被覆盖的内容记录下来，供复核
                old_body_set = {x.strip() for x in old["body"] if x.strip()}
                new_body_set = {x.strip() for x in new_body if x.strip()}
                dropped_body = sorted(old_body_set - new_body_set)
                if dropped_body:
                    dropped.append({"target_page": oi, "field": "body",
                                    "old_values": dropped_body})
                edited.append(oi)
                change_records.append({
                    "target_page": oi,
                    "storyboard_page": si,
                    "storyboard_slide_id": sp.get("slide_id"),
                    "fields": ["title", "body", "claim", "evidence"] + (["notes"] if new_notes != old["notes"] else []),
                    "old": {"title": old["title"], "claim": old["body"][0] if old["body"] else "",
                            "body": old["body"], "notes": old["notes"]},
                    "new": {"title": new_title, "claim": new_body[0] if new_body else "",
                            "body": new_body, "notes": new_notes},
                    "source": "storyboard",
                    "operator": "talk-organization-v4",
                })

        if oi in notes_pages_i and oi not in edit_pages_i:
            # notes-only edit：用对应 storyboard 页的 notes。
            si = mapping.get(oi, oi)
            if 1 <= si <= len(story_pages):
                story_notes = story_pages[si - 1].get("notes", "")
                if story_notes and story_notes != old["notes"]:
                    new_notes = story_notes
                    edited.append(oi)
                    change_records.append({
                        "target_page": oi, "storyboard_page": si,
                        "storyboard_slide_id": story_pages[si - 1].get("slide_id"),
                        "fields": ["notes"],
                        "old": {"notes": old["notes"]},
                        "new": {"notes": new_notes},
                        "source": "storyboard", "operator": "talk-organization-v4",
                    })
                    if oi not in notes_edited:
                        notes_edited.append(oi)

        # notes 实际更新（编辑页或 notes-only 页）
        if new_notes != old["notes"]:
            existed, np = update_notes_part(parts, part, new_notes)
            if not existed:
                notes_created += 1
            if oi not in notes_edited:
                notes_edited.append(oi)
        if oi not in edited:
            preserved.append(oi)

    # max_pages：默认保留全部；若明确要求且 old 超限，仅保留 presentation 顺序前 N 页。
    dropped_pages = []
    if max_pages is not None and len(order) > int(max_pages):
        keep = order[:int(max_pages)]
        drop = order[int(max_pages):]
        # 从 presentation.xml 删除超限 sldId，并删除对应 slide/notes 部件以保持 deck 页数一致。
        pres = parts["ppt/presentation.xml"].decode("utf-8")
        rels = parts["ppt/_rels/presentation.xml.rels"].decode("utf-8")
        # 找 slide part 对应 rId 与 sldId
        rid_by_target = {}
        for m in re.finditer(r"<Relationship\b[^>]*>", rels):
            tag = m.group(0)
            rid = re.search(r'Id="([^"]+)"', tag)
            tgt = re.search(r'Target="([^"]+)"', tag)
            if rid and tgt:
                resolved = _resolve_target("ppt/presentation.xml", tgt.group(1))
                rid_by_target[resolved] = rid.group(1)
        drop_rids = {rid_by_target[p] for p in drop if p in rid_by_target}
        for rid in drop_rids:
            pres = re.sub(r'<p:sldId\b[^>]*r:id="%s"[^>]*/>' % re.escape(rid), "", pres)
        parts["ppt/presentation.xml"] = pres.encode("utf-8")
        for p in drop:
            parts.pop(p, None)
            rp = _rels_part(p)
            parts.pop(rp, None)
            np = notes_part_for_slide(parts, p)
            if np:
                parts.pop(np, None)
                parts.pop(_rels_part(np), None)
            dropped_pages.append(p)
        for oi in [i for i in range(len(order) - len(drop) + 1, len(order) + 1)]:
            if oi in preserved:
                preserved.remove(oi)
            if oi in edited:
                edited.remove(oi)
        uncertainty.append({"kind": "starting_deck_over_slide_limit",
                            "dropped_pages": dropped_pages,
                            "max_pages": int(max_pages)})

    new_deck = zip_parts(parts)
    meta = {
        "old_order": order,
        "new_order": [p for p in slide_order(parts)],
        "old_page_count": len(order),
        "new_page_count": len(slide_order(parts)),
        "old_notes_count": old_notes_count,
        "notes_created": notes_created,
        "preserved_pages": sorted(set(preserved) - set(edited)),
        "edited_pages": sorted(set(edited)),
        "notes_edited_pages": sorted(set(notes_edited)),
        "dropped_content": dropped,
        "dropped_pages": dropped_pages,
        "changed_records": change_records,
        "uncertainty": uncertainty,
        "old_shape_counts": old_shape_counts,
        "new_shape_counts": {p: shape_counts(parts[p].decode("utf-8", errors="replace"))
                             for p in slide_order(parts)},
        "old_deck_sha256": None,
        "new_deck_sha256": None,
        "page_mapping": mapping,
        "edit_pages": edit_pages_i,
        "notes_pages": notes_pages_i,
    }
    return new_deck, meta


def adapt_deck(old: bytes, template: bytes | None = None, storyboard: dict | None = None,
               **kwargs) -> tuple[bytes, dict, int]:
    """保留兼容入口的 v4 版本。

    旧实现只读标题/正文后重建，丢页序/notes/素材。v4 在 storyboard 存在时
    调用 edit_starting_deck；没有 storyboard 时原样返回 old，不做破坏性重建。
    """
    if storyboard is None:
        parts = parts_of(old)
        order = slide_order(parts)
        return old, {"adapted": False, "reason": "no storyboard; preserve original deck",
                     "page_count": len(order)}, len(order)
    new, meta = edit_starting_deck(old, storyboard, **kwargs)
    return new, meta, meta["new_page_count"]


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case_dir")
    ap.add_argument("--out", required=True)
    ap.add_argument("--edit-pages", default="")
    ap.add_argument("--notes-pages", default="")
    a = ap.parse_args()
    print("deck_edit is a library; use run_l6.py for full pipeline")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
