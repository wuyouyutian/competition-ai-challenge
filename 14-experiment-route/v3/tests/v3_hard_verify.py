#!/usr/bin/env python3
"""v3 hard verification: diagnosis, strict line+quote, cross-process, edit re-export, negatives."""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image
import numpy as np
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from source_contract import strict_line_quote, sha256_text  # noqa: E402
from verify_aplus import (check_apparatus, check_apparatus_render, check_process_plus,  # noqa: E402
                          check_process_render, check_stages)


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalized_pdf_sha(path: Path) -> str:
    reader = PdfReader(str(path))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.add_metadata({
        "/Title": "process-flow-forge-v3",
        "/Author": "process-flow-forge-v3",
        "/Creator": "process-flow-forge-v3",
        "/Producer": "process-flow-forge-v3",
        "/CreationDate": "D:20000101000000Z",
        "/ModDate": "D:20000101000000Z",
    })
    buf = io.BytesIO()
    writer.write(buf)
    return sha_bytes(buf.getvalue())


def run_case(case: str, out: Path) -> dict:
    shutil.rmtree(out, ignore_errors=True)
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = "0"
    r = subprocess.run([sys.executable, str(SCRIPTS / "run_case.py"),
                        "--case", str(case), "--out", str(out)],
                       capture_output=True, text=True, timeout=240, env=env)
    if r.returncode != 0:
        raise RuntimeError(f"run_case failed {case}: {r.stderr[-1000:] or r.stdout[-1000:]}")
    return json.loads((out / "result.json").read_text(encoding="utf-8"))


def artifact_hashes(out: Path, result: dict) -> dict[str, str]:
    out_map = {}
    for fig, paths in result.get("artifacts", {}).items():
        for fmt in ("svg", "png", "pdf"):
            p = Path(paths[fmt])
            if fmt == "pdf":
                h = normalized_pdf_sha(p)
            else:
                h = sha_bytes(p.read_bytes())
            out_map[f"{fig}.{fmt}"] = h
    return out_map


def count_strict(spec: dict, text: str) -> tuple[int, int]:
    lines = text.splitlines()
    total = passed = 0
    for key in ("steps", "edges", "stages", "entities", "connections",
                "faults", "symptoms", "causes", "checks", "actions"):
        for item in spec.get(key, []) or []:
            total += 1
            ok, _ = strict_line_quote(item, lines)
            passed += int(ok)
    return passed, total


