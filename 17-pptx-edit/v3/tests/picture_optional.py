#!/usr/bin/env python3
"""A control: picture placeholder present -> used; absent -> picture_not_available, deck still exports."""
from __future__ import annotations
import io, json, re, shutil, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT.parent / "v3-runtime" / "picture-optional"
sys.path.insert(0, str(ROOT / "scripts"))
import build_v2, export_deck, plan_deck, verify_export  # noqa: E402
from template_chain import assert_template  # noqa: E402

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

def main() -> int:
    base = ROOT.parent / "v3-runtime" / "lab-7min"
    if not (base / "template.pptx").exists():
        print("SKIP: run e2e_v2.py first")
        return 0
    story = json.loads((base / "storyboard.json").read_text(encoding="utf-8"))
    tpl = (base / "template.pptx").read_bytes()
    image = (base / "chart.png").read_bytes()
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    pos_deck, pos_meta = build_v2.build(story, tpl, image)
    (OUT / "deck_pic.pptx").write_bytes(pos_deck)
    pos_export = export_deck.export(str(OUT / "deck_pic.pptx"), str(OUT / "render_pic"))
    pos_verify = verify_export.verify(str(OUT / "deck_pic.pptx"), pos_export["pdf"],
                                      pos_export["png_dir"], story["page_count"], expect_image=True)
    neg_deck, neg_meta = build_v2.build(story, strip_pic(tpl), image)
    (OUT / "deck_no_pic.pptx").write_bytes(neg_deck)
    neg_export = export_deck.export(str(OUT / "deck_no_pic.pptx"), str(OUT / "render_no_pic"))
    neg_verify = verify_export.verify(str(OUT / "deck_no_pic.pptx"), neg_export["pdf"],
                                      neg_export["png_dir"], story["page_count"], expect_image=False)
    pos_ok = (pos_meta["picture_status"] == "used" and pos_meta["picture_page"] == 3
              and pos_verify["status"] == "PASS"
              and pos_verify["checks"]["image_crop"].get("not_applicable") is not True)
    neg_ok = (neg_meta["picture_status"] == "picture_not_available"
              and neg_meta["picture_page"] is None
              and neg_verify["status"] == "PASS"
              and neg_verify["checks"]["image_crop"].get("not_applicable") is True
              and assert_template(neg_deck)["status"] == "PASS")
    report = {"status": "PASS" if pos_ok and neg_ok else "FAIL",
              "positive": {"status": "PASS" if pos_ok else "FAIL", "meta": pos_meta,
                           "export": pos_verify},
              "negative": {"status": "PASS" if neg_ok else "FAIL", "meta": neg_meta,
                           "export": neg_verify},
              "artifacts": {"dir": str(OUT), "positive_deck": str(OUT / "deck_pic.pptx"),
                            "negative_deck": str(OUT / "deck_no_pic.pptx")}}
    (HERE / "picture_optional_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"status": report["status"],
                      "positive": {"picture_status": pos_meta["picture_status"], "picture_page": pos_meta["picture_page"],
                                   "six": pos_verify["status"], "image_crop": pos_verify["checks"]["image_crop"]["status"]},
                      "negative": {"picture_status": neg_meta["picture_status"], "picture_page": neg_meta["picture_page"],
                                   "six": neg_verify["status"], "image_crop": neg_verify["checks"]["image_crop"]}}, ensure_ascii=False))
    return 0 if report["status"] == "PASS" else 1

if __name__ == "__main__":
    sys.exit(main())
