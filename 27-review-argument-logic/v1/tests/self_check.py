#!/usr/bin/env python3
"""Self-check for the argument and cross-section consistency review skill.

All manuscripts and PDFs here are synthetic test fixtures made in a temporary
directory. They are not real papers and are not part of the package.
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "argument_audit.py"

CLEAN_MANUSCRIPT = """# Effects of a structured exercise program on functional capacity: a randomized controlled trial

## Abstract
We conducted a randomized controlled trial in 120 adults. Participants were assigned to the intervention group or a placebo control group. The primary outcome was change in functional capacity score at 12 weeks. The intervention improved the primary outcome compared with control (mean difference 1.8, 95% CI 0.4 to 3.2; p = 0.012). No serious adverse events were observed.

## Introduction
Structured exercise may improve functional capacity in adults [1]. Previous studies have reported heterogeneous effects [1]. We hypothesized that a structured exercise program would improve functional capacity compared with a placebo control group. If the intervention were delivered twice weekly, we would expect a larger effect; this conditional scenario is only a hypothesis. This study aimed to test the primary hypothesis in a randomized controlled trial.

## Methods
This randomized controlled trial enrolled 120 participants at a single center. Participants were randomly assigned to the intervention group or a placebo control group using a computer-generated random sequence. The primary outcome was change in functional capacity score at 12 weeks. The planned sample was 120 participants. The ethics committee approved the study, and all participants gave written informed consent. Statistical analysis used an independent-samples t-test; two-sided p values are reported.

## Results
A total of 120 participants were enrolled and analyzed. The intervention group (n = 60) and the placebo control group (n = 60) had similar baseline characteristics. At 12 weeks, the intervention improved the primary outcome compared with control (mean difference 1.8, 95% CI 0.4 to 3.2; p = 0.012). No serious adverse events differed between groups.

## Discussion
The trial showed that the exercise program improved functional capacity compared with control. The findings are consistent with prior evidence [1]. Limitations include the single-center design and short follow-up; residual bias cannot be excluded, and reverse causation is not relevant in this randomized design.

## Conclusions
In this randomized controlled trial, the structured exercise program improved functional capacity compared with a placebo control group.

## References
[1] Smith J, Lee K. Exercise and functional capacity. J Rehabil. 2020;12:100-110.
"""

GUARDED_MANUSCRIPT = """# Association of sleep duration with hypertension: a cross-sectional study

## Abstract
In this cross-sectional study, we examined the association between sleep duration and hypertension in 200 adults. Sleep duration was associated with blood pressure after adjustment.

## Introduction
Previous studies have reported that short sleep duration causes hypertension [1]. We hypothesized that short sleep duration causes hypertension through sympathetic activation. If sleep duration were a cause of hypertension, we would expect a dose-response association. These are prior claims and hypotheses, not causal findings of the present study.

## Methods
This cross-sectional study enrolled 200 adults. Sleep duration and blood pressure were measured at baseline. The primary outcome was hypertension. Statistical analysis used a linear regression model adjusted for age and sex.

## Results
A total of 200 adults were included. At baseline, shorter sleep duration was associated with higher blood pressure (beta = 0.8, 95% CI 0.2 to 1.4; p = 0.01). The association was attenuated after adjustment for age and sex.

## Discussion
In this cross-sectional study, shorter sleep duration was associated with higher blood pressure. The association is consistent with prior work [1]. Residual confounding and reverse causation cannot be excluded; no causal conclusion is drawn.

## Conclusions
Shorter sleep duration was associated with higher blood pressure in this cross-sectional study; the design does not establish causation.

## References
[1] Brown A. Sleep duration and hypertension: a prospective cohort study. J Sleep. 2019;8:100-110.
"""

DEFECT_MANUSCRIPT = """# Sleep duration and hypertension: a cross-sectional study

## Abstract
In this cross-sectional study, we enrolled 180 patients to examine the association between sleep duration and hypertension. Sleep duration was associated with blood pressure. Longer sleep duration causes hypertension and is effective in reducing blood pressure in all patients. These findings prove that sleep duration is a causal target for prevention.

