#!/usr/bin/env python3
"""v5 input-role discovery and page-order preservation checks."""
from __future__ import annotations
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import adapt_deck
import fixtures_v5
import input_select
import run_case


def main() -> int:
    base = Path("/tmp/v5-input-order")
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True, exist_ok=True)

    # 1 structural role detection with non-default names
    sdir = base / "structural"
    inp = fixtures_v5.make_input("lab_7min", sdir, starting_deck=True)
    template = sdir / "template.pptx"
    deck = sdir / "starting_deck.pptx"
    # rename to custom (non-default) names; template has "master" hint,
    # deck has notes/media and "starting" hint.
    t2 = sdir / "brand_master.pptx"
    d2 = sdir / "aaa_starting_deck.pptx"
    template.rename(t2); deck.rename(d2)
    (sdir / "case.json").unlink()  # discovery must not rely on case fields here
    key = json.loads((ROOT / "examples/lab_7min/case.json").read_text())
    t_found = input_select.find_template(sdir, key)
    d_found = input_select.find_starting_deck(sdir, key, t_found)
    structural = {"template": t_found.name, "starting_deck": d_found.name,
                  "pass": t_found.name == t2.name and d_found.name == d2.name}

    # 2 ambiguous template candidates without explicit field must raise, not pick first
    adir = base / "ambiguous"
    adir.mkdir()
    sys.path.insert(0, str(ROOT / "examples"))
    import make_template
    make_template.main(str(adir / "a.pptx"))
    make_template.main(str(adir / "b.pptx"))
    try:
        input_select.find_template(adir, {})
        ambiguous = {"raised": False}
    except RuntimeError as exc:
        ambiguous = {"raised": True, "message": str(exc)[:160]}

    # 2b explicit template_path / old_deck fields are resolved directly
    edir = base / "explicit"
    edir.mkdir()
    make_template.main(str(edir / "target_custom.pptx"))
    (edir / "existing_custom.pptx").write_bytes(fixtures_v5.build_starting_deck(
        "lab_7min", (edir / "target_custom.pptx").read_bytes()))
    case = {"template_path": "target_custom.pptx", "old_deck": "existing_custom.pptx"}
    et = input_select.find_template(edir, case)
    ed = input_select.find_starting_deck(edir, case, et)
    explicit = {"template": et.name, "starting_deck": ed.name,
                "pass": et.name == "target_custom.pptx" and ed.name == "existing_custom.pptx"}

    # 3 slide order preserved from presentation.xml sldIdLst, not filename order
    odir = base / "order"
    oin = fixtures_v5.make_input("lab_7min", odir / "input", starting_deck=True)
    old_path = oin / "starting_deck.pptx"
    old_path.write_bytes(fixtures_v5.reorder_presentation(old_path.read_bytes(), reverse=True))
    old_pages, _ = adapt_deck.read_deck_pages(old_path.read_bytes())
    r = run_case.run(str(oin), str(odir / "output"))
    out_story = json.loads((odir / "output" / "storyboard.json").read_text(encoding="utf-8"))
    out_pages = out_story["pages"]
    order_ok = (len(old_pages) == len(out_pages) and
                all(a.get("title") == b.get("title") and a.get("body") == b.get("body") and
                    a.get("notes") == b.get("notes") for a, b in zip(old_pages, out_pages)))
    order = {"status": r["status"], "mode": r["input_mode"],
             "old_titles": [p["title"] for p in old_pages],
             "out_titles": [p["title"] for p in out_pages],
             "page_count": r["page_count"], "order_preserved": order_ok,
             "pass": r["status"] == "PASS" and r["input_mode"] == "starting_deck" and order_ok}
    report = {"schema": "pptx-input-order/v5", "structural": structural,
              "explicit_fields": explicit, "ambiguous_template": ambiguous, "page_order": order,
              "all_pass": structural["pass"] and explicit["pass"] and ambiguous["raised"] and order["pass"]}
    out = ROOT / "tests" / "v5_input_order_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
