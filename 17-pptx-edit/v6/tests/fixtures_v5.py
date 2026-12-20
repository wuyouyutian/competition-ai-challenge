#!/usr/bin/env python3
"""Self-contained v5 fixtures: source case and a real starting deck.

The starting deck contains a reversed p:sldIdLst order, notes on every page,
one native table (plus an extra image that must be dropped), one cached chart
(plot cache XML), and one real image.  No official answers or binaries are
shipped; fixture decks are generated at test time.
"""
from __future__ import annotations
import io
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "examples"))
import build_v2
import make_template
import plan_deck

MATERIALS = ("lab_7min", "defense_12min", "review_5min")


def png_bytes(color=(31, 78, 121), size=(320, 180)) -> bytes:
    im = Image.new("RGB", size, (245, 247, 250))
    d = ImageDraw.Draw(im)
    d.rectangle([20, 20, size[0] - 20, size[1] - 20], fill=color)
    d.line([30, size[1] - 30, size[0] - 30, 30], fill=(255, 255, 255), width=4)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def reorder_presentation(deck: bytes, reverse: bool = True) -> bytes:
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    x = parts["ppt/presentation.xml"].decode("utf-8")
    m = re.search(r"<p:sldIdLst>.*?</p:sldIdLst>", x, re.S)
    if m:
        ids = re.findall(r"<p:sldId\b[^>]*/>", m.group(0))
        if reverse:
            ids = list(reversed(ids))
        x = x[:m.start()] + "<p:sldIdLst>" + "".join(ids) + "</p:sldIdLst>" + x[m.end():]
    parts["ppt/presentation.xml"] = x.encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(parts):
            info = zipfile.ZipInfo(n, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, parts[n])
    return buf.getvalue()


def _chart_xml(labels: list[str], values: list[float], title: str) -> bytes:
    pts = "".join(f'<c:pt idx="{i}"><c:v>{escape(str(v))}</c:v></c:pt>' for i, v in enumerate(labels))
    vpts = "".join(f'<c:pt idx="{i}"><c:v>{float(v):g}</c:v></c:pt>' for i, v in enumerate(values))
    return (f'<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
            f'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            f'<c:chart><c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>{escape(title)}</a:t></a:r></a:p>'
            f'</c:rich></c:tx></c:title><c:plotArea><c:layout/><c:barChart><c:barDir val="col"/>'
            f'<c:grouping val="clustered"/><c:varyColors val="0"/><c:ser><c:idx val="0"/><c:order val="0"/>'
            f'<c:cat><c:strRef><c:strCache><c:ptCount val="{len(labels)}"/>{pts}</c:strCache></c:strRef></c:cat>'
            f'<c:val><c:numRef><c:numCache><c:formatCode>General</c:formatCode>'
            f'<c:ptCount val="{len(values)}"/>{vpts}</c:numCache></c:numRef></c:val></c:ser>'
            f'<c:axId val="1"/><c:axId val="2"/></c:barChart>'
            f'<c:catAx><c:axId val="1"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
            f'<c:axPos val="b"/><c:crossAx val="2"/></c:catAx>'
            f'<c:valAx><c:axId val="2"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
            f'<c:axPos val="l"/><c:crossAx val="1"/></c:valAx></c:plotArea></c:chart></c:chartSpace>').encode("utf-8")


def add_cached_chart(deck: bytes, page: int, data: dict, geom: dict, ph_idx: int = 8) -> bytes:
    """Insert a native chart reference with c:numCache; adapt_deck reads cache bytes."""
    import zipfile
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    # choose a unique chart part
    n = 1
    while f"ppt/charts/chart{n}.xml" in parts:
        n += 1
    chart_part = f"ppt/charts/chart{n}.xml"
    parts[chart_part] = _chart_xml(data["labels"], data["values"], data.get("title", "Chart"))
    ct = parts["[Content_Types].xml"].decode("utf-8")
    if "/ppt/charts/chart" not in ct:
        ct = ct.replace("</Types>", '<Override PartName="/ppt/charts/chart1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/></Types>')
    parts["[Content_Types].xml"] = ct.encode("utf-8")
    rel = f"ppt/slides/_rels/slide{page}.xml.rels"
    r = parts[rel].decode("utf-8")
    rid = max([int(x) for x in re.findall(r'Id="rId(\d+)"', r)], default=0) + 1
    r = r.replace("</Relationships>",
                  f'<Relationship Id="rId{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart" Target="../charts/chart{n}.xml"/></Relationships>')
    parts[rel] = r.encode("utf-8")
    slide = f"ppt/slides/slide{page}.xml"
    sx = parts[slide].decode("utf-8")
    sx = sx.replace("<p:sld ", '<p:sld xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" ', 1)
    x, y, cx, cy = geom if not isinstance(geom, dict) else (geom["x"], geom["y"], geom["cx"], geom["cy"])
    ids = [int(x) for x in re.findall(r'<p:cNvPr id="(\d+)"', sx)]
    pid = max(ids, default=1) + 1
    frame = (f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{pid}" name="Cached Chart {page}"/>'
             f'<p:cNvGraphicFramePr/><p:nvPr><p:ph type="chart" idx="{ph_idx}"/></p:nvPr></p:nvGraphicFramePr>'
             f'<p:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></p:xfrm>'
             f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
             f'<c:chart r:id="rId{rid}"/></a:graphicData></a:graphic></p:graphicFrame>')
    sx = sx.replace("</p:spTree>", frame + "</p:spTree>")
    parts[slide] = sx.encode("utf-8")
    # deterministic zip
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(parts):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, parts[name])
    return buf.getvalue()


