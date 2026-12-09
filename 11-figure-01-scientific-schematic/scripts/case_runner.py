#!/usr/bin/env python3
"""One command: case.json in, figure + report + result.json out.

Material discovery is deliberately forgiving, because the exact key names of the case
manifest are not part of the contract we were given. Order of attempts:

    1. known keys      material_path / material / source / files / inputs / attachments
    2. any nested path  walk the whole manifest for a string that resolves to a file
    3. directory scan   take the first text/csv/tsv/pdf under the input directory

Only if all three fail is the case undetermined. Guessing a key name and giving up when
it is absent would fail cases that are perfectly readable.

Usage:
    python case_runner.py --case /input/case.json --out /app/output --work /app/work
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = "scientific-schematic"
MATERIAL_SUFFIX = {".txt", ".md", ".csv", ".tsv", ".json", ".pdf"}
KEY_CANDIDATES = ("material_path", "material", "source", "input", "file", "path",
                  "files", "inputs", "attachments", "materials", "documents")


def run(script: str, argv: list[str]) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, str(HERE / script), *argv],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def resolve(base: Path, value: str) -> Path | None:
    p = Path(value)
    for cand in (p if p.is_absolute() else base / value, base / p.name):
        if cand.is_file():
            return cand
    return None


def find_material(case_path: Path, case: dict) -> Path | None:
    base = case_path.parent

    def from_node(node) -> Path | None:
        if isinstance(node, str):
            hit = resolve(base, node)
            if hit and hit.suffix.lower() in MATERIAL_SUFFIX:
                return hit
        elif isinstance(node, list):
            for item in node:
                hit = from_node(item)
                if hit:
                    return hit
        elif isinstance(node, dict):
            for key in KEY_CANDIDATES:
                if key in node:
                    hit = from_node(node[key])
                    if hit:
                        return hit
            for value in node.values():
                hit = from_node(value)
                if hit:
                    return hit
        return None

    hit = from_node(case)
    if hit:
        return hit

    # last resort: the input directory itself
    if base.exists():
        for ext in (".txt", ".md", ".csv", ".tsv"):
            found = sorted(p for p in base.glob(f"*{ext}") if p.name != "case.json")
            if found:
                return found[0]
        for ext in (".pdf", ".json"):
            found = sorted(p for p in base.glob(f"*{ext}") if p.name != "case.json")
            if found:
                return found[0]
    return None


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", type=Path, default=Path("/input/case.json"))
    ap.add_argument("--out", type=Path, default=Path("/app/output"))
    ap.add_argument("--work", type=Path, default=Path("/app/work"))
    ap.add_argument("--width-mm", type=float, default=None)
    ap.add_argument("--dpi", type=int, default=None)
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)

    case = {}
    if args.case.exists():
        try:
            case = json.loads(args.case.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            case = {}
    case_id = case.get("case_id") or case.get("id") or case.get("name") or args.case.stem

    canvas = case.get("canvas") if isinstance(case.get("canvas"), dict) else {}
    width_mm = args.width_mm or float(canvas.get("width_mm", 180))
    dpi = args.dpi or int(canvas.get("dpi", 300))

    material = find_material(args.case, case)

    def finish(status: str, notes: list[str], payload: dict) -> int:
        result = {
            "case_id": case_id,
            "input": {"name": material.name if material else None,
                      "sha256": hashlib.sha256(material.read_bytes()).hexdigest() if material else None},
            "run_status": status,
            "notes": notes,
        }
        result.update(payload)
        (args.out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                              encoding="utf-8")
        print(f"result: {status} | {payload.get('figure_type', '-')} | "
              f"FAIL {payload.get('checks', {}).get('FAIL', '-')} -> {args.out / 'result.json'}")
        return 0 if status != "undetermined" else 2

    if not material:
        return finish("undetermined", ["输入目录里找不到可读材料"], {"artifacts": {}})
    if material.suffix.lower() == ".pdf":
        return finish("undetermined",
                      ["PDF 材料需要先转文本（pypdf/pdftotext），当前环境未提供"],
                      {"artifacts": {}})

    spec_path = args.work / "spec.json"
    rc, log = run("parse_material.py", ["--material", str(material), "-o", str(spec_path),
                                        "--width-mm", str(width_mm), "--dpi", str(dpi)])
    if rc != 0 or not spec_path.exists():
        return finish("undetermined", [f"解析失败：{log.strip()[-200:]}"], {"artifacts": {}})

    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    if not spec.get("entities") and not spec.get("series"):
        return finish("undetermined", spec.get("missing", []) or ["材料里没有可绘制的实体或数据"],
                      {"artifacts": {}, "missing": spec.get("missing", [])})

    svg_path = args.out / "figure.svg"
    rc, log = run("build_svg.py", ["--spec", str(spec_path), "-o", str(svg_path)])
    if rc != 0:
        return finish("undetermined", [f"出图失败：{log.strip()[-200:]}"], {"artifacts": {}})

    rc, log = run("export_assets.py", ["--svg", str(svg_path), "--out-dir", str(args.out),
                                       "--width-mm", str(width_mm), "--dpi", str(dpi)])
    export_path = args.out / "export.json"
    export = json.loads(export_path.read_text(encoding="utf-8")) if export_path.exists() else {}

    report_path = args.out / "verify_report.md"
    run("verify_figure.py", ["--spec", str(spec_path), "--svg", str(svg_path),
                             "--material", str(material), "--export", str(export_path),
                             "--out-dir", str(args.out), "-o", str(report_path)])

    checks = {"FAIL": 0, "WARN": 0}
    if report_path.exists():
        head = report_path.read_text(encoding="utf-8")[:400]
        for key in checks:
            import re
            m = re.search(rf"(\d+)\s*{key}", head)
            if m:
                checks[key] = int(m.group(1))

    entities = {e["id"]: e["label"] for e in spec.get("entities", [])}
    evidence = []
    for r in spec.get("relations", [])[:20]:
        evidence.append({
            "claim": f"{entities.get(r['from'], r['from'])} {r['rel']} {entities.get(r['to'], r['to'])}",
            "locator": {"line": int(r["source"][1:]) if r.get("source", "").startswith("L") else None,
                        "field": "relation"},
        })
    for e in spec.get("entities", [])[:20]:
        evidence.append({"claim": f"实体 {e['label']}", "locator": {
            "line": int(e["source"][1:]) if e.get("source", "").startswith("L") else None,
            "field": "entity"}})

    notes = list(spec.get("notes", []))
    if export.get("pdf_mode") != "vector":
        notes.append("PDF 为位图渲染（环境无 cairosvg），文字不可选")
    status = "success" if checks["FAIL"] == 0 and export.get("pdf") else "partial"
    if checks["FAIL"]:
        notes.append(f"校验发现 {checks['FAIL']} 处 FAIL，见 verify_report.md")

    return finish(status, notes, {
        "figure_type": spec.get("figure_type"),
        "artifacts": {"svg": "figure.svg" if svg_path.exists() else None,
                      "png": "figure.png" if (args.out / "figure.png").exists() else None,
                      "pdf": "figure.pdf" if (args.out / "figure.pdf").exists() else None,
                      "report": "verify_report.md" if report_path.exists() else None},
        "export": export,
        "counts": {"entities": len(spec.get("entities", [])),
                   "relations": len(spec.get("relations", [])),
                   "metrics": len(spec.get("metrics", [])),
                   "categories": len(spec.get("categories", []))},
        "evidence": evidence,
        "checks": checks,
        "missing": spec.get("missing", []),
    })


if __name__ == "__main__":
    raise SystemExit(main())
