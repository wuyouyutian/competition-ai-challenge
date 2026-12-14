#!/usr/bin/env python3
"""L4：按 minutes 做页数预算，按听众画像选页/排序；不调 LLM。

页面预算不再按 case_id/目录名套模板：
  target_pages = clamp(round(minutes * PAGE_RATE), 1, MAX_PAGES)
  PAGE_RATE 默认 1.25 页/分钟；5 min -> 6 页，15 min -> 15 页（上限）。
slide_limit 保留在 constraints 中作为输入记录，但不再决定页数；时间和源材料
可用 unit 数决定最终页数。若时间只够每页 5 s，仍按每页 5 s 下限裁剪并记录
page_shortfall。
"""
from __future__ import annotations
import hashlib, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from textutil import split_sentences
from l2_audience import derive_audience_profile
from strength import check_wording

WEIGHTS = {"audience": 0.5, "strength": 0.3, "criticality": 0.2}
STRENGTH = {"descriptive": 0.4, "inferential": 0.75, "causal": 0.9, "mechanistic": 1.0, "n/a": 0.35}
CRIT = {"core": 1.0, "supporting": 0.6, "context": 0.2}
PAGE_WEIGHT = {"claim": 0.9, "method": 0.9, "result": 1.3, "limitation": 0.85,
               "definition": 0.6, "figure": 1.0, "background": 0.7}
PAGE_RATE = 1.25                  # 页/分钟；5 min -> 6 页，15 min -> 19 -> 15 页上限
MAX_PAGES = 15
MIN_PAGE_SECONDS = 5
BACKGROUND_SECTION = ("background", "main")


