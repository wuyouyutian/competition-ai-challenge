#!/usr/bin/env python3
"""人工标注 3 段，比对规则切分与 gold 的差异。"""
from __future__ import annotations
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
from textutil import norm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOLD = [
    ("method", "我们收集 40 例样本。随机分为两组。"),
    ("method", "用流式检测 T 细胞。"),
    ("result", "A 组肿瘤体积为 420±85 mm³，p=0.012；"),
    ("result", "B 组为 500±90 mm³，p=0.18。"),
    ("claim", "结果提示 X 可能通过 Y 介导"),
    ("limitation", "样本量小，不能排除 Z。"),
]


def main() -> int:
    d = tempfile.mkdtemp(prefix="calib-")
    case = os.path.join(ROOT, "tests", "calibration", "case.json")
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "l1_intake.py"), case, "--out", d], check=True, capture_output=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "l2_audience.py"), case,
                    "--source-index", os.path.join(d, "source_index.json"), "--out", d], check=True, capture_output=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "l3_units.py"), case,
                    "--source-index", os.path.join(d, "source_index.json"),
                    "--audience", os.path.join(d, "audience.json"),
                    "--constraints", os.path.join(d, "constraints.json"), "--out", d], check=True, capture_output=True)
    units = json.load(open(os.path.join(d, "units.json"), encoding="utf-8"))
    got = [(u["unit_type"], u["text"]) for u in units]
    gset = {(t, norm(x)) for t, x in GOLD}
    rset = {(t, norm(x)) for t, x in got}
    missing = [x for x in GOLD if (x[0], norm(x[1])) not in rset]
    extra = [x for x in got if (x[0], norm(x[1])) not in gset]
    report = {"gold_units": len(GOLD), "rule_units": len(got),
              "matches": len(gset & rset), "missing": missing, "extra": extra,
              "known_divergences_before_fix": [
                  {"where": "方法段", "rule": "3 units（收集 / 随机 / 流式各一）", "gold": "2 units（设计一步 + 检测一步）",
                   "resolution": "把“收集/纳入”后接“随机/分组”的相邻句合并为同一 design step"},
                  {"where": "讨论段", "rule": "1 unit（整句被 limitation 吞掉）", "gold": "2 units（claim + limitation）",
                   "resolution": "在“但/然而/不过”且右侧含 limitation cue 时拆成左右两 unit"}],
              "final_match": not missing and not extra}
    json.dump(report, open(os.path.join(ROOT, "tests", "calibration_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
