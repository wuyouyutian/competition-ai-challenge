#!/usr/bin/env python3
"""Self-contained v5 fixtures.  No official answers or binary deliverables."""
from __future__ import annotations
import io
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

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


def remove_roles(template: bytes, roles: tuple[str, ...]) -> bytes:
    with zipfile.ZipFile(io.BytesIO(template)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    pat = "|".join(roles)
    for n, b in list(parts.items()):
        if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n):
            x = b.decode("utf-8")
            x = re.sub(r"<p:sp>(?:(?!</p:sp>).)*?<p:ph type=\"(?:" + pat + r")\"(?:(?!</p:sp>).)*?</p:sp>",
                       "", x, flags=re.S)
            parts[n] = x.encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(parts):
            z.writestr(n, parts[n])
    return buf.getvalue()


def make_input(material: str, dest: Path, starting_deck: bool = False,
               fallback: bool = False) -> Path:
    """Create one self-contained input directory for a material."""
    src = ROOT / "examples" / material
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(src / "case.json", dest / "case.json")
    shutil.copy(src / "source.md", dest / "source.md")
    data = json.loads((dest / "case.json").read_text(encoding="utf-8"))
    template = dest / "template.pptx"
    make_template.main(str(template))
    if fallback:
        template.write_bytes(remove_roles(template.read_bytes(), ("body", "subTitle", "obj")))
    if starting_deck:
        data["starting_deck"] = "starting_deck.pptx"
        # starting-deck branch must use the starting deck, not regenerate from source
        (dest / "starting_deck.pptx").write_bytes(build_starting_deck(material, template.read_bytes()))
    (dest / "case.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return dest


def reorder_presentation(deck: bytes, reverse: bool = True) -> bytes:
    """Reorder p:sldIdLst while keeping slide XML and rels intact; tests slide order."""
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


def _first_sentence_with(text: str, needle: str) -> str:
    for line in text.splitlines():
        if needle in line:
            for s in re.split(r"(?<=[。；;!?])\s*|(?<=\.)\s+", line):
                s = s.strip()
                if s and needle in s:
                    return s
    raise ValueError(f"sentence not found for {needle!r}")


def build_starting_deck(material: str, template_bytes: bytes) -> bytes:
    """Build a real starting deck with notes, native table, rendered chart and images.

    The deck is deliberately generated from a different storyboard than the
    normal source planner: it exercises preservation rather than re-planning.
    Page 3 also gets a second picture after build so adaptation has a concrete
    unretainable item for dropped_content.
    """
    src = ROOT / "examples" / material
    case = json.loads((src / "case.json").read_text(encoding="utf-8"))
    source = (src / "source.md").read_text(encoding="utf-8")
    plan = plan_deck.plan(str(src / "case.json"), None)
    qs = [p.get("one_sentence_claim", "") for p in plan["pages"]]
    qs = [q for q in qs if q]
    # Pick a numeric source sentence and derive table/chart values only from
    # exact numeric tokens already present in that sentence.
    numeric_sent = next((q for q in qs if re.search(r"\d", q)), qs[0])
    tokens = re.findall(r"\d+(?:\.\d+)?%?", numeric_sent)
    # Keep tokens that are actual substrings of the source (they are).
    toks = []
    for t in tokens:
        if t not in toks:
            toks.append(t)
    if len(toks) < 2:
        # fall back to any numbers in source
        for t in re.findall(r"\d+(?:\.\d+)?%?", source):
            if t not in toks:
                toks.append(t)
            if len(toks) >= 4:
                break
    table_toks = toks[:4] + ["0"] * max(0, 4 - len(toks))
    chart_toks = toks[:2] + ["0"] * max(0, 2 - len(toks))
    # A caption-bearing sentence for the picture pages.
    cap_sent = next((q for q in qs if any(x in q for x in ("Figure", "图", "表", "Table"))), qs[-1])
    second_sent = next((q for q in qs if q != cap_sent and q != numeric_sent), qs[0])
    pages = []
    for p in plan["pages"]:
        pages.append({k: p[k] for k in ("page", "role", "title", "one_sentence_claim",
                                        "body", "evidence_refs", "source_locator", "notes") if k in p})
    # page 3: native table
    pages[2]["body"] = [numeric_sent]
    pages[2]["one_sentence_claim"] = numeric_sent
    pages[2]["notes"] = numeric_sent + "（表格页，来源源文）"
    pages[2]["table"] = {"headers": ["指标", "组1", "组2"],
                         "rows": [[table_toks[0], table_toks[1], table_toks[2]],
                                  [table_toks[3], "", ""]]}
    pages[2]["asset_kind"] = "table"
    pages[2]["asset_id"] = "old-table"
    # page 4: rendered chart with values found in source
    pages[3]["body"] = [numeric_sent]
    pages[3]["one_sentence_claim"] = numeric_sent
    pages[3]["notes"] = numeric_sent + "（图表页，来源源文）"
    vals = []
    for t in chart_toks:
        try:
            vals.append(float(t.rstrip("%")))
        except Exception:
            vals.append(0.0)
    pages[3]["chart"] = {"labels": ["组1", "组2"], "values": vals,
                         "title": "关键数值", "ylabel": ""}
    pages[3]["asset_kind"] = "chart_data"
    pages[3]["asset_id"] = "old-chart"
    # page 5 and (when present) page 6: real images
    pages[4]["body"] = [cap_sent]
    pages[4]["one_sentence_claim"] = cap_sent
    pages[4]["notes"] = cap_sent + "（图片页，来源源文）"
    pages[4]["asset_kind"] = "image"
    pages[4]["asset_id"] = "old-img-1"
    if len(pages) > 5:
        pages[5]["body"] = [second_sent]
        pages[5]["one_sentence_claim"] = second_sent
        pages[5]["notes"] = second_sent + "（图片页，来源源文）"
        pages[5]["asset_kind"] = "image"
        pages[5]["asset_id"] = "old-img-2"
    story = {"case_id": case["case_id"], "title": case["title"],
             "audience": case["audience"], "constraints": case["constraints"],
             "page_count": len(pages), "pages": pages}
    images = {"old-img-1": png_bytes((31, 78, 121)),
              "old-img-2": png_bytes((15, 118, 110))}
    deck, meta = build_v2.build(story, template_bytes, images)
    # Add a second picture to table page 3 (free object) so adapt_deck sees
    # table + images on one old slide and records dropped_content.
    deck = build_v2.add_picture(deck, 3, png_bytes((180, 83, 9)),
                                (838200, 4600000, 5200000, 1600000),
                                None, "extra-p3.png", free=True)
    return deck

def make_negative_story(source_text: str, template: bytes) -> dict:
    """A valid two-page story with a figure and table ref, used by negative tests."""
    lines = source_text.splitlines()
    def find_line(needle):
        for i, line in enumerate(lines, 1):
            if needle in line:
                return i, line
        raise ValueError(needle)
    l1, q1 = find_line("Figure 1")
    l2, q2 = find_line("Table 1")
    l3, q3 = find_line("420±85")
    pages = [
        {"page": 1, "role": "result", "title": "结果",
         "one_sentence_claim": q3, "body": [q3],
         "evidence_refs": [{"id": "F1", "type": "figure", "locator": f"line:{l1}", "quote": q1},
                           {"id": "T1", "type": "table", "locator": f"line:{l2}", "quote": q2}],
         "source_locator": f"line:{l3}", "notes": q3 + "（来源 line:%d）" % l3},
        {"page": 2, "role": "conclusion", "title": "结论",
         "one_sentence_claim": q3, "body": [q3],
         "evidence_refs": [], "source_locator": f"line:{l3}",
         "notes": q3 + "（来源 line:%d）" % l3},
    ]
    return {"case_id": "negative-fixture", "title": "negative",
            "constraints": {"slide_limit": 2}, "page_count": 2, "pages": pages}
