#!/usr/bin/env python3
"""L5：只填 layout placeholder，加 notes，确定性 zip；不新建文本框。"""
from __future__ import annotations
import io, json, os, re, sys, zipfile
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fill_template import (build_deck as fill_deck, layout_index, parts_of, zip_parts,
                           choose_content_layout, TemplateConflict)

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
DATE = (1980, 1, 1, 0, 0, 0)


def notes_xml(text: str) -> str:
    return (f'<p:notes {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
            f'<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm>'
            f'</p:grpSpPr><p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder 1"/>'
            f'<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr>'
            f'</p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="zh-CN" sz="1200">'
            f'<a:latin typeface="Noto Sans CJK SC"/><a:ea typeface="Noto Sans CJK SC"/></a:rPr>'
            f'<a:t>{escape(text)}</a:t></a:r><a:endParaRPr lang="zh-CN"/></a:p></p:txBody></p:sp>'
            f'</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>')


def notes_master_xml() -> str:
    return (f'<p:notesMaster {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
            f'<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm>'
            f'</p:grpSpPr></p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" '
            f'accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" '
            f'accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/></p:notesMaster>')


def add_notes(deck: bytes, pages: list[dict]) -> bytes:
    parts = parts_of(deck)
    parts["ppt/notesMasters/notesMaster1.xml"] = notes_master_xml().encode("utf-8")
    parts["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        '</Relationships>').encode("utf-8")
    for i, page in enumerate(pages, 1):
        text = page.get("notes") or page.get("one_sentence_claim", "")
        parts[f"ppt/notesSlides/notesSlide{i}.xml"] = notes_xml(text).encode("utf-8")
        parts[f"ppt/notesSlides/_rels/notesSlide{i}.xml.rels"] = (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{i}.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="../notesMasters/notesMaster1.xml"/>'
            '</Relationships>').encode("utf-8")
        key = f"ppt/slides/_rels/slide{i}.xml.rels"
        rel = parts[key].decode("utf-8")
        if "notesSlide" not in rel:
            rel = rel.replace("</Relationships>",
                f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{i}.xml"/></Relationships>')
        parts[key] = rel.encode("utf-8")
    ct = parts["[Content_Types].xml"].decode("utf-8")
    if "notesMaster1.xml" not in ct:
        ct = ct.replace("</Types>", '<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/></Types>')
    for i in range(1, len(pages) + 1):
        if f"notesSlide{i}.xml" not in ct:
            ct = ct.replace("</Types>", f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/></Types>')
    parts["[Content_Types].xml"] = ct.encode("utf-8")
    return zip_parts(parts)


def fit_body(body: list[str], geom: dict, font_pt: float) -> tuple[list[str], dict]:
    """按 CJK 宽度估算；溢出则减字号，仍溢出则删回答行并截断。"""
    if isinstance(geom, dict):
        gx, gy, cx, cy = geom["x"], geom["y"], geom["cx"], geom["cy"]
    else:
        gx, gy, cx, cy = geom
    cx, cy = cx / 12700.0, cy / 12700.0
    for size in (font_pt, 18, 16, 14):
        cap = max(1, int(cy / (size * 1.25)))
        lines = 0
        for text in body:
            per = max(1, int(cx / (size * 0.95)))
            lines += max(1, (len(text) + per - 1) // per)
        if lines <= cap:
            return body, {"font_pt": size, "lines": lines, "capacity": cap,
                          "degraded": size != font_pt, "overflow": False}
    # 降级措辞：去掉“回答”行，保留 claim + 证据
    body2 = [body[0], body[1]] if len(body) > 2 else body
    return body2, {"font_pt": 14, "lines": 0, "capacity": 0, "degraded": True, "overflow": True}


def build(storyboard: dict, template: bytes) -> tuple[bytes, dict]:
    pages = storyboard["pages"]
    idx = layout_index(parts_of(template))
    # v4：按 placeholder 结构选 layout，允许任意 layout 名；没有合适 layout 明确失败。
    content, entry = choose_content_layout(idx, preferred="Content")
    phs = entry["ph"]
    body_ph = next((p for p in phs if p["type"] in ("body", "subTitle", "obj")), None)
    title_ph = next((p for p in phs if p["type"] in ("title", "ctrTitle")), None)
    if body_ph is None or title_ph is None:
        raise TemplateConflict("template_conflict: content layout missing title/body placeholder")
    fit, fit_meta = [], []
    for p in pages:
        refs = "；".join(x["id"] for x in p["evidence_refs"])
        body = [p["one_sentence_claim"], "证据：" + refs]
        if p.get("audience_question"):
            body.append("回答：" + p["audience_question"])
        b, m = fit_body(body, body_ph["geom"], body_ph.get("font_pt", 20.0))
        fit.append(b); fit_meta.append(m)
    deck_pages = [{"layout": content, "title": p["title"], "body": fit[i]} for i, p in enumerate(pages)]
    deck, info = fill_deck(template, deck_pages)
    deck = add_notes(deck, [{"notes": p.get("notes", "")} for p in pages])
    return deck, {"layout": entry.get("name") or content, "layout_key": content,
                  "layout_part": entry.get("part"),
                  "layout_candidates": [{"key": k, "name": e.get("name"),
                                         "ph_types": [p["type"] for p in e.get("ph", [])]}
                                        for k, e in idx.items()],
                  "placeholder_title": title_ph, "placeholder_body": body_ph,
                  "fallback": info.get("fallback", []), "unused": info.get("unused", []),
                  "fit": fit_meta, "notes": len(pages)}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", required=True); ap.add_argument("--template", required=True)
    ap.add_argument("--out", required=True); ap.add_argument("--meta", default="")
    a = ap.parse_args()
    s = json.load(open(a.storyboard, encoding="utf-8"))
    tpl = open(a.template, "rb").read()
    try:
        deck, meta = build(s, tpl)
    except TemplateConflict as e:
        print(json.dumps({"status": "partial", "error": "template_conflict", "detail": str(e)},
                         ensure_ascii=False))
        return 2
    open(a.out, "wb").write(deck)
    if a.meta:
        json.dump(meta, open(a.meta, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"bytes": len(deck), "slides": s["page_count"],
                      "overflow": sum(1 for m in meta["fit"] if m["overflow"]),
                      "degraded": sum(1 for m in meta["fit"] if m["degraded"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
