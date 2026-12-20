#!/usr/bin/env python3
"""paper.json → contribution-driven 6–12 page storyline with traceable evidence."""
from __future__ import annotations
import json
import sys

from evidence import overlap, ref_item, ref_section, section_at, supports_claim, tokens

PROBLEM_WORDS = ("限制", "问题", "亟需", "偏低", "挑战", "瓶颈", "依赖", "不足", "受限")
APPROACH_WORDS = ("提出", "旨在", "采用", "构建", "设计", "开发", "建立")
METHOD_WORDS = ("采用", "构建", "合成", "制备", "方法", "通过", "表征", "检测", "反应", "模型", "动物", "细胞", "给药", "成像", "配方")
RESULT_WORDS = ("结果", "显示", "表明", "提高", "降低", "增加", "减少", "抑制", "达到", "延长", "缩短", "改善", "下降", "上升", "检出", "IC50", "生存", "显著", "相比", "回归")
DISCUSSION_WORDS = ("讨论", "提示", "机制", "解释", "可能", "推广", "说明", "归因", "策略")
CONCLUSION_WORDS = ("结论", "综上", "因此", "显示", "具备", "有望", "价值", "证明", "优势")
LIMIT_WORDS = ("局限", "尚需", "有待", "未能", "不能证明", "仅为", "单中心", "样本量", "样本", "外部有效", "未包含", "仍需", "缺乏", "随访时间", "未来需要", "将来", "不足")
PROBLEM_SECTIONS = ("引言", "背景", "问题", "Introduction")
APPROACH_SECTIONS = ("摘要", "Abstract", "引言", "Introduction")
METHOD_SECTIONS = ("方法", "实验", "材料", "Methods", "Method")
RESULT_SECTIONS = ("结果", "Result")
DISCUSSION_SECTIONS = ("讨论", "Discussion")
CONCLUSION_SECTIONS = ("结论", "Conclusion")
LIMIT_SECTIONS = ("局限", "限制", "不足", "展望", "未来", "Limitation", "Limitations")

METHOD_CAPTION = ("合成", "表征", "制备", "配方", "流程", "装置", "检测条", "反应条件", "材料")
RESULT_CAPTION = ("抑制", "生存", "曲线", "疗效", "活性", "表达", "凋亡", "检出", "回归", "释放", "毒性", "体重", "肿瘤体积", "存活")


def _sentences(paper: dict) -> list[dict]:
    return paper.get("all_sentences") or paper.get("claims") or []


def _has_any(text: str, words) -> int:
    return sum(1 for w in words if w in (text or ""))


def _sec_bonus(section: str, names) -> int:
    return 2 if any(n in (section or "") for n in names) else 0


def _pick(paper, used, words, sections, exclude_limit=False, require_section=False):
    cands = []
    for s in _sentences(paper):
        sent = s["sentence"]
        if sent in used:
            continue
        sec = s.get("section") or ""
        if exclude_limit and (any(n in sec for n in LIMIT_SECTIONS) or _has_any(sent, LIMIT_WORDS)):
            continue
        if require_section and not any(n in sec for n in sections):
            continue
        score = _has_any(sent, words) * 2 + _sec_bonus(sec, sections)
        if score > 0:
            cands.append((score, -s["line"], s))
    if not cands:
        return None
    cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return cands[0][2]


def _pick_title(paper):
    sents = _sentences(paper)
    abstract = [s for s in sents if any(k in (s.get("section") or "") for k in ("摘要", "Abstract"))]
    preferred = [s for s in abstract if any(w in s["sentence"] for w in ("提出", "旨在", "我们", "本文", "propose"))]
    return (preferred or abstract or sents or [None])[0]


def _is_method_item(item):
    cap = item.get("caption") or ""
    sec = item.get("section") or ""
    if any(k in cap for k in RESULT_CAPTION):
        return False
    return any(k in cap for k in METHOD_CAPTION) or any(k in sec for k in ("方法", "实验", "材料", "Methods", "Method"))


def _is_result_item(item):
    cap = item.get("caption") or ""
    sec = item.get("section") or ""
    return any(k in cap for k in RESULT_CAPTION) or any(k in sec for k in RESULT_SECTIONS)


