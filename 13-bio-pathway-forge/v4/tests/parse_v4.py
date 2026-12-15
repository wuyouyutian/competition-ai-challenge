#!/usr/bin/env python3
"""S2 acceptance: clause parsing recall + coverage audit (v4).

Reads tests/expect_parse.json, parses examples/parse_{en,zh,list,unknown}.txt
and checks counts, edge types, forbidden tokens, compartments and the
material_coverage check through a real run_case invocation.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
EX = ROOT / "examples"
sys.path.insert(0, str(SCRIPTS))

from parse_case import parse_material  # noqa: E402


def _sig(spec: dict) -> set:
    by_id = {e["id"]: e["label"] for e in spec["entities"]}
    return {(by_id[ed["from"]], by_id[ed["to"]], ed["type"]) for ed in spec["edges"]}


def _run_case(text: Path, work: Path) -> dict:
    case = work / (text.stem + ".json")
    case.write_text(json.dumps({"case_id": text.stem, "material_path": str(text)}),
                    encoding="utf-8")
    subprocess.run([sys.executable, str(SCRIPTS / "run_case.py"), "--case", str(case),
                    "--out", str(work / text.stem)], capture_output=True, text=True,
                   timeout=300)
    return json.loads((work / text.stem / "result.json").read_text(encoding="utf-8"))


def main() -> int:
    expect = json.loads((HERE / "expect_parse.json").read_text(encoding="utf-8"))["fixtures"]
    work = Path(tempfile.mkdtemp(prefix="bio-v4-parse-"))
    checks: dict[str, dict] = {}

    for name in ("en", "zh", "list"):
        exp = expect[name]
        spec = parse_material((EX / exp["file"]).read_text(encoding="utf-8"))
        ent_labels = [e["label"] for e in spec["entities"]]
        edges = _sig(spec)
        problems = []
        if len(spec["entities"]) != exp["entities"]:
            problems.append(f'entities {len(spec["entities"])}!={exp["entities"]}')
        if len(spec["edges"]) != exp["edges"]:
            problems.append(f'edges {len(spec["edges"])}!={exp["edges"]}')
        counts: dict[str, int] = {}
        for ed in spec["edges"]:
            counts[ed["type"]] = counts.get(ed["type"], 0) + 1
        if "edge_type_counts" in exp and counts != exp["edge_type_counts"]:
            problems.append(f"type counts {counts}!={exp['edge_type_counts']}")
        for want in exp.get("edge_asserts", []):
            if (want["from"], want["to"], want["type"]) not in edges:
                problems.append(f"missing edge {want}")
        for bad in exp.get("entity_absent", []):
            if bad in ent_labels:
                problems.append(f"stopword became entity: {bad}")
        for label, zone in exp.get("compartment_asserts", {}).items():
            got = next((e["compartment"] for e in spec["entities"] if e["label"] == label), None)
            if got != zone:
                problems.append(f"compartment {label}={got}!={zone}")
        if exp.get("missing_nonempty") and not spec["missing"]:
            problems.append("missing is empty")
        checks[name] = {"pass": not problems, "detail": {
            "entities": len(spec["entities"]), "edges": len(spec["edges"]),
            "edge_types": counts, "labels": ent_labels, "problems": problems}}

    # unknown predicate -> coverage.uncovered lists the line; status partial.
    exp_u = expect["unknown"]
    res = _run_case(EX / exp_u["file"], work)
    unc = res.get("coverage", {}).get("uncovered", [])
    cov_fail = [c["id"] for c in res["checks"]["items"] if c["status"] == "fail"]
    checks["unknown"] = {
        "pass": (res.get("status") == exp_u["status"]
                 and [u["line"] for u in unc] == [exp_u["uncovered_line"]]
                 and cov_fail == ["material_coverage"]),
        "detail": {"status": res.get("status"), "uncovered": unc, "fails": cov_fail}}

    # The three clean fixtures must run clean through verify (0 FAIL) and
    # expose a passing material_coverage check.
    for name in ("en", "zh", "list"):
        res = _run_case(EX / expect[name]["file"], work)
        mc = next((c for c in res["checks"]["items"] if c["id"] == "material_coverage"), None)
        checks[f"run_{name}"] = {
            "pass": res["checks"]["fail"] == 0 and mc is not None and mc["status"] == "pass",
            "detail": {"status": res["status"], "fail": res["checks"]["fail"],
                       "pass": res["checks"]["pass"],
                       "material_coverage": mc and mc["status"]}}

    passed = all(v["pass"] for v in checks.values())
    report = {"schema": "bio-v4-parse/1", "pass": passed,
              "fail_count": sum(0 if v["pass"] else 1 for v in checks.values()),
              "checks": checks}
    (HERE / "parse_v4_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"pass": passed, "fail_count": report["fail_count"],
                      "fail": [k for k, v in checks.items() if not v["pass"]]},
                     ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
