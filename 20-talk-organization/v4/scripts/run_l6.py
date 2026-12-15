#!/usr/bin/env python3
"""v4 L6：输入双分支、真实模板、约束/数据、版本与修改记录、端到端结果。"""
from __future__ import annotations
import glob, hashlib, io, json, os, shutil, subprocess, sys
from pypdf import PdfReader, PdfWriter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from l6_verify import deck_slides, trace, verify
from input_select import InputSelectionError, select_inputs
from deck_edit import edit_starting_deck, read_deck
from build_deck import TemplateConflict


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def canonicalize_pdf(path: str) -> None:
    """去掉 LibreOffice 的 CreationDate，保证跨进程 PDF 字节可复现。"""
    r = PdfReader(path)
    w = PdfWriter()
    for page in r.pages:
        w.add_page(page)
    w.add_metadata({"/Creator": "Impress", "/Producer": "LibreOffice 24.2",
                    "/CreationDate": "D:20000101000000Z"})
    buf = io.BytesIO()
    w.write(buf)
    open(path, "wb").write(buf.getvalue())


def _write_result(outdir: str, result: dict) -> dict:
    json.dump(result, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    return result


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case_dir")
    ap.add_argument("--out", required=True)
    ap.add_argument("--template", default="")
    ap.add_argument("--starting-deck", default="")
    ap.add_argument("--dpi", type=int, default=150)
    a = ap.parse_args()
    d = os.path.abspath(a.out); os.makedirs(d, exist_ok=True)
    case_dir = os.path.abspath(a.case_dir)
    case_path = os.path.join(case_dir, "case.json")

    try:
        selected_input = select_inputs(case_path, a.template, a.starting_deck)
    except InputSelectionError as e:
        info = {"status": "blocked_input_ambiguity", "error": "input_ambiguity",
                "message": str(e), "version": "v4"}
        json.dump(info, open(os.path.join(d, "input_error.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print(json.dumps(info, ensure_ascii=False))
        return 2

    mode = selected_input["mode"]
    template_path = selected_input.get("template")
    starting_path = selected_input.get("starting_deck")
    template_origin = "input_template" if template_path else None

    # source-only：沿用 v3 的 runtime fixture，但明确记录来源，不冒充官方模板。
    if mode == "source_only":
        template_path = os.path.join(d, "template.pptx")
        if not os.path.exists(template_path):
            run([sys.executable, os.path.join(HERE, "make_template.py"), template_path])
        template_origin = "runtime_make_template_fixture"

    run([sys.executable, os.path.join(HERE, "l1_intake.py"), case_path, "--out", d])
    run([sys.executable, os.path.join(HERE, "l2_audience.py"), case_path,
         "--source-index", os.path.join(d, "source_index.json"), "--out", d])
    run([sys.executable, os.path.join(HERE, "l3_units.py"), case_path,
         "--source-index", os.path.join(d, "source_index.json"), "--audience", os.path.join(d, "audience.json"),
         "--constraints", os.path.join(d, "constraints.json"), "--out", d])
    run([sys.executable, os.path.join(HERE, "l4_planner.py"), os.path.basename(case_dir.rstrip("/")),
         "--units", os.path.join(d, "units.json"), "--audience", os.path.join(d, "audience.json"),
         "--constraints", os.path.join(d, "constraints.json"), "--ledger", os.path.join(d, "cut_ledger.json"), "--out", d])

    story = json.load(open(os.path.join(d, "storyboard.json"), encoding="utf-8"))
    cons = json.load(open(os.path.join(d, "constraints.json"), encoding="utf-8"))
    aud = json.load(open(os.path.join(d, "audience.json"), encoding="utf-8"))
    source_index = json.load(open(os.path.join(d, "source_index.json"), encoding="utf-8"))
    units_path = os.path.join(d, "units_final.json")
    if not os.path.exists(units_path):
        units_path = os.path.join(d, "units.json")
    units = json.load(open(units_path, encoding="utf-8"))
    ledger = json.load(open(os.path.join(d, "cut_ledger_final.json"), encoding="utf-8"))
    deck_path = os.path.join(d, "deck.pptx")
    deck_meta = {}
    starting_meta = None
    template_used = template_path
    starting_used = starting_path
    input_branch = "source_to_template" if mode != "starting_deck" else "starting_deck"

    try:
        if mode == "starting_deck":
            old_bytes = open(starting_path, "rb").read()
            case = json.load(open(case_path, encoding="utf-8"))
            edit_pages = (case.get("starting_edit_pages") or case.get("edit_pages")
                          or case.get("target_pages") or [])
            notes_pages = case.get("starting_notes_pages", case.get("notes_pages"))
            page_map = case.get("starting_page_map") or case.get("page_map")
            new_bytes, starting_meta = edit_starting_deck(
                old_bytes, story,
                edit_pages=edit_pages, notes_pages=notes_pages, page_map=page_map,
                max_pages=(cons.get("slide_limit") if cons.get("slide_limit") is not None else None),
                case=case)
            starting_meta["old_deck_sha256"] = hashlib.sha256(old_bytes).hexdigest()
            open(deck_path, "wb").write(new_bytes)
            starting_meta["new_deck_sha256"] = sha(deck_path)
            deck_meta = {
                "layout": "preserved_starting_deck",
                "layout_key": None,
                "layout_part": None,
                "layout_candidates": [],
                "fallback": [], "unused": [],
                "fit": [{"degraded": False, "overflow": False} for _ in story.get("pages", [])],
                "notes": sum(1 for s in deck_slides(deck_path) if s.get("notes")),
                "starting_deck_meta": starting_meta,
            }
        else:
            try:
                run([sys.executable, os.path.join(HERE, "build_deck.py"), "--storyboard", os.path.join(d, "storyboard.json"),
                     "--template", template_path, "--out", deck_path, "--meta", os.path.join(d, "deck_meta.json")])
            except subprocess.CalledProcessError as e:
                msg = (e.stdout or "") + (e.stderr or "")
                result = {
                    "version": "v4",
                    "case_id": story["case_id"],
                    "status": "partial",
                    "error": "template_conflict" if "template_conflict" in msg else "build_failed",
                    "detail": msg[-2000:],
                    "template_used": template_used,
                    "template_origin": template_origin,
                    "starting_deck_used": False,
                    "constraints": cons, "audience": aud, "storyboard": story,
                }
                _write_result(d, result)
                print(json.dumps({"case_id": story["case_id"], "status": "partial",
                                  "error": result["error"]}, ensure_ascii=False))
                return 2
            deck_meta = json.load(open(os.path.join(d, "deck_meta.json"), encoding="utf-8"))
    except Exception as e:
        result = {
            "version": "v4", "case_id": story["case_id"], "status": "partial",
            "error": "starting_deck_edit_failed", "detail": str(e),
            "template_used": template_used, "starting_deck_used": starting_used,
            "constraints": cons, "audience": aud, "storyboard": story,
        }
        _write_result(d, result)
        print(json.dumps({"case_id": story["case_id"], "status": "partial", "error": result["error"]},
                         ensure_ascii=False))
        return 2

    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", d, deck_path],
                   check=True, capture_output=True, timeout=180)
    pdf_path = os.path.join(d, "deck.pdf")
    canonicalize_pdf(pdf_path)
    render_dir = os.path.join(d, "render", "png")
    if os.path.isdir(render_dir):
        shutil.rmtree(render_dir)
    os.makedirs(render_dir, exist_ok=True)
    subprocess.run(["pdftoppm", "-png", "-r", str(a.dpi), pdf_path, os.path.join(render_dir, "page")],
                   check=True, capture_output=True, timeout=180)

    page_map = None
    verify_page_orders = None
    if starting_meta:
        # starting meta: old_page -> storyboard_page；verify 需要 storyboard_page -> old_page。
        old_to_story = starting_meta.get("page_mapping") or {}
        page_map = {int(si): int(oi) for oi, si in old_to_story.items() if si}
        edited_story_orders = {int(old_to_story.get(int(oi))) for oi in starting_meta.get("edited_pages", [])
                               if old_to_story.get(int(oi))}
        verify_page_orders = edited_story_orders or None
    checks = verify(story, units, ledger, cons, deck_path, pdf_path,
                    page_map=page_map, verify_page_orders=verify_page_orders)
    slides = deck_slides(deck_path)
    tables = source_index.get("tables", [])
    table_errors = []
    for t in tables:
        for e in t.get("errors", []):
            table_errors.append({"table_id": t.get("table_id"), "path": t.get("path"),
                                 **e})
    changed_records = (starting_meta or {}).get("changed_records", [])
    preserved_pages = (starting_meta or {}).get("preserved_pages", [])
    edited_pages = (starting_meta or {}).get("edited_pages", [])
    dropped_content = (starting_meta or {}).get("dropped_content", [])
    if starting_meta:
        dropped_content = list(dropped_content)
        if starting_meta.get("dropped_pages"):
            dropped_content.append({"field": "pages", "old_values": starting_meta["dropped_pages"]})
    artifact_hashes = {
        "deck_sha256": sha(deck_path),
        "pdf_sha256": sha(pdf_path),
        "source_sha256": source_index.get("sha256"),
        "template_sha256": sha(template_path) if template_path and os.path.exists(template_path) else None,
        "starting_deck_sha256": sha(starting_path) if starting_path and os.path.exists(starting_path) else None,
        "render_png_count": len(glob.glob(os.path.join(render_dir, "page-*.png"))),
    }
    uncertainty = []
    uncertainty.extend(story.get("uncertainty", []))
    uncertainty.extend(aud.get("uncertainty", []))
    uncertainty.extend([{"kind": "constraint_uncertainty", "detail": x}
                        for x in (cons.get("uncertainty") or [])])
    uncertainty.extend([{"kind": "table_uncertainty", "detail": x} for x in table_errors])
    if starting_meta:
        uncertainty.extend(starting_meta.get("uncertainty", []))
        uncertainty.append({"kind": "starting_deck_used", "path": starting_path,
                            "preserved_pages": preserved_pages,
                            "edited_pages": edited_pages})
    if mode == "source_only":
        uncertainty.append({"kind": "template_missing", "detail": "no actual template supplied; generated_runtime_fixture"})
    if mode == "template":
        uncertainty.append({"kind": "starting_deck_missing", "detail": "only template supplied; generated new deck"})
    if mode == "starting_deck":
        uncertainty.append({"kind": "template_missing" if not template_path else "template_optional",
                            "detail": "starting deck branch preserves deck theme/layout"})

    result = {
        "version": "v4",
        "case_id": story["case_id"],
        "status": "partial" if (story.get("critical_omissions") or any(c["status"] == "fail" for c in checks)
                                or any(u.get("kind") in ("constraint_missing", "table_uncertainty",
                                                          "starting_deck_over_slide_limit")
                                       for u in uncertainty)) else "ok",
        "input_mode": mode,
        "input_branch": input_branch,
        "input_selection": selected_input,
        "constraints": cons,
        "audience": aud,
        "units": units,
        "ledger": ledger,
        "storyboard": {**story, "page_trace": trace(story, units, ledger)},
        "source_tables": tables,
        "table_errors": table_errors,
        "deck": {"path": "deck.pptx", "sha256": sha(deck_path), "bytes": os.path.getsize(deck_path),
                 "slides": len(slides), "pdf_path": "deck.pdf", "pdf_sha256": sha(pdf_path),
                 "pdf_pages": len(PdfReader(pdf_path).pages), "notes": deck_meta.get("notes", 0),
                 "render_png_dir": "render/png", "render_dpi": a.dpi,
                 "render_png_pages": len(glob.glob(os.path.join(render_dir, "page-*.png"))),
                 "layout": deck_meta.get("layout"), "layout_key": deck_meta.get("layout_key"),
                 "layout_part": deck_meta.get("layout_part"),
                 "overflow": sum(1 for m in deck_meta.get("fit", []) if m.get("overflow")),
                 "degraded": sum(1 for m in deck_meta.get("fit", []) if m.get("degraded")),
                 "starting_deck": starting_meta},
        "verify": {"checks": checks, "pass": sum(1 for c in checks if c["status"] == "pass"),
                   "fail": sum(1 for c in checks if c["status"] == "fail")},
        "preserved_pages": preserved_pages,
        "edited_pages": edited_pages,
        "dropped_content": dropped_content,
        "change_records": changed_records,
        "template_used": template_used,
        "template_origin": template_origin,
        "starting_deck_used": starting_used if starting_used else False,
        "artifact_hashes": artifact_hashes,
        "uncertainty": uncertainty,
    }
    _write_result(d, result)
    json.dump(checks, open(os.path.join(d, "verify.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    json.dump(result["storyboard"]["page_trace"], open(os.path.join(d, "page_trace.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps({"case_id": result["case_id"], "status": result["status"],
                      "mode": mode, "pass": result["verify"]["pass"], "fail": result["verify"]["fail"],
                      "pages": story["page_count"], "pdf_pages": result["deck"]["pdf_pages"],
                      "preserved": len(preserved_pages), "edited": len(edited_pages)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