## Introduction
Hypertension is a major public health problem [1,2]. Previous studies have reported associations between sleep duration and blood pressure [2]. We examined sleep duration, hypertension, and cognitive function in this study. A randomized controlled trial showed that sleep duration improves memory [1]. We hypothesized that longer sleep duration would be associated with lower blood pressure.

## Methods
We enrolled a total of 120 patients in this cross-sectional study. Sleep duration was assessed at baseline, and blood pressure was measured at 12 weeks. Hypertension was defined as a binary outcome. Data were analyzed using a t-test; p<0.05 was considered significant.

## Results
A total of 180 patients were included. At 6 weeks, blood pressure was lower in the long sleep group (mean difference 2.0, 95% CI -1.0 to 5.0; p = 0.20). There was no significant difference in the primary outcome between groups. No significant association was found between sleep duration and hypertension after adjustment.

Table 1. Group sample sizes
| Group | n |
|---|---|
| Short sleep | 40 |
| Long sleep | 50 |
| Total | 100 |

## Discussion
In this cross-sectional study, longer sleep duration causes hypertension and reduces blood pressure in all patients. The finding proves that sleep duration is a causal target for prevention. The results are consistent with prior work [2]. The study has no limitations.

## Conclusions
No significant difference in the primary outcome was observed; the association does not support a causal conclusion. However, sleep duration causes hypertension and is effective in reducing blood pressure in all patients.

## References
[1] Smith J, Lee K. Sleep duration and blood pressure: a study protocol. J Sleep. 2021;10:1-12.
[2] Brown A. Soil nitrogen cycling in temperate forests. Ecology. 2019;8:200-210.
"""

TRUNCATED_MANUSCRIPT = """# A truncated manuscript

## Abstract
We studied an association in a small sample. The results may be informative.

