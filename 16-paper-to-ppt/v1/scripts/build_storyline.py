#!/usr/bin/env python3
"""paper.json → storyline.json：8 页主线，无证据的页面不上。"""
from __future__ import annotations
import json, sys

PAGE_PLAN = [
    {"kind": "title", "title": "标题与贡献", "hints": (), "sections": ("摘要",),
     "refs": [("section", "摘要")]},
    {"kind": "problem", "title": "研究问题", "hints": ("限制", "问题", "亟需"),
     "sections": ("引言",), "refs": [("section", "引言")]},
    {"kind": "approach", "title": "方法路线", "hints": ("提出", "采用"),
     "sections": ("摘要", "方法"), "refs": [("figure", 0), ("table", 0)]},
    {"kind": "method", "title": "制备与表征", "hints": ("合成", "粒径", "共沉淀"),
     "sections": ("方法",), "refs": [("figure", 0)]},
    {"kind": "result", "title": "抑瘤效果", "hints": ("结果显示", "抑制率", "IC50"),
     "sections": ("结果",), "refs": [("figure", 1), ("table", 1)]},
    {"kind": "result", "title": "生存获益", "hints": ("生存期", "延长", "体重"),
     "sections": ("结果",), "refs": [("figure", 2)]},
    {"kind": "discussion", "title": "机制与推广", "hints": ("提示", "减少", "推广"),
     "sections": ("讨论",), "refs": [("section", "讨论")]},
    {"kind": "conclusion", "title": "结论", "hints": ("显示", "价值", "优势"),
     "sections": ("结论",), "refs": [("section", "结论")]},
]


def find_claim(paper, plan, used):
    claims = [c for c in paper["claims"] if c["sentence"] not in used]
    for hint in plan["hints"]:
        for c in claims:
            sec = c.get("section") or ""
            if hint in c["sentence"] and any(p in sec for p in plan["sections"]):
                return c
    for hint in plan["hints"]:
        for c in claims:
            if hint in c["sentence"]:
                return c
    for c in claims:
        if any(p in (c.get("section") or "") for p in plan["sections"]):
            return c
    return None


def build_refs(paper, plan):
    refs = []
    for typ, key in plan["refs"]:
        if typ == "figure" and len(paper["figures"]) > key:
            f = paper["figures"][key]
            refs.append({"type": "figure", "id": f"F{f['id']}", "line": f["line"],
                         "quote": f["caption"]})
        elif typ == "table" and len(paper["tables"]) > key:
            t = paper["tables"][key]
            refs.append({"type": "table", "id": f"T{t['id']}", "line": t["line"],
                         "quote": t["caption"]})
        elif typ == "section":
            sec = next((s for s in paper["sections"] if key in s["title"]), None)
            if sec:
                refs.append({"type": "section", "id": f"S{sec['line']}", "line": sec["line"],
                             "quote": sec["title"]})
    return refs


NOTES = {
    "title": "开场先交代这项工作的定位：把材料、方法与结果串成一条线，后续每页只讲一个判断。",
    "problem": "用临床痛点切入，强调现有方案在酸性环境中的不稳定，避免展开综述式罗列。",
    "approach": "把技术选择讲成因果：为什么选沉淀法、为什么需要 pH 响应，而不是逐条念配方。",
    "method": "重点解释粒径控制与表征手段，若被追问重复性，可指向配方表与合成路线图。",
    "result": "先给效应量再给显著性；被问到个体差异时，补充生存曲线与体重变化两条旁证。",
    "discussion": "区分证据与推测：脱靶毒性下降来自实验，推广到其他瘤种属于合理外推。",
    "conclusion": "收束到一句可检验的判断，并留出后续实验的接口，避免重复结果页数字。",
}


def make_notes(page, prev_title):
    base = NOTES.get(page["kind"], "本页只保留一个判断，细节留给提问环节展开。")
    trans = f"承接上一页“{prev_title}”，" if prev_title else "开场先给出全局路线，"
    refs = "、".join(r["id"] for r in page["evidence_refs"]) or "原文对应章节"
    return f"{trans}{base} 证据落点：{refs}；被问到出处时按编号回查原文，不口头补数据。"


def build(paper: dict, text: str) -> dict:
    pages, missing, used, prev = [], [], set(), ""
    for plan in PAGE_PLAN:
        claim = find_claim(paper, plan, used)
        refs = build_refs(paper, plan)
        if claim is None:
            missing.append({"field": f"page:{plan['kind']}", "reason": "材料无对应主张，不上页"})
            continue
        if not refs:
            missing.append({"field": f"page:{plan['kind']}", "reason": "无 evidence_refs，不上页"})
            continue
        used.add(claim["sentence"])
        vals = [v for v in paper["values"] if v["line"] == claim["line"]]
        page = {"page": len(pages) + 1, "kind": plan["kind"], "title": plan["title"],
                "claim": claim["sentence"], "claim_line": claim["line"],
                "bullets": [claim["sentence"]], "evidence_refs": refs, "values": vals}
        page["notes"] = make_notes(page, prev)
        prev = plan["title"]
        pages.append(page)
    return {"case_id": paper["case_id"], "title": paper["title"],
            "pages": pages, "missing": missing, "page_count": len(pages)}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", required=True)
    ap.add_argument("--material", required=True)
    ap.add_argument("--out", default="storyline.json")
    a = ap.parse_args()
    paper = json.load(open(a.paper, encoding="utf-8"))
    text = open(a.material, encoding="utf-8").read()
    s = build(paper, text)
    json.dump(s, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps({"pages": s["page_count"], "missing": len(s["missing"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
