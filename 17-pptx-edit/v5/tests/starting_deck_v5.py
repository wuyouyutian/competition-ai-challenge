#!/usr/bin/env python3
"""Starting-deck fixture acceptance: single fixed audience, page order, notes,
image, native table, cached chart, dropped_content and export."""
from __future__ import annotations
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(HERE))
import adapt_deck
import fixtures_v5
import run_case


def main() -> int:
    td = Path("/tmp/v5-starting-deck-test")
    if td.exists():
        shutil.rmtree(td)
    inp, out = td / "input", td / "output"
    fixtures_v5.make_input("review_5min", inp, starting_deck=True)
    r = run_case.run(str(inp), str(out), dpi=100, render=True)
    c = r["cases"][0]
    d = r["decks"][0]
    old_pages, old_meta = adapt_deck.read_deck_pages((inp / "starting_deck.pptx").read_bytes())
    story = json.loads((out / "review-5min" / "review" / "storyboard.json").read_text(encoding="utf-8"))
    meta = json.loads((out / "review-5min" / "review" / "build_meta.json").read_text(encoding="utf-8"))
    order = json.loads((out / "review-5min" / "page_order_audit.json").read_text(encoding="utf-8"))
    old_notes = [p.get("notes", "") for p in old_pages]
    out_notes = [p.get("notes", "") for p in story["pages"]]
    deck = out / "review-5min" / "review" / "deck.pptx"
    with zipfile.ZipFile(deck) as z:
        names = z.namelist()
        native_tables = sum(z.read(n).count(b"<a:tbl>") for n in names if n.startswith("ppt/slides/slide"))
        media = sorted(n for n in names if n.startswith("ppt/media/"))
        notes_count = sum(1 for n in names if n.startswith("ppt/notesSlides/notesSlide") and n.endswith(".xml"))
    chart_pages = [p["page"] for p in story["pages"] if p.get("chart")]
    table_pages = [p["page"] for p in story["pages"] if p.get("table")]
    checks = {
        "status": r["status"] == "PASS",
        "single_deck": len(r["decks"]) == 1 and d["audience_key"] == "review",
        "single_audience_dir_only": sorted(x.name for x in (out / "review-5min").iterdir() if x.is_dir()) == ["review"],
        "input_mode": d["input_mode"] == "starting_deck",
        "page_order": order["order_preserved"] and order["page_count"] == 5,
        "old_order_was_non_filename": [p["title"] for p in old_pages] != [p["title"] for p in sorted(old_pages, key=lambda x: x.get("old_slide_part", ""))],
        "notes_preserved": old_notes == out_notes and all(old_notes),
        "notes_filled_empty": c["notes_filled"] == [],
        "dropped_image": any(x.get("page") == 3 and x.get("type") == "image" for x in c["dropped_content"]),
        "native_table": meta.get("native_table_count") == 1 and native_tables >= 1 and table_pages == [3],
        "cached_chart": meta.get("rendered_asset_pages") == [4] and chart_pages == [4] and
                          any(p.get("chart", {}).get("values") for p in story["pages"]),
        "picture": meta.get("picture_pages") == [2] and any("asset-2.png" in m for m in media),
        "notes_slides": notes_count == 5,
        "evidence": d["evidence_pass"] is True,
        "export": d["export_status"] == "PASS",
        "template_chain": d["template_chain"] == "PASS",
    }
    report = {"schema": "pptx-starting-deck/v5", "checks": checks,
              "status": "PASS" if all(checks.values()) else "FAIL",
              "old_titles": [p["title"] for p in old_pages],
              "out_titles": [p["title"] for p in story["pages"]],
              "dropped_content": c["dropped_content"], "notes_filled": c["notes_filled"],
              "native_table_count": meta.get("native_table_count"),
              "rendered_asset_pages": meta.get("rendered_asset_pages"),
              "picture_pages": meta.get("picture_pages"),
              "chart_values": [p.get("chart") for p in story["pages"] if p.get("chart")],
              "build_meta_asset_status": [a.get("status") for a in meta.get("assets", [])]}
    (HERE / "starting_deck_v5_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"status": report["status"], "checks": checks,
                      "dropped_content": c["dropped_content"]}, ensure_ascii=False))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
