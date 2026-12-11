#!/usr/bin/env python3
"""端到端确定性：同一材料跑两个独立进程，比对 SVG/PNG/PDF 字节哈希。"""
from __future__ import annotations
import hashlib, json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CASES = ["full", "missing_conclusion", "ambiguous_unit"]


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()[:16]


def main() -> int:
    rows, fails = [], 0
    for name in CASES:
        dirs = [tempfile.mkdtemp(prefix=f"ga-{name}-") for _ in range(2)]
        for d in dirs:
            subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "run_ga.py"),
                            "--case", os.path.join(ROOT, "examples", f"case_{name}.json"),
                            "--out", d], check=True, capture_output=True)
        hashes = [{f: sha(os.path.join(d, f"graphical_abstract.{f}")) for f in ("svg", "png", "pdf")}
                  for d in dirs]
        same = hashes[0] == hashes[1]
        res = json.load(open(os.path.join(dirs[0], "result.json"), encoding="utf-8"))
        ok = res["checks"]["fail"] == 0 and same
        fails += 0 if ok else 1
        rows.append((name, res["checks"]["pass"], res["checks"]["fail"],
                     "是" if same else "否", res["render_meta"]["scale"]))

    lines = ["# 端到端确定性（两次独立进程）", "",
             "| 材料 | 通过 | FAIL | SVG/PNG/PDF 哈希一致 | 缩放 |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} |")
    lines += ["", f"结论：**{'PASS' if fails == 0 else 'FAIL'}**", ""]
    open(os.path.join(HERE, "e2e.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
