#!/usr/bin/env python3
"""门 1 量化审计：三示例 + redraw fixture 的标题/图例/标签 bbox。"""
from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import case_runner          # noqa: E402
import layout_plan         # noqa: E402
from bbox_audit import audit_svg  # noqa: E402

PASS, FAIL = 0, 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def fmt(box):
    if not box:
        return "—"
    return f"({box[0]:.0f},{box[1]:.0f})-({box[2]:.0f},{box[3]:.0f})"


def run_case(name: str, tmp: str) -> tuple[dict, dict]:
    case = os.path.join(ROOT, "examples", f"case{name}.json")
    out = os.path.join(tmp, f"out{name or '_workorder'}")
    work = os.path.join(tmp, f"work{name or '_workorder'}")
    res = case_runner.run(case, out, work)
    spec = json.load(open(os.path.join(work, "spec.json"), encoding="utf-8"))
    return res, spec


def audit_case(label: str, res: dict, spec: dict) -> None:
    svg = open(res["artifacts"]["svg"], encoding="utf-8").read()
    a = audit_svg(svg)
    W, H = a["viewBox"]
    by_role = {}
    for item in a["items"]:
        by_role.setdefault(item["role"], []).append(item["bbox"])
    title = union(by_role.get("title", []))
    legend = union([b for role, bs in by_role.items() if role.startswith("legend") for b in bs])
    labels = union([b for role, bs in by_role.items()
                    if role in ("entity-label", "entity-type", "relation-label",
                                "group-label", "axis-label", "tick", "value-label")
                    for b in bs])
    caption = union(by_role.get("caption", []))
    bad = a["outside"]
    check(f"{label} bbox 全部在画布内", not bad,
          f"canvas={W:.0f}x{H:.0f}; title={fmt(title)}; legend={fmt(legend)}; "
          f"labels={fmt(labels)}; caption={fmt(caption)}; outside={len(bad)}")
    if spec.get("material_type") != "data_table":
        p = layout_plan.build(spec)
        check(f"{label} LayoutPlan bbox_ok", bool(p.get("bbox_ok")),
              f"content={p['content']}; outside={[i['id'] for i in p.get('outside', [])]}")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="layout-audit-")
    print("[1] 三示例")
    for name in ("", "_caption", "_chart"):
        res, spec = run_case(name, tmp)
        audit_case(name or "_workorder", res, spec)

    print("\n[2] redraw fixture")
    for state in ("before", "after"):
        case = os.path.join(ROOT, "evidence", f"case_{state}.json")
        # evidence 目录的 case 是相对 material_path，复制到临时目录保持相对路径
        d = os.path.join(tmp, f"redraw-{state}")
        os.makedirs(d, exist_ok=True)
        for fn in (f"case_{state}.json", f"chart_data_{state}.csv"):
            with open(os.path.join(ROOT, "evidence", fn), encoding="utf-8") as src, \
                    open(os.path.join(d, fn), "w", encoding="utf-8") as dst:
                dst.write(src.read())
        cp = os.path.join(d, f"case_{state}.json")
        res = case_runner.run(cp, os.path.join(d, "out"), os.path.join(d, "work"))
        spec = json.load(open(os.path.join(d, "work", "spec.json"), encoding="utf-8"))
        audit_case(f"redraw_{state}", res, spec)

    print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
