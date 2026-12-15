#!/usr/bin/env python3
"""v3 L4：slide_limit 硬上限 + v1 页结构 + 受众化 claim/证据/讲法。

页数规则回到 v1：constraints.slide_limit 是硬约束；minutes*1.25 只用于
没有 slide_limit 的兼容场景。主线页数、总页数都必须 <= slide_limit。
"""
from __future__ import annotations
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from textutil import split_sentences

try:
    from audience_content import claim_for_unit, question_for_unit, support_refs
except ImportError:  # pragma: no cover
    from .audience_content import claim_for_unit, question_for_unit, support_refs

WEIGHTS = {"audience": 0.5, "strength": 0.3, "criticality": 0.2}
STRENGTH = {"descriptive": 0.4, "inferential": 0.75, "causal": 0.9, "mechanistic": 1.0, "n/a": 0.35}
CRIT = {"core": 1.0, "supporting": 0.6, "context": 0.2}
# v1 的页型顺序和配额：恢复两页方法、两页限制与 v1 内容结构。
PHASE = {
    "lab_10min": {"claim": 1, "definition": 2, "method": 2, "result": 3, "figure": 3, "limitation": 4},
    "defense_15min": {"claim": 0, "definition": 1, "method": 2, "result": 3, "figure": 3, "limitation": 5},
    "review_8min": {"result": 0, "figure": 1, "claim": 1, "definition": 2, "method": 2, "limitation": 3},
}
QUOTA = {
    "lab_10min": {"claim": 1, "method": 1, "result": 4, "limitation": 2},
    "defense_15min": {"claim": 3, "method": 2, "result": 4, "limitation": 3},
    "review_8min": {"claim": 1, "method": 1, "result": 2, "limitation": 2},
}
PAGE_WEIGHT = {"claim": 0.9, "method": 0.9, "result": 1.3, "limitation": 0.85,
               "definition": 0.6, "figure": 1.0, "background": 0.7}
PAGE_RATE = 1.25
MAX_PAGES = 15
MIN_PAGE_SECONDS = 5


def base_key(case_id: str) -> str:
    s = (case_id or "").lower().replace("-", "_")
    for k in ("lab_10min", "defense_15min", "review_8min"):
        if k in s:
            return k
    if "defense" in s or "答辩" in s:
        return "defense_15min"
    if "review" in s or "评审" in s:
        return "review_8min"
    return "lab_10min"


def page_budget(constraints: dict) -> dict:
    """slide_limit 优先；没有它才用 minutes*1.25 的兼容目标。"""
    minutes = float(constraints.get("minutes", 0) or 0)
    time_target = max(1, int(round(minutes * PAGE_RATE))) if minutes > 0 else 1
    time_target = min(MAX_PAGES, time_target)
    raw_limit = constraints.get("slide_limit")
    if raw_limit is not None:
        limit = max(1, int(raw_limit))
        target = limit
        max_pages = limit
        strict = True
    else:
        limit = None
        target = time_target
        max_pages = MAX_PAGES
        strict = False
    return {
        "minutes": minutes,
        "page_rate": PAGE_RATE,
        "minutes_target_pages": time_target,
        "slide_limit": limit,
        "slide_limit_declared": raw_limit,
        "strict_slide_limit": strict,
        "target_pages": target,
        "target_pages_raw": time_target,
        "min_pages": target,
        "max_pages": max_pages,
        "min_page_seconds": MIN_PAGE_SECONDS,
    }


def score(u: dict, profile: dict | None = None) -> float:
    links = u.get("audience_links") or []
    aud = 0.0 if not links else min(len(links), 3) / 3.0
    total = (WEIGHTS["audience"] * aud
             + WEIGHTS["strength"] * STRENGTH.get(u.get("strength"), 0.3)
             + WEIGHTS["criticality"] * CRIT.get(u.get("criticality"), 0.2))
    if profile:
        role = profile.get("role_kind")
        t = u.get("unit_type")
        if role == "mentor" and t == "method":
            total += 0.02
        elif role == "reviewer" and t in ("claim", "result"):
            total += 0.02
        elif role == "peer" and t == "result":
            total += 0.01
    return round(total, 6)


