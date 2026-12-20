#!/usr/bin/env python3
"""Local smoke checks for the S02 battery-cycle plotting skill."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path


def _run(script: Path, csv_path: Path, req_path: Path, out_dir: Path):
    return subprocess.run(
        [sys.executable, "-B", str(script), str(csv_path), str(req_path), str(out_dir)],
        capture_output=True, text=True, timeout=120,
    )


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    script = root / "plot_cycles.py"
    examples = root / "examples" / "minimal"
    csv_path = examples / "cycles_raw.csv"
    req_path = examples / "requirements.json"
    failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="s02-self-check-") as td:
        td = Path(td)
        out = td / "primary"
        proc = _run(script, csv_path, req_path, out)
        svg = out / "figure.svg"
        result_path = out / "result.json"
        if proc.returncode != 0 or not svg.exists() or not result_path.exists():
            print("primary: FAILED", proc.returncode, proc.stdout[-300:], proc.stderr[-300:])
            failures.append("primary-run")
        else:
            root_el = ET.parse(str(svg)).getroot()
            r = json.loads(result_path.read_text(encoding="utf-8"))
            m = r.get("metrics", {})
            cycles = {c["cycle"]: c for c in r.get("cycles", [])}
            print(f"primary: status={r.get('status')} missing_cycles={m.get('missing_cycles')} "
                  f"target={m.get('target_cycle')} retention={m.get('target_retention_percent')} "
                  f"ce={m.get('target_coulombic_efficiency_percent')}")
            if not root_el.tag.lower().endswith("svg"):
                failures.append("primary-svg")
            if r.get("status") != "partial" or m.get("missing_cycles") != [3]:
                failures.append("primary-missing-cycle")
            if abs((m.get("target_capacity_mAh_g") or 0) - 470.0) > 1e-6:
                failures.append("primary-target-capacity")
            if abs((m.get("target_retention_percent") or 0) - 102.173913) > 1e-4:
                failures.append("primary-retention")
            if abs((m.get("target_coulombic_efficiency_percent") or 0) - 95.918367) > 1e-4:
                failures.append("primary-ce")
            # Missing cycle must remain a gap, never an interpolated point.
            if cycles.get(3, {}).get("valid") is not False or cycles.get(3, {}).get("discharge_specific_capacity_mAh_g") is not None:
                failures.append("primary-gap")
            if cycles.get(3, {}).get("retention_percent") is not None:
                failures.append("primary-no-fabricated-retention")

        # Clean version: remove the incomplete cycle 3, use nested mass config,
        # charge capacity, a different CE definition and baseline=max.
        clean_rows = []
        with csv_path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            fieldnames = reader.fieldnames or []
            for row in reader:
                if row.get("cycle") != "3":
                    clean_rows.append(row)
        clean_csv = td / "clean.csv"
        with clean_csv.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(clean_rows)
        clean_req = td / "clean_req.json"
        clean_req.write_text(json.dumps({
            "case_id": "clean-synthetic",
            "active_material_mass": {"value": 5.0, "unit": "mg"},
            "target_cycle": "last",
            "retention_baseline": "max",
            "capacity_type": "charge",
            "coulombic_efficiency": "charge_over_discharge",
            "figure_width": "7 cm",
        }), encoding="utf-8")
        clean_out = td / "clean_out"
        proc2 = _run(script, clean_csv, clean_req, clean_out)
        clean_result = clean_out / "result.json"
        if proc2.returncode != 0 or not clean_result.exists():
            print("clean: FAILED", proc2.returncode, proc2.stdout[-300:], proc2.stderr[-300:])
            failures.append("clean-run")
        else:
            r2 = json.loads(clean_result.read_text(encoding="utf-8"))
            m2 = r2.get("metrics", {})
            print(f"clean: status={r2.get('status')} target={m2.get('target_cycle')} "
                  f"baseline={m2.get('baseline_cycle')} retention={m2.get('target_retention_percent')} "
                  f"ce={m2.get('target_coulombic_efficiency_percent')}")
            if r2.get("status") != "ok" or m2.get("missing_cycles") != []:
                failures.append("clean-status")
            if m2.get("target_cycle") != 5 or m2.get("baseline_cycle") != 1:
                failures.append("clean-target-baseline")
            if abs((m2.get("target_capacity_mAh_g") or 0) - 440.0) > 1e-6:
                failures.append("clean-charge-capacity")
            if abs((m2.get("target_retention_percent") or 0) - 88.0) > 1e-4:
                failures.append("clean-retention")
            if abs((m2.get("target_coulombic_efficiency_percent") or 0) - 115.789474) > 1e-4:
                failures.append("clean-ce")

        # A missing CSV must fail honestly rather than producing a fake ok.
        missing_out = td / "missing_out"
        proc3 = _run(script, td / "does_not_exist.csv", req_path, missing_out)
        if not (missing_out / "result.json").exists():
            failures.append("missing-csv-no-result")
            print("missing-csv: FAILED no result.json")
        else:
            r3 = json.loads((missing_out / "result.json").read_text(encoding="utf-8"))
            print(f"missing-csv: status={r3.get('status')} rc={proc3.returncode}")
            if r3.get("status") != "failed" or proc3.returncode == 0:
                failures.append("missing-csv-status")

    if failures:
        print("SELF-CHECK FAILED:", ", ".join(failures))
        return 1
    print("SELF-CHECK PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