def _best_claim_for_item(paper, item, ref, used):
    cands = []
    for s in _sentences(paper):
        if s["sentence"] in used:
            continue
        ok, sc, how = supports_claim(s["sentence"], s["line"], ref, paper)
        if not ok:
            continue
        sec = s.get("section") or ""
        score = sc * 3 + _sec_bonus(sec, RESULT_SECTIONS) + _has_any(s["sentence"], RESULT_WORDS)
        score -= abs(s["line"] - item["line"]) * 0.01
        cands.append((score, -s["line"], s))
    if not cands:
        return None
    cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return cands[0][2]


def _item_refs(paper, claim_sentence, claim_line, only_method=False):
    refs = []
    for f in paper.get("figures", []):
        item = f
        if only_method and not _is_method_item(item):
            continue
        r = ref_item(item, "figure")
        ok, sc, how = supports_claim(claim_sentence, claim_line, r, paper)
        if ok:
            refs.append((sc, r))
    for t in paper.get("tables", []):
        item = t
        if only_method and not _is_method_item(item):
            continue
        r = ref_item(item, "table")
        ok, sc, how = supports_claim(claim_sentence, claim_line, r, paper)
        if ok:
            refs.append((sc, r))
    refs.sort(key=lambda x: x[0], reverse=True)
    return [r for _, r in refs]


def _make_page(kind, title, claim, refs, component, score=0.0, bullets=None, extra=None):
    page = {
        "page": 0, "kind": kind, "title": title, "claim": claim["sentence"],
        "claim_line": claim["line"], "claim_section": claim.get("section") or "",
        "bullets": bullets or [claim["sentence"]],
        "evidence_refs": refs, "values": [], "notes": "",
        "component": component, "contribution_score": round(float(score), 3),
    }
    if extra:
        page.update(extra)
    return page


def _limitation_sentences(paper):
    out, seen = [], set()
    for s in _sentences(paper):
        sec = s.get("section") or ""
        in_sec = any(k in sec for k in LIMIT_SECTIONS)
        if in_sec or _has_any(s["sentence"], LIMIT_WORDS) >= 1:
            if s["sentence"] not in seen:
                out.append(s)
                seen.add(s["sentence"])
    return out


def _coverage(paper: dict, pages: list[dict], missing: list[dict]) -> dict:
    """Every figure / table / section is referenced by a page or recorded in missing."""
    ref_ids = {r.get("id") for p in pages for r in p.get("evidence_refs", [])}
    miss_fields = [str(m.get("field", "")) for m in missing]

    def covered(i: str) -> bool:
        return i in ref_ids or any(f == i or f.endswith(":" + i) for f in miss_fields)

    figs = [f"F{f['id']}" for f in paper.get("figures", [])]
    tabs = [f"T{t['id']}" for t in paper.get("tables", [])]
    secs = [f"S{s['line']}" for s in paper.get("sections", [])]
    uncovered = [i for i in figs + tabs + secs if not covered(i)]
    for i in uncovered:
        missing.append({"field": f"coverage:{i}",
                        "reason": "not referenced by any page; recorded in missing"})
    return {"figures": {"total": len(figs), "referenced": sum(1 for i in figs if i in ref_ids)},
            "tables": {"total": len(tabs), "referenced": sum(1 for i in tabs if i in ref_ids)},
            "sections": {"total": len(secs), "referenced": sum(1 for i in secs if i in ref_ids)},
            "unreferenced": uncovered}


def _apply_slide_limit(pages: list[dict], missing: list[dict], limit: int | None) -> list[dict]:
    """Drop weakest evidence pages (then non-core pages) until page_count <= limit."""
    if not limit or len(pages) <= limit:
        return pages
    while len(pages) > limit:
        ev = [i for i, p in enumerate(pages) if p["kind"] == "evidence"]
        if ev:
            idx = min(ev, key=lambda i: pages[i].get("contribution_score", 0))
        else:
            keep = [i for i, p in enumerate(pages) if p["kind"] not in ("title", "conclusion")]
            if not keep:
                break
            idx = keep[-1]
        rm = pages.pop(idx)
        missing.append({"field": f"page_limit:{rm.get('title', 'page')}",
                        "reason": f"over slide_limit {limit}; dropped (page was {rm['page']})"})
    return pages