def page_budget(constraints: dict) -> dict:
    minutes = float(constraints.get("minutes", 0) or 0)
    raw = max(1, int(round(minutes * PAGE_RATE))) if minutes > 0 else 1
    target = min(MAX_PAGES, raw)
    if constraints.get("strict_slide_limit") and constraints.get("slide_limit") is not None:
        target = min(target, max(1, int(constraints["slide_limit"])))
    return {
        "minutes": minutes,
        "page_rate": PAGE_RATE,
        "target_pages_raw": raw,
        "target_pages": target,
        "min_pages": max(1, min(target, int(round(minutes * 0.8)))) if minutes > 0 else 1,
        "max_pages": MAX_PAGES,
        "slide_limit_declared": constraints.get("slide_limit"),
        "strict_slide_limit": bool(constraints.get("strict_slide_limit")),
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
            total += 0.08          # 组会/导师：方法和进度优先
        elif role == "reviewer" and t in ("claim", "result"):
            total += 0.08          # 评审：结论与证据强度优先
        elif role == "peer" and t == "result":
            total += 0.05
    return round(total, 6)


def allocate(pages: list[dict], minutes: int, qna: int) -> tuple[list[int], dict]:
    available = max(0, int(minutes) * 60 - int(qna) * 60 - 30)  # 30 s 固定转场
    raw = [PAGE_WEIGHT.get(p["page_type"], 1.0) for p in pages]
    total = sum(raw) or 1
    secs = [max(MIN_PAGE_SECONDS, int(round(available * w / total))) for w in raw]
    while sum(secs) > available:
        i = max(range(len(secs)), key=lambda k: secs[k])
        if secs[i] <= MIN_PAGE_SECONDS:
            break
        secs[i] -= 1
    return secs, {"available_seconds": available, "total_seconds": sum(secs),
                  "slack_seconds": available - sum(secs), "qna_seconds": int(qna) * 60,
                  "transition_seconds": 30, "min_page_seconds": MIN_PAGE_SECONDS}


def claim_title(text: str) -> str:
    t = text.strip().rstrip("。；;")
    return t if len(t) <= 22 else t[:21] + "…"


def make_page(u: dict, aud: dict, profile: dict, idx: int) -> dict:
    sents = split_sentences(u["text"])
    claim = sents[0] if sents else u["text"]
    links = [x for x in u.get("audience_links", []) if isinstance(x, int)]
    q = next((aud["questions"][i] for i in links if 0 <= i < len(aud["questions"])), None)
    if q is None and "decision" in u.get("audience_links", []):
        q = {"text": aud["decision"]["value"], "source_ref": aud["decision"]["source_ref"]}
    if q is None:
        q = {"text": aud["questions"][0]["text"], "source_ref": aud["questions"][0]["source_ref"]}
    refs = [{"kind": "source", "id": u["locator"], "quote": u["text"][:80]}]
    for d in u.get("depends_on", []):
        refs.append({"kind": "figure", "id": d, "quote": d})
    return {"slide_id": f"s{idx:02d}", "order": idx, "layout": "Content",
            "title": claim_title(claim), "one_sentence_claim": claim,
            "audience_question": q["text"], "audience_question_ref": q.get("source_ref"),
            "evidence_refs": refs, "notes": "", "page_type": u["unit_type"],
            "page_role": u.get("page_role", "main"),
            "term_explain": bool(u.get("term_explain")),
            "is_lead": False, "is_appendix": False,
            "primary_unit": u["unit_id"], "strength": u["strength"],
            "score": score(u, profile), "criticality": u["criticality"],
            "source_locators": [u["locator"]], "critical_omission": False, "seconds": 0}


def _jaccard_chars(a: str, b: str) -> float:
    """与诊断报告一致的字符集 Jaccard；用于 notes 与页面重叠的硬阈值。"""
    aa, bb = set(a or ""), set(b or "")
    return len(aa & bb) / len(aa | bb) if (aa | bb) else 0.0


def _note_emphasis(p: dict, u: dict) -> str:
    t, strength = p.get("page_type"), p.get("strength")
    if t == "result":
        if strength == "inferential":
            return "强调这是统计关联，先报效应量与区间，不说成因果。"
        if strength == "causal":
            return "强调对照/随机设计怎样支撑因果判断，不把结论外推到未做的场景。"
        if strength == "mechanistic":
            return "强调机制链条的证据来源，同时保留替代通路。"
        return "强调这是描述性观察，只说到数据本身。"
    if t == "method":
        return "强调设计怎样排除替代解释，步骤只讲与判断有关的。"
    if t == "claim":
        return "强调这是本页唯一主张，先给判断，再补适用边界。"
    if t == "limitation":
        return "先承认边界，再给下一步；不要让限制听起来像否定全部工作。"
    if t == "definition" or p.get("term_explain"):
        return "只解释一个术语，解释完立刻回到研究问题。"
    if p.get("page_role") == "background":
        return "只补听众缺的前置，不展开成综述。"
    return "围绕本页判断讲，不增加页外事实。"


def _note_transition(p: dict, idx: int) -> str:
    if p.get("is_appendix"):
        return "不主动进入主线，只有听众追问时才打开这一页。"
    if idx == 1:
        return "开场先把听众带到本页要回答的问题，再进入证据。"
    return "先用一句话承接上一页，再说明本页在主线上承担哪一步。"


def build_notes(p: dict, u: dict, idx: int, pages: list[dict], units_by_id: dict,
                main_pages: list[dict], appendix_pages: list[dict]) -> str:
    """写“怎么讲”，不复述页面标题/claim/正文。

    过渡句 + 强调点 + 被追问时的备用证据定位。Jaccard 的硬检查在 L6。
    """
    if p.get("is_appendix"):
        backup_pool = main_pages
    else:
        backup_pool = appendix_pages
    backup = backup_pool[(idx - 1) % len(backup_pool)] if backup_pool else None
    parts = [
        "讲法：" + _note_transition(p, idx),
        "强调：" + _note_emphasis(p, u),
    ]
    if backup is not None:
        bu = units_by_id.get(backup["primary_unit"], {})
        quote = (bu.get("text") or "").strip()
        if len(quote) > 36:
            quote = quote[:35] + "…"
        parts.append(
            f"被追问时翻到备用页 {backup['slide_id']}（{bu.get('unit_id','')}，{bu.get('locator','')}）；"
            f"先直接回答，再指到该页证据：{quote}"
        )
    else:
        parts.append("被追问时回到源材料 locator：" + (u.get("locator") or ""))
    return " ".join(parts)


def pick_appendix(units: list[dict], selected_ids: set[str], profile: dict,
                  questions: list[dict], n: int = 2) -> list[dict]:
    """从没进主线的 unit 里挑至少 2 页真实附录，优先 Q&A/backup 候选。"""
    shared = profile.get("terminology_mode") == "shared"
    pool = []
    for u in units:
        if u["unit_id"] in selected_ids or u.get("unit_type") == "figure":
            continue
        if shared and u.get("unit_type") == "definition":
            continue
        # 附录也是 deck 页：先排除会让 wording 闸门失败的 unit。
        claim = (split_sentences(u.get("text", "")) or [u.get("text", "")])[0]
        if check_wording(claim, u):
            continue
        pool.append(u)

    def qhits(u):
        return sum(1 for q in questions if q.get("index") in (u.get("audience_links") or []))

    pool.sort(key=lambda u: (0 if u.get("decision") == "backup" else 1,
                             -qhits(u), -score(u, profile), u.get("locator", "")))
    return pool[:max(0, n)]


def build_qna(aud: dict, pages: list[dict], units_by_id: dict) -> list[dict]:
    """每个预判问题都落到真实页号；answer_points 必须能在引用页找到。"""
    out = []
    appendix_pages = [p for p in pages if p.get("is_appendix")]
    questions = aud.get("questions") or []
    for qi, q in enumerate(questions):
        idx = q.get("index", qi)
        qtext = q.get("text")
        if not qtext:
            continue
        candidates = []
        for p in pages:
            u = units_by_id.get(p["primary_unit"], {})
            if idx in (u.get("audience_links") or []) or p.get("audience_question") == qtext:
                candidates.append(p)
        if not candidates:
            terms = q.get("match_terms") or []
            for p in pages:
                text = " ".join([p.get("title", ""), p.get("one_sentence_claim", ""),
                                 p.get("audience_question", "")])
                if any(t and t in text for t in terms):
                    candidates.append(p)
        if not candidates and appendix_pages:
            candidates.append(appendix_pages[idx % len(appendix_pages)])
        if not candidates:
            continue
        # 一题给一到两个能回答的页：优先一页主线 + 一页相关备用页。
        main_c = sorted([p for p in candidates if not p.get("is_appendix")], key=lambda p: p["order"])
        app_c = sorted([p for p in candidates if p.get("is_appendix")], key=lambda p: p["order"])
        if main_c:
            chosen = main_c[:1]
            if app_c:
                chosen.append(app_c[qi % len(app_c)])
        elif app_c:
            chosen = app_c[:2]
        else:
            chosen = sorted(candidates, key=lambda p: p["order"])[:2]
        out.append({
            "question_index": idx,
            "question": qtext,
            "source_ref": q.get("source_ref"),
            "answer_points": [p["one_sentence_claim"] for p in chosen],
            "page_refs": [p["slide_id"] for p in chosen],
            "appendix_refs": [p["slide_id"] for p in chosen if p.get("is_appendix")],
        })
    return out


def _sort_key(u: dict, profile: dict):
    return (0 if u.get("criticality") == "core" else 1,
            -score(u, profile), u.get("locator", ""))


def pick_background(units: list[dict], profile: dict) -> list[dict]:
    """按听众先验选背景页；术语解释页只在非 shared 模式进入候选。"""
    shared = profile.get("terminology_mode") == "shared"
    pool = []
    for u in units:
        if u.get("page_role") != "background":
            continue
        if u.get("unit_type") == "definition" and shared:
            continue
        pool.append(u)
    if not pool:
        return []
    # 需要解释术语时，定义页优先；否则按核心度/分数/源顺序。
    term_target = int(profile.get("terminology_target", 0) or 0)

    def key(u):
        return (0 if (u.get("unit_type") == "definition" and term_target > 0) else 1,
                0 if u.get("criticality") == "core" else 1,
                -score(u, profile), u.get("locator", ""))
    pool.sort(key=key)
    return pool[:max(0, int(profile.get("background_target", 1) or 0))]


def pick_main(pool: list[dict], n: int, profile: dict) -> list[dict]:
    """从 main 候选里选 n 页；先保证类型覆盖，再按分数补足。"""
    if n <= 0:
        return []
    ordered = sorted(pool, key=lambda u: _sort_key(u, profile))
    chosen: list[dict] = []
    seen: set[str] = set()

    def add(u):
        if u["unit_id"] not in seen and len(chosen) < n:
            chosen.append(u); seen.add(u["unit_id"])

    # 6 页及以上至少保留方法/结果/主张/限制各一类，避免全是结果页。
    if n >= 4:
        for t in ("method", "result", "claim", "limitation"):
            cand = [u for u in ordered if u.get("unit_type") == t]
            if cand:
                add(cand[0])
    elif n >= 2:
        # 小预算也要有“结论/结果 + 方法或限制”，其余按分数补。
        for t in ("result", "claim", "method", "limitation"):
            cand = [u for u in ordered if u.get("unit_type") == t]
            if cand:
                add(cand[0])
                if len(chosen) >= n:
                    break
    for u in ordered:
        if len(chosen) >= n:
            break
        add(u)
    return chosen[:n]


def _phase_rank(p: dict, profile: dict) -> int:
    if p.get("is_appendix") or p.get("page_role") == "appendix":
        return 99
    role = profile.get("role_kind")
    is_bg = p.get("page_role") == "background"
    t = p.get("page_type")
    if role == "reviewer":
        # 评审：结论强度前置，然后背景，再方法/结果/限制。
        if p.get("is_lead"):
            return 0
        if is_bg:
            return 1
        if t == "method":
            return 2
        if t in ("claim", "result"):
            return 3
        if t == "limitation":
            return 4
        return 5
    if role == "mentor":
        # 导师/组会：先结论，再背景（最多 1 页），方法与进度靠前。
        if is_bg:
            return 1
        if t == "claim":
            return 0
        if t == "method":
            return 2
        if t == "result":
            return 3
        if t == "limitation":
            return 4
        return 5
    if role == "peer":
        # 同行：主张/结果先行，方法后置，背景可压缩。
        if t == "claim":
            return 0
        if is_bg:
            return 1
        if t == "result":
            return 2
        if t == "method":
            return 3
        if t == "limitation":
            return 4
        return 5
    if is_bg:
        return 1
    return {"claim": 0, "method": 2, "result": 3, "limitation": 4}.get(t, 5)


def run(case_id: str, units_path: str, audience_path: str, constraints_path: str, ledger_path: str, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    units = json.load(open(units_path, encoding="utf-8"))
    aud = json.load(open(audience_path, encoding="utf-8"))
    cons = json.load(open(constraints_path, encoding="utf-8"))
    ledger = json.load(open(ledger_path, encoding="utf-8"))
    profile = aud.get("audience_profile") or derive_audience_profile(aud)
    b = page_budget(cons)
    target = int(b["target_pages"])

    # 背景页与主页面分开选，背景页数由听众 prior/role 决定，而不是 case 名。
    bg_selected = pick_background(units, profile)
    bg_ids = {u["unit_id"] for u in bg_selected}
    main_pool = [u for u in units
                 if u.get("unit_type") != "figure"
                 and u.get("page_role") != "background"
                 and u["unit_id"] not in bg_ids]
    main_n = max(0, target - len(bg_selected))
    main_selected = pick_main(main_pool, main_n, profile)
    selected = bg_selected + main_selected

    # 时间下限保护：若可用秒数连每页 5 s 都不够，先裁剪主线页面并记录 shortfall。
    available = max(0, int(cons["minutes"]) * 60 - int(cons.get("qna_minutes", 0)) * 60 - 30)
    max_by_time = max(1, available // MIN_PAGE_SECONDS) if available else 1
    trimmed = 0
    if len(selected) > max_by_time:
        trimmed = len(selected) - max_by_time
        selected = selected[:max_by_time]

    # 主线页 + 真实附录页。附录页不占主讲预算、不参与主线排序，但仍是 deck 页。
    appendix_units = pick_appendix(units, {u["unit_id"] for u in selected},
                                   profile, aud.get("questions") or [], 2)
    selected_all = selected + appendix_units
    main_pages = [make_page(u, aud, profile, i + 1) for i, u in enumerate(selected)]
    appendix_pages = [make_page(u, aud, profile, 0) for u in appendix_units]
    for p in appendix_pages:
        p["page_role"] = "appendix"
        p["is_appendix"] = True
        p["title"] = "备用｜" + p["title"]

    # 评审：选一个最强 claim/result 作为结论前置页。
    if profile.get("conclusion_first") and main_pages:
        mains = [p for p in main_pages if p.get("page_role") == "main"
                 and p.get("page_type") in ("claim", "result")]
        if mains:
            max(mains, key=lambda p: (p["score"], p["source_locators"][0]))["is_lead"] = True

    secs, budget = allocate(main_pages, cons["minutes"], cons.get("qna_minutes", 0))
    budget.update({k: b[k] for k in ("target_pages", "target_pages_raw", "min_pages", "page_rate",
                                     "max_pages", "slide_limit_declared", "strict_slide_limit",
                                     "min_page_seconds")})
    budget["pages_by_time_floor"] = max_by_time
    budget["trimmed_by_time_floor"] = trimmed
    for p, s in zip(main_pages, secs):
        p["seconds"] = s
    for p in appendix_pages:
        p["seconds"] = 0

    main_pages.sort(key=lambda p: (_phase_rank(p, profile), -p["score"], p["source_locators"][0]))
    appendix_pages.sort(key=lambda p: (-p["score"], p["source_locators"][0]))
    pages = main_pages + appendix_pages
    for i, p in enumerate(pages, 1):
        p["order"] = i; p["slide_id"] = f"s{i:02d}"
    main_page_count = len(main_pages)
    appendix_page_count = len(appendix_pages)
    units_by_id = {u["unit_id"]: u for u in units}
    qna = build_qna(aud, pages, units_by_id)
    for idx, p in enumerate(pages, 1):
        u = units_by_id[p["primary_unit"]]
        p["notes"] = build_notes(p, u, idx, pages, units_by_id, main_pages, appendix_pages)

    # 最终 ledger 以“页面实际入选”为准：selected -> include，其余 -> cut/backup。
    # 这样 ledger 中 include 与 storyboard.pages 是同一集合，不允许一边 include 一边不上页。
    selected_ids = [u["unit_id"] for u in selected_all]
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
                critical_omissions.append({
                    "unit_id": uid, "text": u.get("text", ""), "reason": "time_budget",
                    "locator": u.get("locator"), "page_budget": target,
                })
            elif r.get("decision") == "include":
                # 原本 core，但不在最终页面（例如时间裁剪/页数预算）
                r["decision"] = "cut"
                r["reason_code"] = "time_budget"
                r["critical_omission"] = bool(u.get("criticality") == "core")
                if r["critical_omission"]:
                    critical_omissions.append({
                        "unit_id": uid, "text": u.get("text", ""), "reason": "time_budget",
                        "locator": u.get("locator"), "page_budget": target,
                    })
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
    ledger["reason_distribution"] = {k: sum(1 for r in rows if r.get("reason_code") == k)
                                     for k in ledger.get("reason_codes", [])}
    ledger["include_count"] = len(selected_set)
    ledger["page_count"] = len(pages)
    page_ids = [p["primary_unit"] for p in pages]
    include_ids = {r["unit_id"] for r in rows if r.get("decision") == "include"}
    ledger["include_consistency"] = {
        "selected_pages": len(page_ids),
        "include_rows": len(include_ids),
        "page_not_include": sorted(set(page_ids) - include_ids),
        "include_not_page": sorted(include_ids - set(page_ids)),
        "duplicate_pages": len(page_ids) != len(set(page_ids)),
        "ok": (set(page_ids) == include_ids and len(page_ids) == len(set(page_ids))),
    }
    # 同步 units_final，供 L6/page_trace 使用；原始 units.json 保留 L3 初判。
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
             "audience_profile": profile,
             "qna": qna,
             "critical_omissions": critical_omissions,
             "uncertainty": ([{"kind": "critical_omission", "unit_id": x["unit_id"],
                               "reason": "hard_page_budget", "locator": x["locator"]}
                              for x in critical_omissions]
                             + ([{"kind": "page_shortfall", "target": target, "actual": main_page_count,
                                  "reason": "source_or_time_units"}]
                                if main_page_count < target else [])
                             + ([{"kind": "appendix_shortfall", "target": 2,
                                  "actual": appendix_page_count}]
                                if appendix_page_count < 2 else [])),
             "selection": {"eligible": sum(1 for u in units if u.get("unit_type") != "figure"),
                           "selected": len(selected_all), "main_selected": main_page_count,
                           "appendix_selected": appendix_page_count,
                           "omitted": len(units) - len(selected_all),
                           "target_pages": target, "target_pages_raw": b["target_pages_raw"],
                           "background_target": profile.get("background_target"),
                           "background_selected": len(bg_selected),
                           "terminology_target": profile.get("terminology_target"),
                           "terminology_explained": sum(1 for u in selected if u.get("term_explain")),
                           "trimmed_by_time_floor": trimmed,
                           "weights": WEIGHTS}}
    contracts = {"case_id": case_id, "page_count": len(pages),
                 "main_page_count": main_page_count, "appendix_page_count": appendix_page_count,
                 "pages": [{k: p[k] for k in ("slide_id", "order", "audience_question", "one_sentence_claim",
                                               "evidence_refs", "seconds", "page_type",
                                               "page_role", "term_explain", "is_lead",
                                               "is_appendix", "critical_omission")}
                           for p in pages],
                 "qna": qna,
                 "budget": budget, "critical_omissions": critical_omissions,
                 "uncertainty": story["uncertainty"]}
    structure = json.dumps([{k: p[k] for k in ("order", "one_sentence_claim", "audience_question",
                                               "evidence_refs", "page_type", "page_role",
                                               "term_explain", "is_lead", "is_appendix")}
                            for p in pages], ensure_ascii=False, sort_keys=True)
    story["structure_sha256"] = hashlib.sha256(structure.encode("utf-8")).hexdigest()
    contracts["structure_sha256"] = story["structure_sha256"]
    json.dump(story, open(os.path.join(outdir, "storyboard.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    json.dump(contracts, open(os.path.join(outdir, "page_contracts.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    json.dump(ledger, open(os.path.join(outdir, "cut_ledger_final.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    json.dump(units_final, open(os.path.join(outdir, "units_final.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    report = {"case_id": case_id, "page_count": len(pages),
              "main_page_count": main_page_count, "appendix_page_count": appendix_page_count,
              "budget": budget,
              "audience_profile": profile,
              "background_pages": sum(1 for p in pages if p.get("page_role") == "background"),
              "terminology_explained": sum(1 for p in pages if p.get("term_explain")),
              "critical_omissions": critical_omissions,
              "qna": qna,
              "include_consistency": ledger["include_consistency"],
              "structure_sha256": story["structure_sha256"],
              "selected": [{"slide": p["slide_id"], "unit": p["primary_unit"],
                            "claim": p["one_sentence_claim"], "page_type": p["page_type"],
                            "page_role": p["page_role"], "term_explain": p["term_explain"],
                            "is_appendix": p.get("is_appendix", False),
                            "seconds": p["seconds"]} for p in pages]}
    json.dump(report, open(os.path.join(outdir, "l4_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return report


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case_id"); ap.add_argument("--units", required=True); ap.add_argument("--audience", required=True)
    ap.add_argument("--constraints", required=True); ap.add_argument("--ledger", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(json.dumps(run(a.case_id, a.units, a.audience, a.constraints, a.ledger, a.out), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