def make_input(material: str, dest: Path, starting_deck: bool = False) -> Path:
    src = ROOT / "examples" / material
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(src / "case.json", dest / "case.json")
    shutil.copy(src / "source.md", dest / "source.md")
    if (src / "source_en.md").exists():
        shutil.copy(src / "source_en.md", dest / "source_en.md")
    data = json.loads((dest / "case.json").read_text(encoding="utf-8"))
    template = dest / "template.pptx"
    make_template.main(str(template))
    if starting_deck:
        data["starting_deck"] = "starting_deck.pptx"
        (dest / "starting_deck.pptx").write_bytes(build_starting_deck(material, template.read_bytes()))
    (dest / "case.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return dest


def build_starting_deck(material: str, template_bytes: bytes) -> bytes:
    src = ROOT / "examples" / material
    case = json.loads((src / "case.json").read_text(encoding="utf-8"))
    source_text = (src / "source.md").read_text(encoding="utf-8")
    # Prefer percent/decimal result tokens so the table/chart are meaningful
    # and still occur verbatim in the source line.
    ordered = (re.findall(r"\d+(?:\.\d+)?%", source_text) +
               re.findall(r"\d+\.\d+(?!%)", source_text) +
               re.findall(r"\d+", source_text))
    nums = []
    for t in ordered:
        if t not in nums:
            nums.append(t)
    if len(nums) < 4:
        nums += ["0", "1", "2", "3"]
    plan = plan_deck.plan(str(src / "case.json"), None)
    pages = []
    for p in plan["pages"]:
        pages.append({k: p[k] for k in ("page", "role", "title", "claim", "one_sentence_claim",
                                        "audience_framing", "decision_tail", "body", "selected_points",
                                        "dropped_points", "evidence_refs", "source_locator", "notes")
                      if k in p})
    story = {"case_id": case["case_id"], "title": case["title"], "audience": case["audience"],
             "constraints": case["constraints"], "page_count": len(pages), "pages": pages,
             "language": "zh", "profile": plan.get("profile", "reviewer"),
             "source_terms": plan.get("source_terms", [])}
    # Base pages without assets (no image argument -> no picture placeholder added).
    deck, _ = build_v2.build(story, template_bytes, image=None, images={}, language="zh")
    # Page 2: native cached chart with numeric tokens taken verbatim from source.
    def _num(s):
        try:
            return float(str(s).rstrip("%"))
        except Exception:
            return 0.0
    chart_vals = [_num(nums[0]), _num(nums[1])]
    deck = add_cached_chart(deck, 2, {"labels": ["组1", "组2"], "values": chart_vals,
                                      "title": "关键数值"}, (6300000, 4600000, 5000000, 1600000), 8)
    # Page 3: native table + an extra image (image must be dropped, table kept).
    deck = build_v2.add_table(deck, 3, {"headers": ["指标", "组1", "组2"],
                                        "rows": [["数值", nums[0], nums[1]],
                                                 ["另一", nums[2], ""]]},
                              (6300000, 4600000, 5000000, 1600000), 7, "Table 3")
    deck = build_v2.add_picture(deck, 3, png_bytes((180, 83, 9)), (838200, 4600000, 5200000, 1600000),
                                "extra-p3.png", ph_type="pic", ph_idx=6, free=False)
    # Page 4: one real image.
    deck = build_v2.add_picture(deck, 4, png_bytes((31, 78, 121)), (838200, 4600000, 5200000, 1600000),
                                "old-p4.png", ph_type="pic", ph_idx=6, free=False)
    # Reverse p:sldIdLst: output must follow presentation order, not filename order.
    deck = reorder_presentation(deck, reverse=True)
    return deck


def make_negative_story() -> tuple[str, dict]:
    """Two-line source with F1 and T1 plus a numeric sentence for eight negative tests."""
    source = ("Figure 1. 负控图一标题。\n"
              "Table 1. 负控表一标题。\n"
              "关键结果为 420±85 mm³，p=0.012。\n")
    lines = source.splitlines()
    l1, q1 = 1, "Figure 1. 负控图一标题。"
    l2, q2 = 2, "Table 1. 负控表一标题。"
    l3, q3 = 3, "关键结果为 420±85 mm³，p=0.012。"
    pages = [
        {"page": 1, "role": "result", "title": "结果",
         "claim": q3, "one_sentence_claim": q3, "body": [q3],
         "selected_points": [{"text": q3, "source_locator": f"line:{l3}"}],
         "dropped_points": [], "evidence_refs": [
             {"id": "F1", "type": "figure", "locator": f"line:{l1}", "quote": q1},
             {"id": "T1", "type": "table", "locator": f"line:{l2}", "quote": q2}],
         "source_locator": f"line:{l3}", "notes": q3},
        {"page": 2, "role": "conclusion", "title": "结论",
         "claim": q3, "one_sentence_claim": q3, "body": [q3],
         "selected_points": [{"text": q3, "source_locator": f"line:{l3}"}],
         "dropped_points": [], "evidence_refs": [],
         "source_locator": f"line:{l3}", "notes": q3},
    ]
    story = {"case_id": "negative-fixture", "title": "negative",
             "constraints": {"slide_limit": 2}, "page_count": 2, "pages": pages}
    return source, story
