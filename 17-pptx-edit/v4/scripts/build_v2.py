#!/usr/bin/env python3
"""Fill template placeholders, apply audience style, add notes/chart, deterministic zip."""
from __future__ import annotations
import io, json, re, sys, zipfile
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fill_template import build_deck as fill_deck, layout_index, parts_of, zip_parts
from template_chain import assert_template
from styles import apply_style, style_for
import terms as term_tools

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')


def notes_xml(text: str, lang: str = "zh-CN") -> str:
    return (f'<p:notes {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
            f'<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm>'
            f'</p:grpSpPr><p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder 1"/>'
            f'<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr>'
            f'</p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="{lang}" sz="1200">'
            f'<a:latin typeface="Noto Sans CJK SC"/><a:ea typeface="Noto Sans CJK SC"/></a:rPr>'
            f'<a:t>{escape(text)}</a:t></a:r><a:endParaRPr lang="{lang}"/></a:p></p:txBody></p:sp>'
            f'</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>')


def notes_master_xml() -> str:
    return (f'<p:notesMaster {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
            f'<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm>'
            f'</p:grpSpPr></p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" '
            f'accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" '
            f'accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/></p:notesMaster>')


def add_notes(deck: bytes, pages: list[dict], language: str = "zh") -> bytes:
    parts = parts_of(deck)
    lang = "en-US" if language == "en" else "zh-CN"
    parts["ppt/notesMasters/notesMaster1.xml"] = notes_master_xml().encode("utf-8")
    parts["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        '</Relationships>').encode("utf-8")
    for i, page in enumerate(pages, 1):
        parts[f"ppt/notesSlides/notesSlide{i}.xml"] = notes_xml(page.get("notes", ""), lang).encode("utf-8")
        parts[f"ppt/notesSlides/_rels/notesSlide{i}.xml.rels"] = (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{i}.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="../notesMasters/notesMaster1.xml"/>'
            '</Relationships>').encode("utf-8")
        key = f"ppt/slides/_rels/slide{i}.xml.rels"
        rel = parts[key].decode("utf-8")
        if "notesSlide" not in rel:
            ids = [int(x) for x in re.findall(r'Id="rId(\d+)"', rel)]
            rid = max(ids, default=0) + 1
            rel = rel.replace("</Relationships>",
                f'<Relationship Id="rId{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{i}.xml"/></Relationships>')
        parts[key] = rel.encode("utf-8")
    ct = parts["[Content_Types].xml"].decode("utf-8")
    if "notesMaster1.xml" not in ct:
        ct = ct.replace("</Types>", '<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/></Types>')
    for i in range(1, len(pages) + 1):
        if f"notesSlide{i}.xml" not in ct:
            ct = ct.replace("</Types>", f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/></Types>')
    parts["[Content_Types].xml"] = ct.encode("utf-8")
    return zip_parts(parts)


def fit_body(body: list[str], geom, font_pt: float, leading: float = 1.25) -> tuple[list[str], dict]:
    if isinstance(geom, dict):
        cx, cy = geom["cx"] / 12700.0, geom["cy"] / 12700.0
    else:
        cx, cy = geom[2] / 12700.0, geom[3] / 12700.0
    sizes = []
    for s in (font_pt, font_pt - 1, font_pt - 2, 18, 16, 14):
        if s >= 14 and s not in sizes:
            sizes.append(s)
    for size in sizes:
        cap = max(1, int(cy / (size * leading)))
        lines = 0
        for text in body:
            per = max(1, int(cx / (size * 0.95)))
            lines += max(1, (len(text) + per - 1) // per)
        if lines <= cap:
            return body, {"font_pt": size, "lines": lines, "capacity": cap,
                          "degraded": size != font_pt, "overflow": False}
    return (body[:2] if len(body) > 2 else body), {"font_pt": 14, "lines": 0, "capacity": 0,
                                                     "degraded": True, "overflow": True}


def _rel_id(parts: dict[str, bytes], part: str) -> int:
    d, f = __import__("posixpath").split(part)
    rel = f"{d}/_rels/{f}.rels"
    text = parts[rel].decode("utf-8") if rel in parts else ""
    return max([int(x) for x in re.findall(r'Id="rId(\d+)"', text)], default=0) + 1


def add_picture(deck: bytes, page: int, image: bytes, geom: dict, name: str = "chart.png") -> bytes:
    parts = parts_of(deck)
    media = "ppt/media/" + name
    n = 1
    while media in parts:
        n += 1
        media = f"ppt/media/chart{n}.png"
    parts[media] = image
    ct = parts["[Content_Types].xml"].decode("utf-8")
    if 'Extension="png"' not in ct:
        ct = ct.replace('<Default Extension="xml" ContentType="application/xml"/>',
                        '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>')
    parts["[Content_Types].xml"] = ct.encode("utf-8")
    slide = f"ppt/slides/slide{page}.xml"
    rel = f"ppt/slides/_rels/slide{page}.xml.rels"
    rid = _rel_id(parts, slide)
    r = parts[rel].decode("utf-8")
    r = r.replace("</Relationships>", f'<Relationship Id="rId{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/{media.split("/")[-1]}"/></Relationships>')
    parts[rel] = r.encode("utf-8")
    sx = parts[slide].decode("utf-8")
    ids = [int(x) for x in re.findall(r'<p:cNvPr id="(\d+)"', sx)]
    pid = max(ids, default=1) + 1
    if isinstance(geom, dict):
        x, y, cx, cy = geom["x"], geom["y"], geom["cx"], geom["cy"]
    else:
        x, y, cx, cy = geom
    from PIL import Image
    with Image.open(io.BytesIO(image)) as im:
        iw, ih = im.size
    ratio = iw / ih
    if cx / cy > ratio:
        ncx, ncy = int(cy * ratio), cy
    else:
        ncx, ncy = cx, int(cx / ratio)
    ox, oy = x + (cx - ncx) // 2, y + (cy - ncy) // 2
    pic = (f'<p:pic><p:nvPicPr><p:cNvPr id="{pid}" name="Chart {page}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/>'
           f'</p:cNvPicPr><p:nvPr><p:ph type="pic" idx="6"/></p:nvPr></p:nvPicPr><p:blipFill>'
           f'<a:blip r:embed="rId{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr>'
           f'<a:xfrm><a:off x="{ox}" y="{oy}"/><a:ext cx="{ncx}" cy="{ncy}"/></a:xfrm>'
           f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
    sx = sx.replace("</p:spTree>", pic + "</p:spTree>")
    parts[slide] = sx.encode("utf-8")
    return zip_parts(parts)


def validate_source_binding(story: dict, source_text: str) -> dict:
    """Reject a storyboard whose selected/dropped source sentence is no longer in source."""
    missing = []
    checked = 0
    for page in story.get("pages", []):
        for point in (page.get("selected_points") or []) + (page.get("dropped_points") or []):
            checked += 1
            text = point.get("text", "")
            if text and text not in source_text:
                missing.append({"page": page.get("page"), "locator": point.get("source_locator"),
                                "text": text[:100]})
    return {"status": "PASS" if not missing else "FAIL",
            "checked_points": checked, "missing": missing}


def build(storyboard: dict, template: bytes, image: bytes,
          source_text: str | None = None, language: str | None = None) -> tuple[bytes, dict]:
    pages = storyboard["pages"]
    language = language or storyboard.get("language", "zh")
    n = int(storyboard["constraints"]["slide_limit"])
    if len(pages) != n:
        raise RuntimeError(f"page_count_mismatch: {len(pages)} != {n}")
    profile = storyboard.get("profile", "reviewer")
    style = style_for(profile)
    styled_template, style_meta = apply_style(template, profile)
    idx = layout_index(parts_of(styled_template))
    content = "Content" if "Content" in idx else next(iter(idx))
    title_layout = "Title Slide" if "Title Slide" in idx else content
    phs = idx[content]["ph"]
    body_ph = next((p for p in phs if p["type"] in ("body", "subTitle", "obj")), None)
    title_ph = next((p for p in phs if p["type"] in ("title", "ctrTitle")), None)
    pic_ph = next((p for p in phs if p["type"] == "pic"), None)
    if body_ph is None or title_ph is None:
        raise RuntimeError("template_conflict: Content layout missing title/body placeholder")
    binding = {"status": "not_checked", "checked_points": 0, "missing": []}
    if source_text is not None:
        binding = validate_source_binding(storyboard, source_text)
        if binding["status"] != "PASS":
            raise RuntimeError("source_binding_failed: " + json.dumps(binding["missing"][:3], ensure_ascii=False))
    fit, fit_meta = [], []
    picture_page = next((p["page"] for p in pages if p["role"] == "result"), None)
    picture_status = "used" if pic_ph is not None else "picture_not_available"
    if pic_ph is None:
        picture_page = None
    for p in pages:
        selected = p.get("selected_points") or [{"text": p["one_sentence_claim"]}]
        body = [p.get("one_sentence_claim", "")]
        colon = ": " if language == "en" else "："
        for j, x in enumerate(selected, 1):
            label = "Evidence" if language == "en" else "证据"
            body.append(f"{label} {j}{colon}" + x["text"])
        ev = list(dict.fromkeys(r["id"] for r in p.get("evidence_refs", [])))
        label = "Evidence" if language == "en" else "证据"
        body.append(f"{label}{colon}" + "；".join(ev))
        b, m = fit_body(body, body_ph["geom"], body_ph.get("font_pt", style["body_pt"]), style.get("leading", 1.25))
        fit.append(b); fit_meta.append(m)
    deck_pages = [{"layout": title_layout if i == 0 else content,
                   "title": p["title"], "body": fit[i],
                   "picture": p["page"] == picture_page} for i, p in enumerate(pages)]
    deck, info = fill_deck(styled_template, deck_pages, language=language)
    deck = add_notes(deck, [{"notes": p.get("notes", "")} for p in pages], language=language)
    if picture_page:
        deck = add_picture(deck, picture_page, image, pic_ph["geom"])
    chain = assert_template(deck)
    if chain["status"] != "PASS":
        raise RuntimeError("template_conflict: " + json.dumps(chain["conflicts"], ensure_ascii=False))
    # Term lock is checked on the actually built deck, after notes and picture.
    parts = parts_of(deck)
    slide_text, notes_text = term_tools.slide_texts(parts)
    term_lock = term_tools.check_points(storyboard, slide_text, notes_text,
                                         storyboard.get("source_terms") or [])
    if term_lock["status"] != "PASS":
        raise RuntimeError("term_lock_failed: " + json.dumps(term_lock["missing"][:3], ensure_ascii=False))
    return deck, {"layout": content, "title_layout": title_layout,
                  "placeholder_title": title_ph, "placeholder_body": body_ph,
                  "placeholder_picture": pic_ph, "picture_status": picture_status,
                  "picture_not_available": pic_ph is None, "fallback": info.get("fallback", []),
                  "unused": info.get("unused", []), "fit": fit_meta,
                  "notes": len(pages), "picture_page": picture_page, "profile": profile,
                  "language": language, "language_status": storyboard.get("language_status", "source"),
                  "style": style_meta, "term_lock": term_lock, "source_binding": binding,
                  "selection": [{"page": p["page"], "role": p["role"],
                                 "profile": (p.get("selection") or {}).get("profile"),
                                 "claim": p.get("one_sentence_claim", ""),
                                 "keep": (p.get("selection") or {}).get("keep", []),
                                 "drop": (p.get("selection") or {}).get("drop", [])}
                                for p in pages],
                  "template_chain": chain}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", required=True); ap.add_argument("--template", required=True)
    ap.add_argument("--image", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--meta", default=""); ap.add_argument("--source", default="")
    a = ap.parse_args()
    s = json.loads(Path(a.storyboard).read_text(encoding="utf-8"))
    source_text = Path(a.source).read_text(encoding="utf-8") if a.source else None
    deck, meta = build(s, Path(a.template).read_bytes(), Path(a.image).read_bytes(), source_text=source_text,
                       language=s.get("language"))
    Path(a.out).write_bytes(deck)
    if a.meta:
        Path(a.meta).write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"bytes": len(deck), "slides": s["page_count"],
                      "picture_page": meta["picture_page"], "template": meta["template_chain"]["status"],
                      "term_lock": meta["term_lock"]["status"], "style": meta["style"]["density"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