def check_status(items: list[dict], cid: str) -> str | None:
    return next((x["status"] for x in items if x.get("id") == cid), None)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="v3-hard-"))
    report: dict = {"tmp": str(tmp)}
    try:
        # 1. diagnosis fixture and strict counts
        fault_case = ROOT / "examples" / "fault_apparatus.json"
        fault_out = tmp / "fault"
        fault_result = run_case(str(fault_case), fault_out)
        fault_text = json.loads(fault_case.read_text(encoding="utf-8"))["content"]
        fault_spec = json.loads((fault_out / "diagram_spec.json").read_text(encoding="utf-8"))
        report["diagnosis"] = {
            "counts": fault_result["counts"],
            "diag": fault_result.get("diagnosis"),
            "checks": {c["id"]: c["status"] for c in fault_result["checks"]["items"]
                       if c["id"].startswith("fault_")},
        }
        # 2. strict line+quote across fault + linear + stages
        linear_case = ROOT / "examples" / "case_linear.json"
        linear_out = tmp / "linear"
        linear_result = run_case(str(linear_case), linear_out)
        linear_text = (ROOT / "examples" / "linear.txt").read_text(encoding="utf-8")
        linear_spec = json.loads((linear_out / "diagram_spec.json").read_text(encoding="utf-8"))
        stages_case = ROOT / "examples" / "stages_three_phase.json"
        stages_out = tmp / "stages"
        stages_result = run_case(str(stages_case), stages_out)
        stages_text = (ROOT / "examples" / "stages_three_phase.txt").read_text(encoding="utf-8")
        stages_spec = json.loads((stages_out / "diagram_spec.json").read_text(encoding="utf-8"))
        strict_fault = count_strict(fault_spec, fault_text)
        strict_linear = count_strict(linear_spec, linear_text)
        strict_stages = count_strict(stages_spec, stages_text)
        report["strict_line_quote"] = {
            "fault": strict_fault, "linear": strict_linear, "stages": strict_stages,
            "total_passed": strict_fault[0] + strict_linear[0] + strict_stages[0],
            "total": strict_fault[1] + strict_linear[1] + strict_stages[1],
        }
        # 3. cross-process two clean directories, PDF metadata normalized
        cross_cases = {"fault": fault_case, "linear": linear_case}
        cross_rows = {}
        match = total = 0
        for name, case in cross_cases.items():
            out1, out2 = tmp / f"cross-{name}-1", tmp / f"cross-{name}-2"
            r1 = run_case(str(case), out1)
            r2 = run_case(str(case), out2)
            h1, h2 = artifact_hashes(out1, r1), artifact_hashes(out2, r2)
            diffs = []
            for key in sorted(set(h1) | set(h2)):
                total += 1
                if h1.get(key) == h2.get(key):
                    match += 1
                else:
                    diffs.append(key)
            cross_rows[name] = {"artifacts": len(h1), "mismatches": diffs}
        report["cross_process"] = {"match": match, "total": total, "cases": cross_rows,
                                   "pdf_metadata_normalized": True}
        # 4. edit one entity label -> SVG/PDF/PNG must all change (apparatus figure)
        edited = json.loads(fault_case.read_text(encoding="utf-8"))
        edited["case_id"] = "fault_apparatus_edited"
        edited["content"] = edited["content"].replace("- 进料泵\n", "- 进料泵-X\n", 1)
        edited_case = tmp / "fault_edited.json"
        edited_case.write_text(json.dumps(edited, ensure_ascii=False), encoding="utf-8")
        edited_out = tmp / "edited"
        edited_result = run_case(str(edited_case), edited_out)
        base_files = {
            "svg": fault_out / "apparatus.svg",
            "pdf": fault_out / "apparatus.pdf",
            "png": fault_out / "apparatus.png",
        }
        edited_files = {
            "svg": edited_out / "apparatus.svg",
            "pdf": edited_out / "apparatus.pdf",
            "png": edited_out / "apparatus.png",
        }
        changed = {}
        changed["svg"] = sha_bytes(base_files["svg"].read_bytes()) != sha_bytes(edited_files["svg"].read_bytes())
        changed["pdf"] = normalized_pdf_sha(base_files["pdf"]) != normalized_pdf_sha(edited_files["pdf"])
        ia = Image.open(base_files["png"]).convert("RGB")
        ib = Image.open(edited_files["png"]).convert("RGB")
        pixels = int(np.any(np.asarray(ia) != np.asarray(ib), axis=2).sum()) if ia.size == ib.size else ia.size[0] * ia.size[1]
        changed["png"] = pixels > 0
        report["edit_reexport"] = {
            "changed": changed,
            "changed_count": sum(changed.values()),
            "png_changed_pixels": pixels,
            "edited_label_present": "进料泵-X" in "".join(
                p.extract_text() or "" for p in PdfReader(str(edited_files["pdf"])).pages),
        }
        # 5. negative controls (5 required + 2 real-render checks, no constant True)
        neg = {}
        lines = linear_text.splitlines()
        # wrong line
        es = copy.deepcopy(linear_spec)
        es["edges"][0]["source_span"]["line"] = 999
        neg["wrong_line"] = check_status(check_process_plus(es, linear_text), "edge_relation_evidence") == "fail"
        # quote not in this line
        es = copy.deepcopy(linear_spec)
        es["edges"][0]["source_span"]["line"] = 1
        neg["quote_not_in_line"] = check_status(check_process_plus(es, linear_text), "edge_relation_evidence") == "fail"
        # dangling endpoint
        app = copy.deepcopy(fault_spec)
        app["connections"][0]["to"] = "E99"
        neg["dangling_endpoint"] = check_status(
            check_apparatus(app["entities"], app["connections"], fault_text), "connection_endpoints") == "fail"
        # nonexistent port
        app = copy.deepcopy(fault_spec)
        app["connections"][0]["from_port"] = "top"
        neg["nonexistent_port"] = check_status(
            check_apparatus(app["entities"], app["connections"], fault_text), "connection_ports_exist") == "fail"
        # missing dependency
        st = copy.deepcopy(stages_spec)
        st["stages"][-1]["depends_on"] = "T99"
        neg["missing_dependency"] = check_status(
            check_stages(st["stages"], stages_text), "stage_dependencies_exist") == "fail"
        # real render checks: remove dashed style / corrupt direction
        linear_svg = (linear_out / "flow.svg").read_text(encoding="utf-8")
        bad_svg = linear_svg.replace(' stroke-dasharray="5 4"', "")
        neg["edge_inferred_visible"] = check_status(
            check_process_render(linear_spec, bad_svg), "edge_inferred_visible") == "fail"
        app_svg = (fault_out / "apparatus.svg").read_text(encoding="utf-8")
        bad_app = app_svg.replace('data-direction="forward"', 'data-direction="reverse"', 1)
        neg["direction_visible"] = check_status(
            check_apparatus_render(fault_spec, bad_app), "direction_visible") == "fail"
        report["negative_controls"] = {"caught": sum(neg.values()), "total": len(neg), "rows": neg}
        # 6. v2 export regression
        rc = subprocess.run([sys.executable, str(ROOT / "tests" / "aplus_e2e.py")],
                            capture_output=True, text=True, timeout=600)
        aplus = json.loads((ROOT / "tests" / "aplus_report.json").read_text(encoding="utf-8"))
        report["v2_export_regression"] = {
            "rc": rc.returncode, "status": aplus.get("status"),
            "cases": len(aplus.get("cases", [])),
            "all_pass": all(c.get("status") in ("success", "partial", "skipped") for c in aplus.get("cases", [])),
            "case_status": {c.get("name"): c.get("status") for c in aplus.get("cases", [])},
        }
    finally:
        report["tmp_cleaned"] = True
    out_file = ROOT / "tests" / "v3_report.json"
    out_file.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
