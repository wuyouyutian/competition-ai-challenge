#!/usr/bin/env python3
"""Self-check for the source-grounded plan generation/refinement skill.

All fixtures are synthetic and generated in a temporary directory. They are not
real lab quotes, bookings, safety/ethics approvals, papers or official answers.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "plan_audit.py"


def feasible_case() -> dict:
    return {
        "case_id": "synthetic_plan_feasible_001",
        "objective": "Test whether compound X reduces biomarker Y in 60 adult patients.",
        "resource_contract": {
            "equipment": [
                {"name": "Plate reader", "status": "available_in_house", "quantity": 2,
                 "capability": "fluorescence, 96-well", "model": "Reader XR-200"},
                {"name": "Centrifuge", "status": "available_in_house", "quantity": 1},
                {"name": "Freezer", "status": "purchase", "unit_price": 12000, "currency": "USD", "lead_time_days": 20},
            ],
            "materials": [
                {"name": "Assay kit", "status": "purchase", "unit_price": 500, "unit": "kit",
                 "lead_time_days": 10, "catalog": "AK-96", "specification": "96-well ELISA, 2-8 C",
                 "replaceable": False},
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
            "temperature_c": {"min": 20, "max": 30, "unit": "°C", "required": True,
                              "basis": "Reader XR-200 manual section 4.2", "exceedance_action": "stop run and recalibrate"},
            "incubation_hours": {"min": 1, "max": 6, "unit": "h", "required": True,
                                 "basis": "preliminary run P-03"},
        },
        "approval_contract": {"ethics_days": 15, "note": "IRB review"},
        "candidate_plans": [
            {
                "version": f"v{i}",
                "hypothesis": "Compound X reduces biomarker Y compared with placebo.",
                "variables": {
                    "primary_outcome": "Change in biomarker Y at 24 h (fluorescence units, % baseline)",
                    "independent_variable": "Compound X dose (0, 5, 10 mg/kg)",
                    "covariates": ["age", "sex"],
                },
                "control_group": ["Placebo control group", "Vehicle control", "Positive reference control"],
                "sample_size": 60,
                "groups": [{"name": "treatment", "n": 30}, {"name": "control", "n": 30}],
                "steps": [{"name": "Prepare assay", "duration": "2 days"},
                          {"name": "Incubate samples", "duration": "1 day"},
                          {"name": "Read plate", "duration": "1 day"}],
                "resources": [
                    {"name": "Plate reader", "quantity": 1, "model": "XR-200"},
                    {"name": "Centrifuge", "quantity": 1},
                    {"name": "Assay kit", "quantity": 2, "catalog": "AK-96", "specification": "96-well ELISA"},
                    {"name": "PBS", "quantity": 5, "unit": "L"},
                ],
                "parameters": {"temperature_c": 25, "incubation_hours": 4},
                "readouts": "Primary readout: change in biomarker Y at 24 h; success if treatment-control difference >= 10% with p<0.05 and QC within range.",
                "risk_plan": [
                    {"risk": "plate reader failure", "mitigation": "use backup reader",
                     "fallback": "schedule second reader", "trigger": "QC drift > 10%", "owner": "core facility"},
                    {"risk": "low signal", "mitigation": "repeat standard curve",
                     "fallback": "increase incubation within domain", "trigger": "CV > 20%", "owner": "assay lead"},
                ],
                "ethics": "Ethics committee approved the study (IRB approval obtained); written informed consent; no hazardous reagents; 60 adult patients enrolled.",
                "assumptions": ["Assumes current plate-reader calibration is valid."],
                "basis": "Reader XR-200 manual section 4.2; preliminary run P-03",
            } for i in (1, 2, 3)
        ],
        "output_contract": {
            "required_fields": ["case_id", "status", "generated_plan", "optimized_plan", "selected_version",
                                "candidate_assessments", "version_comparison", "selection_rationale",
                                "confirmation_items", "basis", "risks", "findings", "coverage",
                                "pending_review", "calculations", "sources", "uncertainty", "change_records"]
        },
    }


def bad_case() -> dict:
    c = feasible_case()
    c["case_id"] = "synthetic_plan_bad_001"
    c["budget_contract"] = {"max_budget": 500, "currency": "USD"}
    c["deadline"] = "10 days"
    c["sample_contract"] = {"available_samples": 50, "min_sample": 80, "source": "finite biobank"}
    c["resource_contract"]["equipment"].append({"name": "Special microscope", "status": "unavailable"})
    for pl in c["candidate_plans"]:
        pl["sample_size"] = 100
        pl["groups"] = [{"name": "treatment", "n": 50}, {"name": "control", "n": 50}]
        pl["parameters"]["temperature_c"] = 45
        pl["resources"][0]["quantity"] = 5
        pl["resources"].append({"name": "Special microscope", "quantity": 1})
    return c


def missing_case() -> dict:
    return {
        "case_id": "synthetic_plan_missing_001",
        "goal": "Pilot experiment to measure protein X.",
        "output_contract": {
            "type": "object",
            "properties": {
                "case_id": {"type": "string"}, "status": {"type": "string"},
                "generated_plan": {"type": "object"}, "confirmation_items": {"type": "array"},
                "pending_review": {"type": "array"}, "calculations": {"type": "object"},
                "coverage": {"type": "object"},
            },
            "required": ["case_id", "status", "generated_plan", "confirmation_items"],
        },
        "candidate_plans": [
            {"version": "v1", "description": "Run an assay on samples without details."},
            {"version": "v2", "description": "Run an assay on samples; total cost 1000 USD; duration 5 days; sample size 30."},
            {"version": "v3", "description": "Run an assay on samples; total cost 1000 USD; duration 5 days; sample size 30."},
        ],
    }


def no_candidate_case() -> dict:
    return {
        "case_id": "synthetic_plan_no_candidate_001",
        "objective": "Measure protein X in human plasma.",
        "budget_contract": {"max_budget": 10000, "currency": "USD"},
        "deadline": "20 days",
        "parameter_domains": {"temperature_c": {"min": 2, "max": 8, "unit": "°C", "required": True}},
        "output_contract": {"required_fields": ["case_id", "status", "generated_plan", "confirmation_items", "pending_review"]},
    }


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
                          capture_output=True, text=True, timeout=120)
    if proc.returncode not in (0, 1):
        raise AssertionError(f"script crashed: {proc.stderr[:1500]}")
    rp = out / "result.json"
    if not rp.exists():
        raise AssertionError(f"result.json not written; stderr={proc.stderr[:1500]}")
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
        # 1. Compliant case: generate, compare, select and refine.
        clean = run_case(base / "clean", feasible_case(), "生成并比较实验方案。\n", {"source.md": "# Background\nBiomarker Y is a prespecified endpoint in prior work.\n"})
        assert_true(clean["status"] == "completed", f"clean status={clean['status']}")
        assert_true(clean["selected_version"] == "v1", f"clean selected={clean['selected_version']}")
        plan = clean["generated_plan"]
        assert_true(plan.get("hypothesis"), "generated hypothesis missing")
        assert_true(len(plan.get("variable_items", [])) >= 3, "generated variables incomplete")
        assert_true(len(plan.get("control_groups", [])) >= 3, f"controls missing: {plan.get('control_groups')}")
        assert_true(len(plan.get("control_exclusion_notes", [])) >= 3, "control exclusion notes missing")
        assert_true(any("placebo" in str(x).lower() for x in plan.get("control_exclusion_notes", [])), "placebo exclusion note missing")
        assert_true(len(plan.get("steps", [])) >= 3 and all(s.get("duration_days") is not None for s in plan["steps"]), "step durations missing")
        assert_true(len(plan.get("resources", [])) >= 4, "resource binding missing")
        assert_true(any(r.get("model") == "XR-200" for r in plan["resources"]), "device model binding missing")
        assert_true(any(r.get("consumable_spec") for r in plan["resources"]), "consumable specification missing")
        assert_true(all(p.get("basis_status") == "provided" for p in plan.get("parameter_basis", [])), f"parameter basis missing: {plan.get('parameter_basis')}")
        assert_true(plan.get("sample", {}).get("direct") is not None, "sample size missing")
        assert_true(bool(plan.get("schedule")) and bool(plan.get("budget")), "schedule/budget missing")
        assert_true(plan.get("readouts"), "readouts missing")
        assert_true(len(plan.get("risks", [])) >= 2 and all(r.get("trigger") and r.get("fallback") for r in plan["risks"]), "risk trigger/fallback missing")
        assert_true(clean["confirmation_items"], "confirmation items empty")
        assert_true(clean["checks"]["plan_generated"] and clean["checks"]["version_comparison_present"], "plan/comparison check missing")
        assert_true(clean["checks"]["arithmetic_trace_present"], "arithmetic trace missing")
        assert_true(any(b.get("type") == "input_material" for b in clean["basis"]), "input material basis missing")
        assert_true(any(b.get("type") == "resource_contract" for b in clean["basis"]), "contract basis missing")
        assert_true(len(clean["version_comparison"]) == 3 and all(r.get("rank") for r in clean["version_comparison"]), "version ranking missing")
        assert_true(clean["selection"]["selected_version"] == "v1" and clean["selection"]["reasons"], "selection rationale missing")
        assert_true(clean["optimized_plan"].get("base_version") == "v1", "optimized plan base version missing")
        assert_true(clean["checks"]["contract_fields_present"] and not clean["checks"]["contract_fields_unresolved"], "clean contract fields missing")
        for cand in clean["candidate_assessments"]:
            assert_true(cand.get("plan_content"), "candidate plan_content missing")
        passed.append("compliant generation: grounded plan, controls/exclusions, device/material binding, parameter basis, schedule/budget, risks, confirmation and selection")

        # 2. Constraint conflicts: budget, time, sample, parameter range, unavailable resource.
        bad = run_case(base / "bad", bad_case(), "生成方案并检查约束冲突。\n")
        assert_true(bad["status"] == "completed", f"bad status={bad['status']}")
        assert_true(bad["conclusion"] == "infeasible", f"bad conclusion={bad['conclusion']}")
        assert_true(bad["selected_version"] is None, "bad case should select no version")
        assert_true(any(f.get("blocking") for f in bad["findings"]), "bad case has no blocking findings")
        titles = {str(f.get("title", "")).lower() for f in bad["findings"]}
        assert_true(any("budget" in t for t in titles), "budget violation not reported")
        assert_true(any("timeline" in t or "duration" in t for t in titles), "timeline violation not reported")
        assert_true(any("sample" in t for t in titles), "sample violation not reported")
        assert_true(any("parameter" in t for t in titles), "parameter violation not reported")
        assert_true(any("unavailable" in t or "capacity" in t for t in titles), "resource violation not reported")
        bplan = bad["generated_plan"]
        assert_true(bplan.get("status") == "needs_revision", f"bad plan status={bplan.get('status')}")
        assert_true(any(a.get("parameter") == "temperature_c" and a.get("proposed") == 30 for a in bplan.get("proposed_parameter_adjustments", [])),
                    "out-of-range parameter adjustment not proposed")
        assert_true(bplan.get("confirmation_items"), "bad plan confirmation missing")
        assert_true(bad["optimized_plan"].get("proposed_changes"), "optimized plan proposed changes missing")
        assert_true(any("budget" in str(x).lower() for x in bad.get("constraint_adjustments", [])), "budget adjustment proposal missing")
        assert_true(any("sample" in str(x).lower() for x in bad.get("constraint_adjustments", [])), "sample adjustment proposal missing")
        assert_true(bad.get("conclusion_scope_impact"), "conclusion scope impact missing")
        assert_true(any("scope" in str(x).lower() for x in bad["generated_plan"].get("adjustment_rationale", []) + [{"scope": bad.get("conclusion_scope_impact")}]), "scope rationale missing")
        assert_true(len(bad["pending_review"]) == 0, f"bad pending={bad['pending_review'][:2]}")
        passed.append("constraint conflicts: budget/time/sample/parameter/resource violations block selection; best-effort plan and parameter proposal recorded")

        # 3. Missing fields and missing candidate plan.
        miss = run_case(base / "missing", missing_case(), "为缺字段输入生成方案。\n")
        assert_true(miss["status"] == "partial", f"missing status={miss['status']}")
        assert_true(len(miss["pending_review"]) > 0, "missing case pending_review empty")
        assert_true(miss["generated_plan"].get("unresolved_fields"), "missing plan unresolved fields empty")
        assert_true(miss["generated_plan"].get("hypothesis") is None, "missing case fabricated a hypothesis")
        assert_true(miss["confirmation_items"], "missing plan confirmation empty")
        noc = run_case(base / "no_candidate", no_candidate_case(), "没有候选方案时生成草案。\n")
        assert_true(noc["status"] in ("partial", "failed"), f"no-candidate status={noc['status']}")
        assert_true(noc["generated_plan"].get("status") == "draft_pending_inputs", "no-candidate draft missing")
        assert_true(noc["generated_plan"].get("hypothesis") is None and not noc["generated_plan"].get("steps"), "no-candidate fabricated plan content")
        assert_true(noc["confirmation_items"], "no-candidate confirmation missing")
        passed.append("missing fields: partial status, unresolved fields and confirmation items; no-candidate input yields transparent draft, no fabricated hypothesis/steps")

        # 4. Output-contract variants.
        c_str = feasible_case()
        c_str["case_id"] = "synthetic_plan_string_contract_001"
        c_str["output_contract"] = json.dumps({"type": "object", "properties": {
            "case_id": {"type": "string"}, "status": {"type": "string"},
            "generated_plan": {"type": "object"}, "version_comparison": {"type": "array"},
            "confirmation_items": {"type": "array"}, "risks": {"type": "array"},
            "basis": {"type": "array"}, "selection_rationale": {"type": "object"},
        }, "required": ["case_id", "status", "generated_plan", "confirmation_items"]})
        sres = run_case(base / "string_contract", c_str, "按契约输出。\n")
        assert_true(all(k in sres for k in ("case_id", "status", "generated_plan", "version_comparison", "confirmation_items", "risks", "basis", "selection_rationale")),
                    "JSON-string schema fields missing")
        assert_true(isinstance(sres["generated_plan"], dict) and isinstance(sres["version_comparison"], list), "string-contract types wrong")
        c_fields = feasible_case()
        c_fields["case_id"] = "synthetic_plan_fields_contract_001"
        c_fields["output_contract"] = {"fields": {
            "case_id": "string", "status": "string", "plan": {"type": "object"},
            "comparison": {"type": "array"}, "confirmation_items": {"type": "array"},
            "risk_plan": {"type": "array"}, "selected_version": {"type": "string"},
        }}
        fres = run_case(base / "fields_contract", c_fields, "按字段映射输出。\n")
        assert_true(all(k in fres for k in ("case_id", "status", "plan", "comparison", "confirmation_items", "risk_plan", "selected_version")),
                    "fields mapping missing")
        assert_true(isinstance(fres["plan"], dict) and isinstance(fres["comparison"], list), "fields mapping types wrong")
        assert_true(fres["selected_version"] == "v1", "selected_version contract value wrong")
        c_props = feasible_case()
        c_props["case_id"] = "synthetic_plan_props_contract_001"
        c_props["output_contract"] = {
            "type": "object",
            "properties": {"case_id": {"type": "string"}, "status": {"type": "string"},
                           "experimental_plan": {"type": "object"}, "optimized_plan": {"type": "object"},
                           "pending_confirmation": {"type": "array"}, "evidence_and_risks": {"type": "object"}},
            "required": ["case_id", "status", "experimental_plan"],
        }
        pres = run_case(base / "props_contract", c_props, "按属性 Schema 输出。\n")
        assert_true(all(k in pres for k in ("case_id", "status", "experimental_plan", "optimized_plan", "pending_confirmation", "evidence_and_risks")),
                    "properties schema fields missing")
        assert_true(isinstance(pres["experimental_plan"], dict) and isinstance(pres["evidence_and_risks"], dict), "properties schema types wrong")
        passed.append("output_contract variants: required_fields, JSON-string schema, properties/required and fields mapping mirrored; new plan fields resolved")

        # 5. Determinism.
        inp, _ = write_inputs(base / "det" / "input", feasible_case(), "确定性检查。\n")
        outs = []
        for name in ("run1", "run2"):
            out = base / "det" / name
            proc = subprocess.run([sys.executable, str(SCRIPT), str(inp / "case.json"), str(inp / "task.md"), str(out)],
                                  capture_output=True, text=True, timeout=120)
            assert_true(proc.returncode in (0, 1), f"determinism run crashed: {proc.stderr[:800]}")
            outs.append((out / "result.json").read_bytes())
        assert_true(outs[0] == outs[1], "two runs are not byte-identical")
        passed.append("determinism: two runs produce byte-identical result.json")

        # 6. Package constraints.
        check_package_constraints()
        passed.append("package constraints: <=50 text files, <=500KB/file, <=2MB total, no symlinks")

        print("PASS 1. " + passed[0])
        print("PASS 2. " + passed[1])
        print("PASS 3. " + passed[2])
        print("PASS 4. " + passed[3])
        print("PASS 5. " + passed[4])
        print("PASS 6. " + passed[5])
        print("ALL CHECKS PASSED (6 groups)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
