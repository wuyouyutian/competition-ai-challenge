#!/usr/bin/env python3
"""Probe three input shapes and verify auto table/chart/image routing."""
from __future__ import annotations
import io, json, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT.parent / "v3-runtime" / "probe"
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "examples"))
import bind_assets, build_v2, export_deck, make_template, plan_deck, probe_assets, verify_export, verify_template  # noqa: E402

CASE = ROOT / "examples" / "lab_7min" / "case.json"


def fixture(name: str, with_csv: bool, with_png: bool) -> dict:
    d = OUT / name
    if d.exists():
        shutil.rmtree(d)
    (d / "input").mkdir(parents=True)
    if with_csv:
        (d / "input" / "measure.csv").write_text(
            "组别,测量值,备注\nControl,28.4,基线\n阻断组,17.1,处理\n", encoding="utf-8")
    if with_png:
        from PIL import Image
        Image.new("RGB", (160, 90), (30, 80, 120)).save(d / "input" / "figure.png")
    assets = probe_assets.scan([d / "input"])
    (d / "assets.json").write_text(json.dumps(assets, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"dir": d, "assets": assets, "manifest": d / "assets.json"}


def run(name: str, with_csv: bool, with_png: bool, case_path: Path = CASE) -> dict:
    f = fixture(name, with_csv, with_png)
    d = f["dir"]
    story = plan_deck.plan(str(case_path), str(f["manifest"]))
    (d / "storyboard.json").write_text(json.dumps(story, ensure_ascii=False, indent=1), encoding="utf-8")
    template = d / "template.pptx"
    make_template.main(str(template))
    assets = bind_assets.load(f["manifest"])
    images = {k: v["bytes"] for k, v in assets.items() if v["kind"] == "image"}
    deck, meta = build_v2.build(story, template.read_bytes(), images)
    (d / "deck.pptx").write_bytes(deck)
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    exp = export_deck.export(str(d / "deck.pptx"), str(d / "render"))
    # Expected image count comes from the input story/asset kinds, not builder metadata.
    expected = sum(1 for p in story["pages"]
                   if p.get("asset_id") and p.get("asset_kind") in ("image", "chart", "chart_data"))
    checks = verify_export.verify(str(d / "deck.pptx"), exp["_abs"]["pdf"], exp["_abs"]["png_dir"],
                                  story["page_count"], expect_image=expected > 0)
    tcheck = verify_template.check(deck, template.read_bytes(), pdf_path=exp["_abs"]["pdf"], expected_assets=expected)
    kinds = sorted(a["kind"] for a in f["assets"]["assets"])
    return {"name": name, "input": {"csv": with_csv, "png": with_png},
            "assets_json": str(f["manifest"]), "asset_kinds": kinds,
            "asset_count": len(f["assets"]["assets"]),
            "assets": [{k: a.get(k) for k in ("asset_id", "kind", "path", "columns", "labels", "values", "confidence", "basis")}
                       for a in f["assets"]["assets"]],
            "bindings": story.get("bindings"), "page_map": meta["page_map"],
            "table_pages": meta["table_pages"], "rendered_asset_pages": meta["rendered_asset_pages"],
            "picture_pages": meta["picture_pages"], "native_table_count": meta["native_table_count"],
            "rendered_asset_count": meta["rendered_asset_count"], "chart_sources": meta["chart_sources"],
            "export": checks, "template_checks": tcheck,
            "expected_assets": expected,
            "artifacts": {"dir": str(d), "deck": str(d / "deck.pptx"), "pdf": exp["_abs"]["pdf"],
                          "png_dir": exp["_abs"]["png_dir"]},
            "ok": (checks["status"] == "PASS" and len(tcheck) == 12
                   and all(c["status"] == "pass" for c in tcheck))}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    csv = run("csv_only", True, False)
    png = run("png_only", False, True)
    both = run("csv_png", True, True, ROOT / "examples" / "defense_12min" / "case.json")
    csv["ok"] = csv["ok"] and csv["asset_kinds"] == ["chart_data", "table"]
    csv["ok"] = csv["ok"] and csv["native_table_count"] == 1 and csv["rendered_asset_count"] == 1
    csv["ok"] = csv["ok"] and csv["table_pages"] == [3] and csv["rendered_asset_pages"] == [4]
    png["ok"] = png["ok"] and png["asset_kinds"] == ["image"]
    png["ok"] = png["ok"] and png["picture_pages"] == [3] and png["native_table_count"] == 0 and png["rendered_asset_count"] == 0
    both["ok"] = both["ok"] and both["asset_kinds"] == ["chart_data", "image", "table"]
    both["ok"] = both["ok"] and both["native_table_count"] == 1 and both["rendered_asset_count"] == 1
    both["ok"] = both["ok"] and both["picture_pages"] == [4] and both["table_pages"] == [5] and both["rendered_asset_pages"] == [6]
    report = {"schema": "assets-probe-e2e/v1", "cases": {"csv_only": csv, "png_only": png, "csv_png": both}}
    report["ok"] = all(x["ok"] for x in report["cases"].values())
    (HERE / "probe_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in report["cases"].items():
        print(k, v["asset_kinds"], "table", v["table_pages"], "chart", v["rendered_asset_pages"],
              "pics", v["picture_pages"], "export", v["export"]["status"], "tpl", sum(c["status"] == "pass" for c in v["template_checks"]), "/12", "OK" if v["ok"] else "FAIL")
    print("ALL", "PASS" if report["ok"] else "FAIL")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
