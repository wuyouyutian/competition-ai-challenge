#!/usr/bin/env python3
"""Template v2 acceptance: fixed geometry, true images, fit, notes, export, adaptation."""
from __future__ import annotations
import io, json, re, shutil, subprocess, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT.parent / "v3-runtime"
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "examples"))
import adapt_deck, bind_assets, build_v2, export_deck, make_chart, make_template, plan_deck, parse_template, layout_select, verify_export, verify_template  # noqa: E402

CASES = [ROOT / "examples" / "lab_7min", ROOT / "examples" / "defense_12min", ROOT / "examples" / "review_5min"]
ASSETS = {"lab-7min": 2, "defense-12min": 1, "review-5min": 1}

def strip_pic(template: bytes) -> bytes:
    parts = {}
    with zipfile.ZipFile(io.BytesIO(template)) as z:
        for n in z.namelist():
            parts[n] = z.read(n)
    lay = "ppt/slideLayouts/slideLayout2.xml"
    xml = parts[lay].decode("utf-8")
    xml = re.sub(r'<p:sp>(?:(?!</p:sp>).)*?<p:ph type="pic" idx="6"/>(?:(?!</p:sp>).)*?</p:sp>', '', xml, flags=re.S)
    parts[lay] = xml.encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(parts):
            z.writestr(n, parts[n])
    return buf.getvalue()

def two_master(template: bytes) -> bytes:
    """Duplicate master1 as master2 with an Appendix layout, preserving declaration order."""
    parts = {}
    with zipfile.ZipFile(io.BytesIO(template)) as z:
        for n in z.namelist():
            parts[n] = z.read(n)
    # new layout from Content, named Appendix
    lay = parts["ppt/slideLayouts/slideLayout2.xml"].decode("utf-8").replace('name="Content"', 'name="Appendix"')
    parts["ppt/slideLayouts/slideLayout3.xml"] = lay.encode("utf-8")
    parts["ppt/slideLayouts/_rels/slideLayout3.xml.rels"] = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster2.xml"/>'
        '</Relationships>').encode("utf-8")
    m = parts["ppt/slideMasters/slideMaster1.xml"].decode("utf-8").replace(
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/><p:sldLayoutId id="2147483650" r:id="rId2"/></p:sldLayoutIdLst>',
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483651" r:id="rId1"/></p:sldLayoutIdLst>')
    parts["ppt/slideMasters/slideMaster2.xml"] = m.encode("utf-8")
    parts["ppt/slideMasters/_rels/slideMaster2.xml.rels"] = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout3.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        '</Relationships>').encode("utf-8")
    pres = parts["ppt/presentation.xml"].decode("utf-8")
    pres = pres.replace('</p:sldMasterIdLst>', '<p:sldMasterId id="2147483649" r:id="rId99"/></p:sldMasterIdLst>')
    parts["ppt/presentation.xml"] = pres.encode("utf-8")
    prels = parts["ppt/_rels/presentation.xml.rels"].decode("utf-8")
    prels = prels.replace('</Relationships>', '<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster2.xml"/></Relationships>')
    parts["ppt/_rels/presentation.xml.rels"] = prels.encode("utf-8")
    ct = parts["[Content_Types].xml"].decode("utf-8")
    ct = ct.replace('</Types>', '<Override PartName="/ppt/slideMasters/slideMaster2.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/><Override PartName="/ppt/slideLayouts/slideLayout3.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/></Types>')
    parts["[Content_Types].xml"] = ct.encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(parts):
            z.writestr(n, parts[n])
    return buf.getvalue()

def rename_layout(template: bytes, old: str, new: str) -> bytes:
    parts = {}
    with zipfile.ZipFile(io.BytesIO(template)) as z:
        for n in z.namelist():
            parts[n] = z.read(n)
    for n in list(parts):
        if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n):
            parts[n] = parts[n].replace(f'name="{old}"'.encode(), f'name="{new}"'.encode())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(parts):
            z.writestr(n, parts[n])
    return buf.getvalue()

def two_content_masters(template: bytes) -> bytes:
    mm = two_master(template)
    return rename_layout(mm, "Appendix", "Content")

