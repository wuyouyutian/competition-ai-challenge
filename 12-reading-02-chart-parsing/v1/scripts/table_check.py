#!/usr/bin/env python3
"""图-表一致性：把解析结果与原始数据表逐格比对，冲突单独列出。

表格式：CSV/TXT，首行表头；自动识别「分类列 + 数值列（+ 误差列）」。
图与表冲突时两说并存，不用表覆盖图。
"""
from __future__ import annotations

import csv
import os


def read_table(path: str):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = [r for r in csv.reader(fh) if any(str(c).strip() for c in r)]
    if len(rows) < 2:
        return {"columns": [], "rows": []}
    header, body = rows[0], rows[1:]
    return {"columns": [h.strip() for h in header],
            "rows": [[c.strip() for c in r] for r in body]}


def _num(s):
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return None


def compare(parsed: dict, table: dict, tol: float = 0.01) -> dict:
    """bars 与表比对；曲线按 x 匹配表里的两列（x, y）。"""
    cols = table.get("columns") or []
    numeric_cols = [i for i in range(len(cols))
                    if sum(1 for r in table["rows"] if i < len(r) and _num(r[i]) is not None) >= max(1, len(table["rows"]) // 2)]
    conflicts, checked = [], 0
    if parsed.get("bars") and table["rows"]:
        vals = [g["value"] for g in parsed["bars"]]
        for r in table["rows"]:
            nums = [_num(c) for c in r]
            nums = [n for n in nums if n is not None]
            if not nums:
                continue
            want = nums[-1]
            got = min(vals, key=lambda v: abs(v - want)) if vals else None
            checked += 1
            if got is None or abs(got - want) > max(tol * abs(want), 0.005):
                conflicts.append({"table_value": want, "figure_value": got,
                                  "row": r, "delta": None if got is None else round(got - want, 4)})
    elif parsed.get("series") and len(numeric_cols) >= 2 and table["rows"]:
        pts = parsed["series"][0]["points"]
        for r in table["rows"]:
            xs = [_num(r[numeric_cols[0]]), _num(r[numeric_cols[1]])]
            if None in xs:
                continue
            x, y = xs
            near = min(pts, key=lambda p: abs(p[0] - x)) if pts else None
            checked += 1
            if near is None or abs(near[0] - x) > 0.5 or abs(near[1] - y) > max(tol * abs(y), 0.005):
                conflicts.append({"table": [x, y], "figure": near,
                                  "delta": None if near is None else round(near[1] - y, 4)})
    return {"checked": checked, "conflicts": conflicts,
            "consistent": checked > 0 and not conflicts,
            "status": "ok" if checked else "no_table_match"}


if __name__ == "__main__":
    import json, sys
    parsed = json.load(open(sys.argv[1], encoding="utf-8"))
    print(json.dumps(compare(parsed, read_table(sys.argv[2])), ensure_ascii=False)[:500])
