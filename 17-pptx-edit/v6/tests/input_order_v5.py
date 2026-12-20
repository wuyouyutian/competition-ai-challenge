#!/usr/bin/env python3
"""Input-role discovery and presentation-order preservation checks for v5."""
from __future__ import annotations
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "examples"))
import adapt_deck
import fixtures_v5
import input_select
import make_template
import run_case


def main() -> int:
    base = Path("/tmp/v5-input-order")
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True, exist_ok=True)

    sdir = base / "structural"
    fixtures_v5.make_input("lab_7min", sdir, starting_deck=True)
    t2, d2 = sdir / "brand_master.pptx", sdir / "aaa_starting_deck.pptx"
    (sdir / "template.pptx").rename(t2)
    (sdir / "starting_deck.pptx").rename(d2)
    (sdir / "case.json").unlink()
    key = json.loads((ROOT / "examples/lab_7min/case.json").read_text(encoding="utf-8"))
    tf = input_select.find_template(sdir, key)
    df = input_select.find_starting_deck(sdir, key, tf)
    structural = {"template": tf.name, "starting_deck": df.name,
                  "pass": tf.name == t2.name and df.name == d2.name}

    adir = base / "ambiguous"
    adir.mkdir()
    make_template.main(str(adir / "a.pptx"))
    make_template.main(str(adir / "b.pptx"))
    try:
        input_select.find_template(adir, {})
        ambiguous = {"raised": False}
    except RuntimeError as exc:
        ambiguous = {"raised": True, "message": str(exc)[:160]}

    edir = base / "explicit"
    edir.mkdir()
    make_template.main(str(edir / "target_custom.pptx"))
    (edir / "existing_custom.pptx").write_bytes(fixtures_v5.build_starting_deck(
        "review_5min", (edir / "target_custom.pptx").read_bytes()))
    case = {"template_path": "target_custom.pptx", "old_deck": "existing_custom.pptx"}
    et = input_select.find_template(edir, case)
    ed = input_select.find_starting_deck(edir, case, et)
    explicit = {"template": et.name, "starting_deck": ed.name,
                "pass": et.name == "target_custom.pptx" and ed.name == "existing_custom.pptx"}

    odir = base / "order"
    oin = fixtures_v5.make_input("review_5min", odir / "input", starting_deck=True)
    old_path = oin / "starting_deck.pptx"
    old_pages, _ = adapt_deck.read_deck_pages(old_path.read_bytes())
    r = run_case.run(str(oin), str(odir / "output"), dpi=60)
    out_deck = odir / "output" / "review-5min" / "review" / "deck.pptx"
    out_pages, _ = adapt_deck.read_deck_pages(out_deck.read_bytes())
    order_ok = (len(old_pages) == len(out_pages) and
                all(a.get("title") == b.get("title") and
                    a.get("body") == b.get("body") and
                    a.get("notes") == b.get("notes") for a, b in zip(old_pages, out_pages)))
    order = {"status": r["status"], "mode": r["decks"][0]["input_mode"],
             "old_titles": [p["title"] for p in old_pages],
             "out_titles": [p["title"] for p in out_pages],
             "page_count": r["decks"][0]["page_count"],
             "order_preserved": order_ok,
             "pass": r["status"] == "PASS" and r["decks"][0]["input_mode"] == "starting_deck" and order_ok}
    report = {"schema": "pptx-input-order/v5", "structural": structural,
              "explicit_fields": explicit, "ambiguous_template": ambiguous,
              "page_order": order,
              "all_pass": structural["pass"] and explicit["pass"] and ambiguous["raised"] and order["pass"]}
    (ROOT / "tests" / "v5_input_order_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
