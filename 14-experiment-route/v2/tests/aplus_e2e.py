#!/usr/bin/env python3
"""End-to-end checks for A+ (steps, route, apparatus spike, long text, PDF)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))

from run_case import run  # noqa: E402


def _run(case: str, out: Path) -> dict:
    shutil.rmtree(out, ignore_errors=True)
    r = run(str(case), str(out))
    assert (out / "result.json").exists(), "result.json missing"
    assert (out / "diagram_spec.json").exists(), "diagram_spec.json missing"
    return r


def _check(r: dict, expect_status: str, *, fail: bool = False) -> None:
    assert r["status"] == expect_status, (r["status"], r.get("missing"), r["checks"]["fail"])
    if fail:
        assert r["checks"]["fail"] == 0, [c for c in r["checks"]["items"] if c["status"] == "fail"]


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="aplus-e2e-"))
    rows = []
    try:
        # 1. linear
        r = _run(ROOT / "examples/case_linear.json", tmp / "linear")
        _check(r, "success", fail=True)
        assert r["counts"]["steps"] == 5
        assert (tmp / "linear/flow.pdf").exists()
        rows.append(("linear", "success", "steps=5, export checks pass"))

        # 2. loop: missing must force partial
        r = _run(ROOT / "examples/case_loop.json", tmp / "loop")
        _check(r, "partial", fail=True)
        assert any(m["field"].startswith("loop_count:") for m in r["missing"])
        rows.append(("loop", "partial", "loop_count missing is visible"))

        # 3. parallel
        r = _run(ROOT / "examples/case_parallel.json", tmp / "parallel")
        _check(r, "success", fail=True)
        rows.append(("parallel", "success", "parallel merge checks pass"))

        # 4. technical route
        r = _run(ROOT / "examples/stages_three_phase.json", tmp / "stages")
        _check(r, "success", fail=True)
        assert r["counts"]["stages"] == 3
        assert (tmp / "stages/route.pdf").exists()
        rows.append(("stages", "success", "3 stages, route PDF/PNG"))

        # 5. apparatus spike
        r = _run(ROOT / "examples/spike_apparatus.json", tmp / "spike")
        _check(r, "success", fail=True)
        assert r["counts"]["entities"] == 3
        assert r["counts"]["connections"] == 2
        assert (tmp / "spike/apparatus.pdf").exists()
        rows.append(("spike", "success", "3 entities, 2 connections, apparatus PDF/PNG"))

        # 6. long text: no wrap truncation; full text survives PDF extraction
        long_text = ("① " + "称取前驱体并加入去离子水，" * 16 +
                     "\n② 转入反应釜，180 ℃ 保温 6 h\n")
        p = tmp / "long.json"
        p.write_text(json.dumps({"case_id": "long", "title": "长文本", "content": long_text},
                                ensure_ascii=False), encoding="utf-8")
        r = _run(p, tmp / "long")
        _check(r, "success", fail=True)
        pdf_check = [c for c in r["checks"]["items"] if c["id"] == "pdf_text_complete"][0]
        assert pdf_check["status"] == "pass", pdf_check
        rows.append(("long_text", "success", "PDF text complete, no truncation"))

        # 7. PDF input adapter (LibreOffice is available in the target image;
        # if not, report skipped rather than claiming a pass).
        soffice = shutil.which("soffice")
        if soffice:
            html = tmp / "input.html"
            html.write_text(
                "<html><meta charset='utf-8'><body>"
                "<p>图 1 水热法制备流程</p><p>① 称取 2.0 g 前驱体</p>"
                "<p>② 加入 20 mL 水，搅拌 10 min</p><p>③ 转入反应釜，180 ℃ 保温 6 h</p>"
                "</body></html>", encoding="utf-8")
            subprocess.run([soffice, "--headless", "--convert-to", "pdf",
                            "--outdir", str(tmp), str(html)],
                           check=True, capture_output=True, timeout=120)
            pdf = tmp / "input.pdf"
            if pdf.exists():
                p = tmp / "pdf.json"
                p.write_text(json.dumps({"case_id": "pdf", "title": "PDF",
                                         "material_path": str(pdf)}, ensure_ascii=False),
                             encoding="utf-8")
                r = _run(p, tmp / "pdf")
                _check(r, "success", fail=True)
                assert r["source"]["kind"] == "pdftotext"
                rows.append(("pdf_input", "success", "pdftotext adapter, 3 steps"))
            else:
                rows.append(("pdf_input", "skipped", "LibreOffice produced no PDF"))
        else:
            rows.append(("pdf_input", "skipped", "soffice not installed"))

        report = {"status": "pass", "cases": [{"name": n, "status": s, "evidence": e}
                                              for n, s, e in rows], "tmp": str(tmp)}
        (HERE / "aplus_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0
    except Exception as exc:  # noqa: BLE001
        report = {"status": "fail", "error": f"{type(exc).__name__}: {exc}", "cases": rows,
                  "tmp": str(tmp)}
        (HERE / "aplus_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
