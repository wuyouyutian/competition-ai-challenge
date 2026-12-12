#!/usr/bin/env python3
"""L1+L2+L3 批量入口；同时审计四条验收锚。"""
from __future__ import annotations
import argparse, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIX = {"off_audience", "time_budget", "redundant", "weak_evidence", "backup_for_qna", "out_of_scope"}


def audit(units, ledger):
    rows = ledger["rows"]
    bad_fields = [u["unit_id"] for u in units if not all(k in u for k in ("unit_type", "strength", "locator", "criticality"))]
    bad_cut = [r["unit_id"] for r in rows if r["decision"] in ("cut", "backup") and r["reason_code"] not in SIX]
    bad_stage = [u["unit_id"] for u in units if u["decision"] == "on_stage" and (not u.get("audience_links") or not u.get("locator"))]
    bad_nonclaim = [u["unit_id"] for u in units if u["unit_type"] in ("method", "definition", "limitation", "figure")
                    and not (u["strength"] == "n/a" and u.get("strength_reason") == "non_claim")]
    return {"coverage_ok": ledger["ledger_coverage"] == 1.0,
            "reason_codes_ok": not bad_cut, "fields_ok": not bad_fields,
            "on_stage_links_ok": not bad_stage, "nonclaim_ok": not bad_nonclaim,
            "bad_cut": bad_cut, "bad_fields": bad_fields, "bad_stage_links": bad_stage,
            "bad_nonclaim": bad_nonclaim}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=os.path.join(ROOT, "examples"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    summary = []
    for name in ("lab_10min", "defense_15min", "review_8min"):
        case = os.path.join(a.cases, name, "case.json")
        d = os.path.join(a.out, name); os.makedirs(d, exist_ok=True)
        subprocess.run([sys.executable, os.path.join(HERE, "l1_intake.py"), case, "--out", d], check=True, capture_output=True)
        subprocess.run([sys.executable, os.path.join(HERE, "l2_audience.py"), case,
                        "--source-index", os.path.join(d, "source_index.json"), "--out", d], check=True, capture_output=True)
        subprocess.run([sys.executable, os.path.join(HERE, "l3_units.py"), case,
                        "--source-index", os.path.join(d, "source_index.json"),
                        "--audience", os.path.join(d, "audience.json"),
                        "--constraints", os.path.join(d, "constraints.json"), "--out", d], check=True, capture_output=True)
        units = json.load(open(os.path.join(d, "units.json"), encoding="utf-8"))
        ledger = json.load(open(os.path.join(d, "cut_ledger.json"), encoding="utf-8"))
        report = json.load(open(os.path.join(d, "l3_report.json"), encoding="utf-8"))
        au = json.load(open(os.path.join(d, "audience.json"), encoding="utf-8"))
        summary.append({"case_id": name, "audience_complete": au["complete"],
                        "candidates": report["candidates"], "coverage": report["ledger_coverage"],
                        "types": report["by_type"], "strength": report["by_strength"],
                        "reasons": report["reason_distribution"], "audit": audit(units, ledger)})
    json.dump(summary, open(os.path.join(a.out, "pipeline_summary.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if all(all(v for k, v in s["audit"].items() if k.endswith("_ok")) for s in summary) else 1


if __name__ == "__main__":
    sys.exit(main())
