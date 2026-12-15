#!/usr/bin/env python3
"""解析覆盖回归：中文实体、多分句归属、缺标签、多要素句、undetermined/missing。"""
from __future__ import annotations
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from parse_ga import parse  # noqa: E402
from verify_ga import _strict_source  # noqa: E402


def main() -> int:
    cases = ["full", "missing_conclusion", "ambiguous_unit", "mixed_unlabeled"]
    rows, report, ok_all = [], {}, True
    for name in cases:
        text = open(os.path.join(ROOT, "examples", f"{name}.txt"), encoding="utf-8").read()
        spec = parse(text, name)
        src_lines = text.splitlines()
        # 所有实体/关系/数值逐项 line+quote 严格，且数量 > 0 的项都要有来源。
        bad = []
        for e in spec["entities"]:
            ok, d = _strict_source(e, src_lines)
            if not ok or e["label"] not in e["source"]["quote"]:
                bad.append(f"entity:{e['id']}:{d}")
        for r in spec["relations"]:
            ok, d = _strict_source(r, src_lines)
            if not ok:
                bad.append(f"relation:{r['id']}:{d}")
        for v in spec["values"]:
            ok, d = _strict_source(v, src_lines)
            if not ok or v["raw"] not in v["source"]["quote"]:
                bad.append(f"value:{v['id']}:{d}")
        ok = not bad
        if name == "mixed_unlabeled":
            roles = {p["role"]: p for p in spec["panels"]}
            ok = (ok
                  and roles["problem"]["missing"] is True
                  and roles["approach"]["missing"] is False
                  and roles["finding"]["missing"] is False
                  and roles["implication"]["missing"] is False
                  and any(v["raw"] == "41.5%" and v["status"] == "ok" for v in spec["values"])
                  and any("肿瘤抑制率" in e["label"] for e in spec["entities"])
                  and any("纳米载体" in e["label"] for e in spec["entities"])
                  and len(roles["approach"].get("clauses", [])) >= 1
                  and len(roles["finding"].get("clauses", [])) >= 1)
        if name == "ambiguous_unit":
            ok = ok and any(v["raw"] == "37" and v["status"] == "undetermined" for v in spec["values"])
            ok = ok and any(v["raw"] == "2.4 倍" and v["status"] == "ok" for v in spec["values"])
        if name == "missing_conclusion":
            ok = ok and spec["missing"] == [{"field": "element:implication", "role": "implication",
                                              "reason": "材料未写该要素，不编造"}]
        ok_all &= ok
        rows.append((name, len(spec["entities"]), len(spec["relations"]),
                     len(spec["values"]), "PASS" if ok else "FAIL"))
        report[name] = {"entities": len(spec["entities"]), "relations": len(spec["relations"]),
                        "values": len(spec["values"]), "bad": bad,
                        "status": "PASS" if ok else "FAIL"}
    lines = ["# 图形摘要解析覆盖回归", "",
             "| 材料 | 实体 | 关系 | 数值 | 判定 |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} |")
    lines += ["", f"结论：**{'PASS' if ok_all else 'FAIL'}**", ""]
    open(os.path.join(HERE, "coverage.md"), "w", encoding="utf-8").write("\n".join(lines))
    json.dump(report, open(os.path.join(HERE, "coverage_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    print("\n".join(lines))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
