#!/usr/bin/env python3
"""Gate 2: 3 materials x 3 input modes (source / starting deck / missing-layout fallback)."""
from __future__ import annotations
import copy
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import adapt_deck
import evidence_audit
import fixtures_v5
import run_case

MODES = ("source_generate", "starting_deck", "missing_layout_fallback")


def _negative_claim(story: dict, source_path: Path) -> dict:
    contract = copy.deepcopy(story["evidence_contract"])
    c = contract["pages"][0]["claim"]
    c["text"] = str(c.get("text", "")) + " 虚构"
    res = evidence_audit.audit(contract, source_path)
    return {"expected_check": "claim_line_quote",
            "caught": bool(res["failures"].get("claim_line_quote")),
            "status": res["status"]}


def _run_one(material: str, mode: str, base: Path) -> dict:
    inp = base / f"in-{material}-{mode}"
    out = base / f"out-{material}-{mode}"
    if inp.exists():
        shutil.rmtree(inp)
    if out.exists():
        shutil.rmtree(out)
    is_adapt = (mode == "starting_deck")
    is_fallback = (mode == "missing_layout_fallback")
    fixtures_v5.make_input(material, inp, starting_deck=is_adapt, fallback=is_fallback)
    r = run_case.run(str(inp), str(out))
    src = inp / "source.md"
    story = json.loads((out / "storyboard.json").read_text(encoding="utf-8"))
    checks = {
        "run_status": r["status"] == "PASS",
        "input_mode": r["input_mode"] == ("source_generate" if mode == "missing_layout_fallback" else mode),
        "placeholder_blue_zero": r["visible_audit"]["placeholder_blue_pixels"] == 0,
        "font_violations_zero": r["font_fidelity"]["violations"] == 0,
        "content_audit": r["content_audit"]["pass"],
        "evidence_audit": r["evidence_audit"]["pass"],
        "template_pass": r["verify_template"]["status"] == "PASS",
        "export_pass": r["verify_export"]["status"] == "PASS",
    }
    detail = {"material": material, "mode": mode, "status": r["status"],
              "page_count": r["page_count"], "checks": checks,
              "negative": _negative_claim(story, src)}
    if is_adapt:
        old_in = inp / "starting_deck.pptx"
        old_pages, old_meta = adapt_deck.read_deck_pages(old_in.read_bytes())
        out_pages = story["pages"]
        order_ok = (len(old_pages) == len(out_pages) and
                    all(a.get("title") == b.get("title") and
                        a.get("body") == b.get("body") and
                        a.get("notes") == b.get("notes")
                        for a, b in zip(old_pages, out_pages)))
        dropped = r.get("dropped_content", [])
        dropped_ok = any(d.get("page") == 3 and d.get("type") == "image" for d in dropped)
        detail.update({"old_page_count": len(old_pages), "page_order_content_notes_preserved": order_ok,
                       "dropped_content": dropped, "dropped_image_recorded": dropped_ok})
        checks["page_order_content_notes_preserved"] = order_ok
        checks["dropped_image_recorded"] = dropped_ok
        checks["notes_filled_empty"] = not r.get("notes_filled")
    if is_fallback:
        detail["layout_fallback"] = r.get("layout_fallback", "")
        detail["free_placeholders"] = len(r.get("free_placeholders", []))
        checks["fallback_recorded"] = "no standard title+body layout" in r.get("layout_fallback", "")
        checks["free_placeholders_recorded"] = len(r.get("free_placeholders", [])) == r["page_count"]
    detail["pass"] = all(checks.values()) and detail["negative"]["caught"]
    return detail


def main() -> int:
    base = Path("/tmp/v5-matrix")
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True, exist_ok=True)
    cells = []
    for material in fixtures_v5.MATERIALS:
        for mode in MODES:
            print(f"running {material} / {mode}", flush=True)
            cells.append(_run_one(material, mode, base))
    report = {
        "schema": "pptx-matrix/v5",
        "matrix": "3x3",
        "materials": list(fixtures_v5.MATERIALS),
        "modes": list(MODES),
        "cells": cells,
        "summary": {"cell_count": len(cells),
                    "pass_count": sum(1 for c in cells if c["pass"]),
                    "all_pass": all(c["pass"] for c in cells)},
    }
    out = ROOT / "tests" / "v5_matrix_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))
    print(json.dumps([{k: c[k] for k in ("material", "mode", "status", "pass")} for c in cells],
                     ensure_ascii=False))
    return 0 if report["summary"]["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