def allocate(pages: list[dict], minutes: float, qna: float) -> tuple[list[int], dict]:
    available = max(0, int(minutes) * 60 - int(qna) * 60 - 30)
    raw = [PAGE_WEIGHT.get(p["page_type"], 1.0) for p in pages]
    total = sum(raw) or 1
    secs = [max(MIN_PAGE_SECONDS, int(round(available * w / total))) for w in raw]
    while sum(secs) > available:
        i = max(range(len(secs)), key=lambda k: secs[k]) if secs else 0
        if not secs or secs[i] <= MIN_PAGE_SECONDS:
            break
        secs[i] -= 1
    return secs, {"available_seconds": available, "total_seconds": sum(secs),
                  "slack_seconds": available - sum(secs), "qna_seconds": int(qna) * 60,
                  "transition_seconds": 30, "min_page_seconds": MIN_PAGE_SECONDS}


def claim_title(text: str) -> str:
    t = (text or "").strip().rstrip("。；;")
    return t if len(t) <= 28 else t[:27] + "…"


def pick_pages_v1(units: list[dict], case_key: str, n_pages: int) -> tuple[list[dict], list[dict], list[dict]]:
    """v1 的选页/配额/顺序；不改变 8/12/6 页和 2 方法/2 限制。"""
    quota = QUOTA.get(case_key, QUOTA["lab_10min"])
    cands = [u for u in units if u["unit_type"] != "figure"
             and u.get("audience_links")
             and u.get("decision") in ("include", "backup")]
    cands.sort(key=lambda u: (0 if u["criticality"] == "core" else 1,
                              -score(u), u.get("locator", "")))
    selected, seen = [], set()
    for t, q in quota.items():
        for u in [x for x in cands if x["unit_type"] == t][:q]:
            if u["unit_id"] not in seen:
                selected.append(u); seen.add(u["unit_id"])
    for u in cands:
        if len(selected) >= n_pages:
            break
        if u["unit_id"] not in seen:
            selected.append(u); seen.add(u["unit_id"])
    if len(selected) > n_pages:
        selected.sort(key=lambda u: (0 if u["criticality"] == "core" else 1,
                                     -score(u), u.get("locator", "")))
        selected = selected[:n_pages]
    # v1 的 figure 补页仅在候选不足时发生；figure 不单独占页的常规路径不触发。
    if len(selected) < n_pages:
        for u in units:
            if len(selected) >= n_pages:
                break
            if u["unit_type"] == "figure" and u.get("audience_links") and u not in selected:
                selected.append(u); seen.add(u["unit_id"])
    omitted = [u for u in cands if u["unit_id"] not in seen]
    return selected, omitted, cands


def build_qna(aud: dict, pages: list[dict]) -> list[dict]:
    """每题给真实主线页号；没有附录时只引用真实主线页。"""
    out = []
    for qi, q in enumerate(aud.get("questions") or []):
        idx = q.get("index", qi)
        qtext = q.get("text")
        if not qtext:
            continue
        candidates = []
        for p in pages:
            if idx in (p.get("audience_links") or []) or p.get("audience_question") == qtext:
                candidates.append(p)
        if not candidates:
            terms = q.get("match_terms") or []
            for p in pages:
                text = " ".join([p.get("title", ""), p.get("one_sentence_claim", ""),
                                 p.get("audience_question", "")])
                if any(t and t in text for t in terms):
                    candidates.append(p)
        chosen = sorted(candidates, key=lambda p: p["order"])[:2]
        if not chosen:
            continue
        out.append({"question_index": idx, "question": qtext,
                    "source_ref": q.get("source_ref"),
                    "answer_points": [p["one_sentence_claim"] for p in chosen],
                    "page_refs": [p["slide_id"] for p in chosen],
                    "appendix_refs": []})
    return out


