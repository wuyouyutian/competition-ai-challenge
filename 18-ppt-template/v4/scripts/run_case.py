#!/usr/bin/env python3
"""Single runtime entry: /input/case.json + template + materials -> /app/output/.

This is the command advertised in SKILL.md.  It keeps all official-case
artifacts under the output directory and runs the same visible/font/content
audits used for the v4 comparison report.
"""
from __future__ import annotations
import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_visible
import bind_assets
import build_v2
import export_deck
import plan_deck
import probe_assets
import verify_export
import verify_template


def _find_case(input_path: Path) -> Path:
    if input_path.is_file():
        return input_path
    c = input_path / "case.json"
    if c.exists():
        return c
    candidates = sorted(input_path.glob("*/case.json"))
    if candidates:
        return candidates[0]
    raise FileNotFoundError(f"case.json not found under {input_path}")


def _find_template(input_dir: Path, case: dict, explicit: str = "") -> Path:
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p
        raise FileNotFoundError(f"template not found: {p}")
    for key in ("template", "template_path", "template_file"):
        val = case.get(key)
        if val:
            p = Path(val)
            if not p.is_absolute():
                p = input_dir / p
            if p.exists():
                return p
    for name in ("template.pptx", "official.pptx"):
        p = input_dir / name
        if p.exists():
            return p
    ppts = sorted(p for p in input_dir.glob("*.pptx") if not p.name.startswith("~$"))
    if ppts:
        return ppts[0]
    raise FileNotFoundError(f"template .pptx not found under {input_dir}")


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


def run(input_path: str, output_path: str, template_arg: str = "", assets_arg: str = "") -> dict:
    inp = Path(input_path).resolve()
    out = Path(output_path).resolve()
    out.mkdir(parents=True, exist_ok=True)
    case_path = _find_case(inp)
    input_dir = inp if inp.is_dir() else inp.parent
    case = json.loads(case_path.read_text(encoding="utf-8"))
    template_path = _find_template(input_dir, case, template_arg)
    # Make relative source paths resolve from the directory holding case.json.
    source_path = Path(case.get("source", ""))
    if not source_path.is_absolute():
        source_path = case_path.parent / source_path
    if not source_path.exists():
        raise FileNotFoundError(f"source not found: {source_path}")

    assets_path = Path(assets_arg) if assets_arg else out / "assets.json"
    if not assets_arg:
        scan = probe_assets.scan([input_dir])
        # The paper/source PDF is evidence, not a table/chart asset.
        src_resolved = str(source_path.resolve())
        scan["assets"] = [a for a in scan.get("assets", [])
                          if str(Path(a.get("path", "")).resolve()) != src_resolved]
        assets_path.write_text(json.dumps(scan, ensure_ascii=False, indent=1), encoding="utf-8")

    story = plan_deck.plan(str(case_path), str(assets_path))
    (out / "storyboard.json").write_text(json.dumps(story, ensure_ascii=False, indent=1), encoding="utf-8")
    images = _load_images(assets_path)
    deck, meta = build_v2.build(story, template_path.read_bytes(), images)
    deck_path = out / "deck.pptx"
    deck_path.write_bytes(deck)
    (out / "build_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    render = out / "render"
    export_deck.export(str(deck_path), str(render), dpi=300)
    expected_assets = sum(
        1 for a in meta.get("assets", [])
        if a.get("status") in ("used", "rendered_asset"))
    verify_t = verify_template.check(
        deck, template_path.read_bytes(),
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
    content = audit_visible.content_audit(story, source_text_path, template_path.read_bytes(),
                                          [p.get("notes", "") for p in story["pages"]])
    (out / "content_audit.json").write_text(json.dumps(content, ensure_ascii=False, indent=1),
                                            encoding="utf-8")
    font = audit_visible.font_audit(deck, template_path.read_bytes())
    (out / "font_audit.json").write_text(json.dumps(font, ensure_ascii=False, indent=1), encoding="utf-8")
    visual = audit_visible.blue_audit(render / "png", str(deck_path))
    (out / "visual_audit.json").write_text(json.dumps(visual, ensure_ascii=False, indent=1), encoding="utf-8")

    status = "PASS"
    if verify_t_payload["status"] != "PASS" or verify_e["status"] != "PASS":
        status = "FAIL"
    if content["failed_pages"] or font["violation_count"]:
        status = "FAIL"
    result = {
        "case_id": story.get("case_id", case.get("case_id")),
        "status": status,
        "input": {"case": str(case_path), "template": str(template_path),
                  "source": str(source_path), "assets": str(assets_path)},
        "outputs": {
            "deck": "deck.pptx", "pdf": "render/deck.pdf", "png_dir": "render/png",
            "storyboard": "storyboard.json", "build_meta": "build_meta.json",
            "content_audit": "content_audit.json", "font_audit": "font_audit.json",
            "visual_audit": "visual_audit.json", "verify_template": "verify_template.json",
            "verify_export": "verify_export.json",
        },
        "page_count": len(story["pages"]),
        "layout_fallback": meta.get("layout_fallback", ""),
        "free_placeholders": meta.get("free_placeholders", []),
        "fallback": meta.get("fallback", []),
        "font_fidelity": {"violations": font["violation_count"],
                          "pages": len(story["pages"])},
        "content_audit": {"pass": content["pass"], "failed_pages": content["failed_pages"],
                          "pages": len(content["pages"])},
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
    a = ap.parse_args()
    r = run(a.input, a.output, a.template, a.assets)
    print(json.dumps({k: r[k] for k in ("case_id", "status", "page_count", "font_fidelity",
                                        "content_audit", "visible_audit", "layout_fallback",
                                        "free_placeholders")}, ensure_ascii=False))
    return 0 if r["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