def slide_ph_types(deck: bytes, page: int) -> list[str]:
    import parse_template
    spec = parse_template.parse(deck, "deck")
    return [sh["ph"]["type"] for sh in spec["slides"][page - 1]["shapes"] if sh.get("ph")]

def table_mutate(story: dict) -> None:
    p = story["pages"][2]
    p["asset_id"] = "table1"
    p["asset_kind"] = "table"
    p["table"] = {"headers": ["组别", "CD11b+Gr-1+ 比例", "p 值"],
                  "rows": [["Control", "28.4%", "—"], ["阻断组", "17.1%", "0.008"]]}
    p["source_locator"] = "table:fig1"

def chart_mutate(story: dict) -> None:
    p = story["pages"][2]
    p["asset_id"] = "fig1"
    p["asset_kind"] = "chart"
    p["chart"] = {"labels": ["Control", "阻断组"], "values": [28.4, 17.1],
                  "title": "CD11b+Gr-1+ 比例", "ylabel": "%"}
    p["source_locator"] = "line:21"

def make_assets(work: Path, case_json: Path, n: int) -> tuple[dict, Path]:
    w = work
    manifest = {"assets": []}
    for i in range(n):
        p = w / f"asset{i+1}.png"
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_chart.py"), "--case", str(case_json),
                        "--out", str(p)], check=True, capture_output=True, text=True)
        manifest["assets"].append({"asset_id": f"fig{i+1}", "kind": "image",
                                   "source_locator": f"line:{10+i}", "path": p.name})
    mp = w / "assets.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return bind_assets.load(mp, w), mp

def prep(case_dir: Path, tag: str = "") -> dict:
    case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    work = OUT / (case["case_id"] + ("-" + tag if tag else ""))
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    tpl = work / "template.pptx"; make_template.main(str(tpl))
    story = plan_deck.plan(str(case_dir / "case.json"))
    for p in story["pages"]:
        p["notes"] = p.get("notes") or f"第 {p['page']} 页讲稿：{p['one_sentence_claim']}"
    return {"case": case, "work": work, "template": tpl, "story": story}

def run_case(case_dir: Path, count: int, no_pic: bool = False, long_title: bool = False,
             mutate=None, template_data: bytes | None = None, tag: str = "") -> dict:
    x = prep(case_dir, tag)
    work, story, tpl = x["work"], x["story"], x["template"]
    assets, manifest = make_assets(work, case_dir / "case.json", count)
    bind = bind_assets.assign(story, assets)
    (work / "storyboard.json").write_text(json.dumps(story, ensure_ascii=False, indent=1), encoding="utf-8")
    if long_title:
        story["pages"][1]["title"] = ("这是一个非常长的学术汇报标题用来验证模板字号阶梯是否会自动降级并且不会越出版心边界"
                                       "同时还要保留完整的论文主线和证据定位不能为了塞进标题而丢掉关键限定词与数字")
    template = template_data if template_data is not None else (strip_pic(tpl.read_bytes()) if no_pic else tpl.read_bytes())
    images = {k: v["bytes"] for k, v in assets.items()}
    if mutate:
        mutate(story)
    deck, meta = build_v2.build(story, template, images)
    (work / "deck.pptx").write_bytes(deck)
    (work / "build_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "bindings.json").write_text(json.dumps(bind, ensure_ascii=False, indent=1), encoding="utf-8")
    export = export_deck.export(str(work / "deck.pptx"), str(work / "render"))
    expected, expected_src = _expected_images(story, template)
    checks = verify_export.verify(str(work / "deck.pptx"), export["_abs"]["pdf"], export["_abs"]["png_dir"],
                                  story["page_count"], expect_image=expected > 0)
    tcheck = verify_template.check(deck, template, pdf_path=export["_abs"]["pdf"], expected_assets=expected)
    ph_audit = _placeholder_audit(deck, template)
    return {"case_id": x["case"]["case_id"], "no_pic": no_pic, "long_title": long_title,
            "page_count": story["page_count"], "asset_count_requested": count,
            "picture_pages": meta["picture_pages"], "picture_status": meta["picture_status"],
            "table_pages": meta.get("table_pages", []), "rendered_asset_pages": meta.get("rendered_asset_pages", []),
            "native_table_count": meta.get("native_table_count", 0), "native_chart": meta.get("native_chart", 0),
            "rendered_asset_count": meta.get("rendered_asset_count", 0),
            "chart_sources": meta.get("chart_sources", []),
            "asset_not_supplied": meta["asset_not_supplied"], "fit": meta["fit"],
            "bindings": bind, "expected_assets": expected, "expected_assets_source": expected_src,
            "placeholder_audit": ph_audit,
            "export": checks, "template_checks": tcheck,
            "notes_pages": meta.get("notes", 0), "assets": meta.get("assets", []),
            "page_map": meta["page_map"], "artifacts": {"dir": str(work), "deck": str(work / "deck.pptx"),
                                                         "pdf": export["_abs"]["pdf"],
                                                         "png_dir": export["_abs"]["png_dir"]}}

def _tbl_count(deck: bytes) -> int:
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        return sum(z.read(n).decode("utf-8").count("<a:tbl>")
                   for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n))

