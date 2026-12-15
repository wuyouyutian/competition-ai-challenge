#!/usr/bin/env python3
"""v4 L4：slide_limit 硬上限 + 角色化叙事顺序 + 约束/时长驱动取舍。

不再按 lab_10min / defense_15min / review_8min 的 case 名套固定页型。
页数、页型和顺序由 audience_profile、minutes、slide_limit 与 unit 分布决定。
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
PAGE_WEIGHT = {"claim": 1.0, "method": 0.9, "result": 1.35, "limitation": 0.95,
               "definition": 0.65, "data": 1.1, "figure": 1.0, "background": 0.7}
ROLE_ORDER = {
    "mentor": ("result", "method", "limitation", "claim", "data", "definition", "figure"),
    "reviewer": ("claim", "result", "limitation", "method", "data", "definition", "figure"),
    "peer": ("method", "result", "limitation", "claim", "data", "definition", "figure"),
    "other": ("claim", "result", "method", "limitation", "data", "definition", "figure"),
}
ROLE_TYPE_WEIGHTS = {
    "mentor": {"claim": 1.0, "method": 2.0, "result": 3.2, "limitation": 1.9,
               "definition": 0.5, "data": 1.4, "figure": 0.5},
    "reviewer": {"claim": 2.1, "method": 1.0, "result": 2.7, "limitation": 2.7,
                 "definition": 1.0, "data": 1.4, "figure": 0.5},
    "peer": {"claim": 1.0, "method": 2.7, "result": 2.6, "limitation": 1.6,
             "definition": 0.7, "data": 1.2, "figure": 0.5},
    "other": {"claim": 1.2, "method": 1.5, "result": 2.5, "limitation": 1.7,
              "definition": 0.8, "data": 1.2, "figure": 0.5},
}
PAGE_RATE = 1.25
MAX_PAGES = 15
MIN_PAGE_SECONDS = 5


def page_budget(constraints: dict) -> dict:
    """slide_limit 优先；没有它才用 minutes*1.25 的兼容目标。"""
    minutes = float(constraints.get("minutes") or 0)
    time_target = max(1, int(round(minutes * PAGE_RATE))) if minutes > 0 else 8
    time_target = min(MAX_PAGES, time_target)
    raw_limit = constraints.get("slide_limit")
    if raw_limit is not None:
        try:
            limit = max(1, int(raw_limit))
        except Exception:
            limit = None
    else:
        limit = None
    if limit is not None:
        target = limit
        max_pages = limit
        strict = True
    else:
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
        role = profile.get("role_kind") or "other"
        t = u.get("unit_type")
        total += {"mentor": {"result": 0.10, "method": 0.06, "limitation": 0.04},
                  "reviewer": {"claim": 0.10, "limitation": 0.08, "result": 0.04},
                  "peer": {"method": 0.10, "result": 0.04, "limitation": 0.02},
                  "other": {"result": 0.04}}.get(role, {}).get(t, 0.0)
        if t == "data":
            total += 0.05
    return round(total, 6)


def _time_pressure(minutes: float, qna: float, target: int) -> tuple[str, float]:
    available = max(0.0, float(minutes or 0) * 60 - float(qna or 0) * 60 - 30)
    per_page = available / max(1, target)
    if per_page < 45:
        return "short", round(per_page, 2)
    if per_page > 80:
        return "long", round(per_page, 2)
    return "neutral", round(per_page, 2)


def _type_weight(role: str, t: str, pressure: str) -> float:
    w = ROLE_TYPE_WEIGHTS.get(role, ROLE_TYPE_WEIGHTS["other"]).get(t, 1.0)
    if pressure == "short":
        w *= {"claim": 1.15, "result": 1.25, "limitation": 1.05, "method": 0.70,
              "definition": 0.45, "data": 1.15}.get(t, 1.0)
    elif pressure == "long":
        w *= {"claim": 0.90, "result": 0.90, "limitation": 1.15, "method": 1.25,
              "definition": 1.35, "data": 1.05}.get(t, 1.0)
    return w


def _unit_priority(u: dict, profile: dict, pressure: str) -> float:
    role = profile.get("role_kind") or "other"
    base = score(u, profile)
    t = u.get("unit_type", "claim")
    p = base + 0.25 * _type_weight(role, t, pressure)
    if u.get("criticality") == "core":
        p += 0.15
    if u.get("unit_type") == "data":
        p += 0.10
    return round(p, 6)


def select_pages(units: list[dict], target: int, profile: dict, pressure: str) -> tuple[list[dict], list[dict], list[dict]]:
    """按角色权重与 unit 分布选页；不依赖 case id 或合成案例名。"""
    role = profile.get("role_kind") or "other"
    candidates = [u for u in units
                  if u.get("unit_type") != "figure"
                  and u.get("decision") in ("include", "backup")
                  and (u.get("audience_links") or u.get("criticality") == "core"
                       or u.get("unit_type") in ("data", "method", "definition"))]
    groups = {}
    for u in candidates:
        groups.setdefault(u.get("unit_type", "claim"), []).append(u)
    for t in groups:
        groups[t].sort(key=lambda u: (-_unit_priority(u, profile, pressure),
                                      u.get("locator", ""), u.get("unit_id", "")))
    selected, selected_ids = [], set()
    counts = {t: 0 for t in groups}
    # 保证每个可用主类型至少有 1 页，再按角色权重分配剩余页位。
    min_order = ["claim", "method", "result", "limitation", "data", "definition"]
    for t in min_order:
        if len(selected) >= target:
            break
        if groups.get(t) and counts.get(t, 0) == 0:
            u = groups[t][0]
            selected.append(u); selected_ids.add(u["unit_id"]); counts[t] = 1
    remaining = max(0, target - len(selected))
    while remaining > 0:
        choices = [t for t in groups if counts.get(t, 0) < len(groups[t])]
        if not choices:
            break
        # 按“角色权重 × 该类型余量占比”做可解释的水位分配。
        best = max(choices, key=lambda t: (
            _type_weight(role, t, pressure) * (len(groups[t]) - counts[t]) / max(1, len(groups[t])),
            _type_weight(role, t, pressure), t))
        u = groups[best][counts[best]]
        selected.append(u); selected_ids.add(u["unit_id"]); counts[best] += 1
        remaining -= 1
    if len(selected) < target:
        for t in ("figure",):
            for u in groups.get(t, []):
                if len(selected) >= target:
                    break
                if u["unit_id"] not in selected_ids:
                    selected.append(u); selected_ids.add(u["unit_id"])
        for u in sorted(candidates, key=lambda u: -_unit_priority(u, profile, pressure)):
            if len(selected) >= target:
                break
            if u["unit_id"] not in selected_ids:
                selected.append(u); selected_ids.add(u["unit_id"])
    omitted = [u for u in candidates if u["unit_id"] not in selected_ids]
    return selected, omitted, candidates


def _role_order_key(page_type: str, role: str, order: tuple | list | None = None) -> int:
    order = tuple(order) if order is not None else ROLE_ORDER.get(role, ROLE_ORDER["other"])
    try:
        return order.index(page_type)
    except ValueError:
        return len(order)


def allocate(pages: list[dict], minutes: float, qna: float, profile: dict, pressure: str) -> tuple[list[int], dict]:
    available = max(0, int(float(minutes or 0) * 60) - int(float(qna or 0) * 60) - 30)
    raw = [PAGE_WEIGHT.get(p["page_type"], 1.0) for p in pages]
    if pressure == "short":
        raw = [raw[i] * {"claim": 1.1, "result": 1.2, "method": 0.75, "definition": 0.5}.get(p["page_type"], 1.0)
               for i, p in enumerate(pages)]
    elif pressure == "long":
        raw = [raw[i] * {"method": 1.2, "definition": 1.3, "limitation": 1.1, "result": 0.9}.get(p["page_type"], 1.0)
               for i, p in enumerate(pages)]
    total = sum(raw) or 1
    secs = [max(MIN_PAGE_SECONDS, int(round(available * w / total))) for w in raw] if available > 0 else [0 for _ in raw]
    while sum(secs) > available:
        i = max(range(len(secs)), key=lambda k: secs[k]) if secs else 0
        if not secs or secs[i] <= MIN_PAGE_SECONDS:
            break
        secs[i] -= 1
    return secs, {"available_seconds": available, "total_seconds": sum(secs),
                  "slack_seconds": available - sum(secs),
                  "qna_seconds": int(float(qna or 0) * 60),
                  "transition_seconds": 30, "min_page_seconds": MIN_PAGE_SECONDS,
                  "time_pressure": pressure}


def claim_title(text: str) -> str:
    t = (text or "").strip().rstrip("。；;")
    return t if len(t) <= 28 else t[:27] + "…"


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


def _ref_for_unit(u: dict | None, kind: str | None = None) -> dict | None:
    if not u:
        return None
    if u.get("unit_type") == "data":
        kind = kind or "data"
    elif u.get("unit_type") == "figure":
        kind = kind or "figure"
    else:
        kind = kind or "source"
    return {"kind": kind, "id": u.get("locator"), "quote": u.get("text", ""),
            "source_hash": u.get("source_hash") or u.get("source_sha256"),
            "unit_id": u.get("unit_id")}


def make_page(u: dict, aud: dict, profile: dict, units: list[dict]) -> dict:
    ci = claim_for_unit(u, profile)
    q = question_for_unit(u, aud, profile)
    refs = [{"kind": "data" if u.get("unit_type") == "data" else "source",
             "id": u["locator"], "quote": u["text"],
             "source_hash": u.get("source_hash") or u.get("source_sha256")}]
    by_id = {x["unit_id"]: x for x in units}
    for d in u.get("depends_on", []):
        du = by_id.get(d)
        r = _ref_for_unit(du, "figure")
        if r:
            refs.append(r)
        else:
            refs.append({"kind": "figure", "id": d, "quote": d})
    # 把正文引用图/表携带的数据行显式放进 evidence_refs。
    for d in u.get("data_refs", []):
        du = by_id.get(d)
        r = _ref_for_unit(du, "data")
        if r and r["id"] not in {x.get("id") for x in refs}:
            refs.append(r)
    support = support_refs(u, profile, units, limit=1)
    for r in support:
        if r.get("id") not in {x.get("id") for x in refs}:
            refs.append(r)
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
            "data_refs": u.get("data_refs", []),
            "notes": "", "page_type": u["unit_type"],
            "page_role": u.get("page_role", "main"),
            "term_explain": bool(u.get("term_explain")),
            "is_lead": False, "is_appendix": False,
            "primary_unit": u["unit_id"], "strength": u["strength"],
            "score": score(u, profile), "criticality": u["criticality"],
            "source_locators": [u["locator"]],
            "source_hash": u.get("source_hash") or u.get("source_sha256"),
            "critical_omission": False, "seconds": 0}


def run(case_id: str, units_path: str, audience_path: str, constraints_path: str,
        ledger_path: str, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    units = json.load(open(units_path, encoding="utf-8"))
    aud = json.load(open(audience_path, encoding="utf-8"))
    cons = json.load(open(constraints_path, encoding="utf-8"))
    ledger = json.load(open(ledger_path, encoding="utf-8"))
    profile = aud.get("audience_profile") or {}
    role = profile.get("role_kind") or "other"
    b = page_budget(cons)
    target = int(b["target_pages"])
    pressure, per_page_seconds = _time_pressure(cons.get("minutes"), cons.get("qna_minutes"), target)
    selected, omitted, cands = select_pages(units, target, profile, pressure)
    pages = [make_page(u, aud, profile, units) for u in selected]

    # 真实角色化叙事顺序：同一批 unit 不再按固定 case 模板排序。
    # conclusion_first 不是标记：低先验/评审需要结论前置时，实际把 claim
    #（没有 claim 时 result）移到页序第一，而不是只设置 is_lead。
    by_id = {u["unit_id"]: u for u in units}
    role_order = list(ROLE_ORDER.get(role, ROLE_ORDER["other"]))
    if profile.get("conclusion_first"):
        present = {p["page_type"] for p in pages}
        lead = "claim" if "claim" in present else ("result" if "result" in present else None)
        if lead:
            role_order = [lead] + [t for t in role_order if t != lead]
    pages.sort(key=lambda p: (_role_order_key(p["page_type"], role, role_order),
                              -p["score"],
                              p["source_locators"][0]))
    for i, p in enumerate(pages, 1):
        p["order"] = i; p["slide_id"] = f"s{i:02d}"
        p["is_lead"] = (i == 1 and p["page_type"] in ("claim", "result", "method"))

    secs, budget = allocate(pages, cons.get("minutes") or 0, cons.get("qna_minutes") or 0, profile, pressure)
    budget.update({k: b[k] for k in ("target_pages", "target_pages_raw", "minutes_target_pages",
                                     "min_pages", "page_rate", "max_pages", "slide_limit",
                                     "slide_limit_declared", "strict_slide_limit",
                                     "min_page_seconds")})
    budget["seconds_per_page"] = per_page_seconds
    budget["role_kind"] = role
    budget["role_order"] = role_order
    for p, s in zip(pages, secs):
        p["seconds"] = s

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
                                if main_page_count < target else [])
                             + ([{"kind": "constraint_uncertainty", "detail": x}
                                 for x in (cons.get("uncertainty") or [])])),
             "selection": {"eligible": sum(1 for u in units if u.get("unit_type") != "figure"),
                           "selected": len(selected), "main_selected": main_page_count,
                           "appendix_selected": 0, "omitted": len(units) - len(selected),
                           "target_pages": target, "target_pages_raw": b["target_pages_raw"],
                           "slide_limit": b["slide_limit"], "strict_slide_limit": b["strict_slide_limit"],
                           "role_kind": role, "role_order": role_order,
                           "time_pressure": pressure,
                           "weights": ROLE_TYPE_WEIGHTS.get(role, ROLE_TYPE_WEIGHTS["other"])}}
    contracts = {"case_id": case_id, "page_count": len(pages),
                 "main_page_count": main_page_count, "appendix_page_count": 0,
                 "pages": [{k: p.get(k) for k in ("slide_id", "order", "audience_question",
                                                   "one_sentence_claim", "source_claim", "claim_type",
                                                   "evidence_refs", "seconds", "page_type",
                                                   "page_role", "term_explain", "is_lead",
                                                   "is_appendix", "critical_omission",
                                                   "source_locators", "data_refs", "source_hash")}
                           for p in pages],
                 "qna": qna, "budget": budget,
                 "critical_omissions": critical_omissions, "uncertainty": story["uncertainty"]}
    structure = json.dumps([{k: p.get(k) for k in ("order", "one_sentence_claim", "source_claim",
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
              "page_types": [p["page_type"] for p in pages],
              "page_order": [{"slide": p["slide_id"], "page_type": p["page_type"],
                              "unit": p["primary_unit"], "seconds": p["seconds"]} for p in pages],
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
