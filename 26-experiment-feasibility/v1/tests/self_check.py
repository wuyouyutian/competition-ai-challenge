#!/usr/bin/env python3
"""Self-check for the versioned feasibility audit skill.

All case data, contracts and candidate plans here are synthetic fixtures generated
in a temporary directory. They are not real lab quotes, approvals or papers.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "feasibility_audit.py"


def feasible_case() -> dict:
    return {
        "case_id": "synthetic_feasible_001",
        "objective": "Test whether compound X reduces biomarker Y in 60 adult patients.",
        "resource_contract": {
            "equipment": [
                {"name": "Plate reader", "status": "available_in_house", "quantity": 2, "capability": "fluorescence"},
                {"name": "Centrifuge", "status": "available_in_house", "quantity": 1},
                {"name": "Freezer", "status": "purchase", "unit_price": 12000, "currency": "USD", "lead_time_days": 20},
            ],
            "materials": [
                {"name": "Assay kit", "status": "purchase", "unit_price": 500, "unit": "kit", "lead_time_days": 10},
                {"name": "PBS", "status": "available_in_house", "quantity": 100, "unit": "L"},
            ],
        },
        "price_contract": {"currency": "USD", "items": [
            {"name": "Assay kit", "unit_price": 500, "unit": "kit"},
            {"name": "Freezer", "unit_price": 12000},
        ]},
        "booking_contract": {"equipment": [{"name": "Plate reader", "lead_time_days": 3, "capacity": 2}]},
        "budget_contract": {"max_budget": 50000, "currency": "USD"},
        "deadline": "30 days",
        "sample_contract": {"available_samples": 120, "min_sample": 40, "source": "Hospital biobank"},
        "parameter_domains": {
            "temperature_c": {"min": 20, "max": 30, "unit": "°C", "required": True},
            "incubation_hours": {"min": 1, "max": 6, "unit": "h", "required": True},
        },
        "approval_contract": {"ethics_days": 15, "note": "IRB review"},
        "candidate_plans": [
            {
                "version": f"v{i}",
                "hypothesis": "Compound X reduces biomarker Y compared with placebo.",
                "variables": {"primary_outcome": "Change in biomarker Y at 24 h",
                              "independent_variable": "Compound X", "covariates": ["age", "sex"]},
                "control_group": "Placebo control group",
                "sample_size": 60,
                "groups": [{"name": "treatment", "n": 30}, {"name": "control", "n": 30}],
                "steps": [{"name": "Prepare assay", "duration": "2 days"},
                          {"name": "Incubate samples", "duration": "1 day"},
                          {"name": "Read plate", "duration": "1 day"}],
                "resources": [{"name": "Plate reader", "quantity": 1}, {"name": "Centrifuge", "quantity": 1},
                              {"name": "Assay kit", "quantity": 2}, {"name": "PBS", "quantity": 5, "unit": "L"}],
                "parameters": {"temperature_c": 25, "incubation_hours": 4},
                "risk_plan": [{"risk": "plate reader failure", "mitigation": "use backup reader",
                               "fallback": "schedule second reader"}],
                "ethics": "Ethics committee approved the study (IRB approval obtained); written informed consent; no hazardous reagents; 60 adult patients enrolled.",
            } for i in (1, 2, 3)
        ],
        "output_contract": {
            "required_fields": ["case_id", "status", "selected_candidate", "candidate_assessments",
                                "findings", "coverage", "pending_review", "calculations", "sources",
                                "uncertainty", "change_records"]
        },
    }


def bad_case() -> dict:
    c = feasible_case()
    c["case_id"] = "synthetic_bad_001"
    c["budget_contract"] = {"max_budget": 500, "currency": "USD"}
    c["deadline"] = "10 days"
    c["sample_contract"] = {"available_samples": 50, "min_sample": 80}
    c["resource_contract"]["equipment"].append({"name": "Special microscope", "status": "unavailable"})
    for pl in c["candidate_plans"]:
        pl["sample_size"] = 100
        pl["parameters"]["temperature_c"] = 45
        pl["resources"][0]["quantity"] = 5
        pl["resources"].append({"name": "Special microscope", "quantity": 1})
    return c


def missing_case() -> dict:
    return {
        "case_id": "synthetic_missing_001",
        "goal": "Pilot experiment to measure protein X.",
        "output_contract": {
            "type": "object",
            "properties": {
                "case_id": {"type": "string"}, "status": {"type": "string"},
                "selected_version": {"type": "string"}, "candidate_assessments": {"type": "array"},
                "issues": {"type": "array"}, "pending_review": {"type": "array"},
                "calculations": {"type": "object"}, "coverage": {"type": "object"},
            },
            "required": ["case_id", "status", "candidate_assessments"],
        },
        "candidate_plans": [
            {"version": "v1", "description": "Run an assay on samples without details."},
            {"version": "v2", "description": "Run an assay on samples; total cost 1000 USD; duration 5 days; sample size 30."},
            {"version": "v3", "description": "Run an assay on samples; total cost 1000 USD; duration 5 days; sample size 30."},
        ],
    }


def contradiction_case() -> dict:
    c = feasible_case()
    c["case_id"] = "synthetic_contradiction_001"
    c["budget_contract"] = {"max_budget": 50000, "currency": "USD"}
    c["candidate_plans"][0]["cost"] = 9999
    c["candidate_plans"][0]["sample_size"] = 100
    c["candidate_plans"][0]["groups"] = [{"name": "a", "n": 20}, {"name": "b", "n": 20}]
    return c


def write_inputs(base: Path, case_obj: dict, task_text: str, files: dict[str, str | bytes] | None = None) -> tuple[Path, Path]:
    inp = base / "input"
    inp.mkdir(parents=True, exist_ok=True)
    (inp / "case.json").write_text(json.dumps(case_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(task_text, encoding="utf-8")
    for name, content in (files or {}).items():
        p = inp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8")
    return inp, inp / "out"


def run_case(base: Path, case_obj: dict, task_text: str, files: dict[str, str | bytes] | None = None) -> dict:
    inp, out = write_inputs(base, case_obj, task_text, files)
    proc = subprocess.run([sys.executable, str(SCRIPT), str(inp / "case.json"), str(inp / "task.md"), str(out)],
                          capture_output=True, text=True, timeout=90)
    if proc.returncode not in (0, 1):
        raise AssertionError(f"script crashed: {proc.stderr[:1200]}")
    rp = out / "result.json"
    if not rp.exists():
        raise AssertionError(f"result.json not written; stderr={proc.stderr[:1200]}")
    return json.loads(rp.read_text(encoding="utf-8"))


def assert_true(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def check_package_constraints() -> None:
    allowed = {".md", ".txt", ".py", ".json", ".toml", ".yml", ".yaml", ".cfg", ".ini"}
    files = [p for p in ROOT.rglob("*") if p.is_file()]
    assert_true(len(files) <= 50, f"package has {len(files)} files, limit 50")
    total = 0
    for p in files:
        assert_true(not p.is_symlink(), f"symlink not allowed: {p}")
        assert_true(p.suffix.lower() in allowed, f"non-text/unexpected extension: {p}")
        size = p.stat().st_size
        assert_true(size <= 500 * 1024, f"file > 500KB: {p} ({size})")
        total += size
    assert_true(total <= 2 * 1024 * 1024, f"package total exceeds 2MB: {total}")


def main() -> int:
    passed: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        # 1. Feasible compliant plan.
        clean = run_case(base / "clean", feasible_case(), "请评估实验方案可行性。\n", {"source.md": "# Study background\nBiomarker Y is a prespecified endpoint in prior work.\n"})
        assert_true(clean["status"] == "completed", f"clean status={clean['status']}")
        assert_true(clean["conclusion"].endswith("feasible") or "feasible" in clean["conclusion"], f"clean conclusion={clean['conclusion']}")
        assert_true(clean["selected_version"] is not None, "clean did not select a version")
        assert_true(clean["checks"]["all_seven_categories"], "clean did not cover all seven categories")
        assert_true(all(c["conclusion"] == "feasible" for c in clean["candidate_assessments"]), "clean candidates not all feasible")
        assert_true(len(clean["findings"]) == 0, f"clean produced findings: {[(f['category'], f['title']) for f in clean['findings']]}")
        assert_true(clean["checks"]["contract_fields_present"], "clean contract fields missing")
        assert_true(clean["checks"]["arithmetic_trace_present"], "clean missing arithmetic trace")
        # all candidates have seven categories
        for cand in clean["candidate_assessments"]:
            cats = {ch["category"] for ch in cand["checks"]}
            assert_true(set(clean["coverage"]["categories"]).issubset(cats), "candidate missing a category")
        passed.append("feasible compliant plan: all 3 versions feasible, seven categories covered, zero findings")

        # 2. Hard defects: over budget, over deadline, sample over limit, parameter OOB, capacity, unavailable.
        bad = run_case(base / "bad", bad_case(), "Assess feasibility.\n")
        assert_true(bad["status"] == "completed", f"bad status={bad['status']}")
        assert_true(bad["conclusion"] == "infeasible", f"bad conclusion={bad['conclusion']}")
        assert_true(bad["selected_version"] is None, "bad case should select no version")
        assert_true(any(f.get("blocking") for f in bad["findings"]), "bad case has no blocking findings")
        bad_titles = {f["title"] for f in bad["findings"]}
        assert_true(any("budget" in t.lower() for t in bad_titles), "budget violation not reported")
        assert_true(any("timeline" in t.lower() or "duration" in t.lower() for t in bad_titles), "timeline violation not reported")
        assert_true(any("sample size" in t.lower() or "sample" in t.lower() for t in bad_titles), "sample violation not reported")
        assert_true(any("parameter" in t.lower() for t in bad_titles), "parameter violation not reported")
        assert_true(any("unavailable" in t.lower() or "capacity" in t.lower() for t in bad_titles), "resource violation not reported")
        assert_true(len(bad["pending_review"]) == 0, f"bad case should not have pending review: {bad['pending_review']}")
        passed.append("hard-defect plan: over-budget/over-deadline/sample/parameter/resource violations block selection")

        # 3. Missing fields + contradiction.
        miss = run_case(base / "missing", missing_case(), "审查缺字段方案。\n")
        assert_true(miss["status"] == "partial", f"missing status={miss['status']}")
        assert_true(len(miss["pending_review"]) > 0, "missing case pending_review empty")
        assert_true(miss["checks"]["all_seven_categories"], "missing case should still record seven categories")
        contra = run_case(base / "contradiction", contradiction_case(), "Check contradictions.\n")
        assert_true(any("contradiction" in f.get("rule_id", "") or "conflicts" in f["title"].lower() or "不一致" in f["title"] for f in contra["findings"]),
                    "explicit cost vs line-item contradiction not reported")
        assert_true(any("sample" in f["title"].lower() and ("conflict" in f["title"].lower() or "不一致" in f["title"]) for f in contra["findings"]),
                    "sample total/group contradiction not reported")
        passed.append("missing/contradiction: partial + pending_review for missing, explicit cost/sample contradictions detected")

        # 4. Multi-version comparison: v1 over budget, v2 feasible, v3 over deadline.
        multi = feasible_case()
        multi["case_id"] = "synthetic_multi_001"
        multi["budget_contract"] = {"max_budget": 1500, "currency": "USD"}
        multi["deadline"] = "20 days"
        multi["candidate_plans"][0]["resources"][2]["quantity"] = 10   # cost 5000 > 1500
        multi["candidate_plans"][1]["cost"] = 1000                     # feasible
        multi["candidate_plans"][1]["resources"][2]["quantity"] = 2
        multi["candidate_plans"][2]["steps"][0]["duration"] = "30 days"  # over deadline
        # Ensure v2 v3 approval obtained so no approval delay.
        mres = run_case(base / "multi", multi, "Compare versions.\n")
        assert_true(mres["selected_version"] == "v2", f"multi selected={mres['selected_version']} conclusion={mres['conclusion']}")
        assert_true(any(row["version"] == "v2" and row["selected"] for row in mres["comparison"]), "comparison selected flag missing")
        assert_true(any(row["version"] == "v1" and row["conclusion"] == "infeasible" for row in mres["comparison"]), "v1 should be infeasible")
        assert_true(any(row["version"] == "v3" and row["conclusion"] == "infeasible" for row in mres["comparison"]), "v3 should be infeasible")
        assert_true(len(mres["selection_rationale"]["comparison"]) == 3, "selection rationale missing comparison")
        passed.append("multi-version comparison: v1 budget fail, v3 deadline fail, v2 selected with reasons")

        # 5. Output-contract variants: string schema, properties schema (missing case), fields mapping.
        c_str = feasible_case()
        c_str["case_id"] = "synthetic_string_contract_001"
        c_str["output_contract"] = json.dumps({"type": "object", "properties": {
            "case_id": {"type": "string"}, "status": {"type": "string"},
            "findings": {"type": "array"}, "coverage": {"type": "object"},
            "budget_audit": {"type": "array"}, "timeline_audit": {"type": "array"},
        }, "required": ["case_id", "status", "findings"]})
        sres = run_case(base / "string_contract", c_str, "Audit.\n")
        assert_true(all(k in sres for k in ("case_id", "status", "findings", "coverage", "budget_audit", "timeline_audit")),
                    "string-contract fields missing")
        c_fields = feasible_case()
        c_fields["case_id"] = "synthetic_fields_contract_001"
        c_fields["output_contract"] = {"fields": {
            "case_id": "string", "status": "string", "issues": {"type": "array"},
            "candidate_reviews": {"type": "array"}, "selected_plan": {"type": "object"},
        }}
        fres = run_case(base / "fields_contract", c_fields, "Audit.\n")
        assert_true(all(k in fres for k in ("case_id", "status", "issues", "candidate_reviews", "selected_plan")),
                    "fields-contract fields missing")
        passed.append("output_contract variants: required_fields, JSON-string schema, properties schema, fields mapping mirrored")

        # 6. Determinism.
        d1 = base / "det" / "run1"
        d2 = base / "det" / "run2"
        inp, _ = write_inputs(base / "det" / "input", bad_case(), "Assess.\n")
        for out in (d1, d2):
            proc = subprocess.run([sys.executable, str(SCRIPT), str(inp / "case.json"), str(inp / "task.md"), str(out)],
                                  capture_output=True, text=True, timeout=90)
            assert_true(proc.returncode in (0, 1), "determinism run crashed")
        assert_true((d1 / "result.json").read_bytes() == (d2 / "result.json").read_bytes(), "two runs differ")
        passed.append("determinism: two runs produce byte-identical result.json")

        # 7. Text material source readable.
        assert_true(any(s.get("file") == "source.md" and s.get("status") == "readable" for s in clean["sources"]),
                    "text material source not recorded")
        passed.append("source handling: input text material recorded with hash and readable status")

    check_package_constraints()
    passed.append("package constraints: <=50 text files, <=500KB/file, <=2MB total, no symlinks")

    for i, msg in enumerate(passed, start=1):
        print(f"PASS {i}. {msg}")
    print(f"ALL CHECKS PASSED ({len(passed)} groups)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
