#!/usr/bin/env python3
"""Five required negative controls for v3 (all must be caught as FAIL)."""
from __future__ import annotations
import io, json, re, shutil, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RUNTIME = ROOT.parent / "v3-runtime"
BASE = RUNTIME / "lab-7min-base"
sys.path.insert(0, str(ROOT / "scripts"))
import build_v2, export_deck, verify_template, verify_repro, parse_template  # noqa: E402


def rewrite(data: bytes, edit) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    edit(parts)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(parts):
            z.writestr(n, parts[n])
    return buf.getvalue()


def status(checks, cid):
    return next(c for c in checks if c["id"] == cid)


def main() -> int:
    deck = (BASE / "deck.pptx").read_bytes()
    tpl = (BASE / "template.pptx").read_bytes()
    pdf = str(BASE / "deck.pdf")
    expected = 2
    report = {"schema": "template-v3-negative/v1", "checks": {}}

    # 1) missing pic: remove the actual p:pic from page 4
    def drop_pic(parts):
        key = "ppt/slides/slide4.xml"
        x = parts[key].decode("utf-8")
        x2, n = re.subn(r"<p:pic>.*?</p:pic>", "", x, count=1, flags=re.S)
        parts[key] = x2.encode("utf-8")
        report["checks"]["missing_pic"] = {"removed": n}
    bad = rewrite(deck, drop_pic)
    c = verify_template.check(bad, tpl, pdf_path=pdf, expected_assets=expected)
    s = status(c, "placeholder_types")
    removed = report["checks"]["missing_pic"]["removed"]
    report["checks"]["missing_pic"] = {"status": "FAIL_CAUGHT" if s["status"] == "fail" else "FAIL_NOT_CAUGHT",
                                       "check": s, "missing_pic_xml_removed": removed}

    # 2) page-2 Title/Body overlap: set Content layout Title y == Body y,
    #    build a real deck and export it, then verify by all-page PDF bboxes.
    def overlap_layout(parts):
        key = "ppt/slideLayouts/slideLayout2.xml"
        x = parts[key].decode("utf-8")
        x = x.replace('<p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr><p:ph type="title" idx="0"/>', 
                      '<p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr><p:ph type="title" idx="0"/>', 1)
        # the Title shape is the first y=365125 occurrence in Content layout
        x = x.replace('y="365125"', 'y="1825625"', 1)
        parts[key] = x.encode("utf-8")
    tpl_overlap = rewrite(tpl, overlap_layout)
    story = json.loads((BASE / "storyboard.json").read_text(encoding="utf-8"))
    raw = json.loads((BASE / "assets.json").read_text(encoding="utf-8"))
    images = {a["asset_id"]: (BASE / a["path"]).read_bytes() for a in raw["assets"]}
    od, ometa = build_v2.build(story, tpl_overlap, images)
    ow = RUNTIME / "negative-overlap"
    if ow.exists():
        shutil.rmtree(ow)
    ow.mkdir(parents=True)
    (ow / "deck.pptx").write_bytes(od)
    (ow / "template.pptx").write_bytes(tpl_overlap)
    oexp = export_deck.export(str(ow / "deck.pptx"), str(ow / "render"))
    oc = verify_template.check(od, tpl_overlap, pdf_path=oexp["_abs"]["pdf"], expected_assets=expected)
    os_ = status(oc, "title_body_overlap")
    report["checks"]["page2_overlap"] = {"status": "FAIL_CAUGHT" if os_["status"] == "fail" else "FAIL_NOT_CAUGHT",
                                         "check": os_, "page_2_mentioned": "2" in os_["detail"]}

    # 3) p:pic geometry offset: shift the actual p:pic on page 4 by 10000 EMU
    def shift_pic(parts):
        key = "ppt/slides/slide4.xml"
        x = parts[key].decode("utf-8")
        m = re.search(r"<p:pic>.*?</p:pic>", x, re.S)
        assert m, "no p:pic"
        pic = m.group(0)
        pic2 = re.sub(r'<a:off x="(-?\d+)"', lambda mm: f'<a:off x="{int(mm.group(1)) + 10000}"', pic, count=1)
        parts[key] = x.replace(pic, pic2, 1).encode("utf-8")
    shifted = rewrite(deck, shift_pic)
    gc = verify_template.check(shifted, tpl, pdf_path=pdf, expected_assets=expected)
    gs = status(gc, "placeholder_geometry")
    report["checks"]["pic_geometry_offset"] = {"status": "FAIL_CAUGHT" if gs["status"] == "fail" else "FAIL_NOT_CAUGHT",
                                               "check": gs}

    # 4) no PDF: dependent checks must not silently PASS
    nc = verify_template.check(deck, tpl, pdf_path=None, expected_assets=expected)
    ids = ("text_fit", "title_body_overlap", "pdf_pages", "image_objects")
    rows = {cid: status(nc, cid) for cid in ids}
    report["checks"]["no_pdf"] = {"status": "FAIL_CAUGHT" if all(x["status"] == "fail" for x in rows.values()) else "FAIL_NOT_CAUGHT",
                                  "checks": {k: v["status"] for k, v in rows.items()}}

    # 5) second build mismatch: use the independent-process repro report's
    #    deliberately changed second build; comparator must return FAIL.
    rp = HERE / "repro_v3_report.json"
    if rp.exists():
        rr = json.loads(rp.read_text(encoding="utf-8"))
        nm = rr.get("negative_mismatch", {})
        report["checks"]["second_build_mismatch"] = {
            "status": "FAIL_CAUGHT" if nm.get("status") == "PASS_CAUGHT" else "FAIL_NOT_CAUGHT",
            "detail": nm, "source": str(rp)}
    else:
        report["checks"]["second_build_mismatch"] = {"status": "NOT_RUN", "source": str(rp)}

    report["ok"] = all(x.get("status") == "FAIL_CAUGHT" for x in report["checks"].values())
    (HERE / "negative_v3_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v["status"] for k, v in report["checks"].items()}, ensure_ascii=False))
    print("ok", report["ok"])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