def _chart_count(deck: bytes) -> int:
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        return sum(z.read(n).decode("utf-8").count("<c:chart")
                   for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n))

def _pic_count(deck: bytes) -> int:
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        return sum(z.read(n).decode("utf-8").count("<p:pic")
                   for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n))

def _photo_count(deck: bytes) -> int:
    """Actual pictures only (a blip), not empty picture placeholders."""
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        total = 0
        for n in z.namelist():
            if re.match(r"ppt/slides/slide\d+\.xml$", n):
                for pic in re.findall(r"<p:pic>.*?</p:pic>", z.read(n).decode("utf-8"), re.S):
                    if "<a:blip" in pic:
                        total += 1
        return total


def _placeholder_audit(deck: bytes, template: bytes) -> list[dict]:
    """Per-page type multiset equality between selected layout and slide."""
    from collections import Counter
    tspec = parse_template.parse(template, "tpl")
    dspec = parse_template.parse(deck, "deck")
    tmap = {l["part"]: Counter(p["type"] for p in l["placeholders"]) for l in tspec["layouts"]}
    lname = {l["part"]: l["name"] for l in tspec["layouts"]}
    rows = []
    for sl in dspec["slides"]:
        need = tmap.get(sl["layout_part"], Counter())
        have = Counter(sh["ph"]["type"] for sh in sl["shapes"] if sh.get("ph"))
        rows.append({"page": sl["page"], "layout": lname.get(sl["layout_part"], sl["layout_part"]),
                     "template_count": sum(need.values()), "deck_count": sum(have.values()),
                     "template_types": dict(sorted(need.items())), "deck_types": dict(sorted(have.items())),
                     "equal": need == have})
    return rows


def _expected_images(story: dict, template: bytes) -> tuple[int, str]:
    """Expected image outputs from INPUT story + template capability, never builder metadata."""
    tspec = parse_template.parse(template, "tpl")
    content = layout_select.content(template)[0]["part"]
    has_pic = any(p["type"] == "pic" for l in tspec["layouts"] if l["part"] == content
                  for p in l["placeholders"])
    n = 0
    for p in story["pages"]:
        kind = p.get("asset_kind") or ("table" if p.get("table") else "chart" if p.get("chart") else "image")
        if p.get("asset_id") and kind in ("image", "chart") and (has_pic or p.get("chart")):
            n += 1
    return n, "input story asset_id/kind + template pic capability"


def _pdf_text(pdf: str) -> str:
    return subprocess.run(["pdftotext", pdf, "-"], capture_output=True, text=True, timeout=60).stdout

def _base_ok(r: dict) -> bool:
    return (r["export"]["status"] == "PASS" and len(r["template_checks"]) == 12
            and all(c["status"] == "pass" for c in r["template_checks"])
            and all(x["equal"] for x in r["placeholder_audit"])
            and r["page_count"] == len(r["page_map"]) and r["notes_pages"] == r["page_count"])

