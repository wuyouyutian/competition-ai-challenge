#!/usr/bin/env python3
"""判据 2 验收：三案例 × 5/15 min × 导师/评审/同行。

每个组合都实际跑 L1-L4（不生成 deck，避免把导出耗时混进规划验收）。
为验证“术语解释量”这一维，临时源在原文末尾追加两条明确的定义句；原文本身
不改。输出报告记录页数、背景页数、术语解释页数，并检查：
- 同 case/audience 的 5 min 与 15 min 页数不同；
- 同 case/min 的导师与评审背景页数不同；
- 评审（低先验、需解释）的术语解释页数高于同行（共享术语、不解释）。
"""
from __future__ import annotations
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
CASES = ("lab_10min", "defense_15min", "review_8min")
DEFS = "\n\n## 术语\nGPR81 定义为乳酸受体。TAM 定义为肿瘤相关巨噬细胞。\n"


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def audience(base: dict, kind: str) -> dict:
    base = json.loads(json.dumps(base))
    if kind == "mentor":
        role, prior, term = "导师（课题组负责人）", "熟悉本领域，不需要从基础讲起", "高；术语共享，无需解释"
    elif kind == "reviewer":
        role, prior, term = "基金评审专家", "不熟悉本团队前期数据，需要背景", "低；首次出现术语需解释"
    else:
        role, prior, term = "同行研究者", "熟悉本领域常用方法", "高；同行共享术语，无需解释"
    base["audience"]["role"] = {"value": role, "source_ref": "case:audience.role"}
    base["audience"]["prior_knowledge"] = {"value": prior, "source_ref": "case:audience.prior_knowledge"}
    base["audience"]["terminology_tolerance"] = {"value": term, "source_ref": "case:audience.terminology"}
    return base


def run_case(case_name: str, minutes: int, kind: str) -> dict:
    d = Path(tempfile.mkdtemp(prefix=f"matrix-{case_name}-{kind}-{minutes}-"))
    source = (ROOT / "examples" / case_name / "source.md").read_text(encoding="utf-8") + DEFS
    (d / "source.md").write_text(source, encoding="utf-8")
    case = json.load(open(ROOT / "examples" / case_name / "case.json", encoding="utf-8"))
    case["source"] = "source.md"
    case["constraints"]["minutes"] = minutes
    case = audience(case, kind)
    (d / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    run([sys.executable, str(SCRIPTS / "l1_intake.py"), str(d / "case.json"), "--out", str(d)])
    run([sys.executable, str(SCRIPTS / "l2_audience.py"), str(d / "case.json"),
         "--source-index", str(d / "source_index.json"), "--out", str(d)])
    run([sys.executable, str(SCRIPTS / "l3_units.py"), str(d / "case.json"),
         "--source-index", str(d / "source_index.json"), "--audience", str(d / "audience.json"),
         "--constraints", str(d / "constraints.json"), "--out", str(d)])
    run([sys.executable, str(SCRIPTS / "l4_planner.py"), case_name,
         "--units", str(d / "units.json"), "--audience", str(d / "audience.json"),
         "--constraints", str(d / "constraints.json"), "--ledger", str(d / "cut_ledger.json"),
         "--out", str(d)])
    r = json.load(open(d / "l4_report.json", encoding="utf-8"))
    au = json.load(open(d / "audience.json", encoding="utf-8"))
    return {
        "case": case_name, "audience": kind, "minutes": minutes,
        "page_count": r.get("main_page_count", r["page_count"]),
        "appendix_page_count": r.get("appendix_page_count", 0),
        "total_page_count": r["page_count"],
        "target_pages": r["budget"]["target_pages"],
        "background_pages": r["background_pages"],
        "terminology_explained": r["terminology_explained"],
        "terminology_target": au["audience_profile"].get("terminology_target"),
        "role_kind": au["audience_profile"].get("role_kind"),
        "prior_level": au["audience_profile"].get("prior_level"),
        "page_types": [x["page_type"] for x in r["selected"] if not x.get("is_appendix")],
        "include_consistency": r["include_consistency"],
        "qna_count": len(r.get("qna", [])),
    }


def main() -> int:
    rows = []
    for c in CASES:
        for kind in ("mentor", "reviewer", "peer"):
            for m in (5, 15):
                rows.append(run_case(c, m, kind))
    by = {(r["case"], r["audience"], r["minutes"]): r for r in rows}
    checks = []
    for c in CASES:
        for kind in ("mentor", "reviewer", "peer"):
            a, b = by[(c, kind, 5)], by[(c, kind, 15)]
            checks.append({
                "check": "5_vs_15_pages", "case": c, "audience": kind,
                "pages_5": a["page_count"], "pages_15": b["page_count"],
                "ok": a["page_count"] != b["page_count"],
            })
            checks.append({
                "check": "appendix_pages", "case": c, "audience": kind,
                "appendix_5": a["appendix_page_count"], "appendix_15": b["appendix_page_count"],
                "ok": a["appendix_page_count"] >= 2 and b["appendix_page_count"] >= 2,
            })
        for m in (5, 15):
            mentor, reviewer = by[(c, "mentor", m)], by[(c, "reviewer", m)]
            checks.append({
                "check": "mentor_vs_reviewer_background", "case": c, "minutes": m,
                "mentor_background": mentor["background_pages"],
                "reviewer_background": reviewer["background_pages"],
                "ok": mentor["background_pages"] != reviewer["background_pages"]
                      and mentor["background_pages"] <= 1 and reviewer["background_pages"] == 2,
            })
            peer = by[(c, "peer", m)]
            checks.append({
                "check": "reviewer_vs_peer_terminology", "case": c, "minutes": m,
                "reviewer_term_pages": reviewer["terminology_explained"],
                "peer_term_pages": peer["terminology_explained"],
                "ok": reviewer["terminology_explained"] > peer["terminology_explained"]
                      and peer["terminology_explained"] == 0,
            })
    out = {
        "fixture_note": "三个原文末尾临时追加两条明确术语定义句，仅用于验证术语解释维度；原文/正式示例未改。",
        "rows": rows, "checks": checks,
        "pass": all(x["ok"] for x in checks),
    }
    json.dump(out, open(ROOT / "tests" / "audience_time_matrix_report.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps({"pass": out["pass"], "checks": len(checks),
                      "failed": [x for x in checks if not x["ok"]]}, ensure_ascii=False, indent=1))
    for c in CASES:
        print(c, "5min", {k: by[(c, k, 5)]["page_count"] for k in ("mentor", "reviewer", "peer")},
              "15min", {k: by[(c, k, 15)]["page_count"] for k in ("mentor", "reviewer", "peer")},
              "bg(r/m)", by[(c, "reviewer", 5)]["background_pages"], "/", by[(c, "mentor", 5)]["background_pages"])
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