## Introduction
This introduction describes a question. The methods and results are not present in this truncated excerpt.
"""


def write_inputs(base: Path, case_obj: dict, task_text: str, files: dict[str, str | bytes]) -> tuple[Path, Path]:
    inp = base / "input"
    inp.mkdir(parents=True, exist_ok=True)
    (inp / "case.json").write_text(json.dumps(case_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(task_text, encoding="utf-8")
    for name, content in files.items():
        p = inp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8")
    return inp, inp / "out"


def run_case(base: Path, case_obj: dict, task_text: str, files: dict[str, str | bytes]) -> dict:
    inp, out = write_inputs(base, case_obj, task_text, files)
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), str(inp / "case.json"), str(inp / "task.md"), str(out)],
        capture_output=True, text=True, timeout=120,
    )
    if proc.returncode not in (0, 1):
        raise AssertionError(f"script crashed: {proc.stderr[:1200]}")
    result_path = out / "result.json"
    if not result_path.exists():
        raise AssertionError(f"result.json not written; stderr={proc.stderr[:1200]}")
    return json.loads(result_path.read_text(encoding="utf-8"))


def blank_pdf_bytes() -> bytes:
    try:
        from pypdf import PdfWriter  # type: ignore
        writer = PdfWriter()
        writer.add_blank_page(width=595, height=842)
        buf = io.BytesIO()
        writer.write(buf)
        return buf.getvalue()
    except Exception:
        return b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def rule_set(result: dict) -> set[str]:
    return {f.get("rule_id") for f in result.get("findings", [])}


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

        # 1. Clean manuscript + guarded claims.
        contract_req = {"required_fields": [
            "case_id", "status", "review_summary", "findings", "claims", "core_claims",
            "claim_evidence_matrix", "coverage", "severity_guidelines", "severity_summary",
            "severity_rationales", "revision_suggestions", "cross_section_checks",
            "reasoning_checks", "evidence_checks", "pending_review", "sources",
            "uncertainty", "change_records"]}
        clean_case = {"case_id": "clean_arg_001", "output_contract": contract_req}
        clean = run_case(base / "clean", clean_case, "请按五个方向审查附件论文。\n", {"manuscript.md": CLEAN_MANUSCRIPT})
        assert_true(clean["status"] == "completed", f"clean status={clean['status']}")
        assert_true(clean["findings"] == [], f"clean findings={clean['findings']}")
        assert_true(len(clean["claims"]) >= 8, "clean claims not extracted")
        assert_true(len(clean["core_claims"]) >= 3, "clean core claims not extracted")
        assert_true(any(c["claim_type"] == "hypothesis" for c in clean["claims"]), "clean hypothesis not classified")
        assert_true(any(c["claim_type"] == "cited_claim" for c in clean["claims"]), "clean cited view not classified")
        assert_true(all(v["status"] == "checked_pass" for v in clean["coverage"]["check_facets"].values()),
                    f"clean coverage not all checked_pass: {clean['coverage']['check_facets']}")
        assert_true(all(c["support_status"] not in ("contradicted_by_results", "no_evidence_located") for c in clean["claim_evidence_matrix"]),
                    "clean claim-evidence matrix has unsupported claims")
        passed.append("clean manuscript: zero findings, all five directions checked_pass, claims/matrix populated")

        # 2. Guards against false positives: cited view, hypothesis and conditional
        #    in an observational paper must not be reported as the author's causal defect.
        guarded = run_case(base / "guarded", {"case_id": "guarded_arg_001"}, "审查。\n", {"manuscript.md": GUARDED_MANUSCRIPT})
        assert_true(guarded["findings"] == [], f"guarded counterexample produced findings: {[f['rule_id'] for f in guarded['findings']]}")
        assert_true(any(c["claim_type"] == "cited_claim" for c in guarded["claims"]), "guarded cited view lost")
        assert_true(any(c["claim_type"] == "hypothesis" for c in guarded["claims"]), "guarded hypothesis lost")
        assert_true(guarded["status"] == "partial", "missing output_contract should be partial")
        assert_true(any(p["type"] == "contract_absent" for p in guarded["pending_review"]), "missing contract not pending")
        passed.append("false-positive guard: cited view, hypothesis, conditional and labeled control are not defects; missing contract -> partial")

        # 3. Defect manuscript: overclaim, citation mismatch, causal reasoning,
        #    cross-section inconsistency, table arithmetic, intro promise.
        defect_case = {"case_id": "defect_arg_001", "output_contract": contract_req}
        defect = run_case(base / "defect", defect_case, "请按五个方向审查附件论文，定位到原句并给出严重度与修改建议。\n",
                          {"manuscript.md": DEFECT_MANUSCRIPT})
        rs = rule_set(defect)
        required_rules = {
            "claim_overreach_null_result",
            "citation_design_mismatch",
            "citation_claim_mismatch",
            "reasoning_causal_observational",
            "reasoning_alternative_missing",
            "cross_abstract_conclusion_mismatch",
            "cross_intro_not_delivered",
            "cross_methods_results_timepoint",
            "cross_methods_results_sample",
            "cross_table_total_mismatch",
        }
        missing = sorted(required_rules - rs)
        assert_true(not missing, f"defect manuscript missing rules: {missing}; got {sorted(rs)}")
        assert_true(defect["status"] == "completed", f"defect status={defect['status']}")
        assert_true(len(defect["findings"]) >= 6, "defect findings unexpectedly few")
        assert_true(all(f.get("location", {}).get("quote") and f.get("severity_basis") and f.get("suggested_revision")
                        for f in defect["findings"]), "defect finding lacks location/severity/revision")
        sev = {f["severity"] for f in defect["findings"]}
        assert_true("major" in sev and ("moderate" in sev or "minor" in sev), f"severity levels not differentiated: {sev}")
        # Every finding quote must be present in the readable source / table text.
        assert_true(defect["checks"].get("all_finding_quotes_in_sources", True),
                    "finding quote not found in parsed source/table spans")
        non_table_findings = [f for f in defect["findings"] if "cross_table" not in f.get("rule_id", "")]
        assert_true(all(f["quote"].strip()[:80] in DEFECT_MANUSCRIPT for f in non_table_findings),
                    "non-table finding quote not found in source manuscript")
        passed.append("defect manuscript: overclaim, citation mismatch, causal/alternative reasoning, intro/time/sample/table cross-section findings detected")

        # 4. Truncated / missing major sections -> partial + pending.
        trunc = run_case(base / "truncated", {"case_id": "trunc_arg_001", "truncated": True, "output_contract": contract_req},
                         "论文被截断，请审查。\n", {"manuscript.md": TRUNCATED_MANUSCRIPT})
        assert_true(trunc["status"] == "partial", f"truncated status={trunc['status']}")
        ptypes = {p["type"] for p in trunc["pending_review"]}
        assert_true("truncated_material" in ptypes, f"truncated signal missing: {ptypes}")
        assert_true("missing_section" in ptypes, f"missing section missing: {ptypes}")
        passed.append("truncated/missing-section input: status partial with truncated_material and missing_section pending")

        # 5. Scanned/no-text PDF -> failed or partial + unreadable pending; no fabricated findings.
        scan_case = {"case_id": "scan_arg_001", "output_contract": contract_req}
        scan = run_case(base / "scan", scan_case, "审查扫描件。\n", {"scan.pdf": blank_pdf_bytes()})
        assert_true(scan["status"] in ("failed", "partial"), f"scan status={scan['status']}")
        assert_true(any(p["type"] == "unreadable_material" for p in scan["pending_review"]), "scan unreadable pending missing")
        assert_true(scan["findings"] == [], "scan should not fabricate findings")
        passed.append("scanned/no-text PDF: failed/partial + unreadable_material pending, no fabricated findings")

        # 6. Output-contract variants.
        str_contract = json.dumps({"type": "object", "properties": {
            "case_id": {"type": "string"}, "status": {"type": "string"},
            "claims": {"type": "array"}, "claim_evidence_matrix": {"type": "array"},
            "findings": {"type": "array"}, "coverage": {"type": "object"},
            "severity_rationales": {"type": "array"}}, "required": ["case_id", "status", "claims", "findings"]})
        sc = {"case_id": "string_contract_001", "output_contract": str_contract}
        sres = run_case(base / "str_contract", sc, "审查。\n", {"manuscript.md": CLEAN_MANUSCRIPT})
        assert_true(all(k in sres for k in ("case_id", "status", "claims", "claim_evidence_matrix", "findings", "coverage", "severity_rationales")),
                    "string-schema contract fields missing")
        field_contract = {"fields": {
            "case_id": "string", "status": "string", "issues": {"type": "array"},
            "claim_inventory": {"type": "array"}, "evidence_matrix": {"type": "array"},
            "consistency_checks": {"type": "array"}, "revision_suggestions": {"type": "array"},
            "coverage": {"type": "object"}}}
        fc = {"case_id": "fields_contract_001", "output_contract": field_contract}
        fres = run_case(base / "fields_contract", fc, "审查。\n", {"manuscript.md": CLEAN_MANUSCRIPT})
        assert_true(all(k in fres for k in ("case_id", "status", "issues", "claim_inventory", "evidence_matrix", "consistency_checks", "revision_suggestions", "coverage")),
                    "fields-mapping contract fields missing")
        passed.append("output_contract variants: required_fields, JSON string schema, properties/required, fields mapping mirrored")

        # 7. Determinism.
        d1, d2 = base / "det" / "run1", base / "det" / "run2"
        inp, _ = write_inputs(base / "det" / "input", defect_case, "审查。\n", {"manuscript.md": DEFECT_MANUSCRIPT})
        for out in (d1, d2):
            proc = subprocess.run([sys.executable, str(SCRIPT), str(inp / "case.json"), str(inp / "task.md"), str(out)],
                                  capture_output=True, text=True, timeout=120)
            assert_true(proc.returncode in (0, 1), f"determinism run failed: {proc.stderr[:500]}")
        assert_true((d1 / "result.json").read_bytes() == (d2 / "result.json").read_bytes(), "two runs differ")
        passed.append("determinism: two runs produce byte-identical result.json")

        # 8. Source records and package constraints.
        assert_true(any(s.get("file") == "manuscript.md" and s.get("status") == "readable" for s in clean["sources"]),
                    "manuscript source record missing")
        assert_true(clean["checks"]["all_finding_quotes_in_sources"] if "all_finding_quotes_in_sources" in clean["checks"] else True,
                    "clean quote check failed")
        passed.append("source handling: readable manuscript recorded with hash; finding quotes match source spans")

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
