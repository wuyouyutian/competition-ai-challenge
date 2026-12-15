#!/usr/bin/env python3
"""v5 single runtime entry: real-input dual branch + page evidence gate.

Default: process each case with the audience fixed in case.json.
Explicit --audiences mentor,reviewer,peer runs the v4 comparison mode.
If a starting deck exists it is adapted in place (page order, notes, images,
native tables and cached charts); otherwise v4 source-to-deck generation runs.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import adapt_deck
import audit_visible
import build_v2
import evidence_audit
import export_deck
import input_select
import make_template
import plan_deck
import verify_export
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


def _sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _audience_keys(case: dict, requested) -> list[str]:
    if requested:
        return [str(x) for x in requested]
    raw = str((case.get("audience") or {}).get("profile") or "review").strip()
    return [raw if raw in ("mentor", "reviewer", "peer", "lab", "defense", "review") else "reviewer"]


def _resolve_template(case_dir: Path, case: dict, out_case: Path, explicit: str = ""):
    try:
        p = input_select.find_template(case_dir, case, explicit)
        return p, str(p), "input"
    except Exception as exc:
        # If a starting deck exists, it can be the visual base; otherwise use
        # the v4 synthetic template fallback for local smoke tests.
        try:
            sd = input_select.find_starting_deck(case_dir, case, None)
        except Exception:
            sd = None
        if sd is not None:
            return sd, str(sd), "starting_deck_as_template"
        if "template_not_explicit_or_ambiguous" in str(exc):
            raise
        out_case.mkdir(parents=True, exist_ok=True)
        tpl = out_case / "template.pptx"
        make_template.main(str(tpl))
        return tpl, "generated_minimal_template", "generated"


def _resolve_starting(case_dir: Path, case: dict, template_path: Path, explicit: str = ""):
    if explicit:
        p = Path(explicit)
        if not p.is_absolute():
            p = case_dir / p
        if not p.exists():
            raise FileNotFoundError(f"starting deck not found: {explicit}")
        return p
    return input_select.find_starting_deck(case_dir, case, template_path)


def run(input_path: str, output_path: str, audiences=None, language: str | None = None,
        dpi: int = 300, render: bool = True, template_arg: str = "",
        starting_deck_arg: str = "") -> dict:
    inp, out = Path(input_path).resolve(), Path(output_path).resolve()
    cases = find_cases(inp)
    if not cases:
        raise RuntimeError(f"no case.json found under {inp}")
    out.mkdir(parents=True, exist_ok=True)
    requested = list(audiences) if audiences else None
    summary = {"schema": "pptx-v5-run/v1", "input": str(inp), "output": str(out),
               "audiences": requested or "case_fixed", "cases": [], "decks": []}
    for cdir in cases:
        case = json.loads((cdir / "case.json").read_text(encoding="utf-8"))
        case_id = case["case_id"]
        out_case = out / case_id
        out_case.mkdir(parents=True, exist_ok=True)
        lang = normalize_language(language if language is not None else case.get("constraints", {}).get("language", "zh"))
        source_path = cdir / case["source"]
        if not source_path.exists():
            raise FileNotFoundError(f"source not found: {source_path}")
        template_path, template_source, _ttype = _resolve_template(cdir, case, out_case, template_arg)
        template_bytes = template_path.read_bytes()
        starting_path = _resolve_starting(cdir, case, template_path, starting_deck_arg)
        # If the resolved template is only a starting deck, keep it as floor.
        audience_keys = _audience_keys(case, requested)
        case_rows, dropped_content, notes_filled, evidence_results = [], [], [], []
        input_mode = "starting_deck" if starting_path else "source_generate"
        for audience_key in audience_keys:
            legacy_image = None
            images = {}
            if starting_path:
                old_bytes = starting_path.read_bytes()
                story, images, dropped, adapt_meta = adapt_deck.prepare(
                    old_bytes, template_bytes, source_path, case, cdir / "case.json",
                    audience_key, lang)
                dropped_content.extend(dropped)
                notes_filled.extend(adapt_meta.get("notes_filled", []))
                # If template was synthesized from nothing, use old deck as visual base.
                if str(template_path) == str(starting_path):
                    template_bytes_for_build = old_bytes
                else:
                    template_bytes_for_build = template_bytes
                story["input_mode"] = "starting_deck"
                story["starting_deck"] = str(starting_path)
                story["source_file"] = str(source_path) if lang != "en" else story.get("source_file", str(source_path))
            else:
                template_bytes_for_build = template_bytes
                chart_path = out_case / ("chart_en.png" if lang == "en" else "chart.png")
                subprocess.run([sys.executable, str(HERE / "make_chart.py"), "--case", str(cdir / "case.json"),
                                "--out", str(chart_path), "--language", lang], check=True, capture_output=True, text=True)
                legacy_image = chart_path.read_bytes()
                story = plan_deck.plan(str(cdir / "case.json"), audience_key, lang)
                images = {}
                story["input_mode"] = "source_generate"
                story["starting_deck"] = ""
            story["case_id"] = story.get("case_id") or case_id
            evidence_source = Path(story.get("source_file") or source_path)
            if not evidence_source.exists():
                evidence_source = source_path
            contract = evidence_audit.build_contract(story, evidence_source)
            story["evidence_contract"] = contract
            (out_case / "case_inputs.json").write_text(json.dumps({
                "case_id": case_id, "input_mode": input_mode,
                "template": str(template_path), "template_source": template_source,
                "starting_deck": str(starting_path) if starting_path else "",
                "source": str(evidence_source), "audience_keys": audience_keys,
            }, ensure_ascii=False, indent=1), encoding="utf-8")
            adir = out_case / audience_key
            adir.mkdir(parents=True, exist_ok=True)
            deck, meta = build_v2.build(story, template_bytes_for_build,
                                        image=legacy_image, source_text=evidence_source.read_text(encoding="utf-8"),
                                        language=lang, images=images)
            if starting_path:
                for a in meta.get("asset_not_supplied", []):
                    dropped_content.append({"page": a.get("page"), "type": a.get("kind"),
                                            "asset_id": a.get("asset_id"),
                                            "reason": "target template has no usable placeholder or asset unavailable"})
            deck_path = adir / "deck.pptx"
            deck_path.write_bytes(deck)
            (adir / "storyboard.json").write_text(json.dumps(story, ensure_ascii=False, indent=1), encoding="utf-8")
            (adir / "build_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            row = {"case_id": case_id, "audience_key": audience_key, "audience": audience_key,
                   "profile": story.get("profile"), "requested_profile": (story.get("audience") or {}).get("requested_profile"),
                   "role": (story.get("audience") or {}).get("role"),
                   "decision": (story.get("audience") or {}).get("decision"),
                   "language": lang, "language_status": story.get("language_status"),
                   "page_count": len(story["pages"]), "deck": str(deck_path),
                   "template": template_source, "template_chain": meta["template_chain"]["status"],
                   "term_lock": meta["term_lock"]["status"], "style": meta["style"],
                   "source_binding": meta["source_binding"]["status"],
                   "picture_page": meta.get("picture_page"), "picture_pages": meta.get("picture_pages"),
                   "table_pages": meta.get("table_pages"), "chart_sources": meta.get("chart_sources"),
                   "native_table_count": meta.get("native_table_count"),
                   "rendered_asset_pages": meta.get("rendered_asset_pages"),
                   "fit": meta.get("fit"), "input_mode": input_mode}
            if render:
                exp = export_deck.export(str(deck_path), str(adir / "render"), dpi=dpi)
                expect_image = bool(meta.get("picture_page") or meta.get("picture_pages") or meta.get("rendered_asset_pages"))
                ver = verify_export.verify(str(deck_path), exp["pdf"], exp["png_dir"],
                                           len(story["pages"]), dpi=dpi, expect_image=expect_image)
                (adir / "verify_export.json").write_text(json.dumps(ver, ensure_ascii=False, indent=1), encoding="utf-8")
                row.update({"pdf": exp["pdf"], "png_dir": exp["png_dir"],
                            "export_status": ver["status"],
                            "export_checks": {k: v["status"] for k, v in ver["checks"].items()}})
            else:
                row["export_status"] = "not_run"
            evidence = evidence_audit.audit(contract, evidence_source)
            (adir / "evidence_audit.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=1), encoding="utf-8")
            evidence_results.append(evidence)
            row["evidence_pass"] = evidence["pass"]
            row["evidence_status"] = evidence["status"]
            row["status"] = "PASS" if (row["export_status"] == "PASS" and meta["term_lock"]["status"] == "PASS"
                                        and meta["source_binding"]["status"] in ("PASS", "not_checked")
                                        and meta["template_chain"]["status"] == "PASS"
                                        and evidence["pass"]) else "FAIL"
            case_rows.append(row)
            summary["decks"].append(row)
        if render and len(audience_keys) > 1:
            visible = audit_visible.audience_audit(out_case, audiences=tuple(audience_keys))
        else:
            visible = {"status": "SKIPPED_SINGLE_AUDIENCE", "failures": []}
        (out_case / "visible_audit.json").write_text(json.dumps(visible, ensure_ascii=False, indent=1), encoding="utf-8")
        if starting_path:
            old_pages = adapt_deck.read_deck_pages(starting_path.read_bytes())[0]
            old_titles = [str(p.get("title", "")).strip() for p in old_pages]
            out_titles = []
            for ak in audience_keys:
                s = json.loads((out_case / ak / "storyboard.json").read_text(encoding="utf-8"))
                out_titles.append([str(p.get("title", "")).strip() for p in s["pages"]])
            order_ok = bool(out_titles) and all(x == old_titles for x in out_titles)
            order = {"status": "PASS" if order_ok else "FAIL", "mode": "starting_deck",
                     "old_titles": old_titles, "out_titles": out_titles[0] if out_titles else [],
                     "page_count": len(old_pages), "order_preserved": order_ok}
        else:
            order = audit_visible.page_order_audit(out_case, cdir / "case.json", audiences=tuple(audience_keys))
        (out_case / "page_order_audit.json").write_text(json.dumps(order, ensure_ascii=False, indent=1), encoding="utf-8")
        summary["cases"].append({
            "case_id": case_id, "case_dir": str(cdir), "input_mode": input_mode,
            "starting_deck": str(starting_path) if starting_path else "",
            "template_source": template_source, "language": lang,
            "page_count": case_rows[0]["page_count"] if case_rows else 0,
            "audiences": case_rows,
            "visible_audit": visible["status"], "page_order_audit": order["status"],
            "visible_failures": visible.get("failures", []), "dropped_content": dropped_content,
            "notes_filled": notes_filled,
        })
    ok = all(d.get("status") == "PASS" for d in summary["decks"])
    for c in summary["cases"]:
        ok = ok and c["page_order_audit"] == "PASS"
    summary["status"] = "PASS" if ok else "FAIL"
    (out / "result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "run_summary.json").write_text(json.dumps({
        "schema": "pptx-v5-summary/v1", "status": summary["status"],
        "decks": len(summary["decks"]),
        "cases": [{"case_id": c["case_id"], "input_mode": c["input_mode"],
                   "page_count": c["page_count"], "audiences": len(c["audiences"]),
                   "visible_audit": c["visible_audit"], "page_order_audit": c["page_order_audit"],
                   "dropped_content": len(c["dropped_content"])} for c in summary["cases"]],
        "audiences": requested or "case_fixed",
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary


run_case = run


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--audiences", default="")
    ap.add_argument("--language", default="")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--template", default="")
    ap.add_argument("--starting-deck", default="")
    a = ap.parse_args()
    audiences = tuple(x.strip() for x in a.audiences.split(",") if x.strip()) if a.audiences else None
    r = run(a.input, a.output, audiences=audiences, language=(a.language or None),
            dpi=a.dpi, render=not a.no_render, template_arg=a.template,
            starting_deck_arg=a.starting_deck)
    print(json.dumps({"status": r["status"], "decks": len(r["decks"]),
                      "cases": [{"case_id": c["case_id"], "input_mode": c["input_mode"],
                                 "pages": c["page_count"], "audiences": len(c["audiences"]),
                                 "page_order_audit": c["page_order_audit"],
                                 "dropped_content": len(c["dropped_content"])}
                                for c in r["cases"]]}, ensure_ascii=False))
    return 0 if r["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
