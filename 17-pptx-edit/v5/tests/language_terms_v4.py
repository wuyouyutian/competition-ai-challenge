#!/usr/bin/env python3
"""Language switch + term lock through the actual build path, including a negative term check."""
from __future__ import annotations
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
import run_case
import terms


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="pptx-v4-i18n-") as td:
        out = Path(td) / "out"
        r = run_case.run(str(ROOT / "examples" / "lab_7min"), str(out), audiences=("mentor", "reviewer", "peer"), language="en",
                         dpi=60, render=False)
        croot = out / "lab-7min"
        rows, failures = [], []
        for a in ("mentor", "reviewer", "peer"):
            s = json.loads((croot / a / "storyboard.json").read_text(encoding="utf-8"))
            m = json.loads((croot / a / "build_meta.json").read_text(encoding="utf-8"))
            claim = s["pages"][0]["one_sentence_claim"]
            body = s["pages"][0]["body"]
            row = {"audience": a, "language": s["language"], "language_status": s["language_status"],
                   "claim": claim, "body_first": body[1] if len(body) > 1 else "",
                   "term_lock": m["term_lock"], "source_terms": s["source_terms"][:10]}
            rows.append(row)
            if s["language"] != "en" or s["language_status"] != "translated_source":
                failures.append(f"language:{a}")
            if "Method feasibility" not in claim and "Evidence strength" not in claim and "Mechanism" not in claim:
                failures.append(f"claim_en:{a}")
            all_text = "".join(body) + "\n" + s["pages"][0].get("notes", "")
            if not any(t in all_text for t in ("IL-6", "B16-OVA", "PD-1")):
                failures.append(f"terms_visible:{a}")
            if m["term_lock"]["status"] != "PASS":
                failures.append(f"term_lock:{a}")
        # Hard negative: removing a term from rendered text must make term check FAIL.
        s = json.loads((croot / "mentor" / "storyboard.json").read_text(encoding="utf-8"))
        pages = ["".join(p["body"]) for p in s["pages"]]
        notes = [p["notes"] for p in s["pages"]]
        bad = [x.replace("IL-6", "IL6") for x in pages]
        bad_notes = [x.replace("IL-6", "IL6") for x in notes]
        neg = terms.check_points(s, bad, bad_notes, s.get("source_terms") or [])
        if neg["status"] != "FAIL":
            failures.append("term_lock_negative")
        report = {"schema": "pptx-v4-language-terms/v1",
                  "language": "en", "decks": len(rows), "rows": rows,
                  "term_negative": {"status": neg["status"], "missing": neg["missing"][:5]},
                  "failures": failures,
                  "status": "PASS" if not failures else "FAIL"}
        (HERE / "language_terms_v4_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"status": report["status"], "decks": len(rows),
                          "term_negative": report["term_negative"]["status"],
                          "failures": failures[:5]}, ensure_ascii=False))
        return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
