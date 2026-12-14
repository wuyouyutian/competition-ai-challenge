#!/usr/bin/env python3
"""Build the 3x3 audience matrix and check the deck actually carries two points.

This is deliberately separate from the export suite: it verifies the selection
layer reaches the PPTX body/notes, not just the storyboard JSON.
"""
from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_v2, make_template, plan_deck  # noqa: E402

CASES = ["lab_7min", "defense_12min", "review_5min"]
PROFILES = ["mentor", "reviewer", "peer"]


def png() -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (8, 8), (30, 78, 121)).save(b, format="PNG")
    return b.getvalue()


def main() -> int:
    tpl = Path("/tmp/v3-audience-template.pptx")
    make_template.main(str(tpl))
    template = tpl.read_bytes()
    report = {"schema": "pptx-v3-audience-build/v1", "decks": []}
    ok = True
    for case_dir in CASES:
        case_path = ROOT / "examples" / case_dir / "case.json"
        case = json.loads(case_path.read_text(encoding="utf-8"))
        # page order is fixed by the original case, not by --audience
        for profile in PROFILES:
            story = plan_deck.plan(str(case_path), profile)
            deck, meta = build_v2.build(story, template, png())
            with zipfile.ZipFile(io.BytesIO(deck)) as z:
                for p in story["pages"]:
                    i = p["page"]
                    slide = z.read(f"ppt/slides/slide{i}.xml").decode("utf-8")
                    notes = z.read(f"ppt/notesSlides/notesSlide{i}.xml").decode("utf-8")
                    selected = p["selected_points"]
                    dropped = p["dropped_points"][0]
                    checks = {
                        "page_count": story["page_count"] == case["constraints"]["slide_limit"],
                        "template": meta["template_chain"]["status"] == "PASS",
                        "two_selected": len(selected) == 2,
                        "body_has_both": all(escape(x["text"][:18]) in slide for x in selected),
                        "dropped_in_notes": escape(dropped["text"][:24]) in notes,
                        "locator_in_notes": dropped["source_locator"] in notes,
                    }
                    if not all(checks.values()):
                        ok = False
                        print(f"FAIL {case_dir} {profile} p{i}: {checks}")
            report["decks"].append({"case_id": case_dir, "profile": profile,
                                    "pages": story["page_count"],
                                    "profile_label": story["audience"]["label"],
                                    "template": meta["template_chain"]["status"],
                                    "body_fit": meta["fit"]})
            print(f"{case_dir:14s} {profile:8s} pages={story['page_count']} "
                  f"template={meta['template_chain']['status']}")
    report["status"] = "PASS" if ok else "FAIL"
    (HERE / "audience_build_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(report["status"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
