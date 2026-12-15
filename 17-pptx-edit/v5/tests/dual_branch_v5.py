#!/usr/bin/env python3
"""Dual-branch acceptance: 3 materials x source_generate / starting_deck."""
from __future__ import annotations
import json
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(HERE))
import adapt_deck
import fixtures_v5
import run_case

MATERIALS = ("lab_7min", "defense_12min", "review_5min")


def main() -> int:
    base = Path("/tmp/v5-dual-branch")
    if base.exists():
        shutil.rmtree(base)
    rows, failures = [], []
    for material in MATERIALS:
        case0 = json.loads((ROOT / "examples" / material / "case.json").read_text(encoding="utf-8"))
        expected_pages = int(case0["constraints"]["slide_limit"])
        expected_aud = str(case0["audience"]["profile"])
        for mode in ("source_generate", "starting_deck"):
            inp = base / f"{material}-{mode}" / "input"
            out = base / f"{material}-{mode}" / "output"
            fixtures_v5.make_input(material, inp, starting_deck=(mode == "starting_deck"))
            r = run_case.run(str(inp), str(out), dpi=80)
            c = r["cases"][0]; d = r["decks"][0]
            order = json.loads((out / case0["case_id"] / "page_order_audit.json").read_text(encoding="utf-8"))
            checks = {
                "status": r["status"] == "PASS",
                "single_deck": len(r["decks"]) == 1 and d["audience_key"] == expected_aud,
                "input_mode": d["input_mode"] == mode,
                "pages": d["page_count"] == expected_pages,
                "evidence": d["evidence_pass"] is True,
                "export": d["export_status"] == "PASS",
                "template_chain": d["template_chain"] == "PASS",
                "page_order": order["status"] == "PASS",
            }
            detail = {"material": material, "mode": mode, "case_id": case0["case_id"],
                      "audience_key": d["audience_key"], "page_count": d["page_count"],
                      "status": r["status"], "checks": checks, "pass": all(checks.values())}
            if mode == "starting_deck":
                old_pages, old_meta = adapt_deck.read_deck_pages((inp / "starting_deck.pptx").read_bytes())
                img_page = next((p["page"] for p in old_pages if p.get("asset_kind") == "image"), None)
                table_page = next((p["page"] for p in old_pages if p.get("asset_kind") == "table"), None)
                chart_page = next((p["page"] for p in old_pages if p.get("asset_kind") == "chart_data"), None)
                drop_page = next((x.get("page") for x in c["dropped_content"] if x.get("type") == "image"), None)
                out_deck = out / case0["case_id"] / expected_aud / "deck.pptx"
                new_pages, _ = adapt_deck.read_deck_pages(out_deck.read_bytes())
                preserved = (len(old_pages) == len(new_pages) and
                             all(a.get("title") == b.get("title") and a.get("body") == b.get("body") and
                                 a.get("notes") == b.get("notes") for a, b in zip(old_pages, new_pages)))
                with zipfile.ZipFile(out_deck) as z:
                    names = z.namelist()
                    native_tables = sum(z.read(n).count(b"<a:tbl>") for n in names if n.startswith("ppt/slides/slide"))
                extra = {
                    "preserved_title_body_notes": preserved,
                    "page_order_preserved": order.get("order_preserved", False),
                    "dropped_image": drop_page is not None and any(x.get("page") == drop_page and x.get("type") == "image" for x in c["dropped_content"]),
                    "notes_filled_empty": c["notes_filled"] == [],
                    "native_table": d.get("native_table_count") == 1 and native_tables >= 1 and d.get("table_pages") == [table_page],
                    "cached_chart": d.get("rendered_asset_pages") == [chart_page],
                    "image_preserved": d.get("picture_pages") == [img_page],
                }
                detail.update(extra)
                checks.update(extra)
                detail["dropped_content"] = c["dropped_content"]
                detail["pass"] = all(checks.values())
            rows.append(detail)
            if not detail["pass"]:
                failures.append(f"{material}:{mode}:{sorted(k for k, v in checks.items() if not v)}")
    report = {"schema": "pptx-dual-branch/v5", "cell_count": len(rows),
              "pass_count": sum(1 for x in rows if x["pass"]),
              "all_pass": not failures, "rows": rows, "failures": failures}
    (HERE / "dual_branch_v5_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"cell_count": report["cell_count"], "pass_count": report["pass_count"],
                      "all_pass": report["all_pass"], "failures": failures}, ensure_ascii=False))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
