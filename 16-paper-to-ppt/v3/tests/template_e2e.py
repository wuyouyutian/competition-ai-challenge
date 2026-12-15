#!/usr/bin/env python3
"""A-gate: template application + PDF export checks + long-claim degradation."""
from __future__ import annotations
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
from build_from_template import build  # noqa: E402
from build_storyline import build as build_story  # noqa: E402
from parse_paper import parse  # noqa: E402
from template_profile import read_template  # noqa: E402
from verify_export import verify as verify_pdf  # noqa: E402

TEMPLATE = ROOT / "examples" / "template.pptx"
if not TEMPLATE.exists():
    _tmpl = Path(tempfile.mkdtemp(prefix="ppt-demo-template-")) / "template.pptx"
    _r = subprocess.run([sys.executable, str(ROOT / "examples" / "make_template.py"),
                         "--out", str(_tmpl)], capture_output=True, text=True, timeout=120)
    if _r.returncode != 0:
        raise RuntimeError(f"make_template failed: {_r.stderr}")
    TEMPLATE = _tmpl
PAPER = ROOT / "examples" / "paper.md"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def soffice() -> str:
    return shutil.which("soffice") or ""


def render(pptx: Path, outdir: Path) -> Path:
    exe = soffice()
    if not exe:
        raise RuntimeError("soffice unavailable")
    r = subprocess.run([exe, "--headless", "--norestore", "--convert-to", "pdf",
                        "--outdir", str(outdir), str(pptx)],
                       capture_output=True, timeout=240)
    pdf = outdir / (pptx.stem + ".pdf")
    if r.returncode != 0 or not pdf.exists():
        raise RuntimeError(f"soffice_failed: {r.stderr.decode(errors='replace')[:300]}")
    return pdf


def soffice_version() -> str:
    exe = soffice()
    if not exe:
        return "unavailable"
    r = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=60)
    return (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr) else "unknown"


def check_deck_template(pptx: Path, page_count: int, accent1: str) -> dict:
    from pptx import Presentation
    from pptx.enum.shapes import PP_PLACEHOLDER
    p = Presentation(str(pptx))
    layouts = [s.slide_layout.name for s in p.slides]
    footer_pages = 0
    title_body_pages = 0
    for s in p.slides:
        kinds = {str(ph.placeholder_format.type) for ph in s.placeholders}
        if any("FOOTER" in k for k in kinds):
            footer_pages += 1
        if any("TITLE" in k or "CENTER_TITLE" in k for k in kinds) and any(
                k in ("BODY", "OBJECT", "SUBTITLE") or "OBJECT" in k or "BODY" in k or "SUBTITLE" in k
                for k in kinds):
            title_body_pages += 1
    with zipfile.ZipFile(pptx) as z:
        theme_name = next(n for n in z.namelist()
                          if n.startswith("ppt/theme/theme") and n.endswith(".xml"))
        theme_xml = z.read(theme_name).decode("utf-8")
    return {
        "theme_accent1_preserved": accent1 in theme_xml,
        "slide_count": len(p.slides),
        "page_count_expected": page_count,
        "slide_layouts": layouts,
        "title_slide_layout": layouts[0] if layouts else None,
        "content_layout_count": sum(1 for x in layouts if x == "Title and Content"),
        "footer_placeholder_pages": footer_pages,
        "title_body_placeholder_pages": title_body_pages,
        "all_notes_present": all(bool(s.notes_slide.notes_text_frame.text.strip())
                                 for s in p.slides),
    }


