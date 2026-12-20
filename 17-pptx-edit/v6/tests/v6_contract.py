#!/usr/bin/env python3
"""v6 local acceptance: schema aliases, structured output and real PDF extraction."""
from __future__ import annotations
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(HERE))
import run_case
import fixtures_v5


def alias_case(base: Path) -> dict:
    inp = base / "alias" / "input"
    fixtures_v5.make_input("review_5min", inp, starting_deck=False)
    shutil.move(str(inp / "template.pptx"), str(inp / "official_template.pptx"))
    case = json.loads((inp / "case.json").read_text(encoding="utf-8"))
    case.pop("template", None)
    case.pop("constraints", None)
    case.update({
        "case_id": "alias-case",
        "title": "Alias schema local check",
        "material_path": "source.md",
        "template_pptx": "official_template.pptx",
        "audience": "reviewer",
        "slide_limit": 5,
        "time_minutes": 5,
        "output_contract": {"required_files": ["deck.pptx", "result.json"],
                            "required_fields": ["case_id", "status", "sources"]},
    })
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=1), encoding="utf-8")
    out = base / "alias" / "output"
    summary = run_case.run(str(inp), str(out), dpi=50)
    root = json.loads((out / "result.json").read_text(encoding="utf-8"))
    per_case = json.loads((out / "alias-case" / "result.json").read_text(encoding="utf-8"))
    checks = {
        "run_pass": summary["status"] == "PASS",
        "root_ok": root.get("status") == "ok",
        "root_case_id": root.get("case_id") == "alias-case",
        "contract_flattened": root.get("required_files") == ["deck.pptx", "result.json"],
        "sources_present": any(s.get("type") == "material" for s in root.get("sources", [])),
        "missing_present": isinstance(root.get("missing"), list),
        "uncertainty_present": isinstance(root.get("uncertainty"), list),
        "per_case_contract": per_case.get("case_id") == "alias-case" and per_case.get("status") == "ok",
        "root_deck": (out / "deck.pptx").exists(),
        "root_preview": (out / "preview.pdf").exists() and (out / "preview.png").exists(),
        "change_log": (out / "change_log.json").exists(),
    }
    return {"name": "schema_alias_contract", "checks": checks, "pass": all(checks.values())}


def pdf_case(base: Path) -> dict:
    inp = base / "pdf" / "input"
    fixtures_v5.make_input("review_5min", inp, starting_deck=False)
    source_md = (inp / "source.md").read_text(encoding="utf-8")
    try:
        from docx import Document
        doc = Document()
        for line in source_md.splitlines():
            if line.strip():
                doc.add_paragraph(line)
        docx = inp / "paper.docx"
        doc.save(docx)
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf",
                        "--outdir", str(inp), str(docx)], check=True,
                       capture_output=True, text=True, timeout=120)
        pdf = inp / "paper.pdf"
        if not pdf.exists():
            raise RuntimeError("pdf conversion did not produce paper.pdf")
        case = json.loads((inp / "case.json").read_text(encoding="utf-8"))
        case.pop("template", None)
        case["case_id"] = "pdf-case"
        case["material_path"] = "paper.pdf"
        case["template"] = "template.pptx"
        (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=1), encoding="utf-8")
        out = base / "pdf" / "output"
        summary = run_case.run(str(inp), str(out), dpi=50)
        root = json.loads((out / "result.json").read_text(encoding="utf-8"))
        material = next((s for s in root.get("sources", []) if s.get("type") == "material"), {})
        checks = {
            "run_pass": summary["status"] == "PASS",
            "source_extraction_pdf": material.get("extraction") == "pdf",
            "text_sha_present": bool(material.get("text_sha256")),
            "lines_extracted": material.get("lines", 0) > 0,
            "evidence_pass": root.get("checks", {}).get("decks", [{}])[0].get("evidence_status") == "PASS",
            "preview_exists": (out / "preview.pdf").exists() and (out / "preview.png").exists(),
        }
        return {"name": "pdf_source_contract", "checks": checks, "pass": all(checks.values())}
    except Exception as exc:  # local optional tool failure is reported, not hidden
        return {"name": "pdf_source_contract", "checks": {"available": False},
                "detail": f"{type(exc).__name__}: {str(exc)[:200]}", "pass": False}


def chart_refusal() -> dict:
    with tempfile.TemporaryDirectory(prefix="v6-chart-") as td:
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "make_chart.py"),
                            "--out", str(Path(td) / "chart.png")],
                           capture_output=True, text=True)
        return {"name": "no_synthetic_chart", "checks": {"refused_without_data": r.returncode != 0},
                "detail": (r.stderr or r.stdout).strip()[:180], "pass": r.returncode != 0}


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="pptx-v6-contract-") as td:
        base = Path(td)
        rows = [alias_case(base), pdf_case(base), chart_refusal()]
    report = {"schema": "pptx-v6-contract/v1", "rows": rows,
              "status": "PASS" if all(r["pass"] for r in rows) else "FAIL"}
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
