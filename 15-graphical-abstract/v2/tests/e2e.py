#!/usr/bin/env python3
"""端到端确定性：同一材料跑两个独立进程，比较 panel_map/SVG/PNG/PDF 完整 SHA-256。

只声明“跨进程”（同一机器上两个独立进程、两个干净目录），不声称跨机器。
"""
from __future__ import annotations
import hashlib, json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CASES = ["full", "missing_conclusion", "ambiguous_unit", "mixed_unlabeled"]
FILES = ["panel_map.json", "graphical_abstract.svg", "graphical_abstract.png", "graphical_abstract.pdf"]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def run_pair(case_name):
    dirs = [tempfile.mkdtemp(prefix=f"ga-{case_name}-") for _ in range(2)]
    for d in dirs:
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "run_ga.py"),
                        "--case", os.path.join(ROOT, "examples", f"case_{case_name}.json"),
                        "--out", d], check=True, capture_output=True)
    hashes = [{f: sha(os.path.join(d, f)) for f in FILES} for d in dirs]
    res = json.load(open(os.path.join(dirs[0], "result.json"), encoding="utf-8"))
    return dirs, hashes, res


def main() -> int:
    rows, fails, report = [], 0, {}
    for name in CASES:
        dirs, hashes, res = run_pair(name)
        same = hashes[0] == hashes[1]
        ok = res["checks"]["fail"] == 0 and res["checks"]["pass"] > 0 and same
        fails += 0 if ok else 1
        rows.append((name, res["checks"]["pass"], res["checks"]["fail"],
                     "是" if same else "否", res["render_meta"]["scale"]))
        report[name] = {"pass": res["checks"]["pass"], "fail": res["checks"]["fail"],
                        "same": same, "hashes_a": hashes[0], "hashes_b": hashes[1]}
    lines = ["# 端到端确定性（两次独立进程，完整 SHA-256）", "",
             "比较文件：panel_map.json、SVG、PNG、PDF；只声明跨进程，不声称跨机器。", "",
             "| 材料 | 通过 | FAIL | 四文件哈希一致 | 缩放 |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} |")
    lines += ["", f"结论：**{'PASS' if fails == 0 else 'FAIL'}**", ""]
    open(os.path.join(HERE, "e2e.md"), "w", encoding="utf-8").write("\n".join(lines))
    json.dump(report, open(os.path.join(HERE, "e2e_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    print("\n".join(lines))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
