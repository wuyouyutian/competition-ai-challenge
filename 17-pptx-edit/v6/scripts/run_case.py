#!/usr/bin/env python3
"""v6 single runtime entry: real-input dual branch + page evidence gate.

Default: process each case with the audience fixed in case.json.
Explicit --audiences mentor,reviewer,peer runs the v4 comparison mode.
If a starting deck exists it is adapted in place (page order, notes, images,
native tables and cached charts); otherwise v6 source-to-deck generation runs
without synthesizing charts and records missing assets honestly.  Per-case
result.json, source hashes/uncertainty and change logs are always written.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import shutil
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
from parse_paper import read_source_text
import diff_pptx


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


def _sha_file(path: str | Path) -> str:
    p = Path(path)
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _first(case: dict, keys, default=None):
    for k in keys:
        if k in case and case[k] not in (None, "", [], {}):
            return case[k]
    return default


def _normalize_case(case: dict, case_dir: Path, out_case: Path) -> dict:
    """Accept the v5 schema and the platform runtime's material/template aliases."""
    c = json.loads(json.dumps(case, ensure_ascii=False))
    c["case_id"] = str(_first(c, ("case_id", "caseId", "id"), "case") or "case")
    c["title"] = str(c.get("title") or c.get("name") or c["case_id"])

    aud = c.get("audience")
    if isinstance(aud, str):
        c["audience"] = {"profile": aud}
    elif not isinstance(aud, dict):
        c["audience"] = {"profile": c.get("audience_profile") or c.get("profile") or "review"}

    cons = c.get("constraints")
    if not isinstance(cons, dict):
        cons = {}
    for k in ("slide_limit", "max_slides", "max_pages", "page_limit", "pages_max", "slide_count"):
        if cons.get("slide_limit") is None and c.get(k) is not None:
            cons["slide_limit"] = c[k]
            break
    for k in ("minutes", "time_minutes", "duration_minutes", "talk_minutes",
              "time_limit_minutes", "time_limit", "duration_min", "time_budget_minutes"):
        if cons.get("minutes") is None and c.get(k) is not None:
            cons["minutes"] = c[k]
            break
    if cons.get("language") is None and c.get("language") is not None:
        cons["language"] = c["language"]
    cons.setdefault("slide_limit", 6)
    cons.setdefault("minutes", 10)
    c["constraints"] = cons

    source_candidates = []
    for key in ("material_path", "material", "source", "paper_path", "input_path"):
        val = c.get(key)
        if isinstance(val, dict):
            val = (val.get("path") or val.get("file") or val.get("source")
                   or val.get("name"))
        if val:
            p = Path(str(val))
            if not p.is_absolute():
                p = (case_dir / p).resolve()
            source_candidates.append((key, p))
    if source_candidates:
        chosen = next((p for _k, p in source_candidates if p.exists()), source_candidates[0][1])
        c["source"] = str(chosen)
        for key in ("material_path", "material", "paper_path", "input_path"):
            if key in c:
                c[key] = str(chosen)
        c["_source_original"] = str(chosen)
    else:
        inline = _first(c, ("material_text", "source_text", "paper_text", "input_text"))
        if inline is not None:
            p = out_case / "source_inline.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(str(inline), encoding="utf-8")
            c["source"] = str(p)
            c["_source_original"] = "inline:material_text"
    for src_key, dst in (("template_pptx", "template"), ("pptx_template", "template"),
                         ("template_path", "template"), ("template_file", "template"),
                         ("starting_pptx", "starting_deck"), ("old_deck", "starting_deck"),
                         ("start_deck", "starting_deck"), ("old_pptx", "starting_deck")):
        if src_key in c and c.get(dst) in (None, ""):
            c[dst] = c[src_key]
    if "output_contract" not in c or not isinstance(c.get("output_contract"), dict):
        c["output_contract"] = c.get("output_contract") if isinstance(c.get("output_contract"), dict) else {}
    return c


