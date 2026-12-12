#!/usr/bin/env python3
"""跑 A/B/C 三份材料：L1 抽表 + L2 绑定，汇总七条验收。"""
from __future__ import annotations
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CASES = ["A", "B", "C"]


def run(case: str) -> dict:
    base = os.path.join(ROOT, "examples", case)
    out = tempfile.mkdtemp(prefix=f"bind-{case}-")
    cj = os.path.join(base, "case.json")
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "extract_table.py"), cj,
                    "--base", base, "--out", os.path.join(out, "dataset.json")],
                   check=True, capture_output=True, text=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "map_spec.py"), cj,
                    "--dataset", os.path.join(out, "dataset.json"), "--outdir", out],
                   check=True, capture_output=True, text=True)
    b = json.load(open(os.path.join(out, "bindings.json"), encoding="utf-8"))
    f = json.load(open(os.path.join(out, "figure_spec.json"), encoding="utf-8"))
    return {"bindings": b, "figure": f, "out": out}


def main() -> int:
    rows = []
    for c in CASES:
        r = run(c)
        b = r["bindings"]
        fails = [x["id"] for x in b["validation"] if x["status"] == "fail"]
        rows.append({"case": c, "elements": len(b["elements"]), "coverage": b["coverage"],
                     "unbound": len(b["unbound"]), "missing": len(b["missing"]),
                     "fails": fails, "axes": [a["axis_id"] for a in b["axes"]]})
        if c == "C":
            print("C axes:", [(a["axis_id"], a["pane_id"], a["x"].get("inherits_from")) for a in b["axes"]])
            print("C share:", [(p["pane_id"], p["share"]) for p in b["panels"]])
            print("C clim:", [(a["axis_id"], (a["clim"] or {}).get("min"), (a["clim"] or {}).get("max"),
                               (a["clim"] or {}).get("legend_id")) for a in b["axes"] if a.get("clim")])
        print(c, json.dumps(rows[-1], ensure_ascii=False))
        if b["missing"]:
            print(c, "missing sample:", json.dumps(b["missing"][:2], ensure_ascii=False))
    open(os.path.join(HERE, "report.json"), "w", encoding="utf-8").write(
        json.dumps(rows, ensure_ascii=False, indent=1))
    bad = [r for r in rows if r["fails"]]
    print("结论:", "PASS" if not bad else "FAIL")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