def _note_emphasis(p: dict, u: dict, profile: dict) -> str:
    role = profile.get("role_kind") or "other"
    t, strength = p.get("page_type"), p.get("strength")
    if role == "mentor":
        if t == "limitation":
            return "先承认限制，再把它翻成下一步补实验清单，不要停在否定。"
        if t == "method":
            return "只讲与推进决策有关的对照、关键参数和重复性。"
        return "把本页结论落到是否推进、下一步补什么，不扩展页外事实。"
    if role == "reviewer":
        if t == "limitation":
            return "先讲限制如何改变结论强度，再给可接受的修改或资助边界。"
        if t in ("result", "claim"):
            return "先报效应量与统计把握度，再说明证据强度，克制因果措辞。"
        return "重点审设计、对照与混杂，避免替作者补结论。"
    if role == "peer":
        if t == "method":
            return "重点复现参数、分组、检测窗口和独立重复，不替作者省略细节。"
        if t == "limitation":
            return "说明哪条替代通路或外推边界还未排除，给重复实验条件。"
        return "沿机制链核对干预特异性、对照和重复，不把相关说成机制已证。"
    return "围绕本页判断讲，不增加页外事实。"


def _note_transition(p: dict, idx: int, profile: dict) -> str:
    role = profile.get("role_kind") or "other"
    if idx == 1:
        return "开场先把听众带到本页要回答的问题，再进入证据。"
    if role == "mentor":
        return "承接上一页的进度，说明本页对下一步决策的作用。"
    if role == "reviewer":
        return "承接上一页证据，先说明本页在结论强度判断中的位置。"
    if role == "peer":
        return "承接上一页的机制链，说明本页对复现或替代解释的作用。"
    return "先用一句话承接上一页，再说明本页在主线上承担哪一步。"


def build_notes(p: dict, u: dict, idx: int, pages: list[dict], units_by_id: dict,
                profile: dict) -> str:
    backup_pool = [x for x in pages if x["slide_id"] != p["slide_id"]] or pages
    backup = backup_pool[(idx - 1) % len(backup_pool)] if backup_pool else None
    parts = ["讲法：" + _note_transition(p, idx, profile),
             "强调：" + _note_emphasis(p, u, profile)]
    if backup is not None:
        bu = units_by_id.get(backup["primary_unit"], {})
        parts.append(
            f"被追问时翻到备用页 {backup['slide_id']}（{bu.get('locator','')}）；"
            "先直接回答，再让听众看该页证据，不把备用页讲成主线。"
        )
    else:
        parts.append("被追问时回到源材料 locator：" + (u.get("locator") or ""))
    return " ".join(parts)


def make_page(u: dict, aud: dict, profile: dict, units: list[dict]) -> dict:
    ci = claim_for_unit(u, profile)
    q = question_for_unit(u, aud, profile)
    refs = [{"kind": "source", "id": u["locator"], "quote": u["text"][:80]}]
    for d in u.get("depends_on", []):
        refs.append({"kind": "figure", "id": d, "quote": d})
    support = support_refs(u, profile, units, limit=1)
    refs.extend(support)
    return {"slide_id": "s00", "order": 0, "layout": "Content",
            "title": claim_title(ci["claim"]),
            "one_sentence_claim": ci["claim"],
            "source_claim": ci["source_claim"],
            "claim_type": ci["claim_type"],
            "audience_question": q["text"],
            "audience_question_ref": q.get("source_ref"),
            "audience_links": u.get("audience_links") or [],
            "evidence_refs": refs,
            "support_refs": [x["id"] for x in support],
            "notes": "", "page_type": u["unit_type"],
            "page_role": u.get("page_role", "main"),
            "term_explain": bool(u.get("term_explain")),
            "is_lead": False, "is_appendix": False,
            "primary_unit": u["unit_id"], "strength": u["strength"],
            "score": score(u), "criticality": u["criticality"],
            "source_locators": [u["locator"]],
            "critical_omission": False, "seconds": 0}


