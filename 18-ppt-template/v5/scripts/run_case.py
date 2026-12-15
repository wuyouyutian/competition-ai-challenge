#!/usr/bin/env python3
"""v5 single runtime entry: real input dual branch + evidence gate + visible gate.

- existing starting deck (case.starting_deck/old_deck or structural detection)
  -> preserve page order/text/notes/images/tables/charts, adapt to template
- otherwise -> v4 source-to-deck branch
Both branches write deck.pptx, PDF, 300-dpi PNG, notes and audits under output.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adapt_deck
import audit_visible
import bind_assets
import build_v2
import evidence_audit
import export_deck
import input_select
import plan_deck
import probe_assets
import verify_export
import verify_template


def _find_case(input_path: Path) -> Path:
    return input_select.find_case(input_path)


def _find_template(input_dir: Path, case: dict, explicit: str = "") -> Path:
    # Delegates to input_select: no arbitrary first-.pptx fallback.
    return input_select.find_template(input_dir, case, explicit)


def _find_starting_deck(input_dir: Path, case: dict, template: Path | None) -> Path | None:
    return input_select.find_starting_deck(input_dir, case, template)


def _load_images(assets_path: Path) -> dict[str, bytes]:
    raw = json.loads(assets_path.read_text(encoding="utf-8"))
    base = assets_path.parent
    out = {}
    for x in raw.get("assets", []):
        p = Path(x["path"])
        if not p.is_absolute():
            p = base / p
        if p.exists() and x.get("kind") == "image":
            out[x["asset_id"]] = p.read_bytes()
    return out


def _sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def run(input_path: str, output_path: str, template_arg: str = "",
        assets_arg: str = "", starting_deck_arg: str = "") -> dict:
    inp = Path(input_path).resolve()
    out = Path(output_path).resolve()
    out.mkdir(parents=True, exist_ok=True)
    case_path = _find_case(inp)
    input_dir = inp if inp.is_dir() else inp.parent
    case = json.loads(case_path.read_text(encoding="utf-8"))
    template_path = _find_template(input_dir, case, template_arg)
    template_bytes = template_path.read_bytes()

    if starting_deck_arg:
        p = Path(starting_deck_arg)
        if not p.is_absolute():
            p = input_dir / p
        if not p.exists():
            raise FileNotFoundError(f"starting deck not found: {starting_deck_arg}")
        starting_path = p
    else:
        starting_path = _find_starting_deck(input_dir, case, template_path)

    source_path = Path(case.get("source", ""))
    if not source_path.is_absolute():
        source_path = case_path.parent / source_path
    if not source_path.exists():
        raise FileNotFoundError(f"source not found: {source_path}")

    inputs = {
        "case": str(case_path), "template": str(template_path),
        "source": str(source_path), "assets": "",
        "starting_deck": str(starting_path) if starting_path else "",
        "template_sha256": _sha_bytes(template_bytes),
        "source_sha256": evidence_audit.source_info(source_path)[2],
        "starting_deck_sha256": _sha_bytes(starting_path.read_bytes()) if starting_path else "",
    }
    dropped_content = []
    adapt_meta = {}
    if starting_path:
        input_mode = "starting_deck"
        old_bytes = starting_path.read_bytes()
        story, images, dropped_content, adapt_meta = adapt_deck.prepare(
            old_bytes, template_bytes, str(source_path), case)
    else:
        input_mode = "source_generate"
        assets_path = Path(assets_arg) if assets_arg else out / "assets.json"
        if not assets_arg:
            scan = probe_assets.scan([input_dir])
            src_resolved = str(source_path.resolve())
            scan["assets"] = [a for a in scan.get("assets", [])
                              if str(Path(a.get("path", "")).resolve()) != src_resolved]
            assets_path.write_text(json.dumps(scan, ensure_ascii=False, indent=1), encoding="utf-8")
        inputs["assets"] = str(assets_path)
        story = plan_deck.plan(str(case_path), str(assets_path))
        story["input_mode"] = "source_generate"
        images = _load_images(assets_path)

    story["case_id"] = story.get("case_id") or case.get("case_id")
    story["input_provenance"] = inputs
    contract = evidence_audit.build_contract(story, source_path)
    story["evidence_contract"] = contract
    # Make v4 content_audit consume the validated line anchors as well (kept
    # separately below as the stricter evidence gate).
    for p, cp in zip(story.get("pages", []), contract.get("pages", [])):
        if cp.get("claim", {}).get("line"):
            p["source_locator"] = f"line:{cp['claim']['line']}"
            p["one_sentence_claim"] = cp["claim"]["text"]
        p["evidence_refs"] = [
            {"id": r.get("id"), "type": r.get("type"),
             "locator": f"line:{r.get('line')}", "quote": r.get("quote")}
            for r in cp.get("refs", []) if r.get("id")
        ]
    (out / "storyboard.json").write_text(json.dumps(story, ensure_ascii=False, indent=1), encoding="utf-8")

    deck, meta = build_v2.build(story, template_bytes, images)
    if starting_path:
        # Record template-capacity losses too, not just old-deck extraction
        # conflicts: a target without pic/tbl/chart must not silently lose one.
        for a in meta.get("assets", []):
            if a.get("status") == "asset_not_supplied":
                dropped_content.append({
                    "page": a.get("page"), "type": a.get("kind"),
                    "asset_id": a.get("asset_id"),
                    "reason": "target template has no usable placeholder or asset unavailable",
                })
    deck_path = out / "deck.pptx"
    deck_path.write_bytes(deck)
    (out / "build_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    render = out / "render"
    export_deck.export(str(deck_path), str(render), dpi=300)
    expected_assets = sum(
        1 for a in meta.get("assets", [])
        if a.get("status") in ("used", "rendered_asset"))
    verify_t = verify_template.check(
        deck, template_bytes,
        pdf_path=str(render / "deck.pdf"), expected_assets=expected_assets)
    verify_t_payload = {"status": "PASS" if all(c["status"] == "pass" for c in verify_t) else "FAIL",
                        "checks": verify_t}
    (out / "verify_template.json").write_text(json.dumps(verify_t_payload, ensure_ascii=False, indent=1),
                                              encoding="utf-8")
    verify_e = verify_export.verify(str(deck_path), str(render / "deck.pdf"),
                                    str(render / "png"), len(story["pages"]),
                                    dpi=300, expect_image=expected_assets > 0)
    (out / "verify_export.json").write_text(json.dumps(verify_e, ensure_ascii=False, indent=1),
                                            encoding="utf-8")

    source_text_path = str(source_path)
    content = audit_visible.content_audit(story, source_text_path, template_bytes,
                                          [p.get("notes", "") for p in story["pages"]])
    evidence = evidence_audit.audit(contract, source_text_path)
    (out / "evidence_audit.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=1),
                                             encoding="utf-8")
    content["evidence_pass"] = evidence["pass"]
    content["evidence_failed_checks"] = {k: len(v) for k, v in evidence["failures"].items() if v}
    content["evidence_contract"] = contract
    content["evidence_audit"] = {
        "status": evidence["status"], "pass": evidence["pass"],
        "check_ids": evidence["check_ids"], "failed_pages": evidence["failed_pages"],
        "failed_checks": content["evidence_failed_checks"],
    }
    content["legacy_pass"] = content["pass"]
    content["pass"] = bool(content["pass"] and evidence["pass"])
    (out / "content_audit.json").write_text(json.dumps(content, ensure_ascii=False, indent=1),
                                            encoding="utf-8")

    font = audit_visible.font_audit(deck, template_bytes)
    (out / "font_audit.json").write_text(json.dumps(font, ensure_ascii=False, indent=1), encoding="utf-8")
    visual = audit_visible.blue_audit(render / "png", str(deck_path))
    (out / "visual_audit.json").write_text(json.dumps(visual, ensure_ascii=False, indent=1), encoding="utf-8")

    status = "PASS"
    if verify_t_payload["status"] != "PASS" or verify_e["status"] != "PASS":
        status = "FAIL"
    if not content["pass"] or font["violation_count"]:
        status = "FAIL"
    if visual["placeholder_blue_pixels"] != 0:
        status = "FAIL"
    result = {
        "case_id": story.get("case_id", case.get("case_id")),
        "status": status,
        "input_mode": input_mode,
        "input": inputs,
        "outputs": {
            "deck": "deck.pptx", "pdf": "render/deck.pdf", "png_dir": "render/png",
            "storyboard": "storyboard.json", "build_meta": "build_meta.json",
            "content_audit": "content_audit.json", "evidence_audit": "evidence_audit.json",
            "font_audit": "font_audit.json", "visual_audit": "visual_audit.json",
            "verify_template": "verify_template.json", "verify_export": "verify_export.json",
        },
        "page_count": len(story["pages"]),
        "starting_deck": str(starting_path) if starting_path else "",
        "dropped_content": dropped_content,
        "notes_filled": adapt_meta.get("notes_filled", []),
        "layout_fallback": meta.get("layout_fallback", ""),
        "free_placeholders": meta.get("free_placeholders", []),
        "fallback": meta.get("fallback", []),
        "font_fidelity": {"violations": font["violation_count"],
                          "pages": len(story["pages"])},
        "content_audit": {"pass": content["pass"], "legacy_pass": content["legacy_pass"],
                          "failed_pages": content["failed_pages"],
                          "evidence_pass": evidence["pass"],
                          "evidence_failed_checks": content["evidence_failed_checks"],
                          "pages": len(content["pages"])},
        "evidence_audit": {
            "status": evidence["status"], "pass": evidence["pass"],
            "failed_pages": evidence["failed_pages"],
            "check_ids": evidence["check_ids"],
            "failed_checks": {k: len(v) for k, v in evidence["failures"].items() if v},
            "source_sha256": evidence["source_sha256"],
        },
        "visible_audit": {"blue_pixels": visual["total_blue_pixels"],
                          "placeholder_blue_pixels": visual["placeholder_blue_pixels"],
                          "pages_with_blue": visual["pages_with_blue"],
                          "pages_with_placeholder_blue": visual["pages_with_placeholder_blue"],
                          "font_violations": font["violation_count"]},
        "verify_template": {"status": verify_t_payload["status"],
                            "checks": {c["id"]: c["status"] for c in verify_t}},
        "verify_export": {"status": verify_e["status"],
                          "checks": {k: v["status"] for k, v in verify_e["checks"].items()}},
    }
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--template", default="")
    ap.add_argument("--assets", default="")
    ap.add_argument("--starting-deck", default="")
    a = ap.parse_args()
    r = run(a.input, a.output, a.template, a.assets, a.starting_deck)
    print(json.dumps({k: r[k] for k in ("case_id", "status", "input_mode", "page_count",
                                        "font_fidelity", "content_audit", "visible_audit",
                                        "dropped_content", "layout_fallback",
                                        "free_placeholders")}, ensure_ascii=False))
    return 0 if r["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
