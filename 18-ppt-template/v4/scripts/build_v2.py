#!/usr/bin/env python3
"""Fill real template placeholders with fitted text, notes and source-bound images."""
from __future__ import annotations
import io, json, re, sys, zipfile
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fill_template import build_deck as fill_deck, layout_index, parts_of, zip_parts, _para
from template_chain import assert_template
import layout_select

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')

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
        text = page.get("notes") or page.get("one_sentence_claim") or "本页无讲稿。"
        parts[f"ppt/notesSlides/notesSlide{i}.xml"] = notes_xml(text).encode("utf-8")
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

def fit_text(lines: list[str], geom, font_pt: float, candidates: tuple[float, ...] | None = None) -> tuple[list[str], dict]:
    if isinstance(geom, dict):
        cx, cy = geom["cx"] / 12700.0, geom["cy"] / 12700.0
    else:
        cx, cy = geom[2] / 12700.0, geom[3] / 12700.0
    if candidates is None:
        # Keep the template size first; only step down when the measured
        # capacity says the content cannot fit.
        sizes = tuple(sorted({float(font_pt), *[float(x) for x in range(int(font_pt) - 2, 13, -2)]}, reverse=True))
    else:
        sizes = tuple(candidates)
    for size in sizes:
        cap = max(1, int(cy / (size * 1.25)))
        lines_n = 0
        for text in lines:
            per = max(1, int(cx / (size * 0.95)))
            lines_n += max(1, (len(text) + per - 1) // per)
        if lines_n <= cap:
            return lines, {"font_pt": size, "template_font_pt": float(font_pt),
                           "lines": lines_n, "capacity": cap,
                           "degraded": size != font_pt, "overflow": False}
    return lines, {"font_pt": sizes[-1], "template_font_pt": float(font_pt),
                   "lines": 0, "capacity": 0, "degraded": True, "overflow": True}

def _rel_id(parts: dict[str, bytes], part: str) -> int:
    import posixpath
    d, f = posixpath.split(part)
    rel = f"{d}/_rels/{f}.rels"
    text = parts[rel].decode("utf-8") if rel in parts else ""
    return max([int(x) for x in re.findall(r'Id="rId(\d+)"', text)], default=0) + 1

def render_chart_png(data: dict) -> bytes:
    """Render page.chart labels/values to PNG. This is the data-to-image binding."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["Noto Sans CJK JP", "Noto Sans CJK SC", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    labels = [str(x) for x in data.get("labels", [])]
    values = [float(x) for x in data.get("values", [])]
    if not labels or len(labels) != len(values):
        raise ValueError("chart data needs equal non-empty labels/values")
    fig, ax = plt.subplots(figsize=(6, 3), dpi=150)
    ax.bar(labels, values, color="#1f4e79")
    ax.set_title(str(data.get("title", "Chart")))
    ax.set_ylabel(str(data.get("ylabel", "")))
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    return buf.getvalue()

def fit_geometry(geom, image: bytes) -> tuple[int, int, int, int]:
    """Return the aspect-preserving box (ox, oy, ncx, ncy) inside the container."""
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
    return ox, oy, ncx, ncy


def _geom4(geom) -> tuple[int, int, int, int]:
    if isinstance(geom, dict):
        return geom["x"], geom["y"], geom["cx"], geom["cy"]
    return tuple(geom)


def add_picture(deck: bytes, page: int, image: bytes, geom: dict, ph_idx: int | None,
                name: str, ph_type: str = "pic", free: bool = False) -> bytes:
    parts = parts_of(deck)
    media = "ppt/media/" + name
    base, ext = media.rsplit(".", 1)
    n = 1
    while media in parts:
        n += 1
        media = f"{base}{n}.{ext}"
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
    ox, oy, ncx, ncy = fit_geometry(geom, image)
    descr = f"container_geom={x},{y},{cx},{cy};fit_geom={ox},{oy},{ncx},{ncy}"
    nvpr = '<p:nvPr/>' if free or ph_idx is None else f'<p:nvPr><p:ph type="{ph_type}" idx="{ph_idx}"/></p:nvPr>'
    pic = (f'<p:pic><p:nvPicPr><p:cNvPr id="{pid}" name="Asset {page}" descr="{escape(descr)}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/>'
           f'</p:cNvPicPr>{nvpr}</p:nvPicPr><p:blipFill>'
           f'<a:blip r:embed="rId{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr>'
           f'<a:xfrm><a:off x="{ox}" y="{oy}"/><a:ext cx="{ncx}" cy="{ncy}"/></a:xfrm>'
           f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
    sx = sx.replace("</p:spTree>", pic + "</p:spTree>")
    parts[slide] = sx.encode("utf-8")
    return zip_parts(parts)

def add_table(deck: bytes, page: int, data: dict, geom: dict, ph_idx: int | None, name: str) -> bytes:
    """Insert a native DrawingML table (a:tbl), not a picture of a table."""
    parts = parts_of(deck)
    slide = f"ppt/slides/slide{page}.xml"
    sx = parts[slide].decode("utf-8")
    ids = [int(x) for x in re.findall(r'<p:cNvPr id="(\d+)"', sx)]
    pid = max(ids, default=1) + 1
    if isinstance(geom, dict):
        x, y, cx, cy = geom["x"], geom["y"], geom["cx"], geom["cy"]
    else:
        x, y, cx, cy = geom
    headers = [str(x) for x in data.get("headers", [])]
    rows = [[str(x) for x in row] for row in data.get("rows", [])]
    ncol = max([len(headers)] + [len(r) for r in rows] or [1])
    if not headers:
        headers = [""] * ncol
    headers = headers + [""] * (ncol - len(headers))
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    all_rows = [headers] + rows
    colw = max(1, cx // max(1, ncol))
    rowh = max(1, cy // max(1, len(all_rows)))
    def cell(v, head=False):
        sz = 1400 if head else 1200
        bold = ' b="1"' if head else ''
        return (f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="zh-CN" sz="{sz}"{bold}>'
                f'<a:latin typeface="Noto Sans CJK SC"/><a:ea typeface="Noto Sans CJK SC"/></a:rPr>'
                f'<a:t>{escape(v)}</a:t></a:r><a:endParaRPr lang="zh-CN"/></a:p></a:txBody>'
                f'<a:tcPr marL="60000" marR="60000" marT="30000" marB="30000" anchor="ctr"/></a:tc>')
    grid = "".join(f'<a:gridCol w="{colw}"/>' for _ in range(ncol))
    trs = "".join(f'<a:tr h="{rowh}">' + "".join(cell(v, i == 0) for v in row) + '</a:tr>'
                  for i, row in enumerate(all_rows))
    frame = (f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{pid}" name="{escape(name)}"/>'
             f'<p:cNvGraphicFramePr/><p:nvPr><p:ph type="tbl" idx="{ph_idx if ph_idx is not None else 0}"/></p:nvPr>'
             f'</p:nvGraphicFramePr><p:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></p:xfrm>'
             f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
             f'<a:tbl><a:tblPr firstRow="1" bandRow="1"/><a:tblGrid>{grid}</a:tblGrid>{trs}</a:tbl>'
             f'</a:graphicData></a:graphic></p:graphicFrame>')
    sx = sx.replace("</p:spTree>", frame + "</p:spTree>")
    parts[slide] = sx.encode("utf-8")
    return zip_parts(parts)

def add_free_text(deck: bytes, page: int, role: str, text: str, geom: dict,
                  font_pt: float, color: str, font: str) -> bytes:
    """Add a recorded fallback text placeholder when the selected layout lacks
    that role.  It carries p:ph so the inheritance audit can report L4; it is
    the only case where a missing title/body is allowed instead of failing."""
    parts = parts_of(deck)
    name = f"ppt/slides/slide{page}.xml"
    sx = parts[name].decode("utf-8")
    sid = 900 + page * 2 + (0 if role == "title" else 1)
    typ = "title" if role == "title" else "body"
    idx = 99 if role == "title" else 100
    x, y, cx, cy = geom["x"], geom["y"], geom["cx"], geom["cy"]
    paras = "".join(_para(t, font_pt, color, font) for t in (text if isinstance(text, list) else [text]))
    if not paras:
        paras = _para("", font_pt, color, font)
    shape = (f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="Free {role.title()}"/><p:cNvSpPr/>'
             f'<p:nvPr><p:ph type="{typ}" idx="{idx}"/></p:nvPr></p:nvSpPr>'
             f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
             f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
             f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>{paras}</p:txBody></p:sp>')
    sx = sx.replace("</p:spTree>", shape + "</p:spTree>")
    parts[name] = sx.encode("utf-8")
    return zip_parts(parts)


def build(storyboard: dict, template: bytes, images: dict[str, bytes] | None = None,
          image: bytes | None = None) -> tuple[bytes, dict]:
    pages = storyboard["pages"]
    n = int(storyboard["constraints"]["slide_limit"])
    if len(pages) != n:
        raise RuntimeError(f"page_count_mismatch: {len(pages)} != {n}")
    images = images or {}
    if image is not None:
        first_asset = next((p for p in pages if p.get("asset_id")), None)
        if first_asset:
            images.setdefault(first_asset["asset_id"], image)
    idx = layout_index(parts_of(template), template)
    base_warn = ""
    try:
        base_lay = layout_select.content(template)[0]
    except Exception:
        base_lay, base_reasons = layout_select.fallback(template)
        base_warn = ("no standard title+body layout; fallback to "
                     + base_lay["part"] + " (" + ",".join(base_reasons) + ")")
    content = base_lay["part"]
    title_layout = layout_select.title(template)["part"]
    base = idx[content]
    font = "Noto Sans CJK SC"
    m = re.search(rb'<a:majorFont><a:latin typeface="([^"]+)"', parts_of(template).get("ppt/theme/theme1.xml", b""))
    if m:
        font = m.group(1).decode()

    def fallback_ph(role: str) -> dict:
        need = ("title", "ctrTitle") if role == "title" else ("body", "subTitle", "obj")
        for e in idx.values():
            for ph in e["ph"]:
                if ph["type"] in need:
                    return ph
        if role == "title":
            return {"type": "title", "idx": 0,
                    "geom": {"x": 838200, "y": 365125, "cx": 10515600, "cy": 1325563},
                    "font_pt": 32.0, "color": "tx1"}
        return {"type": "body", "idx": 1,
                "geom": {"x": 838200, "y": 1825625, "cx": 10515600, "cy": 2600000},
                "font_pt": 20.0, "color": "tx1"}

    def pick(required: tuple[str, ...], fallback: dict) -> tuple[dict, str]:
        try:
            lay = layout_select.content(template, required)[0]
            return idx[lay["part"]], ""
        except Exception:
            return fallback, "no layout with " + ",".join(required) + "; fallback to content"

    fit, assets, deck_pages, asset_geoms = [], [], [], []
    free_specs, fallback_notes = [], []
    for i, p in enumerate(pages):
        required = ()
        if p.get("table") or p.get("asset_kind") == "table":
            required = ("tbl",)
        elif p.get("chart") or p.get("asset_kind") == "chart":
            required = ("pic",)
        if i == 0:
            # The cover must use the template's title layout; `title_layout` is
            # not metadata-only anymore.
            if title_layout in idx:
                entry, layout_warn = idx[title_layout], ""
            else:
                entry, layout_warn = base, "title_layout_missing; fallback to content"
        else:
            entry, layout_warn = pick(required, base)
        phs = entry["ph"]
        body_ph = next((x for x in phs if x["type"] in ("body", "subTitle", "obj")), None)
        title_ph = next((x for x in phs if x["type"] in ("title", "ctrTitle")), None)
        if body_ph is None or title_ph is None:
            entry, phs = base, base["ph"]
            body_ph = next((x for x in phs if x["type"] in ("body", "subTitle", "obj")), None)
            title_ph = next((x for x in phs if x["type"] in ("title", "ctrTitle")), None)
        free_title = title_ph is None
        free_body = body_ph is None
        if free_title:
            title_ph = fallback_ph("title")
        if free_body:
            body_ph = fallback_ph("body")
        if free_title or free_body:
            fallback_notes.append({
                "page": p["page"], "layout": entry["part"], "layout_name": entry["name"],
                "missing": [r for r, f in (("title", free_title), ("body", free_body)) if f],
                "reason": "selected layout lacks role; free placeholder inserted and recorded",
            })
        pic_ph = next((x for x in phs if x["type"] == "pic"), None)
        tbl_ph = next((x for x in phs if x["type"] == "tbl"), None)
        chart_ph = next((x for x in phs if x["type"] == "chart"), None)
        body = p.get("body") or [p.get("one_sentence_claim", ""), "证据：" + "；".join(
            x["id"] for x in p.get("evidence_refs", []))]
        _, tm = fit_text([p.get("title", "")], title_ph["geom"], title_ph.get("font_pt", 32.0))
        _, bm = fit_text(body, body_ph["geom"], body_ph.get("font_pt", 20.0))
        fit.append({"page": p["page"], "title": tm, "body": bm,
                    "layout": entry["part"], "layout_name": entry["name"],
                    "title_fallback": free_title, "body_fallback": free_body})
        if free_title:
            free_specs.append({"page": p["page"], "role": "title",
                               "text": p.get("title", ""), "geom": title_ph["geom"],
                               "font_pt": tm["font_pt"], "color": title_ph.get("color", "tx1")})
        if free_body:
            free_specs.append({"page": p["page"], "role": "body",
                               "text": body, "geom": body_ph["geom"],
                               "font_pt": bm["font_pt"], "color": body_ph.get("color", "tx1")})
        raw_kind = p.get("asset_kind") or ("table" if p.get("table") else "chart" if p.get("chart") else "image")
        kind = "chart" if raw_kind == "chart_data" else raw_kind
        aid = p.get("asset_id")
        status = "none"
        if kind == "table":
            if p.get("table") and tbl_ph:
                status = "used_native_table"
            elif p.get("table") or aid:
                status = "asset_not_supplied"
        elif kind == "chart":
            if p.get("chart") and (pic_ph or chart_ph):
                status = "rendered_asset"
                aid = aid or f"chart-{p['page']}"
                images[aid] = render_chart_png(p["chart"])
            elif p.get("chart") or aid:
                status = "asset_not_supplied"
        elif aid:
            status = "used" if pic_ph and aid in images else "asset_not_supplied"
        assets.append({"page": p["page"], "asset_id": aid, "kind": kind, "status": status,
                       "layout": entry["part"], "layout_name": entry["name"],
                       "placeholder": "tbl" if status == "used_native_table" else
                                      "pic" if status == "used" or (status == "rendered_asset" and pic_ph) else
                                      "chart" if status == "rendered_asset" else None,
                       "chart_source": "page.chart" if kind == "chart" and status == "rendered_asset" else None,
                       "layout_warn": layout_warn})
        deck_pages.append({"layout": entry["part"],
                           "title": p.get("title", ""), "body": p.get("body", []),
                           "picture": status == "used" or (status == "rendered_asset" and bool(pic_ph)),
                           "table_native": status == "used_native_table",
                           "chart_rendered": status == "rendered_asset",
                           "title_size": fit[i]["title"]["font_pt"],
                           "body_size": fit[i]["body"]["font_pt"]})
    deck, info = fill_deck(template, deck_pages)
    for fb in free_specs:
        deck = add_free_text(deck, fb["page"], fb["role"], fb["text"], fb["geom"],
                             fb["font_pt"], fb["color"], font)
    deck = add_notes(deck, [{"notes": p.get("notes", "")} for p in pages])
    picture_pages, table_pages, rendered_pages = [], [], []
    for i, p in enumerate(pages):
        st = assets[i]["status"]
        if st == "used_native_table":
            # table geometry is on the page-specific layout
            lay = idx[assets[i]["layout"]]
            tbl = next(x for x in lay["ph"] if x["type"] == "tbl")
            deck = add_table(deck, p["page"], p["table"], tbl["geom"], tbl["idx"], f"Table {p['page']}")
            table_pages.append(p["page"])
        elif st == "rendered_asset":
            lay = idx[assets[i]["layout"]]
            pic = next((x for x in lay["ph"] if x["type"] == "pic"), None)
            chart = next((x for x in lay["ph"] if x["type"] == "chart"), None)
            geom = (pic or chart or next(x for x in lay["ph"] if x["type"] in ("body", "obj")))["geom"]
            ph_idx = pic["idx"] if pic else None
            fg = fit_geometry(geom, images[assets[i]["asset_id"]])
            gx, gy, gcx, gcy = _geom4(geom)
            asset_geoms.append({"page": p["page"], "asset_id": assets[i]["asset_id"],
                                "container_geom": [gx, gy, gcx, gcy],
                                "fit_geom": list(fg), "ph_type": "pic" if pic else None,
                                "ph_idx": ph_idx})
            deck = add_picture(deck, p["page"], images[assets[i]["asset_id"]], geom, ph_idx,
                               f"rendered-chart-{p['page']}.png", free=pic is None)
            rendered_pages.append(p["page"])
        elif st == "used":
            lay = idx[assets[i]["layout"]]
            pic = next(x for x in lay["ph"] if x["type"] == "pic")
            fg = fit_geometry(pic["geom"], images[p["asset_id"]])
            px, py, pcx, pcy = _geom4(pic["geom"])
            asset_geoms.append({"page": p["page"], "asset_id": p["asset_id"],
                                "container_geom": [px, py, pcx, pcy],
                                "fit_geom": list(fg), "ph_type": "pic", "ph_idx": pic["idx"]})
            deck = add_picture(deck, p["page"], images[p["asset_id"]], pic["geom"], pic["idx"],
                               f"asset-{p['page']}.png")
            picture_pages.append(p["page"])
    chain = assert_template(deck)
    if chain["status"] != "PASS":
        raise RuntimeError("template_conflict: " + json.dumps(chain["conflicts"], ensure_ascii=False))
    page_map = [{"page": p["page"], "role": p.get("role", ""),
                 "title": p.get("title", ""), "layout": assets[i]["layout"],
                 "layout_name": assets[i]["layout_name"],
                 "asset_id": p.get("asset_id"), "asset_kind": assets[i]["kind"],
                 "source_locator": p.get("source_locator", ""),
                 "evidence_refs": [x.get("id") for x in p.get("evidence_refs", [])]}
                for i, p in enumerate(pages)]
    return deck, {"layout": content, "title_layout": title_layout, "page_map": page_map,
                  "layout_fallback": base_warn, "free_placeholders": fallback_notes,
                  "placeholder_title": base["ph"][0] if base["ph"] else {},
                  "placeholder_body": next((x for x in base["ph"] if x["type"] in ("body", "obj")), {}),
                  "placeholder_picture": next((x for x in base["ph"] if x["type"] == "pic"), None),
                  "picture_status": "used" if picture_pages else ("rendered_asset" if rendered_pages else
                                    ("picture_not_available" if not any(x["type"] == "pic" for x in base["ph"]) else "asset_not_supplied")),
                  "picture_pages": picture_pages,
                  "table_pages": table_pages, "rendered_asset_pages": rendered_pages,
                  "native_table_count": len(table_pages), "native_chart": 0,
                  "rendered_asset_count": len(rendered_pages),
                  "chart_sources": [{"page": a["page"], "source": a["chart_source"]}
                                    for a in assets if a["chart_source"]],
                  "asset_not_supplied": [a for a in assets if a["status"] == "asset_not_supplied"],
                  "assets": assets, "asset_geometry": asset_geoms,
                  "fallback": info.get("fallback", []) + fallback_notes,
                  "unused": info.get("unused", []),
                  "fit": fit, "notes": len(pages), "template_chain": chain}

def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", required=True); ap.add_argument("--template", required=True)
    ap.add_argument("--assets", default=""); ap.add_argument("--image", default=""); ap.add_argument("--out", required=True)
    ap.add_argument("--meta", default="")
    a = ap.parse_args()
    s = json.loads(Path(a.storyboard).read_text(encoding="utf-8"))
    images = {}
    if a.assets:
        raw = json.loads(Path(a.assets).read_text(encoding="utf-8"))
        base = Path(a.assets).parent
        for x in raw.get("assets", []):
            images[x["asset_id"]] = (base / x["path"]).read_bytes()
    deck, meta = build(s, Path(a.template).read_bytes(), images, Path(a.image).read_bytes() if a.image else None)
    Path(a.out).write_bytes(deck)
    if a.meta:
        Path(a.meta).write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"bytes": len(deck), "pages": s["page_count"], "pictures": meta["picture_pages"],
                      "asset_not_supplied": len(meta["asset_not_supplied"]),
                      "template": meta["template_chain"]["status"]}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
