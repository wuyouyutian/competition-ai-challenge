#!/usr/bin/env python3
"""v4 single entry: case(s) -> 3 audience decks -> export -> visible audits.

Default invocation processes one input case as three audience variants
(mentor/reviewer/peer).  If --input is a directory containing several
case.json files (the three fixed examples), it produces all 3x3 decks.
"""
from __future__ import annotations
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import build_v2
import export_deck
import make_template
import plan_deck
import verify_export
import audit_visible
from i18n import normalize_language


def find_cases(input_path: Path) -> list[Path]:
    p = Path(input_path)
    if p.is_file():
        return [p.parent] if p.name == "case.json" else []
    if (p / "case.json").exists():
        return [p]
    out = []
    for c in sorted(p.rglob("case.json")):
        if any(x in c.parts for x in ("__pycache__", ".git")):
            continue
        out.append(c.parent)
    return out


def resolve_template(case_dir: Path, case: dict, out_case: Path) -> tuple[Path, str]:
    raw = case.get("template") or case.get("template_path")
    candidates = []
    if raw:
        candidates.append(case_dir / raw)
    candidates += [case_dir / "template.pptx", case_dir / "starting_deck.pptx",
                   case_dir.parent / "template.pptx"]
    for c in candidates:
        if c.exists() and c.is_file():
            return c, str(c)
    out_case.mkdir(parents=True, exist_ok=True)
    tpl = out_case / "template.pptx"
    make_template.main(str(tpl))
    return tpl, "generated_minimal_template"


def run_case(input_path: str, output_path: str, audiences=("mentor", "reviewer", "peer"),
             language: str | None = None, dpi: int = 300, render: bool = True) -> dict:
    inp, out = Path(input_path), Path(output_path)
    cases = find_cases(inp)
    if not cases:
        raise RuntimeError(f"no case.json found under {inp}")
    out.mkdir(parents=True, exist_ok=True)
    summary = {"schema": "pptx-v4-run/v1", "input": str(inp), "output": str(out),
               "audiences": list(audiences), "cases": [], "decks": []}
    for cdir in cases:
        case = json.loads((cdir / "case.json").read_text(encoding="utf-8"))
        case_id = case["case_id"]
        out_case = out / case_id
        out_case.mkdir(parents=True, exist_ok=True)
        template_path, template_source = resolve_template(cdir, case, out_case)
        lang = normalize_language(language if language is not None else case.get("constraints", {}).get("language", "zh"))
        chart_path = out_case / ("chart_en.png" if lang == "en" else "chart.png")
        cmd = [sys.executable, str(HERE / "make_chart.py"), "--case", str(cdir / "case.json"),
               "--out", str(chart_path), "--language", lang]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        case_rows = []
        for audience in audiences:
            story = plan_deck.plan(str(cdir / "case.json"), audience, lang)
            source_used = Path(story["source_file"])
            source_text = source_used.read_text(encoding="utf-8")
            deck, meta = build_v2.build(story, template_path.read_bytes(), chart_path.read_bytes(),
                                        source_text=source_text, language=lang)
            adir = out_case / audience
            adir.mkdir(parents=True, exist_ok=True)
            deck_path = adir / "deck.pptx"
            deck_path.write_bytes(deck)
            (adir / "storyboard.json").write_text(json.dumps(story, ensure_ascii=False, indent=1), encoding="utf-8")
            (adir / "build_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            row = {"case_id": case_id, "audience": audience, "profile": story["profile"],
                   "language": lang, "language_status": story.get("language_status"),
                   "page_count": story["page_count"], "deck": str(deck_path),
                   "template": template_source, "template_chain": meta["template_chain"]["status"],
                   "term_lock": meta["term_lock"]["status"], "style": meta["style"],
                   "source_binding": meta["source_binding"]["status"],
                   "picture_page": meta["picture_page"], "fit": meta["fit"]}
            if render:
                exp = export_deck.export(str(deck_path), str(adir / "render"), dpi=dpi)
                ver = verify_export.verify(str(deck_path), exp["pdf"], exp["png_dir"],
                                           story["page_count"], dpi=dpi,
                                           expect_image=meta["picture_page"] is not None)
                (adir / "verify_export.json").write_text(json.dumps(ver, ensure_ascii=False, indent=1), encoding="utf-8")
                row.update({"pdf": exp["pdf"], "png_dir": exp["png_dir"],
                            "export_status": ver["status"], "export_checks": {k: v["status"] for k, v in ver["checks"].items()}})
                row["status"] = "PASS" if (ver["status"] == "PASS" and meta["term_lock"]["status"] == "PASS"
                                            and meta["source_binding"]["status"] in ("PASS", "not_checked")
                                            and meta["template_chain"]["status"] == "PASS") else "FAIL"
            else:
                row["status"] = "PASS"
                row["export_status"] = "not_run"
            case_rows.append(row)
            summary["decks"].append(row)
        if render and len(audiences) > 1:
            visible = audit_visible.audience_audit(out_case, audiences=tuple(audiences))
        elif len(audiences) == 1:
            visible = {"status": "SKIPPED_SINGLE_AUDIENCE", "failures": []}
        else:
            visible = {"status": "NOT_RENDERED", "failures": []}
        (out_case / "visible_audit.json").write_text(json.dumps(visible, ensure_ascii=False, indent=1), encoding="utf-8")
        order = audit_visible.page_order_audit(out_case, cdir / "case.json", audiences=tuple(audiences))
        (out_case / "page_order_audit.json").write_text(json.dumps(order, ensure_ascii=False, indent=1), encoding="utf-8")
        summary["cases"].append({"case_id": case_id, "case_dir": str(cdir),
                                 "page_count": case_rows[0]["page_count"] if case_rows else 0,
                                 "template_source": template_source, "language": lang,
                                 "audiences": case_rows,
                                 "visible_audit": visible["status"],
                                 "page_order_audit": order["status"],
                                 "visible_failures": visible.get("failures", [])})
    # Overall status: all decks pass and, for 3-audience runs, all visible/page-order audits pass.
    ok = all(d.get("status") == "PASS" for d in summary["decks"])
    for c in summary["cases"]:
        if len(audiences) > 1 and render:
            ok = ok and c["visible_audit"] == "PASS" and c["page_order_audit"] == "PASS"
        else:
            ok = ok and c["page_order_audit"] == "PASS"
    summary["status"] = "PASS" if ok else "FAIL"
    (out / "result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "run_summary.json").write_text(json.dumps({
        "schema": "pptx-v4-summary/v1", "status": summary["status"],
        "decks": len(summary["decks"]),
        "cases": [{"case_id": c["case_id"], "page_count": c["page_count"],
                   "audiences": len(c["audiences"]), "visible_audit": c["visible_audit"],
                   "page_order_audit": c["page_order_audit"]} for c in summary["cases"]],
        "audiences": list(audiences),
        "language": normalize_language(language) if language else "per-case",
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary


run = run_case


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--audiences", default="mentor,reviewer,peer")
    ap.add_argument("--language", default="")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--no-render", action="store_true")
    a = ap.parse_args()
    audiences = tuple(x.strip() for x in a.audiences.split(",") if x.strip())
    r = run_case(a.input, a.output, audiences=audiences, language=(a.language or None),
                 dpi=a.dpi, render=not a.no_render)
    print(json.dumps({"status": r["status"], "decks": len(r["decks"]),
                      "cases": [{"case_id": c["case_id"], "pages": c["page_count"],
                                 "visible_audit": c["visible_audit"], "page_order_audit": c["page_order_audit"]}
                                for c in r["cases"]]}, ensure_ascii=False))
    return 0 if r["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