def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    report = {"schema": "template-v3-e2e/v3", "groups": [], "cases": []}

    # group 1: three normal cases
    for cdir in CASES:
        cid = json.loads((cdir / "case.json").read_text(encoding="utf-8"))["case_id"]
        r = run_case(cdir, ASSETS[cid], tag="base")
        r["ok"] = (_base_ok(r) and len(r["picture_pages"]) == ASSETS[cid]
                   and all(x["status"] == "used" for x in r["assets"] if x["asset_id"]))
        print(f"{r['case_id']}: pages={r['page_count']} pictures={r['picture_pages']} "
              f"export={r['export']['status']} template={sum(c['status']=='pass' for c in r['template_checks'])}/{len(r['template_checks'])}",
              flush=True)
        report["cases"].append(r)
    lab = report["cases"][0]
    report["groups"].append({"id": "baseline", "ok": all(r["ok"] for r in report["cases"]),
                             "cases": [r["case_id"] for r in report["cases"]]})

    # group 2: no-pic must not crash
    no = run_case(CASES[2], 1, no_pic=True, tag="no-pic")
    no["ok"] = (_base_ok(no) and no["picture_pages"] == [] and len(no["asset_not_supplied"]) == 1
                and no["export"]["checks"]["image_crop"]["status"] == "PASS")
    report["no_pic"] = no
    report["groups"].append({"id": "no_pic", "ok": no["ok"]})

    # group 3: long title degrades
    long = run_case(CASES[1], 1, long_title=True, tag="long")
    long["title_degraded"] = any(x["title"]["degraded"] for x in long["fit"])
    long["ok"] = (_base_ok(long) and long["title_degraded"]
                  and long["export"]["checks"]["text_overflow"]["overflow_words"] == 0)
    report["long_title"] = long
    report["groups"].append({"id": "long_title", "ok": long["ok"]})

    # group 4: old deck adaptation
    old = Path(lab["artifacts"]["deck"]).read_bytes()
    tpl = Path(lab["artifacts"]["dir"]).joinpath("template.pptx").read_bytes()
    adapted, ameta, asum = adapt_deck.adapt(old, tpl)
    aw = OUT / "adapt"; aw.mkdir(exist_ok=True)
    (aw / "deck.pptx").write_bytes(adapted)
    aexp = export_deck.export(str(aw / "deck.pptx"), str(aw / "render"))
    adapt_expected = _photo_count(old)
    achk = verify_export.verify(str(aw / "deck.pptx"), aexp["_abs"]["pdf"], aexp["_abs"]["png_dir"],
                                lab["page_count"], expect_image=adapt_expected > 0)
    atpl = verify_template.check(adapted, tpl, pdf_path=aexp["_abs"]["pdf"], expected_assets=adapt_expected)
    report["adapted"] = {"summary": asum, "meta": {k: ameta[k] for k in ("picture_pages", "old_pages", "old_assets", "old_notes", "dropped_content")},
                         "expected_assets": adapt_expected,
                         "expected_assets_source": "input old deck actual p:pic count",
                         "placeholder_audit": _placeholder_audit(adapted, tpl),
                         "export": achk, "template_checks": atpl,
                         "ok": (asum["pages"] == 6 and asum["notes"] == 6 and asum["assets"] == 2
                                and not asum["dropped"] and achk["status"] == "PASS"
                                and len(atpl) == 12 and all(c["status"] == "pass" for c in atpl))}
    report["groups"].append({"id": "adapted", "ok": report["adapted"]["ok"]})

    # group 5: official-style layout name and duplicate Content across masters
    official = rename_layout(tpl, "Content", "Title and Content")
    (OUT / "official.pptx").write_bytes(official)
    off = run_case(CASES[0], 2, template_data=official, tag="official")
    off_layout = off["page_map"][1]["layout"]
    off_types = slide_ph_types(Path(off["artifacts"]["deck"]).read_bytes(), 2)
    off_spec = parse_template.parse(official, "official")
    naive_off = off_spec["layouts"][0]["part"]  # old fallback: first layout
    off["layout_name"] = off["page_map"][1]["layout_name"]
    off["body_placeholder"] = "body" in off_types
    off["no_subtitle_on_content"] = "subTitle" not in off_types
    off["naive_layout"] = naive_off
    off["negative_control_differs"] = naive_off != off_layout
    off["ok"] = (_base_ok(off) and off["layout_name"] == "Title and Content"
                 and off["body_placeholder"] and off["no_subtitle_on_content"]
                 and off["negative_control_differs"])
    report["official_style"] = off

    # duplicate Content: must choose master 1, not the last name collision
    mm = two_content_masters(tpl)
    (OUT / "two_content.pptx").write_bytes(mm)
    multi = run_case(CASES[0], 2, template_data=mm, tag="multi")
    msp = parse_template.parse(mm, "multi")
    chosen = multi["page_map"][1]["layout"]
    chosen_master = next(l["master"] for l in msp["layouts"] if l["part"] == chosen)
    by_name = {}
    for l in msp["layouts"]:
        by_name[l["name"]] = l["part"]
    naive_multi = by_name["Content"]  # old bare-name dict: last wins
    multi["masters"] = len(msp["masters"])
    multi["layouts"] = len(msp["layouts"])
    multi["layout_master"] = [(l["name"], l["master"]) for l in msp["layouts"]]
    multi["chosen_layout"] = chosen
    multi["chosen_master"] = chosen_master
    multi["negative_control_part"] = naive_multi
    multi["negative_control_differs"] = naive_multi != chosen
    multi["body_placeholder"] = "body" in slide_ph_types(Path(multi["artifacts"]["deck"]).read_bytes(), 2)
    multi["ok"] = (_base_ok(multi) and len(msp["masters"]) == 2
                   and chosen_master == 1 and multi["negative_control_differs"]
                   and multi["body_placeholder"])
    report["multi_master"] = multi
    report["groups"].append({"id": "layout", "ok": off["ok"] and multi["ok"],
                             "official_style": off["ok"], "multi_master": multi["ok"]})

    # group 6: native table
    table = run_case(CASES[0], 2, mutate=table_mutate, tag="table")
    ttxt = _pdf_text(table["artifacts"]["pdf"])
    table["tbl_xml_count"] = _tbl_count(Path(table["artifacts"]["deck"]).read_bytes())
    table["pdf_cells"] = {s: (s in ttxt) for s in ("CD11b+Gr-1+", "28.4%", "17.1%", "0.008")}
    table["ok"] = (_base_ok(table) and table["native_table_count"] == 1
                   and table["table_pages"] == [3] and table["tbl_xml_count"] == 1
                   and all(table["pdf_cells"].values()))
    report["table"] = table
    report["groups"].append({"id": "native_table", "ok": table["ok"]})

    # group 7: chart PNG fallback, explicitly not native chart
    chart = run_case(CASES[0], 2, mutate=chart_mutate, tag="chart")
    chart["chart_xml_count"] = _chart_count(Path(chart["artifacts"]["deck"]).read_bytes())
    chart["pic_count"] = _pic_count(Path(chart["artifacts"]["deck"]).read_bytes())
    chart["ok"] = (_base_ok(chart) and chart["rendered_asset_pages"] == [3]
                   and chart["native_chart"] == 0 and chart["rendered_asset_count"] == 1
                   and chart["chart_xml_count"] == 0 and chart["pic_count"] >= 2
                   and chart["chart_sources"] == [{"page": 3, "source": "page.chart"}])
    report["chart"] = chart
    report["groups"].append({"id": "chart_png", "ok": chart["ok"]})

    report["ok"] = all(g["ok"] for g in report["groups"])
    (HERE / "e2e_v3_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("GROUPS", [(g["id"], g["ok"]) for g in report["groups"]])
    print("OFFICIAL", off["layout_name"], off["body_placeholder"], off["negative_control_differs"])
    print("MULTI", multi["chosen_layout"], multi["chosen_master"], multi["negative_control_differs"])
    print("TABLE", table["native_table_count"], table["tbl_xml_count"], table["pdf_cells"])
    print("CHART", chart["rendered_asset_pages"], chart["native_chart"], chart["chart_xml_count"], chart["pic_count"])
    print("ALL", "PASS" if report["ok"] else "FAIL")
    return 0 if report["ok"] else 1

if __name__ == "__main__":
    sys.exit(main())
