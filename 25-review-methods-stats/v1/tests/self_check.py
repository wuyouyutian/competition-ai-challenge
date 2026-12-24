#!/usr/bin/env python3
"""Self-check for the methods/statistics review skill.

All manuscripts and PDFs used here are synthetic test fixtures generated in a
temporary directory. They are not real papers and are not part of the package.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "review_audit.py"

CLEAN_MANUSCRIPT = """# Effects of a structured exercise program on functional capacity: a randomized controlled trial

## Abstract
We conducted a randomized controlled trial to evaluate a structured exercise program in 120 adults. Participants were assigned to the intervention group or a placebo control group. The primary outcome was change in functional capacity score at 12 weeks. The intervention improved the primary outcome compared with control (mean difference 1.8, 95% CI 0.4 to 3.2; t(118) = 2.55, p = 0.012). No serious adverse events were observed.

## Introduction
Structured exercise may improve functional capacity in adults [1]. Previous studies have reported heterogeneous effects.

## Methods
This randomized controlled trial enrolled 120 participants at a single center. Inclusion criteria were age 40 to 75 years and stable clinical status; exclusion criteria were recent surgery and cognitive impairment. Participants were randomly assigned to the intervention group or a placebo control group using a computer-generated random sequence, with allocation concealment by sequential sealed envelopes. Participants, providers, and outcome assessors were blinded (double-blind). The primary outcome was change in functional capacity score at 12 weeks, defined as the difference from baseline to week 12 on a 0-100 scale. Sample size was calculated using an effect size of 0.5, alpha of 0.05, and 80% power, with SPSS version 26; the planned sample was 120 participants. The trial was registered at ClinicalTrials.gov (NCT00000000). Reporting followed the CONSORT guideline. The ethics committee approved the study (approval number 2024-001), and all participants gave written informed consent. No participants were lost to follow-up or withdrew (no attrition). Adverse events were recorded at each visit. Statistical analysis used an independent-samples t-test, Shapiro-Wilk test for normality, and a linear regression model; two-sided p values are reported.

## Results
A total of 120 participants were enrolled and analyzed. The intervention group (n = 60) and the placebo control group (n = 60) had similar baseline characteristics. At 12 weeks, the intervention group improved the primary outcome compared with control (mean difference 1.8, 95% CI 0.4 to 3.2; t(118) = 2.55, p = 0.012). No adverse events differed between groups.

## Discussion
The trial showed that the exercise program improved functional capacity compared with control. The findings are consistent with prior evidence [1]. Limitations include the single-center design and short follow-up; residual bias cannot be excluded.

## Conclusions
In this randomized controlled trial, the structured exercise program improved functional capacity compared with a placebo control group.

## Ethics statement
The ethics committee approved the study, and all participants provided written informed consent.

## Funding and conflict of interest
This work was supported by a research grant. The authors declare no conflict of interest.

## Data availability
Data availability: the de-identified dataset is available from the corresponding author on reasonable request.

## References
[1] Smith J, Lee K. Exercise and functional capacity. J Rehabil. 2020;12:100-110.
"""

NORMAL_MANUSCRIPT = """# Association of sleep duration with hypertension: a cross-sectional study

## Abstract
In this cross-sectional study, we evaluated 200 patients to examine the association between sleep duration and hypertension. Sleep duration was divided at a cutoff into short and long groups. Hypertension was defined as a binary outcome. Longer sleep duration was associated with lower blood pressure and was effective in improving blood pressure. We enrolled 200 patients from a hospital cohort.

## Introduction
Hypertension is a major public health problem [1,2]. Sleep duration has been associated with blood pressure in previous studies [2].

## Methods
We enrolled a total of 180 patients in this cross-sectional study. Sleep duration was divided at a cutoff into short and long groups. Hypertension was defined as a binary outcome. Data were analyzed using a t-test; p<0.05 was considered significant. Missing data were present for sleep duration. Patients were compared between short and long sleep groups. We used no imputation.

## Results
Blood pressure was lower in the long sleep group (mean difference 5.2, 95% CI 8.0 to 2.0; p<0.05). A total of 180 patients were included. Among them, 90/200 (40%) had hypertension. There was no significant difference in the primary outcome between groups in the adjusted analysis, although one subgroup showed p=1.2.

