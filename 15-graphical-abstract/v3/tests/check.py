#!/usr/bin/env python3
"""统一能力检查：pass>0、fail=0、关键能力 ID 全部触发。"""
from __future__ import annotations
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from verify_ga import REQUIRED_IDS as REQUIRED  # noqa: E402
CASES = ["full", "missing_conclusion", "ambiguous_unit", "mixed_unlabeled"]



def main() -> int:
    rows, report, ok_all = [], {}, True
    for name in CASES:
        out = tempfile.mkdtemp(prefix=f"ga-check-{name}-")
        p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "run_ga.py"),
                            "--case", os.path.join(ROOT, "examples", f"case_{name}.json"),
                            "--out", out], capture_output=True, text=True)
        res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
        ids = {c["id"] for c in res["checks"]["items"]}
        missing = [x for x in REQUIRED if x not in ids]
        passed = res["checks"]["pass"]
        failed = res["checks"]["fail"]
        ok = p.returncode == 0 and passed > 0 and failed == 0 and not missing
        ok_all &= ok
        rows.append((name, passed, failed, len(missing), "PASS" if ok else "FAIL"))
        report[name] = {"returncode": p.returncode, "pass": passed, "fail": failed,
                        "missing_required": missing, "status": "PASS" if ok else "FAIL"}
    lines = ["# 图形摘要统一能力检查", "",
             "| 材料 | 通过 | FAIL | 缺关键能力 | 判定 |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} |")
    lines += ["", f"结论：**{'PASS' if ok_all else 'FAIL'}**", ""]
    open(os.path.join(HERE, "check.md"), "w", encoding="utf-8").write("\n".join(lines))
    json.dump(report, open(os.path.join(HERE, "check_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    print("\n".join(lines))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
