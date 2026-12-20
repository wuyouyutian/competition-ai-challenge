#!/usr/bin/env python3
"""v3 negative controls (all must FAIL):
  1) clipped deck  -> verify_export.export_text_coverage catches LibreOffice clipping
  2) wrong-line ref -> strict_source.ref_line_quote FAIL
  3) missing placeholder -> verify_pptx.template_placeholders FAIL
"""
from __future__ import annotations
import copy
import json
import subprocess
import sys
import tempfile
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))

from build_from_template import build as build_deck  # noqa: E402
from build_storyline import build as build_story  # noqa: E402
from parse_paper import parse  # noqa: E402
from strict_source import check as strict_check  # noqa: E402
from template_profile import read_template  # noqa: E402
from verify_export import verify as verify_export  # noqa: E402
from verify_pptx import check as check_pptx  # noqa: E402


def soffice_pdf(pptx: Path) -> Path | None:
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        return None
    r = subprocess.run([exe, "--headless", "--norestore", "--convert-to", "pdf",
                        "--outdir", str(pptx.parent), str(pptx)],
                       capture_output=True, timeout=300)
    pdf = pptx.with_suffix(".pdf")
    return pdf if (r.returncode == 0 and pdf.exists()) else None


def make_clipped_deck(template: str, out: Path) -> Path:
    from pptx import Presentation
    from pptx.enum.text import MSO_AUTO_SIZE
    from pptx.util import Pt

    p = Presentation(template)
    lst = p.slides._sldIdLst
    for sld in list(p.slides):
        for sid in list(lst):
            if int(sid.id) == int(sld.slide_id):
                rid = sid.rId
                lst.remove(sid)
                p.part.drop_rel(rid)
                break
    layout = next((l for l in p.slide_layouts if l.name == "Title and Content"), p.slide_layouts[-1])
    s = p.slides.add_slide(layout)
    if s.shapes.title is not None:
        s.shapes.title.text = "溢出裁切负例"
    body = next((ph for ph in s.placeholders
                 if ("BODY" in str(ph.placeholder_format.type)
                     or "OBJECT" in str(ph.placeholder_format.type))), None)
    if body is None:
        raise RuntimeError("no body placeholder in template")
    long_text = "\n".join(["这是故意超出占位符容量的长文本，用来验证导出检查能发现渲染裁切。" * 3] * 22)
    body.text_frame.text = long_text
    body.text_frame.word_wrap = True
    body.text_frame.auto_size = MSO_AUTO_SIZE.NONE
    for para in body.text_frame.paragraphs:
        for run in para.runs:
            run.font.size = Pt(32)
    p.save(out)
    return out


def make_placeholderless_deck(out: Path) -> Path:
    """A deck whose slides carry no template placeholders (textboxes only)."""
    from pptx import Presentation
    from pptx.util import Inches
    p = Presentation()  # default python-pptx template
    layout = p.slide_layouts[-1]
    for l in p.slide_layouts:
        if "Blank" in l.name:
            layout = l
            break
    s = p.slides.add_slide(layout)
    tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
    tb.text_frame.text = "no placeholder on this slide"
    p.save(out)
    return out


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="ppt-v3-neg-"))
    template = tmp / "template.pptx"
    r = subprocess.run([sys.executable, str(ROOT / "examples" / "make_template.py"),
                        "--out", str(template)], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"make_template failed: {r.stderr[-300:]}")
    profile = read_template(str(template))
    size_pt = [x / 12700.0 for x in profile["slide_size_emu"]]
    fonts = profile.get("allowed_fonts")

    text = (ROOT / "examples" / "paper.md").read_text(encoding="utf-8")
    paper = parse(text, "neg")
    story = build_story(paper, text)

    # positive control: normal deck must PASS all export checks (incl. new ones)
    good = tmp / "good.pptx"
    data, meta = build_deck(story, str(template))
    good.write_bytes(data)
    good_pdf = soffice_pdf(good)
    pos = verify_export(str(good_pdf), expected_pages=story["page_count"],
                        expected_page_size_pt=size_pt, pptx=str(good),
                        allowed_fonts=fonts) if good_pdf else {"status": "NO_SOFFICE"}

    # --- negative 1: clipped deck ---
    clipped = make_clipped_deck(str(template), tmp / "clipped.pptx")
    clipped_pdf = soffice_pdf(clipped)
    neg1 = verify_export(str(clipped_pdf), expected_pages=1, pptx=str(clipped),
                         allowed_fonts=fonts) if clipped_pdf else {"status": "NO_SOFFICE"}
    neg1_caught = (neg1.get("status") == "FAIL"
                   and neg1.get("checks", {}).get("export_text_coverage") is False)

    # --- negative 2: wrong line on a ref ---
    bad = copy.deepcopy(story)
    done = False
    for p in bad["pages"]:
        for ref in p["evidence_refs"]:
            if ref.get("type") in ("figure", "table"):
                ref["line"] = int(ref["line"]) + 1
                done = True
                break
        if done:
            break
    chk = strict_check(bad, paper, text)
    neg2_fail = [c["id"] for c in chk if c["status"] != "pass"]
    neg2_caught = "ref_line_quote" in neg2_fail

    # --- negative 3: placeholder missing ---
    no_ph = make_placeholderless_deck(tmp / "no_placeholder.pptx")
    chk3 = check_pptx(no_ph.read_bytes(), story, paper, text, profile=profile)
    neg3_fail = [c["id"] for c in chk3 if c["status"] != "pass"]
    neg3_caught = "template_placeholders" in neg3_fail

    report = {
        "positive_control": {"status": pos.get("status"),
                             "checks": pos.get("checks"),
                             "text_coverage": (pos.get("text_coverage") or {}).get("coverage")},
        "neg1_clipped_deck": {
            "status": neg1.get("status"), "checks": neg1.get("checks"),
            "text_coverage": (neg1.get("text_coverage") or {}).get("coverage"),
            "deck_chars": (neg1.get("text_coverage") or {}).get("deck_chars"),
            "pdf_chars": (neg1.get("text_coverage") or {}).get("pdf_chars"),
            "caught": neg1_caught},
        "neg2_wrong_line_ref": {"status": "FAIL" if neg2_caught else "PASS_WRONG",
                                "fail_ids": neg2_fail, "caught": neg2_caught},
        "neg3_placeholder_missing": {"status": "FAIL" if neg3_caught else "PASS_WRONG",
                                     "fail_ids": neg3_fail, "caught": neg3_caught},
    }
    (HERE / "negative_v3.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
    lines = [
        "# v3 negative controls", "",
        f"- positive control export: {pos.get('status')} checks={pos.get('checks')} "
        f"coverage={(pos.get('text_coverage') or {}).get('coverage')}",
        f"- neg1 clipped deck: {neg1.get('status')} caught={neg1_caught} "
        f"coverage={(neg1.get('text_coverage') or {}).get('coverage')} "
        f"deck_chars={(neg1.get('text_coverage') or {}).get('deck_chars')} "
        f"pdf_chars={(neg1.get('text_coverage') or {}).get('pdf_chars')}",
        f"- neg2 wrong-line ref: {report['neg2_wrong_line_ref']['status']} {neg2_fail}",
        f"- neg3 placeholder missing: {report['neg3_placeholder_missing']['status']} {neg3_fail}",
    ]
    (HERE / "negative_v3.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    shutil.rmtree(tmp, ignore_errors=True)
    ok = pos.get("status") == "PASS" and neg1_caught and neg2_caught and neg3_caught
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