def build(paper: dict, text: str, slide_limit: int | None = None) -> dict:
    pages, missing, used = [], [], set()
    sents = _sentences(paper)

    def sec_ref(claim):
        return ref_section(paper, claim["line"])

    # --- extract components from the paper, not from a fixed page plan ---
    title_claim = _pick_title(paper)
    if title_claim:
        used.add(title_claim["sentence"])
    problem_claim = _pick(paper, used, PROBLEM_WORDS, PROBLEM_SECTIONS, exclude_limit=True)
    if problem_claim:
        used.add(problem_claim["sentence"])
    approach_claim = _pick(paper, used, APPROACH_WORDS, APPROACH_SECTIONS, exclude_limit=True)
    if approach_claim:
        used.add(approach_claim["sentence"])
    method_claim = _pick(paper, used, METHOD_WORDS, METHOD_SECTIONS, exclude_limit=True)
    if method_claim:
        used.add(method_claim["sentence"])

    # Result evidence: every result figure/table becomes a page, ranked by
    # how strongly its caption/data supports the matching result sentence.
    result_items = [f for f in paper.get("figures", []) if _is_result_item(f)] + \
                   [t for t in paper.get("tables", []) if _is_result_item(t)]
    evidence = []
    for item in result_items:
        typ = "figure" if item in paper.get("figures", []) else "table"
        ref = ref_item(item, typ)
        claim = _best_claim_for_item(paper, item, ref, used | {p["claim"] for p in pages})
        if claim is None:
            missing.append({"field": f"evidence:{ref['id']}", "reason": "no supporting sentence; not put on a page"})
            continue
        refs = [ref]
        sr = sec_ref(claim)
        if sr is None:
            missing.append({"field": f"evidence:{ref['id']}", "reason": "no section ref"})
            continue
        refs.append(sr)
        sc = float(overlap(claim["sentence"], ref["quote"]))
        evidence.append(_make_page("evidence", ref["quote"], claim, refs,
                                   "evidence", score=sc + (0.5 if claim.get("section") else 0)))
        used.add(claim["sentence"])
    evidence.sort(key=lambda p: (-p["contribution_score"], p["claim_line"]))

    discussion_claim = _pick(paper, used, DISCUSSION_WORDS, DISCUSSION_SECTIONS,
                             exclude_limit=True, require_section=True)
    lim_sents = _limitation_sentences(paper)
    strong_limit = any(any(k in (s.get("section") or "") for k in LIMIT_SECTIONS) for s in lim_sents) or len(lim_sents) >= 2
    limitation_page = None
    if lim_sents:
        first = sorted(lim_sents, key=lambda s: (-_has_any(s["sentence"], LIMIT_WORDS),
                                                 -_sec_bonus(s.get("section") or "", LIMIT_SECTIONS),
                                                 s["line"]))[0]
        # reserve limitation sentences so conclusion does not steal them
        if strong_limit:
            refs = [sec_ref(first)] if sec_ref(first) else []
            if refs:
                bullets = []
                for s in lim_sents:
                    if s["sentence"] not in bullets:
                        bullets.append(s["sentence"])
                limitation_page = _make_page("limitation", "局限与边界", first, refs,
                                             "limitation", bullets=bullets[:3])
        else:
            used.add(first["sentence"])

    conclusion_claim = _pick(paper, used, CONCLUSION_WORDS, CONCLUSION_SECTIONS, exclude_limit=True)
    # Avoid the title/approach claim being reused as conclusion.
    if conclusion_claim is None:
        conclusion_claim = _pick(paper, used, CONCLUSION_WORDS, CONCLUSION_SECTIONS)

    # --- assemble in narrative dependency order; page presence is content-driven ---
    if title_claim:
        pages.append(_make_page("title", "标题与贡献", title_claim,
                                [sec_ref(title_claim)] if sec_ref(title_claim) else [],
                                "title"))
        used.add(title_claim["sentence"])
    if problem_claim:
        pages.append(_make_page("problem", "研究问题", problem_claim,
                                [sec_ref(problem_claim)] if sec_ref(problem_claim) else [],
                                "problem"))
        used.add(problem_claim["sentence"])
    if approach_claim:
        pages.append(_make_page("approach", "方法路线", approach_claim,
                                [sec_ref(approach_claim)] if sec_ref(approach_claim) else [],
                                "approach"))
        used.add(approach_claim["sentence"])
    if method_claim:
        refs = _item_refs(paper, method_claim["sentence"], method_claim["line"], only_method=True)
        sr = sec_ref(method_claim)
        if sr:
            refs.append(sr)
        pages.append(_make_page("method", "核心方法", method_claim, refs, "method"))
        used.add(method_claim["sentence"])
    pages.extend(evidence)
    if discussion_claim:
        pages.append(_make_page("discussion", "机制与讨论", discussion_claim,
                                [sec_ref(discussion_claim)] if sec_ref(discussion_claim) else [],
                                "discussion"))
        used.add(discussion_claim["sentence"])
    if limitation_page:
        pages.append(limitation_page)
        for s in lim_sents:
            used.add(s["sentence"])
    if conclusion_claim:
        bullets = [conclusion_claim["sentence"]]
        folded = None
        if len(lim_sents) == 1 and not strong_limit and lim_sents[0]["sentence"] != conclusion_claim["sentence"]:
            folded = lim_sents[0]
            bullets.append(folded["sentence"])
            used.add(folded["sentence"])
        page = _make_page("conclusion", "结论", conclusion_claim,
                          [sec_ref(conclusion_claim)] if sec_ref(conclusion_claim) else [],
                          "conclusion", bullets=bullets)
        if folded:
            page["folded_limitation"] = folded["sentence"]
            page["limitation_policy"] = "folded"
        pages.append(page)
        used.add(conclusion_claim["sentence"])

    # --- guarantee 6–12 pages ---
    while len(pages) < 6:
        nxt = next((s for s in sents if s["sentence"] not in used), None)
        if nxt is None:
            break
        sr = sec_ref(nxt)
        if sr is None:
            break
        p = _make_page("context", "背景与贡献", nxt, [sr], "context")
        p["notes"] = ""
        insert_at = len(pages) - 1 if pages and pages[-1]["kind"] == "conclusion" else len(pages)
        pages.insert(insert_at, p)
        used.add(nxt["sentence"])
    while len(pages) > 12:
        idx = min((i for i, p in enumerate(pages) if p["kind"] == "evidence"),
                  key=lambda i: pages[i]["contribution_score"], default=None)
        if idx is None:
            break
        removed = pages.pop(idx)
        missing.append({"field": f"page_cap:{removed['title']}", "reason": "over 12 pages; dropped weakest evidence"})

    # --- explicit slide limit from case.json is a hard cap ---
    if slide_limit:
        pages = _apply_slide_limit(pages, missing, int(slide_limit))

    # --- finalize numbering and notes ---
    for i, p in enumerate(pages, 1):
        p["page"] = i
        p["values"] = [v for v in paper.get("values", []) if v["line"] == p["claim_line"]]
    prev = ""
    for p in pages:
        refs = "、".join(r["id"] for r in p["evidence_refs"]) or "原文对应章节"
        trans = f"承接上一页“{prev}”，" if prev else "开场先给全局路线，"
        p["notes"] = (f"{trans}本页只讲“{p['title']}”这一判断，"
                      f"证据落点为 {refs}；被问到出处时按编号回查原文，不口头补数据。")
        prev = p["title"]

    # coverage: every figure/table/section referenced or listed in missing
    coverage = _coverage(paper, pages, missing)

    component_summary = {
        "title": any(p["kind"] == "title" for p in pages),
        "problem": any(p["kind"] == "problem" for p in pages),
        "approach": any(p["kind"] == "approach" for p in pages),
        "method": any(p["kind"] == "method" for p in pages),
        "evidence_count": sum(1 for p in pages if p["kind"] == "evidence"),
        "discussion": any(p["kind"] == "discussion" for p in pages),
        "limitation": "standalone" if any(p["kind"] == "limitation" for p in pages)
                      else ("folded" if any(p.get("folded_limitation") for p in pages) else "none"),
        "conclusion": any(p["kind"] == "conclusion" for p in pages),
    }
    return {"case_id": paper["case_id"], "title": paper["title"], "pages": pages,
            "missing": missing, "page_count": len(pages), "coverage": coverage,
            "components": component_summary, "limitation_policy": component_summary["limitation"],
            "slide_limit": int(slide_limit) if slide_limit else None}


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
    print(json.dumps({"pages": s["page_count"], "missing": len(s["missing"]),
                      "components": s["components"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
