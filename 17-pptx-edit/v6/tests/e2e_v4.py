#!/usr/bin/env python3
"""v4 e2e: 3 cases x 3 audiences through the main entry, with rendered audits."""
from __future__ import annotations
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
import run_case
import audit_visible


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="pptx-v4-e2e-") as td:
        out = Path(td) / "out"
        r = run_case.run(str(ROOT / "examples"), str(out), audiences=("mentor", "reviewer", "peer"), dpi=100)
        checks = {"run_status": r["status"], "decks": len(r["decks"])}
        failures = []
        if r["status"] != "PASS":
            failures.append("run_status")
        if len(r["decks"]) != 9:
            failures.append("deck_count")
        case_reports = []
        for c in r["cases"]:
            case_id = c["case_id"]
            croot = out / case_id
            v = json.loads((croot / "visible_audit.json").read_text(encoding="utf-8"))
            po = json.loads((croot / "page_order_audit.json").read_text(encoding="utf-8"))
            if v["status"] != "PASS":
                failures.append(f"visible:{case_id}:{v['failures'][:2]}")
            if po["status"] != "PASS":
                failures.append(f"page_order:{case_id}")
            claims = {}
            for page in range(v["pages"]):
                vals = [v["claim_pages"][page]["claims"][a] for a in v["audiences"]]
                claims[page + 1] = {"distinct": len(set(vals)), "claims": v["claim_pages"][page]["claims"]}
                if len(set(vals)) != 3:
                    failures.append(f"claim:{case_id}:p{page+1}")
            style = {}
            for a in ("mentor", "reviewer", "peer"):
                m = json.loads((croot / a / "build_meta.json").read_text(encoding="utf-8"))
                style[a] = {k: m["style"][k] for k in ("title_pt", "body_pt", "body_geom", "pic_geom", "density")}
            if len({json.dumps(style[a], sort_keys=True) for a in style}) != 3:
                failures.append(f"style:{case_id}")
            case_reports.append({"case_id": case_id, "page_count": v["pages"],
                                 "visible_status": v["status"], "page_order_status": po["status"],
                                 "visible_pair_diffs": [
                                     {"pair": x["pair"], "changed_pages": x["changed_pages"],
                                      "png_changed_total": sum(p["changed_pixels"] for p in x["pages"])}
                                     for x in v["pairwise_png_diff"]],
                                 "claim_table": claims, "style": style,
                                 "expected_page_order": po["expected"]})
        checks["failures"] = failures
        checks["status"] = "PASS" if not failures else "FAIL"
        report = {"schema": "pptx-v4-e2e/v1", "checks": checks, "cases": case_reports,
                  "summary": {"decks": len(r["decks"]), "cases": len(r["cases"]),
                              "status": checks["status"]}}
        (HERE / "e2e_v4_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"status": checks["status"], "decks": len(r["decks"]),
                          "cases": len(r["cases"]), "failures": failures[:5]}, ensure_ascii=False))
        return 0 if checks["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
