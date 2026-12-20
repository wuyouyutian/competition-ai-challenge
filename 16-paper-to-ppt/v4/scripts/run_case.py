#!/usr/bin/env python3
"""v3 contract runner: /input/case.json -> /app/output/{deck.pptx, storyline.json,
paper.json, result.json, change_log.json, preview.pdf, preview.png}.

Markdown branch is kept: `run_case.py --material paper.md --template t.pptx --out DIR`
(or a case.json that only carries material/template fields).
"""
from __future__ import annotations
import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from build_from_template import build as build_deck  # noqa: E402
from build_storyline import build as build_story  # noqa: E402
from parse_paper import parse  # noqa: E402
from strict_source import check as check_strict  # noqa: E402
from template_profile import read_template  # noqa: E402
from verify_export import verify as verify_export  # noqa: E402
from verify_pptx import check as check_pptx  # noqa: E402

CHALLENGE_ID = "ppt-c7b80f0d"
REQUIRED_RESULT_FIELDS = ["case_id", "status", "sources", "uncertainty", "missing"]
CONTRACT_KEYS = ("output_contract", "contract", "outputContract")
MATERIAL_KEYS = ("material_path", "material", "paper_path", "paper", "input_path")
MATERIAL_TEXT_KEYS = ("material_text", "paper_text", "input_text")
TEMPLATE_KEYS = ("template", "template_path", "template_pptx", "pptx_template", "template_file")
STARTING_DECK_KEYS = ("starting_deck", "starting_pptx", "starter_deck", "base_deck",
                      "deck_to_edit", "edit_deck", "source_deck")
LIMIT_KEYS = ("slide_limit", "max_slides", "max_pages", "page_limit", "pages_max", "slide_count")
AUDIENCE_KEYS = ("audience", "target_audience")
TIME_KEYS = ("time_minutes", "duration_minutes", "talk_minutes", "time_limit_minutes")


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def read_material_text(path: str | Path) -> tuple[str, str]:
    """Return (text, extraction_method); supports Markdown/text and actual PDF."""
    p = Path(path)
    if p.suffix.lower() == ".pdf":
        try:
            import subprocess
            r = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(p), "-"],
                               capture_output=True, text=True, timeout=120)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.replace("\f", "\n"), "pdftotext"
        except Exception:
            pass
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(p))
            pages = []
            for page in reader.pages:
                pages.append(page.extract_text() or "")
            text = "\n\n".join(pages)
            if text.strip():
                return text, "pypdf"
        except Exception:
            pass
        raise RuntimeError("PDF text extraction failed (pdftotext/pypdf)")
    if p.suffix.lower() == ".docx":
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        try:
            with zipfile.ZipFile(p) as z:
                xml = z.read("word/document.xml")
            root = ET.fromstring(xml)
            paras = []
            for para in root.iter(ns + "p"):
                line = "".join((t.text or "") for t in para.iter(ns + "t")).strip()
                if line:
                    paras.append(line)
            if paras:
                return "\n".join(paras), "docx"
        except Exception:
            pass
        raise RuntimeError("DOCX text extraction failed")
    return p.read_text(encoding="utf-8"), "text"


def _walk(obj):
    yield obj
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def deep_pick(case: dict, keys) -> object:
    """First non-empty value for any of `keys`, searching nested dicts."""
    key_set = set(keys)
    for node in _walk(case):
        if isinstance(node, dict):
            for k in keys:
                if k in node and node[k] not in (None, "", [], {}):
                    return node[k]
            _ = key_set  # noqa: F841 (kept for clarity)
    return None


def resolve_path(value: str, case_dir: Path) -> str:
    p = Path(str(value))
    if p.is_absolute() and p.exists():
        return str(p)
    for base in (case_dir, Path.cwd(), ROOT):
        cand = base / p
        if cand.exists():
            return str(cand)
    return str(p)


def _pdf_size_pt_for(profile: dict | None):
    if not profile:
        return None
    w, h = profile["slide_size_emu"]
    return [w / 12700.0, h / 12700.0]