## Table 1. Baseline sample by group
| Group | n |
|---|---|
| Short sleep | 40 |
| Long sleep | 50 |
| Total | 100 |

## Discussion
In this cross-sectional study, longer sleep duration causes hypertension and reduces blood pressure. The finding was effective in improving outcomes. Multiple outcomes and subgroups were examined without correction.

## Conclusions
Sleep duration causes hypertension and is effective in reducing blood pressure in all patients.

## References
[1] Smith J. Sleep and blood pressure. J Sleep. 2020;1:1-5.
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
        capture_output=True, text=True, timeout=90,
    )
    if proc.returncode not in (0, 1):
        raise AssertionError(f"script crashed: {proc.stderr[:1000]}")
    result_path = out / "result.json"
    if not result_path.exists():
        raise AssertionError(f"result.json not written; stderr={proc.stderr[:1000]}")
    return json.loads(result_path.read_text(encoding="utf-8"))


def blank_pdf_bytes() -> bytes:
    try:
        from pypdf import PdfWriter  # type: ignore
        import io
        writer = PdfWriter()
        writer.add_blank_page(width=595, height=842)
        buf = io.BytesIO()
        writer.write(buf)
        return buf.getvalue()
    except Exception:
        return b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"


def text_pdf_bytes(text: str) -> bytes | None:
    """Create a one-page text-layer PDF if matplotlib is available (optional)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_pdf import PdfPages
        import io
        lines: list[str] = []
        for para in text.splitlines():
            if not para.strip():
                lines.append("")
                continue
            lines.extend(textwrap.wrap(para, 105))
        fig = plt.figure(figsize=(8.27, 11.69))
        for i, line in enumerate(lines[:75]):
            fig.text(0.05, 0.96 - i * 0.012, line, fontsize=7)
        buf = io.BytesIO()
        with PdfPages(buf) as pdf:
            pdf.savefig(fig)
        plt.close(fig)
        return buf.getvalue()
    except Exception:
        return None


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def finding_rules(result: dict) -> set[str]:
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

        # 1. Clean compliant manuscript: no fabricated findings, all coverage pass.
        clean_case = {
            "case_id": "synthetic_clean_001",
            "materials": [{"name": "manuscript.md", "path": "manuscript.md"}],
            "output_contract": {"required_fields": ["case_id", "status", "review_summary", "findings", "coverage", "pending_review", "uncertainty", "sources", "change_records"]},
        }
        clean = run_case(base / "clean", clean_case, "请审查稿件的五个检查面与六个审查面。\n", {"manuscript.md": CLEAN_MANUSCRIPT})
        assert_true(clean["status"] == "completed", f"clean status={clean['status']}")
        assert_true(clean["findings"] == [], f"clean manuscript produced fabricated findings: {[(f['rule_id'], f['quote']) for f in clean['findings']]}")
        assert_true(all(v["status"] == "checked_pass" for v in clean["coverage"]["check_facets"].values()), "clean coverage not all checked_pass")
        assert_true(all(v["status"] == "checked_pass" for v in clean["coverage"]["review_facets"].values()), "clean review coverage not all checked_pass")
        assert_true(clean["checks"]["contract_fields_present"], "clean contract fields missing")
        assert_true(clean["checks"]["all_finding_quotes_in_sources"], "clean quote check failed")
        passed.append("clean compliant manuscript: zero fabricated findings, all coverage checked_pass")

        # 2. Defect-laden manuscript with known defects and a different contract shape.
        normal_case = {
            "case_id": "synthetic_normal_001",
            "materials": [{"name": "manuscript.md", "path": "manuscript.md"}],
            "output_contract": {
                "fields": {
                    "case_id": "string", "overall_assessment": {"type": "string"},
                    "issues": {"type": "array"}, "coverage_matrix": {"type": "object"},
                    "status": {"type": "string"}, "sources_used": {"type": "array"},
                }
            },
        }
        normal = run_case(base / "normal", normal_case, "Review this manuscript. 检查研究设计、变量定义、统计方法、样本量与检验效能、结果报告。\n",
                          {"manuscript.md": NORMAL_MANUSCRIPT})
        rules = finding_rules(normal)
        expected = {
            "variable_model_mismatch", "stats_p_invalid", "stats_ci_invalid",
            "fact_total_n_inconsistent", "fact_table_total_mismatch",
            "fact_fraction_percent_mismatch", "citation_missing_reference_entry",
            "academic_ethics_missing", "argument_causal_overclaim_observational",
            "sample_size_power_missing", "design_inclusion_criteria_missing",
            "stats_multiple_comparisons_missing", "stats_test_statistic_df_missing",
            "variable_cutoff_missing", "stats_exact_p_missing",
            "argument_positive_abstract_vs_null_result",
        }
        missing = sorted(expected - rules)
        assert_true(not missing, f"known defects not detected: {missing}; got {sorted(rules)}")
        assert_true(all(f["location"].get("quote") and f["location"].get("file") for f in normal["findings"]), "finding missing source location")
        assert_true(normal["checks"]["all_finding_quotes_in_sources"], "normal quote verification failed")
        assert_true(normal["checks"]["contract_fields_present"], "normal contract fields missing")
        for field in ("overall_assessment", "issues", "coverage_matrix", "sources_used"):
            assert_true(field in normal, f"contract field missing from top-level: {field}")
        assert_true(len(normal["issues"]) == len(normal["findings"]), "issues alias not mapped to findings")
        assert_true(normal["status"] == "completed", f"normal status={normal['status']}")
        passed.append("known-defect manuscript: expected defect rules detected, quotes/locations/contract fields verified")

        # 3. Scanned/unreadable PDF: partial/failed + pending review, no invented findings.
        scan_case = {
            "case_id": "synthetic_scan_001",
            "materials": [{"path": "scanned.pdf"}],
            "output_contract": {"properties": {
                "case_id": {"type": "string"}, "status": {"type": "string"},
                "findings": {"type": "array"}, "pending_review": {"type": "array"},
                "sources": {"type": "array"}, "coverage": {"type": "object"},
            }},
        }
        scan = run_case(base / "scan", scan_case, "审查扫描稿件。\n", {"scanned.pdf": blank_pdf_bytes()})
        assert_true(scan["status"] in ("partial", "failed"), f"scan status={scan['status']}")
        assert_true(scan["findings"] == [], "scanned PDF should not produce hallucinated findings")
        assert_true(any(p.get("type") == "unreadable_material" for p in scan["pending_review"]), "scan pending_review missing unreadable_material")
        assert_true(all(v["status"] == "not_checked" for v in scan["coverage"]["check_facets"].values()), "scan coverage should be not_checked")
        assert_true(all(f in scan for f in ("case_id", "status", "findings", "pending_review", "sources", "coverage")), "scan contract fields missing")
        passed.append("scanned/unreadable PDF: failed/partial with pending_review, no fabricated findings")

        # 4. Missing output_contract: partial + pending contract_absent, generic result retained.
        missing_contract_case = {"case_id": "synthetic_nocontract_001", "materials": [{"path": "manuscript.md"}]}
        no_contract = run_case(base / "nocontract", missing_contract_case, "Review the manuscript.\n", {"manuscript.md": CLEAN_MANUSCRIPT})
        assert_true(no_contract["status"] == "partial", f"no-contract status={no_contract['status']}")
        assert_true(any(p.get("type") == "contract_absent" for p in no_contract["pending_review"]), "contract_absent not recorded")
        assert_true(no_contract["contract_fields_applied"] == [], "no contract fields should be applied")
        assert_true(no_contract["findings"] == [], "clean no-contract manuscript should not get fabricated findings")
        unres_case = {"case_id": "synthetic_unresolved_001", "output_contract": {"required_fields": ["case_id", "findings", "mystery_metric"]}}
        unres = run_case(base / "unresolved", unres_case, "Review.\n", {"manuscript.md": CLEAN_MANUSCRIPT})
        assert_true(unres["status"] == "partial", f"unresolved contract field status={unres['status']}")
        assert_true("mystery_metric" in unres, "unresolved contract field key missing from output")
        assert_true(any(p.get("type") == "contract_field_unresolved" for p in unres["pending_review"]), "contract_field_unresolved not pending")
        assert_true(any("mystery_metric" in str(p.get("reason", "")) for p in unres["pending_review"]), "unresolved field name not in pending detail")
        passed.append("missing output_contract/unresolved field: partial + pending contract_absent/contract_field_unresolved, readable manuscript still audited")

        # 5. Contract variants: JSON-string schema and top-level mapping.
        schema_str = json.dumps({"type": "object", "properties": {"case_id": {"type": "string"}, "status": {"type": "string"}, "findings": {"type": "array"}, "coverage": {"type": "object"}}, "required": ["case_id", "status", "findings"]})
        string_case = {"case_id": "synthetic_str_001", "output_contract": schema_str}
        string_res = run_case(base / "string_contract", string_case, "Audit.\n", {"manuscript.md": CLEAN_MANUSCRIPT})
        assert_true(all(f in string_res for f in ("case_id", "status", "findings", "coverage")), "JSON-string contract fields missing")
        assert_true(string_res["findings"] == [], "clean JSON-string contract case has findings")
        top_case = {"case_id": "synthetic_top_001", "output_contract": {"case_id": "string", "status": "string", "findings": "array", "notes": "string"}}
        top_res = run_case(base / "top_contract", top_case, "Audit.\n", {"manuscript.md": CLEAN_MANUSCRIPT})
        assert_true(all(f in top_res for f in ("case_id", "status", "findings", "notes")), "top-level contract fields missing")
        passed.append("output_contract variants: JSON-string schema and top-level field mapping both mirrored")

        # 6. Determinism: two runs produce byte-identical result.json.
        out_dir_1 = base / "repeat" / "run1"
        out_dir_2 = base / "repeat" / "run2"
        inp_dir = base / "repeat" / "input"
        inp_dir.mkdir(parents=True, exist_ok=True)
        (inp_dir / "case.json").write_text(json.dumps(normal_case, ensure_ascii=False, indent=2), encoding="utf-8")
        (inp_dir / "task.md").write_text("Review.\n", encoding="utf-8")
        (inp_dir / "manuscript.md").write_text(NORMAL_MANUSCRIPT, encoding="utf-8")
        for out_dir in (out_dir_1, out_dir_2):
            proc = subprocess.run([sys.executable, str(SCRIPT), str(inp_dir / "case.json"), str(inp_dir / "task.md"), str(out_dir)], capture_output=True, text=True, timeout=90)
            assert_true(proc.returncode in (0, 1), "repeat run crashed")
        assert_true((out_dir_1 / "result.json").read_bytes() == (out_dir_2 / "result.json").read_bytes(), "two runs are not byte-identical")
        passed.append("determinism: two runs on the same inputs produce identical result.json")

        # 7. Optional text-layer PDF.
        pdf_bytes = text_pdf_bytes(CLEAN_MANUSCRIPT)
        if pdf_bytes:
            pdf_case = {"case_id": "synthetic_pdf_001", "materials": ["paper.pdf"], "output_contract": {"required": ["case_id", "status", "findings"]}}
            pdf_res = run_case(base / "pdf", pdf_case, "Audit PDF.\n", {"paper.pdf": pdf_bytes})
            pdf_sources = [s for s in pdf_res["sources"] if s.get("file") == "paper.pdf"]
            assert_true(pdf_sources and pdf_sources[0].get("status") == "readable", "text PDF not readable")
            assert_true(pdf_sources[0].get("method") in ("pypdf", "pdfplumber", "pymupdf", "pdftotext"), "unexpected PDF method")
            assert_true(pdf_res["status"] == "completed", f"PDF status={pdf_res['status']}")
            assert_true(pdf_res["findings"] == [], "clean text PDF produced findings")
            passed.append(f"text-layer PDF: parsed via {pdf_sources[0].get('method')}, clean coverage pass")
        else:
            print("SKIP: optional text-layer PDF check (matplotlib not available)", flush=True)

    # 8. Package constraints.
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