def run(case_id: str, units_path: str, audience_path: str, constraints_path: str,
        ledger_path: str, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    units = json.load(open(units_path, encoding="utf-8"))
    aud = json.load(open(audience_path, encoding="utf-8"))
    cons = json.load(open(constraints_path, encoding="utf-8"))
    ledger = json.load(open(ledger_path, encoding="utf-8"))
    profile = aud.get("audience_profile") or {}
    key = base_key(case_id)
    b = page_budget(cons)
    target = int(b["target_pages"])

    selected, omitted, cands = pick_pages_v1(units, key, target)
    pages = [make_page(u, aud, profile, units) for u in selected]

    # v1 页型顺序：先 claim/方法/结果/限制，再按分数与 locator；保持两方法/两限制。
    phase = PHASE.get(key, PHASE["lab_10min"])
    by_id = {u["unit_id"]: u for u in units}
    pages.sort(key=lambda p: (phase.get(p["page_type"], 3),
                              -score(by_id.get(p["primary_unit"], {})),
                              p["source_locators"][0]))
    for i, p in enumerate(pages, 1):
        p["order"] = i; p["slide_id"] = f"s{i:02d}"

    secs, budget = allocate(pages, cons["minutes"], cons.get("qna_minutes", 0))
    budget.update({k: b[k] for k in ("target_pages", "target_pages_raw", "minutes_target_pages",
                                     "min_pages", "page_rate", "max_pages", "slide_limit",
                                     "slide_limit_declared", "strict_slide_limit",
                                     "min_page_seconds")})
    for p, s in zip(pages, secs):
        p["seconds"] = s

    # 评审的结论前置只是在同页型内部标记，页型序列仍按 v1，避免改变 8/12/6 结构。
    if profile.get("conclusion_first") and pages:
        mains = [p for p in pages if p.get("page_type") in ("claim", "result")]
        if mains:
            max(mains, key=lambda p: (p["score"], p["source_locators"][0]))["is_lead"] = True

    main_page_count = len(pages)
    appendix_page_count = 0
    for p in pages:
        u = by_id.get(p["primary_unit"], {})
        p["notes"] = build_notes(p, u, p["order"], pages, by_id, profile)
    qna = build_qna(aud, pages)

    # 最终 ledger：selected 与 include 集合严格一致；没有附录页。
    selected_ids = [u["unit_id"] for u in selected]
    selected_set = set(selected_ids)
    page_by_unit = {p["primary_unit"]: p for p in pages}
    critical_omissions = []
    rows = ledger.get("rows", [])
    for r in rows:
        uid = r["unit_id"]
        u = next((x for x in units if x["unit_id"] == uid), {})
        if uid in selected_set:
            r["decision"] = "include"
            r["reason_code"] = None
            r["critical_omission"] = False
            r["page_id"] = page_by_unit[uid]["slide_id"]
        else:
            if u.get("criticality") == "core" and u.get("unit_type") != "figure":
                r["decision"] = "cut"
                r["reason_code"] = "time_budget"
                r["critical_omission"] = True
                critical_omissions.append({"unit_id": uid, "text": u.get("text", ""),
                                            "reason": "time_budget", "locator": u.get("locator"),
                                            "page_budget": target})
            elif r.get("decision") == "include":
                r["decision"] = "cut"
                r["reason_code"] = "time_budget"
                r["critical_omission"] = bool(u.get("criticality") == "core")
                if r["critical_omission"]:
                    critical_omissions.append({"unit_id": uid, "text": u.get("text", ""),
                                                "reason": "time_budget", "locator": u.get("locator"),
                                                "page_budget": target})
            elif r.get("decision") == "backup":
                r["decision"] = "backup"
                r["reason_code"] = r.get("reason_code") or "backup_for_qna"
                r["critical_omission"] = False
                r["page_id"] = None
            else:
                r["decision"] = "cut"
                r["reason_code"] = r.get("reason_code") or "off_audience"
                r["critical_omission"] = False
                r["page_id"] = None
    ledger["rows"] = rows
    ledger["ledger_coverage"] = 1.0 if rows else 0.0
    ledger["include_count"] = len(selected_set)
    ledger["page_count"] = len(pages)
    ledger["include_consistency"] = {
        "selected_pages": len(pages),
        "include_rows": len({r["unit_id"] for r in rows if r.get("decision") == "include"}),
        "page_not_include": sorted(set(selected_ids) - {r["unit_id"] for r in rows if r.get("decision") == "include"}),
        "include_not_page": sorted({r["unit_id"] for r in rows if r.get("decision") == "include"} - set(selected_ids)),
        "duplicate_pages": len(selected_ids) != len(set(selected_ids)),
        "ok": set(selected_ids) == {r["unit_id"] for r in rows if r.get("decision") == "include"}
              and len(selected_ids) == len(set(selected_ids)),
    }
    units_final = []
    final_by_id = {r["unit_id"]: r for r in rows}
    for u in units:
        v = dict(u)
        r = final_by_id.get(u["unit_id"])
        if r:
            v["decision"] = r["decision"]; v["reason_code"] = r.get("reason_code")
            v["page_id"] = r.get("page_id"); v["critical_omission"] = r.get("critical_omission", False)
        units_final.append(v)

    story = {"case_id": case_id, "title": cons.get("title", case_id),
             "page_count": len(pages), "main_page_count": main_page_count,
             "appendix_page_count": appendix_page_count,
             "pages": pages, "budget": budget,
             "audience_profile": profile, "qna": qna,
             "critical_omissions": critical_omissions,
             "uncertainty": ([{"kind": "critical_omission", "unit_id": x["unit_id"],
                               "reason": "hard_page_budget", "locator": x["locator"]}
                              for x in critical_omissions]
                             + ([{"kind": "page_shortfall", "target": target,
                                  "actual": main_page_count, "reason": "source_or_time_units"}]
                                if main_page_count < target else [])),
             "selection": {"eligible": sum(1 for u in units if u.get("unit_type") != "figure"),
                           "selected": len(selected), "main_selected": main_page_count,
                           "appendix_selected": 0, "omitted": len(units) - len(selected),
                           "target_pages": target, "target_pages_raw": b["target_pages_raw"],
                           "slide_limit": b["slide_limit"], "strict_slide_limit": b["strict_slide_limit"],
                           "weights": WEIGHTS}}
    contracts = {"case_id": case_id, "page_count": len(pages),
                 "main_page_count": main_page_count, "appendix_page_count": 0,
                 "pages": [{k: p[k] for k in ("slide_id", "order", "audience_question",
                                               "one_sentence_claim", "source_claim", "claim_type",
                                               "evidence_refs", "seconds", "page_type",
                                               "page_role", "term_explain", "is_lead",
                                               "is_appendix", "critical_omission")}
                           for p in pages],
                 "qna": qna, "budget": budget,
                 "critical_omissions": critical_omissions, "uncertainty": story["uncertainty"]}
    structure = json.dumps([{k: p[k] for k in ("order", "one_sentence_claim", "source_claim",
                                               "claim_type", "audience_question", "evidence_refs",
                                               "page_type", "page_role", "term_explain",
                                               "is_lead", "is_appendix")}
                            for p in pages], ensure_ascii=False, sort_keys=True)
    story["structure_sha256"] = hashlib.sha256(structure.encode("utf-8")).hexdigest()
    contracts["structure_sha256"] = story["structure_sha256"]
    for name, obj in (("storyboard.json", story), ("page_contracts.json", contracts),
                      ("cut_ledger_final.json", ledger), ("units_final.json", units_final)):
        json.dump(obj, open(os.path.join(outdir, name), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1, sort_keys=True)
    report = {"case_id": case_id, "page_count": len(pages),
              "main_page_count": main_page_count, "appendix_page_count": 0,
              "budget": budget, "audience_profile": profile,
              "critical_omissions": critical_omissions, "qna": qna,
              "include_consistency": ledger["include_consistency"],
              "structure_sha256": story["structure_sha256"],
              "selected": [{"slide": p["slide_id"], "unit": p["primary_unit"],
                            "claim": p["one_sentence_claim"], "source_claim": p["source_claim"],
                            "claim_type": p["claim_type"], "page_type": p["page_type"],
                            "page_role": p["page_role"], "evidence_refs": p["evidence_refs"],
                            "is_appendix": False, "seconds": p["seconds"]} for p in pages]}
    json.dump(report, open(os.path.join(outdir, "l4_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return report


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case_id"); ap.add_argument("--units", required=True)
    ap.add_argument("--audience", required=True); ap.add_argument("--constraints", required=True)
    ap.add_argument("--ledger", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(json.dumps(run(a.case_id, a.units, a.audience, a.constraints, a.ledger, a.out),
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