def render_previews(deck_path: Path, out_dir: Path) -> dict:
    """soffice -> preview.pdf; pdftoppm -> preview.png. Missing tools = skipped."""
    res = {"pdf": "skipped", "png": "skipped", "reason": None}
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        res["reason"] = "soffice_unavailable"
        return res
    try:
        subprocess.run([soffice, "--headless", "--norestore", "--convert-to", "pdf",
                        "--outdir", str(out_dir), str(deck_path)],
                       capture_output=True, timeout=300)
    except Exception as exc:  # noqa: BLE001
        res["reason"] = f"soffice_error: {str(exc)[:120]}"
        return res
    produced = out_dir / (deck_path.stem + ".pdf")
    pdf = out_dir / "preview.pdf"
    if not produced.exists():
        res["reason"] = "soffice_no_pdf"
        return res
    if produced.resolve() != pdf.resolve():
        produced.replace(pdf)
    res["pdf"] = "ok"
    res["pdf_sha256"] = sha256_file(pdf)
    ppm = shutil.which("pdftoppm")
    if ppm:
        try:
            subprocess.run([ppm, "-png", "-r", "110", "-f", "1", "-l", "1",
                            str(pdf), str(out_dir / "preview")],
                           capture_output=True, timeout=180)
            first = out_dir / "preview-1.png"
            png = out_dir / "preview.png"
            if first.exists():
                first.replace(png)
                res["png"] = "ok"
                res["png_sha256"] = sha256_file(png)
        except Exception as exc:  # noqa: BLE001
            res["reason"] = f"pdftoppm_error: {str(exc)[:120]}"
    else:
        res["reason"] = res.get("reason") or "pdftoppm_unavailable"
    return res


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--material", default="")
    ap.add_argument("--template", default="")
    ap.add_argument("--slide-limit", type=int, default=0)
    ap.add_argument("--case-id", default="")
    a = ap.parse_args()

    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    missing: list[dict] = []
    uncertainty: list[str] = []
    sources: list[dict] = []

    case: dict = {}
    case_path = Path(a.case) if a.case else None
    if case_path and case_path.is_file():
        case = json.loads(case_path.read_text(encoding="utf-8"))
        sources.append({"type": "case_json", "path": str(case_path),
                        "sha256": sha256_file(case_path)})
        case_dir = case_path.parent
    else:
        case_dir = Path.cwd()

    # --- inputs: case.json fields, CLI flags (markdown branch) as fallback ---
    case_id = str(a.case_id or (case.get("case_id") or case.get("caseId") or case.get("id") or "")
                  or "case")
    material_raw = a.material or deep_pick(case, MATERIAL_KEYS)
    material_text_inline = deep_pick(case, MATERIAL_TEXT_KEYS)
    template_raw = a.template or deep_pick(case, TEMPLATE_KEYS)
    starting_raw = deep_pick(case, STARTING_DECK_KEYS)
    slide_limit = a.slide_limit or deep_pick(case, LIMIT_KEYS) or 0
    try:
        slide_limit = int(slide_limit)
    except (TypeError, ValueError):
        slide_limit = 0
    output_contract = deep_pick(case, CONTRACT_KEYS) or {}
    if not isinstance(output_contract, dict):
        output_contract = {"value": output_contract}
    audience = deep_pick(case, AUDIENCE_KEYS)
    time_minutes = deep_pick(case, TIME_KEYS)

    # --- material text (markdown, plain text, or actual PDF branch) ---
    material_path = ""
    material_text = ""
    extraction = None
    if material_raw:
        material_path = resolve_path(str(material_raw), case_dir)
        if Path(material_path).is_file():
            try:
                material_text, extraction = read_material_text(material_path)
            except Exception as exc:  # noqa: BLE001
                uncertainty.append(f"material extraction failed: {str(exc)[:160]}")
            sources.append({"type": "material", "path": material_path,
                            "sha256": sha256_file(material_path),
                            "extraction": extraction,
                            "lines": len(material_text.splitlines())})
        else:
            missing.append({"field": "material_path",
                            "reason": f"material file not found: {material_raw}"})
    if not material_text and material_text_inline:
        material_text = str(material_text_inline)
        extraction = "inline"
        sources.append({"type": "material", "path": "inline:material_text",
                        "sha256": hashlib.sha256(material_text.encode("utf-8")).hexdigest(),
                        "extraction": extraction,
                        "lines": len(material_text.splitlines())})
    if not material_text:
        missing.append({"field": "material", "reason": "no material_path/material_text in case.json"})

    # --- template / starting deck ---
    template_path = ""
    if template_raw:
        template_path = resolve_path(str(template_raw), case_dir)
    starting_path = ""
    if starting_raw:
        starting_path = resolve_path(str(starting_raw), case_dir)
    if starting_path and Path(starting_path).is_file():
        sources.append({"type": "starting_deck", "path": starting_path,
                        "sha256": sha256_file(starting_path)})
    elif starting_raw:
        missing.append({"field": "starting_deck",
                        "reason": f"starting deck not found: {starting_raw}"})
    if template_path and Path(template_path).is_file():
        sources.append({"type": "template", "path": template_path,
                        "sha256": sha256_file(template_path)})
    elif starting_path and Path(starting_path).is_file():
        # An edit/adapt case may provide only the actual starting deck; use its
        # master/layouts as the template instead of silently inventing one.
        template_path = starting_path
        sources.append({"type": "template", "path": template_path,
                        "sha256": sha256_file(template_path),
                        "source": "starting_deck"})
    else:
        missing.append({"field": "template",
                        "reason": f"template not found: {template_raw}" if template_raw
                        else "case.json has no template/starting_deck field"})

    # Prefer the provided starting deck as the presentation base; it carries
    # the actual master/layout a real edit/adapt case expects to preserve.
    base_deck_path = starting_path if (starting_path and Path(starting_path).is_file()) else template_path
    deck_mode = "edit_starting_deck" if base_deck_path == starting_path and starting_path else "template"

    # --- parse -> storyline (with slide-limit cap and coverage audit) ---
    story: dict = {"case_id": case_id, "title": "", "pages": [], "missing": [],
                   "page_count": 0, "coverage": {}, "components": {}}
    paper: dict = {"case_id": case_id, "title": "", "sections": [], "figures": [],
                   "tables": [], "claims": [], "all_sentences": [], "values": []}
    if material_text:
        paper = parse(material_text, case_id)
        story = build_story(paper, material_text, slide_limit=slide_limit or None)
        paper["missing"] = story.get("missing", [])
        _write_json(out_dir / "paper.json", paper)
        _write_json(out_dir / "storyline.json", story)
    else:
        uncertainty.append("no material: paper.json / storyline.json not generated")

    strict_checks = check_strict(story, paper, material_text) if material_text else []
    strict_fail = [c["id"] for c in strict_checks if c["status"] != "pass"]

    # --- deck ---
    deck_path = out_dir / "deck.pptx"
    meta: dict = {}
    pptx_checks: list[dict] = []
    pptx_fail: list[str] = []
    profile = None
    if material_text and base_deck_path and Path(base_deck_path).is_file():
        profile = read_template(base_deck_path)
        data, meta = build_deck(story, base_deck_path)
        meta["deck_mode"] = deck_mode
        meta["starting_deck"] = starting_path or None
        meta["template_source"] = "starting_deck" if deck_mode == "edit_starting_deck" else "template"
        deck_path.write_bytes(data)
        pptx_checks = check_pptx(data, story, paper, material_text, profile=profile)
        pptx_fail = [c["id"] for c in pptx_checks if c["status"] != "pass"]
    elif base_deck_path and Path(base_deck_path).is_file():
        uncertainty.append("no deck built: material missing")

    # --- export verification (always run when a deck exists; skipped if no soffice) ---
    export: dict = {"status": "skipped", "reason": "no_deck"}
    previews = {"pdf": "skipped", "png": "skipped", "reason": "no_deck"}
    if deck_path.exists():
        previews = render_previews(deck_path, out_dir)
        pdf = out_dir / "preview.pdf"
        if previews.get("pdf") == "ok" and pdf.exists():
            export = verify_export(str(pdf), expected_pages=meta.get("slide_count"),
                                   expected_page_size_pt=_pdf_size_pt_for(profile),
                                   pptx=str(deck_path),
                                   allowed_fonts=(profile or {}).get("allowed_fonts"))
        else:
            export = {"status": "skipped",
                      "reason": previews.get("reason") or "no_pdf",
                      "note": "export checks not run; NOT reported as PASS"}
            uncertainty.append(f"export rendering skipped: {export['reason']}")

    # --- status ---
    ok = (deck_path.exists() and not strict_fail and not pptx_fail
          and export.get("status") == "PASS")
    status = "ok" if ok else "partial"
    if status != "ok" and not uncertainty:
        uncertainty.append("partial: " + "; ".join(
            x for x in [("strict_fail:" + ",".join(strict_fail)) if strict_fail else "",
                        ("verify_pptx_fail:" + ",".join(pptx_fail)) if pptx_fail else "",
                        "" if export.get("status") == "PASS" else
                        f"export:{export.get('status')}"] if x))

    result_missing = (list(missing) + story.get("missing", [])) if material_text else list(missing)

    # --- change log ---
    change_log = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "template": base_deck_path or None,
        "template_source": "starting_deck" if deck_mode == "edit_starting_deck" else "template",
        "starting_deck": starting_path or None,
        "starting_deck_sha256": sha256_file(starting_path) if starting_path and Path(starting_path).is_file() else None,
        "deck_mode": deck_mode,
        "template_sha256": (meta or {}).get("template_sha256"),
        "python_pptx_version": (meta or {}).get("python_pptx_version"),
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "slide_limit": slide_limit or None,
        "audience": audience,
        "time_minutes": time_minutes,
        "build_actions": (meta or {}).get("degrade_actions", []),
        "slide_count": (meta or {}).get("slide_count"),
        "requested_pages": (meta or {}).get("requested_pages"),
        "missing": result_missing,
        "steps": ["parse_paper", "build_storyline", "build_from_template",
                  "strict_source", "verify_pptx", "render_previews", "verify_export"],
        "outputs": {},
    }
    for name in ("deck.pptx", "storyline.json", "paper.json", "preview.pdf", "preview.png"):
        p = out_dir / name
        if p.exists():
            change_log["outputs"][name] = {"sha256": sha256_file(p), "bytes": p.stat().st_size}
    _write_json(out_dir / "change_log.json", change_log)

    # --- result.json (contract fields + artifacts + checks + stats) ---
    result = {
        "case_id": case_id,
        "status": status,
        "challenge_id": CHALLENGE_ID,
        "sources": sources,
        "uncertainty": uncertainty,
        "missing": result_missing,
        "output_contract": output_contract,
        "context": {
            "audience": audience,
            "time_minutes": time_minutes,
            "deck_mode": deck_mode,
            "slide_limit": slide_limit or None,
            "material_extraction": extraction,
            "language": deep_pick(case, ("language", "lang")),
        },
        "artifacts": {
            "deck": {"path": "deck.pptx", "exists": deck_path.exists(),
                     "sha256": sha256_file(deck_path) if deck_path.exists() else None,
                     "bytes": deck_path.stat().st_size if deck_path.exists() else 0},
            "storyline": "storyline.json" if (out_dir / "storyline.json").exists() else None,
            "paper": "paper.json" if (out_dir / "paper.json").exists() else None,
            "change_log": "change_log.json",
            "preview_pdf": previews.get("pdf"),
            "preview_png": previews.get("png"),
        },
        "checks": {
            "strict_source": {"pass": sum(1 for c in strict_checks if c["status"] == "pass"),
                              "fail": len(strict_fail), "fail_ids": strict_fail,
                              "checks": strict_checks},
            "verify_pptx": {"pass": sum(1 for c in pptx_checks if c["status"] == "pass"),
                            "fail": len(pptx_fail), "fail_ids": pptx_fail,
                            "checks": pptx_checks},
            "verify_export": export,
        },
        "stats": {
            "pages": story.get("page_count"),
            "page_kinds": [p["kind"] for p in story.get("pages", [])],
            "components": story.get("components"),
            "coverage": story.get("coverage"),
            "refs": sum(len(p.get("evidence_refs", [])) for p in story.get("pages", [])),
            "values": sum(len(p.get("values", [])) for p in story.get("pages", [])),
            "degrade_actions": (meta or {}).get("degrade_actions", []),
        },
    }
    # Preserve every caller-supplied output_contract field both as a nested
    # object and at the top level (the runtime contract asks for all fields).
    for k, v in output_contract.items():
        if isinstance(k, str) and k not in result:
            result[k] = v
    _write_json(out_dir / "result.json", result)

    contract_ok = [k for k in REQUIRED_RESULT_FIELDS if k in result]
    print(json.dumps({
        "case_id": case_id,
        "status": status,
        "output": str(out_dir),
        "result_fields_present": f"{len(contract_ok)}/{len(REQUIRED_RESULT_FIELDS)}",
        "result_fields": REQUIRED_RESULT_FIELDS,
        "files": sorted(p.name for p in out_dir.iterdir()),
        "strict_fail": strict_fail,
        "verify_pptx_fail": pptx_fail,
        "export_status": export.get("status"),
    }, ensure_ascii=False, indent=1))
    return 0 if status == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