def _write_contract(path: Path, case: dict, payload: dict) -> None:
    """Write caller fields at top level while keeping the nested contract."""
    p = path
    p.parent.mkdir(parents=True, exist_ok=True)
    out = dict(payload)
    contract = case.get("output_contract") if isinstance(case.get("output_contract"), dict) else {}
    out["output_contract"] = contract
    for k, v in contract.items():
        if isinstance(k, str) and k not in out:
            out[k] = v
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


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
    try:
        return input_select.find_starting_deck(case_dir, case, template_path)
    except ValueError as exc:
        # A case may provide only a starting deck.  The resolver uses that deck
        # as the visual base too; do not reject the same file for that reason.
        if "same .pptx" in str(exc):
            return input_select.find_starting_deck(case_dir, case, None)
        raise


def run(input_path: str, output_path: str, audiences=None, language: str | None = None,
        dpi: int = 300, render: bool = True, template_arg: str = "",
        starting_deck_arg: str = "") -> dict:
    inp, out = Path(input_path).resolve(), Path(output_path).resolve()
    cases = find_cases(inp)
    if not cases:
        raise RuntimeError(f"no case.json found under {inp}")
    out.mkdir(parents=True, exist_ok=True)
    requested = list(audiences) if audiences else None
    summary = {"schema": "pptx-v6-run/v1", "input": str(inp), "output": str(out),
               "audiences": requested or "case_fixed", "cases": [], "decks": []}
    case_contracts = []
    for cdir in cases:
        raw_case = json.loads((cdir / "case.json").read_text(encoding="utf-8"))
        probe = _normalize_case(raw_case, cdir, out / str(raw_case.get("case_id") or raw_case.get("caseId") or "case"))
        case_id = probe["case_id"]
        out_case = out / case_id
        out_case.mkdir(parents=True, exist_ok=True)
        case = _normalize_case(raw_case, cdir, out_case)
        norm_path = out_case / "case_normalized.json"
        norm_path.write_text(json.dumps(case, ensure_ascii=False, indent=1), encoding="utf-8")
        lang = normalize_language(language if language is not None else case["constraints"].get("language", "zh"))
        source_path = Path(case["source"])
        if not source_path.exists():
            raise FileNotFoundError(f"source not found: {source_path}")
        template_path, template_source, _ttype = _resolve_template(cdir, case, out_case, template_arg)
        template_bytes = template_path.read_bytes()
        starting_path = _resolve_starting(cdir, case, template_path, starting_deck_arg)
        # If the resolved template is only a starting deck, keep it as floor.
        audience_keys = _audience_keys(case, requested)
        case_rows, dropped_content, notes_filled, evidence_results = [], [], [], []
        uncertainty, missing = [], []
        input_mode = "starting_deck" if starting_path else "source_generate"
        if str(template_source).startswith("generated"):
            uncertainty.append("template was generated by make_template.py; no organizer template was available")
        if source_path.suffix.lower() in (".pdf", ".docx"):
            uncertainty.append(f"source text extracted from {source_path.suffix.lower()} via read_source_text; "
                               "line numbers refer to extracted text")
        if starting_path and str(template_path) == str(starting_path):
            uncertainty.append("only starting_deck was given; it is reused as the visual template")
        for audience_key in audience_keys:
            legacy_image = None
            images = {}
            old_bytes = starting_path.read_bytes() if starting_path else None
            if starting_path:
                old_bytes = starting_path.read_bytes()
                story, images, dropped, adapt_meta = adapt_deck.prepare(
                    old_bytes, template_bytes, source_path, case, norm_path,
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
                story = plan_deck.plan(str(norm_path), audience_key, lang)
                images = {}
                story["input_mode"] = "source_generate"
                story["starting_deck"] = ""
                legacy_image = None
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
                "source": str(evidence_source), "source_original": case.get("_source_original", str(source_path)),
                "audience_keys": audience_keys,
            }, ensure_ascii=False, indent=1), encoding="utf-8")
            adir = out_case / audience_key
            adir.mkdir(parents=True, exist_ok=True)
            deck, meta = build_v2.build(story, template_bytes_for_build,
                                        image=legacy_image, source_text=read_source_text(str(evidence_source)),
                                        language=lang, images=images)
            if starting_path:
                for a in meta.get("asset_not_supplied", []):
                    dropped_content.append({"page": a.get("page"), "type": a.get("kind"),
                                            "asset_id": a.get("asset_id"),
                                            "reason": "target template has no usable placeholder or asset unavailable"})
            if not starting_path and meta.get("picture_status") in ("picture_not_available", "asset_not_supplied"):
                missing.append({"field": "picture/chart",
                                "reason": meta.get("picture_status"),
                                "detail": "no source-bound image/chart data supplied"})
            deck_path = adir / "deck.pptx"
            deck_path.write_bytes(deck)
            (adir / "storyboard.json").write_text(json.dumps(story, ensure_ascii=False, indent=1), encoding="utf-8")
            (adir / "build_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            row = {"case_id": case_id, "audience_key": audience_key, "audience": audience_key,
                   "profile": story.get("profile"), "requested_profile": (story.get("audience") or {}).get("requested_profile"),
                   "role": (story.get("audience") or {}).get("role"),
                   "decision": (story.get("audience") or {}).get("decision"),
                   "language": lang, "language_status": story.get("language_status"),
                   "source_file": str(evidence_source),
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
            diff_info = None
            if starting_path:
                try:
                    diff_info = diff_pptx.diff_decks(
                        old_bytes, deck, declared_pages=list(range(1, len(story["pages"]) + 1)))
                except Exception as exc:  # noqa: BLE001
                    diff_info = {"error": str(exc)[:200]}
            change_log = {
                "case_id": case_id,
                "challenge_id": "ppt-6ad93034",
                "audience_key": audience_key,
                "input_mode": input_mode,
                "template": str(template_path),
                "template_sha256": _sha_file(template_path),
                "template_source": template_source,
                "starting_deck": str(starting_path) if starting_path else None,
                "starting_deck_sha256": _sha_file(starting_path) if starting_path else None,
                "source_original": case.get("_source_original", str(source_path)),
                "source_used": str(evidence_source),
                "source_sha256": _sha_file(evidence_source),
                "source_extraction": evidence_source.suffix.lower().lstrip(".") or "text",
                "language": lang,
                "page_count": len(story["pages"]),
                "deck_sha256": _sha_bytes(deck),
                "deck_bytes": len(deck),
                "dropped_content": dropped_content,
                "notes_filled": notes_filled,
                "diff": diff_info,
                "artifacts": {
                    "deck": str(deck_path),
                    "pdf": row.get("pdf"),
                    "png_dir": row.get("png_dir"),
                    "storyboard": str(adir / "storyboard.json"),
                    "evidence_audit": str(adir / "evidence_audit.json"),
                },
            }
            (adir / "change_log.json").write_text(json.dumps(change_log, ensure_ascii=False, indent=1), encoding="utf-8")
            row["change_log"] = str(adir / "change_log.json")
            row["diff"] = diff_info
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
            order = audit_visible.page_order_audit(out_case, norm_path, audiences=tuple(audience_keys))
        (out_case / "page_order_audit.json").write_text(json.dumps(order, ensure_ascii=False, indent=1), encoding="utf-8")
        case_ok = (bool(case_rows) and all(r["status"] == "PASS" for r in case_rows)
                   and order["status"] == "PASS"
                   and (visible["status"] in ("PASS", "SKIPPED_SINGLE_AUDIENCE")))
        for d in dropped_content:
            missing.append({"field": f"dropped:{d.get('page')}:{d.get('type')}",
                            "reason": d.get("reason", ""), "detail": d})
        for nf in notes_filled:
            uncertainty.append(f"notes filled: page {nf.get('page')} ({nf.get('reason', '')})")
        if any(r.get("language_status") == "fallback_source_en_missing" for r in case_rows):
            uncertainty.append("English requested but source_en.md missing; source text was used")
        uncertainty = list(dict.fromkeys(uncertainty))
        missing = list({json.dumps(x, ensure_ascii=False, sort_keys=True): x
                        for x in missing}.values())
        try:
            source_text_for_result = read_source_text(str(source_path))
        except Exception:
            source_text_for_result = ""
        sources = [
            {"type": "case_json", "path": str(cdir / "case.json"),
             "sha256": _sha_file(cdir / "case.json")},
            {"type": "material", "path": str(source_path),
             "sha256": _sha_file(source_path),
             "extraction": source_path.suffix.lower().lstrip(".") or "text",
             "text_sha256": _sha_bytes(source_text_for_result.encode("utf-8")),
             "lines": len(source_text_for_result.splitlines()),
             "original": case.get("_source_original")},
            {"type": "template", "path": str(template_path),
             "sha256": _sha_file(template_path), "source": template_source},
            {"type": "case_normalized", "path": str(norm_path),
             "sha256": _sha_file(norm_path)},
        ]
        if starting_path:
            sources.append({"type": "starting_deck", "path": str(starting_path),
                            "sha256": _sha_file(starting_path)})
        if case_rows and Path(case_rows[0].get("source_file", str(source_path))) != source_path:
            used_source = Path(case_rows[0]["source_file"])
            if used_source.exists():
                sources.append({"type": "material_used", "path": str(used_source),
                                "sha256": _sha_file(used_source),
                                "text_sha256": _sha_bytes(read_source_text(str(used_source)).encode("utf-8"))})
        decks = []
        for r in case_rows:
            deck_rel = str(Path(r["deck"]).relative_to(out_case))
            pdf_rel = (str(Path(r["pdf"]).relative_to(out_case))
                       if r.get("pdf") and Path(r["pdf"]).exists() else None)
            png_dir = Path(r["png_dir"]) if r.get("png_dir") else None
            png_files = sorted(png_dir.glob("*.png")) if png_dir and png_dir.exists() else []
            png_rel = (str(png_files[0].relative_to(out_case)) if png_files else None)
            decks.append({"audience_key": r["audience_key"], "deck": deck_rel,
                          "pdf": pdf_rel, "preview_png": png_rel,
                          "export_status": r.get("export_status")})
        case_change = {
            "case_id": case_id,
            "challenge_id": "ppt-6ad93034",
            "input_mode": input_mode,
            "template": str(template_path),
            "template_sha256": _sha_file(template_path),
            "template_source": template_source,
            "starting_deck": str(starting_path) if starting_path else None,
            "starting_deck_sha256": _sha_file(starting_path) if starting_path else None,
            "source": str(source_path),
            "source_extraction": source_path.suffix.lower().lstrip(".") or "text",
            "audiences": [{"audience_key": r["audience_key"],
                           "change_log": r.get("change_log"), "diff": r.get("diff")}
                          for r in case_rows],
            "dropped_content": dropped_content,
            "notes_filled": notes_filled,
        }
        (out_case / "change_log.json").write_text(json.dumps(case_change, ensure_ascii=False, indent=1), encoding="utf-8")
        case_result = {
            "case_id": case_id,
            "status": "ok" if case_ok else "partial",
            "challenge_id": "ppt-6ad93034",
            "run_status": "PASS" if case_ok else "FAIL",
            "sources": sources,
            "uncertainty": uncertainty,
            "missing": missing,
            "output_contract": case.get("output_contract") or {},
            "context": {
                "input_mode": input_mode,
                "language": lang,
                "audience_keys": list(audience_keys),
                "slide_limit": case["constraints"].get("slide_limit"),
                "minutes": case["constraints"].get("minutes"),
                "source_extraction": source_path.suffix.lower().lstrip(".") or "text",
                "template_source": template_source,
                "starting_deck": str(starting_path) if starting_path else None,
            },
            "artifacts": {
                "decks": decks,
                "change_log": str(out_case / "change_log.json"),
                "case_inputs": str(out_case / "case_inputs.json"),
                "source_raw": str(source_path),
            },
            "checks": {
                "page_order_audit": order,
                "visible_audit": visible,
                "decks": [{"audience_key": r["audience_key"], "status": r["status"],
                           "export_status": r.get("export_status"),
                           "evidence_status": r.get("evidence_status"),
                           "template_chain": r.get("template_chain"),
                           "source_binding": r.get("source_binding")} for r in case_rows],
            },
        }
        _write_contract(out_case / "result.json", case, case_result)
        case_contracts.append(case_result)
        summary["cases"].append({
            "case_id": case_id, "case_dir": str(cdir), "input_mode": input_mode,
            "starting_deck": str(starting_path) if starting_path else "",
            "template_source": template_source, "language": lang,
            "page_count": case_rows[0]["page_count"] if case_rows else 0,
            "audiences": case_rows,
            "visible_audit": visible["status"], "page_order_audit": order["status"],
            "visible_failures": visible.get("failures", []), "dropped_content": dropped_content,
            "notes_filled": notes_filled,
            "result_path": str(out_case / "result.json"),
            "contract_status": "ok" if case_ok else "partial",
            "sources": sources, "uncertainty": uncertainty, "missing": missing,
        })
    ok = all(d.get("status") == "PASS" for d in summary["decks"])
    for c in summary["cases"]:
        ok = ok and c["page_order_audit"] == "PASS" and c.get("contract_status") == "ok"
    summary["status"] = "PASS" if ok else "FAIL"
    root_sources, root_unc, root_missing = [], [], []
    for c in case_contracts:
        root_sources.extend(c.get("sources", []))
        root_unc.extend(c.get("uncertainty", []))
        root_missing.extend(c.get("missing", []))
    root_contract = dict(summary)
    root_contract.update({
        "schema": "pptx-v6-result/v1",
        "status": "ok" if summary["status"] == "PASS" else "partial",
        "run_status": summary["status"],
        "challenge_id": "ppt-6ad93034",
        "sources": root_sources,
        "uncertainty": root_unc,
        "missing": root_missing,
        "output_contract": (case_contracts[0].get("output_contract") if len(case_contracts) == 1 else {}),
    })
    root_artifacts = {"cases": [str(out / c["case_id"] / "result.json") for c in summary["cases"]]}
    single_deck = None
    if len(summary["decks"]) == 1:
        r0 = summary["decks"][0]
        deck_p = Path(r0["deck"])
        if deck_p.exists():
            root_deck = out / "deck.pptx"
            shutil.copy2(deck_p, root_deck)
            single_deck = str(root_deck)
            root_artifacts["deck"] = single_deck
            adir = deck_p.parent
            for src_name, dst_name in (("storyboard.json", "storyboard.json"),
                                       ("build_meta.json", "build_meta.json"),
                                       ("change_log.json", "change_log.json")):
                if (adir / src_name).exists():
                    shutil.copy2(adir / src_name, out / dst_name)
                    root_artifacts[dst_name.replace(".json", "")] = str(out / dst_name)
        if r0.get("pdf") and Path(r0["pdf"]).exists():
            shutil.copy2(r0["pdf"], out / "preview.pdf")
            root_artifacts["preview_pdf"] = str(out / "preview.pdf")
        png_dir = Path(r0["png_dir"]) if r0.get("png_dir") else None
        pngs = sorted(png_dir.glob("*.png")) if png_dir and png_dir.exists() else []
        if pngs:
            shutil.copy2(pngs[0], out / "preview.png")
            root_artifacts["preview_png"] = str(out / "preview.png")
    root_contract["artifacts_root"] = root_artifacts
    if len(case_contracts) == 1:
        root_contract["case_id"] = case_contracts[0]["case_id"]
        root_contract["id"] = case_contracts[0]["case_id"]
        root_contract["context"] = case_contracts[0].get("context", {})
        root_contract["checks"] = case_contracts[0].get("checks", {})
        root_contract["artifacts"] = case_contracts[0].get("artifacts", {})
    else:
        root_contract["cases"] = [c.get("case_id") for c in case_contracts]
    _write_contract(out / "result.json", {"output_contract": root_contract.get("output_contract", {})}, root_contract)
    (out / "run_summary.json").write_text(json.dumps({
        "schema": "pptx-v6-summary/v1", "status": summary["status"],
        "decks": len(summary["decks"]),
        "cases": [{"case_id": c["case_id"], "input_mode": c["input_mode"],
                   "page_count": c["page_count"], "audiences": len(c["audiences"]),
                   "visible_audit": c["visible_audit"], "page_order_audit": c["page_order_audit"],
                   "dropped_content": len(c["dropped_content"])} for c in summary["cases"]],
        "audiences": requested or "case_fixed",
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary


run_case = run


def _failure_report(input_path: str, output_path: str, exc: Exception) -> dict:
    """Write an honest partial contract when a case cannot be completed."""
    inp, out = Path(input_path).resolve(), Path(output_path).resolve()
    out.mkdir(parents=True, exist_ok=True)
    try:
        cases = find_cases(inp)
    except Exception:
        cases = []
    message = f"{type(exc).__name__}: {str(exc)[:500]}"
    records, all_sources = [], []
    for cdir in cases:
        try:
            raw = json.loads((cdir / "case.json").read_text(encoding="utf-8"))
        except Exception:
            raw = {}
        cid = str(raw.get("case_id") or raw.get("caseId") or raw.get("id") or "case")
        out_case = out / cid
        out_case.mkdir(parents=True, exist_ok=True)
        try:
            case = _normalize_case(raw, cdir, out_case)
        except Exception:
            case = raw
        sources = [{"type": "case_json", "path": str(cdir / "case.json")}]
        if (cdir / "case.json").exists():
            sources[0]["sha256"] = _sha_file(cdir / "case.json")
        source_val = case.get("source")
        if source_val:
            sp = Path(str(source_val))
            if sp.exists():
                sources.append({"type": "material", "path": str(sp),
                                "sha256": _sha_file(sp),
                                "extraction": sp.suffix.lower().lstrip(".") or "text"})
        per = {
            "case_id": cid,
            "status": "partial",
            "challenge_id": "ppt-6ad93034",
            "run_status": "FAIL",
            "sources": sources,
            "uncertainty": [message],
            "missing": [{"field": "runtime", "reason": message}],
            "output_contract": (case.get("output_contract") if isinstance(case.get("output_contract"), dict) else {}),
            "artifacts": {"partial": True, "output_dir": str(out_case)},
            "checks": {"runtime": {"status": "FAIL", "message": message}},
        }
        _write_contract(out_case / "result.json", {"output_contract": per["output_contract"]}, per)
        records.append(per)
        all_sources.extend(sources)
    if not records:
        cid = str((inp / "case.json").exists() and "case" or "unknown")
        records.append({"case_id": cid, "status": "partial", "run_status": "FAIL",
                        "sources": [], "uncertainty": [message],
                        "missing": [{"field": "runtime", "reason": message}],
                        "output_contract": {}})
        all_sources = []
    root = {
        "schema": "pptx-v6-result/v1",
        "status": "partial",
        "run_status": "FAIL",
        "challenge_id": "ppt-6ad93034",
        "case_id": records[0]["case_id"] if len(records) == 1 else None,
        "sources": all_sources,
        "uncertainty": [message],
        "missing": [{"field": "runtime", "reason": message}],
        "output_contract": records[0].get("output_contract", {}) if len(records) == 1 else {},
        "artifacts_root": {"cases": [str(out / r["case_id"] / "result.json") for r in records]},
        "cases": [r["case_id"] for r in records],
    }
    _write_contract(out / "result.json", {"output_contract": root["output_contract"]}, root)
    (out / "run_summary.json").write_text(json.dumps({
        "schema": "pptx-v6-summary/v1", "status": "FAIL", "error": message,
        "cases": [{"case_id": r["case_id"]} for r in records],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return root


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
    try:
        r = run(a.input, a.output, audiences=audiences, language=(a.language or None),
                dpi=a.dpi, render=not a.no_render, template_arg=a.template,
                starting_deck_arg=a.starting_deck)
    except Exception as exc:  # keep a structured partial result for the caller
        r = _failure_report(a.input, a.output, exc)
        print(json.dumps({"status": r["status"], "run_status": "FAIL",
                          "error": f"{type(exc).__name__}: {str(exc)[:300]}",
                          "cases": [c for c in r.get("cases", [])]}, ensure_ascii=False))
        return 1
    print(json.dumps({"status": r["status"], "decks": len(r["decks"]),
                      "cases": [{"case_id": c["case_id"], "input_mode": c["input_mode"],
                                 "pages": c["page_count"], "audiences": len(c["audiences"]),
                                 "page_order_audit": c["page_order_audit"],
                                 "dropped_content": len(c["dropped_content"])}
                                for c in r["cases"]]}, ensure_ascii=False))
    return 0 if r["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
