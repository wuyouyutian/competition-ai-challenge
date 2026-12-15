#!/usr/bin/env python3
"""v3 contract gate: case.json -> /app/output contract closure + markdown branch."""
from __future__ import annotations
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REQUIRED = ["case_id", "status", "sources", "uncertainty", "missing"]
FILES = ["deck.pptx", "storyline.json", "paper.json", "result.json", "change_log.json",
         "preview.pdf", "preview.png"]


def run_case(args: list[str]) -> dict:
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_case.py"), *args],
                       capture_output=True, text=True, timeout=600)
    out = {"returncode": r.returncode, "stdout": r.stdout[-1200:], "stderr": r.stderr[-600:]}
    try:
        out["summary"] = json.loads(r.stdout)
    except Exception:
        out["summary"] = None
    return out


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="ppt-v3-contract-"))
    template = tmp / "template.pptx"
    r = subprocess.run([sys.executable, str(ROOT / "examples" / "make_template.py"),
                        "--out", str(template)], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"make_template failed: {r.stderr[-300:]}")

    case = {
        "case_id": "ppt-v3-contract-1",
        "material_path": str(ROOT / "examples" / "paper.md"),
        "template": str(template),
        "slide_limit": 8,
        "output_contract": {"slide_count_max": 8, "audience": "组会", "language": "zh",
                            "notes": True, "previews": ["pdf", "png"]},
    }
    case_path = tmp / "case.json"
    case_path.write_text(json.dumps(case, ensure_ascii=False, indent=1), encoding="utf-8")
    out1 = tmp / "out1"
    run1 = run_case(["--case", str(case_path), "--out", str(out1)])
    res1 = json.loads((out1 / "result.json").read_text(encoding="utf-8")) if (out1 / "result.json").exists() else {}
    fields_present = [k for k in REQUIRED if k in res1]
    files_present = [f for f in FILES if (out1 / f).exists()]
    export_status = (res1.get("checks", {}).get("verify_export") or {}).get("status")
    cov = ((res1.get("checks", {}).get("verify_export") or {}).get("text_coverage") or {}).get("coverage")
    coverage_map = res1.get("stats", {}).get("coverage") or {}

    # markdown branch: no case.json, CLI material/template only
    out2 = tmp / "out2"
    run2 = run_case(["--case", str(tmp / "does-not-exist.json"),
                     "--material", str(ROOT / "examples" / "paper.md"),
                     "--template", str(template), "--out", str(out2)])
    res2 = json.loads((out2 / "result.json").read_text(encoding="utf-8")) if (out2 / "result.json").exists() else {}

    # missing template -> partial + missing entry (no silent fallback)
    out3 = tmp / "out3"
    case3 = dict(case, template=str(tmp / "no-such-template.pptx"), case_id="ppt-v3-notmpl")
    case3_path = tmp / "case3.json"
    case3_path.write_text(json.dumps(case3, ensure_ascii=False, indent=1), encoding="utf-8")
    run3 = run_case(["--case", str(case3_path), "--out", str(out3)])
    res3 = json.loads((out3 / "result.json").read_text(encoding="utf-8")) if (out3 / "result.json").exists() else {}

    report = {
        "case_json_contract": {
            "required": REQUIRED,
            "present": fields_present,
            "count": f"{len(fields_present)}/{len(REQUIRED)}",
            "all_present": len(fields_present) == len(REQUIRED),
            "status": res1.get("status"),
            "case_id": res1.get("case_id"),
            "has_output_contract": "output_contract" in res1,
            "export_status": export_status,
            "export_text_coverage": cov,
            "files_expected": FILES,
            "files_present": files_present,
            "files_count": f"{len(files_present)}/{len(FILES)}",
            "coverage_stats": coverage_map,
            "run_returncode": run1["returncode"],
        },
        "markdown_branch": {
            "status": res2.get("status"),
            "case_id": res2.get("case_id"),
            "has_result": bool(res2),
            "run_returncode": run2["returncode"],
            "files": sorted(p.name for p in out2.iterdir()) if out2.exists() else [],
        },
        "missing_template_negative": {
            "status": res3.get("status"),
            "missing_fields": [m.get("field") for m in res3.get("missing", [])],
            "deck_exists": (out3 / "deck.pptx").exists(),
            "run_returncode": run3["returncode"],
        },
    }
    (HERE / "contract_e2e.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                            encoding="utf-8")
    lines = [
        "# v3 contract gate", "",
        f"- case.json contract fields: {report['case_json_contract']['count']} "
        f"({fields_present})",
        f"- result status: {res1.get('status')}; export: {export_status}; "
        f"export_text_coverage: {cov}",
        f"- files: {report['case_json_contract']['files_count']} {files_present}",
        f"- markdown branch: status={res2.get('status')} case_id={res2.get('case_id')}",
        f"- missing-template: status={res3.get('status')} "
        f"missing={report['missing_template_negative']['missing_fields']} "
        f"deck_exists={report['missing_template_negative']['deck_exists']}",
    ]
    (HERE / "contract_e2e.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    ok = (report["case_json_contract"]["all_present"]
          and len(files_present) == len(FILES)
          and res1.get("status") == "ok"
          and export_status == "PASS"
          and res2.get("status") == "ok"
          and res3.get("status") == "partial"
          and not (out3 / "deck.pptx").exists())
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
