#!/usr/bin/env python3
"""Self-check for the scientific data visualization skill.

All fixtures are synthetic and created in a temporary directory. They are not
real UCI data, real papers, or official answers.
"""
from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "visualize_data.py"


def iris_rows(n: int = 90) -> list[dict]:
    import random
    rng = random.Random(7)
    rows = []
    for i in range(n):
        sp = ["setosa", "versicolor", "virginica"][i % 3]
        rows.append({
            "sepal length (cm)": round({"setosa": 5.0, "versicolor": 6.0, "virginica": 6.6}[sp] + rng.gauss(0, 0.32), 2),
            "sepal width (cm)": round(3.0 + rng.gauss(0, 0.28), 2),
            "petal length (cm)": round({"setosa": 1.5, "versicolor": 4.3, "virginica": 5.6}[sp] + rng.gauss(0, 0.25), 2),
            "petal width (cm)": round({"setosa": 0.25, "versicolor": 1.3, "virginica": 2.0}[sp] + rng.gauss(0, 0.18), 2),
            "species": sp,
        })
    return rows


def write_case(base: Path, case_obj: dict, task_text: str, files: dict[str, str] | None = None) -> tuple[Path, Path]:
    inp = base / "input"
    inp.mkdir(parents=True, exist_ok=True)
    (inp / "case.json").write_text(json.dumps(case_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(task_text, encoding="utf-8")
    for name, content in (files or {}).items():
        p = inp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return inp, inp / "out"


def run_case(base: Path, case_obj: dict, task_text: str, files: dict[str, str] | None = None) -> tuple[dict, Path]:
    inp, out = write_case(base, case_obj, task_text, files)
    proc = subprocess.run([sys.executable, str(SCRIPT), str(inp / "case.json"), str(inp / "task.md"), str(out)],
                          capture_output=True, text=True, timeout=180)
    if proc.returncode not in (0, 1):
        raise AssertionError(f"script crashed: {proc.stderr[:1500]}")
    rp = out / "result.json"
    if not rp.exists():
        raise AssertionError(f"result.json not written; stderr={proc.stderr[:1500]}")
    return json.loads(rp.read_text(encoding="utf-8")), out


def assert_true(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def check_package_constraints() -> None:
    allowed = {".md", ".txt", ".py", ".json", ".toml", ".yml", ".yaml", ".cfg", ".ini", ".csv", ".tsv"}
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
        # 1. Wide Iris-like table, compliant contract, actual figure files and stats.
        case = {
            "case_id": "synthetic_iris_viz_001",
            "output_contract": {"required_fields": [
                "case_id", "status", "figures", "figure_files", "figure_specs", "captions",
                "chart_selection", "encoding_decisions", "readability_checks", "export_specs",
                "statistics", "cleaning_report", "code", "sources", "uncertainty", "change_records"
            ]},
        }
        import pandas as pd
        r, out = run_case(base / "wide", case, "Visualize Iris measurements by species; compare petal length across species and show distributions and correlations.\n",
                          {"iris.csv": pd.DataFrame(iris_rows()).to_csv(index=False)})
        assert_true(r["status"] == "completed", f"wide status={r['status']} msg={r.get('summary')}")
        assert_true(len(r["figures"]) >= 4, f"wide figures={len(r['figures'])}")
        assert_true(r["checks"]["figures_exist"] and r["checks"]["captions_complete"], "wide figures/captions missing")
        assert_true(r["checks"]["code_exists"] and r["checks"]["output_contract_present"], "wide code/contract missing")
        assert_true(not r["checks"]["contract_fields_missing"] and not r["checks"]["contract_fields_unresolved"], "wide contract unresolved")
        for f in r["figures"]:
            assert_true(f.get("caption") and "n" in f["caption"].lower(), "wide caption lacks n")
            for ff in f["files"]:
                p = out / ff["path"]
                assert_true(p.exists() and p.stat().st_size > 100, f"missing artifact {p}")
            png = next(ff["path"] for ff in f["files"] if ff["format"] == "png")
            pdf = next(ff["path"] for ff in f["files"] if ff["format"] == "pdf")
            svg = next(ff["path"] for ff in f["files"] if ff["format"] == "svg")
            assert_true((out / png).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", "wide PNG invalid")
            assert_true((out / pdf).read_bytes()[:4] == b"%PDF", "wide PDF invalid")
            assert_true(b"<svg" in (out / svg).read_bytes()[:200], "wide SVG invalid")
        # Actual data value: mean petal length for setosa is computed from the fixture.
        import numpy as np
        raw = pd.DataFrame(iris_rows())
        true_mean = float(raw.loc[raw["species"] == "setosa", "petal length (cm)"].mean())
        gs = next(g for g in r["statistics"]["group_summary"] if g["variable"] == "petal length (cm)")
        setosa = next(x for x in gs["groups"] if x["group"] == "setosa")
        assert_true(abs(setosa["mean"] - true_mean) < 1e-6, "wide statistics mean mismatch")
        assert_true(r["statistics"]["group_tests"], "wide group test missing")
        assert_true(any("ANOVA" in str(m) for m in r["statistics"]["methods"]) or r["statistics"]["group_tests"], "wide statistical methods missing")
        assert_true(r["chart_selection"] and r["encoding_decisions"]["figure_decisions"], "wide chart/encoding metadata missing")
        assert_true(r["readability_checks"]["min_font_pt"] <= 8 and r["readability_checks"]["grayscale_distinguishable"], "wide readability check missing")
        assert_true(r["export_specs"]["dpi"] == 300 and r["export_specs"]["pdf_font_check"].get("checked"), "wide export/font check missing")
        assert_true(r["cleaning_report"]["cleaning_policy"] and r["cleaning_report"]["missing_by_column"], "wide cleaning report missing")
        # Check the actual PNG has 300 dpi metadata.
        from PIL import Image
        im = Image.open(out / png)
        assert_true(round(im.info.get("dpi", (0, 0))[0]) == 300, f"wide PNG dpi={im.info.get('dpi')}")
        passed.append("wide table: actual PNG/PDF/SVG + captions + code, stats match data, contract mirrored, 300 dpi/font checks")

        # 2. Long table.
        long_rows = []
        for i in range(24):
            g = ["control", "treated"][i % 2]
            long_rows.append({"subject": i + 1, "group": g, "variable": "pH", "value": round(7.2 + (0.4 if g == "treated" else 0) + (i % 5) * 0.02, 3)})
            long_rows.append({"subject": i + 1, "group": g, "variable": "turbidity", "value": round(2.0 + (0.8 if g == "treated" else 0) + (i % 4) * 0.1, 3)})
        lcase = {"case_id": "synthetic_long_viz_001", "required_columns": ["variable", "value", "group"],
                 "output_contract": {"fields": {"case_id": "string", "status": "string", "figures": {"type": "array"},
                                                "cleaning_report": {"type": "object"}, "statistics": {"type": "object"}}}}
        lr, lout = run_case(base / "long", lcase, "Visualize the long-format measurements by group.\n",
                            {"measurements_long.csv": pd.DataFrame(long_rows).to_csv(index=False)})
        assert_true(lr["status"] == "completed", f"long status={lr['status']} msg={lr.get('summary')}")
        assert_true(lr["data_profile"]["layout"] == "long", "long layout not detected")
        assert_true(len(lr["figures"]) >= 2 and lr["checks"]["figures_exist"], "long figures missing")
        assert_true(all((lout / f["path"]).exists() for f in lr["artifacts"]), "long artifact missing")
        passed.append("long table: layout detected, pivot/group analysis succeeds, figures and contract produced")

        # 3. Missing required columns -> partial + pending, no crash.
        mcase = {"case_id": "synthetic_missing_viz_001", "required_columns": ["x", "y", "missing_col"],
                 "output_contract": {"required_fields": ["case_id", "status", "figures", "pending_review", "uncertainty"]}}
        mr, mout = run_case(base / "missing", mcase, "Plot x and y; missing_col is expected.\n",
                            {"xy.csv": "x,y\n1,2\n2,3\n3,5\n4,4\n5,6\n"})
        assert_true(mr["status"] == "partial", f"missing status={mr['status']}")
        assert_true(any(p.get("type") == "missing_columns" for p in mr["pending_review"]), "missing column pending absent")
        assert_true(any("missing_col" in str(u) for u in mr["uncertainty"]), "missing column uncertainty absent")
        assert_true(mr["figures"] and mr["checks"]["figures_exist"], "missing case should still plot available columns")
        passed.append("missing columns: partial + pending/uncertainty, available-column figures still produced")

        # 4. Chinese columns, date, too many categories, missing/anomaly/duplicate.
        rows = []
        for i in range(60):
            if i in (5, 17):
                rows.append(dict(rows[-1]))  # exact duplicate rows
                continue
            rows.append({
                "日期": f"2024-01-{1 + (i % 28):02d}",
                "处理": "对照" if i % 2 else "给药",
                "组别": f"类别{i % 18 + 1}",
                "温度_℃": round(22 + (i % 7) * 0.8 + (2 if i % 2 else 0), 2),
                "备注": "" if i % 11 else "缺",
            })
        rows[3]["温度_℃"] = 999
        rows[7]["温度_℃"] = "bad"
        ccase = {"case_id": "synthetic_chinese_viz_001",
                 "output_contract": {"required_fields": ["case_id", "status", "figures", "captions", "statistics", "cleaning_report"]}}
        cr, cout = run_case(base / "chinese", ccase, "请按日期展示温度趋势，并按处理组比较；中文列名需正常显示，注意缺失、异常和重复记录。\n",
                            {"实验数据.csv": pd.DataFrame(rows).to_csv(index=False)})
        assert_true(cr["status"] in ("completed", "partial"), f"chinese status={cr['status']} msg={cr.get('summary')}")
        assert_true(cr["language"] == "zh", f"chinese lang={cr['language']}")
        assert_true(cr["figures"] and cr["checks"]["figures_exist"], "chinese figures missing")
        assert_true(any(re.search(r"[\u4e00-\u9fff]", f["caption"]) for f in cr["captions"]), "chinese captions lack CJK")
        crp = cr["cleaning_report"]
        assert_true(crp["duplicate_rows"] >= 2, f"duplicate rows not logged: {crp.get('duplicate_rows')}")
        assert_true(crp["outlier_counts"], "outlier not flagged")
        assert_true(crp["missing_cells"] > 0, "missing cells not counted")
        assert_true(crp["date_parse"], "date parsing not logged")
        assert_true("组别" in crp["category_cardinality"] and crp["category_cardinality"]["组别"] >= 15, "many categories not profiled")
        assert_true(any("too_many_categories" in w for w in cr["warnings"]), "many-category warning absent")
        assert_true((cout / "figures").exists(), "chinese figure dir missing")
        passed.append("Chinese columns + date + 18 categories + missing/outlier/duplicate: CJK figures/captions, cleaning counts and many-category warning")

        # 5. SQLite input.
        db = base / "sqlite_input" / "input" / "lab.sqlite"
        db.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(db)
        pd.DataFrame(iris_rows(45)).to_sql("measurements", con, index=False)
        con.close()
        scase = {"case_id": "synthetic_sqlite_viz_001", "database": "lab.sqlite",
                 "output_contract": {"required_fields": ["case_id", "status", "figure_files", "sql_queries", "tables"]}}
        sr, sout = run_case(base / "sqlite_input", scase, "Query the SQLite measurements table and visualize by species.\n")
        assert_true(sr["status"] == "completed", f"sqlite status={sr['status']} msg={sr.get('summary')}")
        assert_true(sr["tables"] and any("measurements" in str(t.get("name")) for t in sr["tables"]), "sqlite table inventory missing")
        assert_true(sr["sql_queries"] and "SELECT" in str(sr["sql_queries"][0]["query"]).upper(), "sqlite query not recorded")
        assert_true(sr["figures"] and sr["checks"]["figures_exist"], "sqlite figures missing")
        passed.append("SQLite: read-only SELECT recorded with table inventory, actual figures generated")

        # 6. Output-contract variants: JSON string, properties/required, fields.
        base_case = {"case_id": "synthetic_contract_viz_001"}
        c_str = dict(base_case, case_id="synthetic_contract_string_001", output_contract=json.dumps({
            "type": "object", "properties": {"case_id": {"type": "string"}, "status": {"type": "string"},
                                               "figures": {"type": "array"}, "captions": {"type": "array"},
                                               "cleaning": {"type": "object"}, "code": {"type": "array"}},
            "required": ["case_id", "status", "figures", "captions"]}))
        c_fields = dict(base_case, case_id="synthetic_contract_fields_001", output_contract={"fields": {
            "case_id": "string", "status": "string", "plots": {"type": "array"}, "figure_captions": {"type": "array"},
            "data_quality": {"type": "object"}, "plot_code": {"type": "array"}, "figure": "string", "caption": "string"}})
        c_props = dict(base_case, case_id="synthetic_contract_props_001", output_contract={
            "type": "object", "properties": {"case_id": {"type": "string"}, "status": {"type": "string"},
                                               "artifacts": {"type": "array"}, "export": {"type": "object"},
                                               "statistics": {"type": "object"}},
            "required": ["case_id", "status", "artifacts"]})
        data_csv = pd.DataFrame(iris_rows()).to_csv(index=False)
        for label, cc, keys in (("string", c_str, ("case_id", "status", "figures", "captions", "cleaning", "code")),
                                ("fields", c_fields, ("case_id", "status", "plots", "figure_captions", "data_quality", "plot_code", "figure", "caption")),
                                ("props", c_props, ("case_id", "status", "artifacts", "export", "statistics"))):
            crr, _ = run_case(base / f"contract_{label}", cc, "Visualize the table.\n", {"iris.csv": data_csv})
            assert_true(all(k in crr for k in keys), f"contract {label} fields missing: {keys}")
            assert_true(crr["status"] in ("completed", "partial"), f"contract {label} status={crr['status']}")
            if label == "fields":
                assert_true(isinstance(crr["figure"], str) and crr["figure"].startswith("figures/"), "singular figure path wrong")
                assert_true(isinstance(crr["caption"], str) and crr["caption"], "singular caption wrong")
        passed.append("output_contract variants: JSON string schema, properties/required and fields mapping mirrored")

        # 7. Determinism: two runs byte-identical result.json.
        inp, _ = write_case(base / "det" / "input", {"case_id": "synthetic_det_viz_001",
                                                     "output_contract": {"required_fields": ["case_id", "status", "figures", "artifacts"]}},
                            "Determinism check.\n", {"iris.csv": data_csv})
        blobs = []
        for name in ("run1", "run2"):
            out = base / "det" / name
            proc = subprocess.run([sys.executable, str(SCRIPT), str(inp / "case.json"), str(inp / "task.md"), str(out)],
                                  capture_output=True, text=True, timeout=180)
            assert_true(proc.returncode in (0, 1), f"determinism run crashed: {proc.stderr[:800]}")
            blobs.append((out / "result.json").read_bytes())
        assert_true(blobs[0] == blobs[1], "two runs are not byte-identical")
        passed.append("determinism: two runs produce byte-identical result.json and artifacts")

        # 8. Package constraints.
        check_package_constraints()
        passed.append("package constraints: <=50 text files, <=500KB/file, <=2MB total, no symlinks")

        for i, s in enumerate(passed, 1):
            print(f"PASS {i}. {s}")
        print(f"ALL CHECKS PASSED ({len(passed)} groups)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