def main() -> int:
    text = PAPER.read_text(encoding="utf-8")
    paper = parse(text, "demo")
    story = build_story(paper, text)
    profile = read_template(str(TEMPLATE))
    expected_size = [x / 12700.0 for x in profile["slide_size_emu"]]
    tmp = Path(tempfile.mkdtemp(prefix="ppt-template-"))
    out_pptx = tmp / "deck.pptx"
    out_meta = tmp / "meta.json"

    # 1. Normal build through the real template.
    data, meta = build(story, str(TEMPLATE))
    out_pptx.write_bytes(data)
    out_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    pdf = render(out_pptx, tmp)
    export = verify_pdf(str(pdf), expected_pages=len(story["pages"]),
                        expected_page_size_pt=expected_size,
                        pptx=str(out_pptx), allowed_fonts=profile.get("allowed_fonts"))
    deck = check_deck_template(out_pptx, len(story["pages"]),
                               profile["theme"]["colors"]["accent1"])
    template_evidence = {
        "template_sha256": profile["template_sha256"],
        "python_pptx_version": profile["python_pptx_version"],
        "slide_size_emu": profile["slide_size_emu"],
        "type_scale_pt": profile["type_scale_pt"],
        "footer_font_pt": profile["footer_font_pt"],
        "footer_text": profile["footer_text"],
        "theme_colors": profile["theme"]["colors"],
        "theme_fonts": profile["theme"]["fonts"],
        "layouts": profile["layouts"],
        "master_placeholders": profile["master_placeholders"],
        "filled_pages": meta["filled_pages"],
        "slide_count": meta["slide_count"],
        "degrade_count": meta["degrade_count"],
        "placeholders_used": meta["placeholders"],
    }

    # 2. Cross-process rebuild: identical bytes with recorded version + template hash.
    (tmp / "story.json").write_text(json.dumps(story, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    cross = []
    for tag in ("A", "B"):
        p = tmp / f"cross_{tag}.pptx"
        m = tmp / f"cross_{tag}.json"
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_pptx.py"),
                            "--storyline", str(tmp / "story.json"),
                            "--template", str(TEMPLATE), "--out", str(p), "--meta", str(m)],
                           capture_output=True, text=True, timeout=240)
        cross.append({"returncode": r.returncode, "sha256": sha(p.read_bytes()) if p.exists() else None,
                      "meta": json.loads(m.read_text(encoding="utf-8")) if m.exists() else None,
                      "stderr": r.stderr[-200:]})
    cross_ok = (all(x["returncode"] == 0 for x in cross) and
                cross[0]["sha256"] == cross[1]["sha256"] and cross[0]["meta"] is not None)

    # 3. Deliberately long claim: degradation must be visible in metadata.
    long_story = copy.deepcopy(story)
    long_text = ("这是一段故意加长的结果主张，用来验证模板正文占位符在超出容量时会先缩小字号，"
                 "再在最小字号仍无法容纳时明确拆成续页，而不是静默裁切或让文本溢出页面。") * 3
    long_story["pages"][2]["claim"] = long_text
    long_story["pages"][2]["bullets"] = [long_text]
    long_data, long_meta = build(long_story, str(TEMPLATE))
    long_pptx = tmp / "long.pptx"
    long_pptx.write_bytes(long_data)
    long_pdf = render(long_pptx, tmp)
    long_export = verify_pdf(str(long_pdf), expected_pages=long_meta["slide_count"],
                             expected_page_size_pt=expected_size,
                             pptx=str(long_pptx), allowed_fonts=profile.get("allowed_fonts"))
    long_case = {
        "degrade_count": long_meta["degrade_count"],
        "degrade_actions": long_meta["degrade_actions"],
        "slide_count": long_meta["slide_count"],
        "export": long_export,
    }

    # 3b. Very long claim: at the minimum size it must split into continuation pages.
    split_story = copy.deepcopy(story)
    split_text = ("这是用于验证正文占位符在最小字号仍放不下时必须明确拆分为续页的长文本，"
                  "不允许静默裁切。") * 60
    split_story["pages"][2]["claim"] = split_text
    split_story["pages"][2]["bullets"] = [split_text]
    split_data, split_meta = build(split_story, str(TEMPLATE))
    split_pptx = tmp / "split.pptx"
    split_pptx.write_bytes(split_data)
    split_pdf = render(split_pptx, tmp)
    split_export = verify_pdf(str(split_pdf), expected_pages=split_meta["slide_count"],
                              expected_page_size_pt=expected_size,
                              pptx=str(split_pptx), allowed_fonts=profile.get("allowed_fonts"))
    split_case = {
        "degrade_count": split_meta["degrade_count"],
        "degrade_actions": split_meta["degrade_actions"],
        "slide_count": split_meta["slide_count"],
        "export": split_export,
    }

    # 4. Negative: a missing template must fail rather than fall back to a default.
    missing = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_pptx.py"),
                              "--storyline", str(tmp / "story.json"),
                              "--template", str(tmp / "no-such-template.pptx"),
                              "--out", str(tmp / "missing.pptx")],
                             capture_output=True, text=True, timeout=120)
    negative_missing_template = {"returncode": missing.returncode,
                                 "stderr": missing.stderr.strip()[-300:]}

    report = {
        "template_evidence": template_evidence,
        "deck": deck,
        "export": export,
        "cross_process": {
            "ok": cross_ok,
            "outputs": cross,
            "python_pptx_version": meta["python_pptx_version"],
            "template_sha256": meta["template_sha256"],
            "python_version": meta.get("python_version"),
            "platform": meta.get("platform"),
            "soffice_version": soffice_version(),
            "pdf_sha256": sha(pdf.read_bytes()),
        },
        "long_claim": long_case,
        "split_case": split_case,
        "negative_missing_template": negative_missing_template,
    }
    (HERE / "template_e2e.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
    lines = [
        "# Template A-gate",
        "",
        f"- template: `{profile['template_sha256'][:16]}`",
        f"- python-pptx: `{profile['python_pptx_version']}`",
        f"- type scale (pt): {profile['type_scale_pt']}; footer {profile['footer_font_pt']} pt",
        f"- filled pages: {meta['filled_pages']}; slides: {meta['slide_count']}; degrade: {meta['degrade_count']}",
        f"- export: {export['status']} pages={export['pdf_pages']} emb={all(f['embedded'] for f in export['fonts'])} "
        f"text={export['text_chars']} bbox_bad={len(export['bbox_bad'])}",
        f"- cross-process: {cross_ok}",
        f"- long claim: degrade={long_case['degrade_count']} actions={long_case['degrade_actions']} export={long_case['export']['status']}",
        f"- forced split: degrade={split_case['degrade_count']} actions={split_case['degrade_actions']} slides={split_case['slide_count']} export={split_case['export']['status']}",
        f"- missing template negative: rc={negative_missing_template['returncode']}",
    ]
    (HERE / "template_e2e.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    ok = (export["status"] == "PASS" and cross_ok and long_case["degrade_count"] >= 1
          and negative_missing_template["returncode"] != 0)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
