#!/usr/bin/env python3
"""Audience-aware planning for v4.

The audience layer changes the visible claim and evidence, not only a label.
Page order is always taken from the original case profile (lab/defense/review)
so changing audience cannot silently change the v2 narrative structure.
"""
from __future__ import annotations
import json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_paper import parse, sentences, read_source_text, _plain_heading
from terms import extract_terms
from i18n import normalize_language, role_label, audience_label, evidence_label, is_english_text

BASE = {
    "lab": ["question", "method", "result", "result", "result", "boundary", "conclusion"],
    "defense": ["question", "method", "method", "result", "result", "result", "boundary", "conclusion"],
    "review": ["question", "method", "result", "boundary", "conclusion"],
}
ALIASES = {"lab": "peer", "defense": "reviewer", "review": "reviewer",
           "mentor": "mentor", "reviewer": "reviewer", "peer": "peer"}
ORDER_FOR_PERSONA = {"mentor": "defense", "reviewer": "review", "peer": "lab"}
WEIGHT = {"question": 1.0, "method": 1.2, "result": 1.4, "boundary": 0.9, "conclusion": 0.8}
HINTS = {
    "question": ("尚未", "不清楚", "缺少", "假设", "问题", "亟需", "有限", "瓶颈", "需解决"),
    "method": ("收集", "构建", "采用", "检测", "处理", "统计", "模型", "共培养", "样本", "终点", "入组", "随机"),
    "result": ("结果", "显示", "达到", "高于", "低于", "增加", "降低", "延长", "相关", "p=", "HR=", "缓解率", "生存期"),
    "boundary": ("局限", "不能", "尚未", "样本", "偏倚", "排除", "单中心", "回顾性", "体外", "风险", "不足", "未达到显著", "未外部验证"),
    "conclusion": ("提示", "新意", "提供", "支持", "价值", "结论", "靶点", "可干预", "拟开展", "资助", "下一轮", "下一步"),
    "mechanism": ("机制", "通过", "调控", "介导", "通路", "受体", "代谢", "免疫", "促进", "抑制", "乳酸"),
    "background": ("重要", "不清楚", "亟需", "背景", "意义", "领域"),
}
HINTS_EN = {
    "question": ("unknown", "unclear", "lack", "hypothesis", "question", "limited", "bottleneck", "need to"),
    "method": ("collected", "constructed", "used", "measured", "model", "mice", "patients", "staining", "flow", "statistical", "randomized", "sample"),
    "result": ("result", "show", "increased", "decreased", "reduced", "p=", "hr=", "response rate", "survival", "tumor volume"),
    "boundary": ("limitation", "cannot", "not significant", "small sample", "single-center", "retrospective", "not validated", "risk", "uncompleted", "bias"),
    "conclusion": ("suggest", "support", "novel", "target", "propose", "phase ii", "conclusion", "next step", "further evaluation"),
    "mechanism": ("mechanism", "pathway", "receptor", "metabolism", "promotes", "inhibits", "via", "macrophage"),
    "background": ("important", "unclear", "background", "field", "significance"),
}

AUDIENCE_RULES = {
    "mentor": {
        "label": "导师", "role": "导师/课题负责人",
        "decision": "判断方法是否扎实、数据是否足够支撑下一步实验",
        "bias": {"method": 7, "result": 3, "boundary": 2, "question": 1,
                 "mechanism": 2, "conclusion": -2, "background": -4},
        "data_bonus": 3, "keep": ("method", "data", "result", "boundary"),
        "drop": ("background", "motivation", "generic conclusion"),
        "why": "导师要方法细节与数据；泛化动机和空泛结论让位给可复核的方法、样本和数值。",
        "drop_why": "该点判断价值低于本页保留的两条证据",
        "claim_type": "method_feasibility", "claim_lead": "方法可行性判断",
        "claim_tail": "下一步先核对样本、对照与效应量，再决定是否进入下一轮实验。",
        "page_rules": {
            "question": ("问题定义、决策点和已知缺口", "领域背景铺陈"),
            "method": ("样本、模型、检测、统计和对照", "结果解释与外推"),
            "result": ("数值、效应量、对照和重复性", "临床/机制外推"),
            "boundary": ("样本限制、偏倚和下一步补实验", "泛化意义"),
            "conclusion": ("下一步实验与决策", "空泛价值表述"),
        },
    },
    "reviewer": {
        "label": "评审", "role": "基金/答辩评审",
        "decision": "判断结论强度、创新点、证据缺口与可行性",
        "bias": {"conclusion": 7, "result": 5, "boundary": 4, "question": 3,
                 "method": 1, "mechanism": 0, "background": -3},
        "data_bonus": 2, "keep": ("conclusion", "result", "boundary", "innovation", "feasibility"),
        "drop": ("protocol detail", "method implementation", "background"),
        "why": "评审要结论先行、创新点和证据强度；方法实现细节让位给结论、效应量和限制。",
        "drop_why": "该点不改变结论或证据强度判断",
        "claim_type": "evidence_strength", "claim_lead": "结论强度判断",
        "claim_tail": "结论是否成立取决于证据缺口、统计显著性与临床可行性。",
        "page_rules": {
            "question": ("问题、创新点和资助/答辩决策", "背景铺陈"),
            "method": ("设计、终点、样本量和可行性", "实验操作细节"),
            "result": ("效应量、临床/统计意义", "单细胞机制细节"),
            "boundary": ("限制、外推风险和证据缺口", "方法细节"),
            "conclusion": ("结论、创新点和资助决策", "方法细节"),
        },
    },
    "peer": {
        "label": "同行", "role": "同领域同行",
        "decision": "判断机制是否成立、实验是否可复现",
        "bias": {"mechanism": 7, "method": 4, "result": 3, "boundary": 2,
                 "question": 2, "conclusion": -1, "background": -3},
        "data_bonus": 1, "keep": ("mechanism", "method", "result", "reproducibility", "control"),
        "drop": ("clinical implication", "funding", "generic conclusion"),
        "why": "同行要机制与可复现；临床推广、资助意义和空泛结论让位给机制、对照和参数。",
        "drop_why": "该点不服务于机制/复现判断",
        "claim_type": "mechanism_reproducibility", "claim_lead": "机制与复现判断",
        "claim_tail": "机制解释需与通路、对照和重复实验相互验证。",
        "page_rules": {
            "question": ("机制缺口和可检验假设", "领域背景"),
            "method": ("模型、对照、参数和复现步骤", "临床推广"),
            "result": ("机制读数和重复实验", "临床意义"),
            "boundary": ("机制边界、对照缺口和失败模式", "资助/推广"),
            "conclusion": ("机制结论和可复现实验", "空泛价值"),
        },
    },
}
CLAIM_EN = {
    "mentor": ("method feasibility", "Next, verify samples, controls and effect sizes before the next experiment."),
    "reviewer": ("evidence strength", "Conclusion strength depends on evidence gaps, statistical significance and feasibility."),
    "peer": ("mechanism and reproducibility", "The mechanism needs validation against pathway controls and repeated experiments."),
}
SUPPORT_KIND = {
    "mentor": {"question": ("method", "result"), "method": ("method", "result"),
               "result": ("result", "method"), "boundary": ("boundary", "method"),
               "conclusion": ("conclusion", "method")},
    "reviewer": {"question": ("conclusion", "result", "boundary"),
                 "method": ("method", "boundary", "conclusion"),
                 "result": ("boundary", "conclusion", "result"),
                 "boundary": ("boundary", "conclusion"),
                 "conclusion": ("conclusion", "boundary")},
    "peer": {"question": ("question", "mechanism", "method"),
             "method": ("method", "mechanism"),
             "result": ("mechanism", "method", "result"),
             "boundary": ("boundary", "method"),
             "conclusion": ("conclusion", "mechanism")},
}


def _profile(profile: str | None, fallback: str = "reviewer") -> str:
    return ALIASES.get(str(profile or fallback), "reviewer")


def _audience_raw(case: dict) -> str:
    aud = case.get("audience")
    if isinstance(aud, dict):
        return str(aud.get("profile") or aud.get("requested_profile") or "review")
    return str(aud or case.get("audience_profile") or case.get("profile") or "review")


def _audience_dict(case: dict) -> dict:
    aud = case.get("audience")
    if isinstance(aud, dict):
        return dict(aud)
    return {"profile": _audience_raw(case), "role": "", "decision": ""}


def _constraints(case: dict) -> dict:
    c = dict(case.get("constraints") or {})
    if "slide_limit" not in c:
        for key in ("slide_limit", "max_slides", "max_pages", "slide_count", "pages_max", "page_limit"):
            if case.get(key) is not None:
                c["slide_limit"] = case[key]
                break
    if "minutes" not in c:
        for key in ("minutes", "time_minutes", "duration_minutes", "talk_minutes",
                    "time_limit_minutes", "time_limit", "duration_min", "time_budget_minutes"):
            if case.get(key) is not None:
                c["minutes"] = case[key]
                break
    if "language" not in c and case.get("language"):
        c["language"] = case["language"]
    c.setdefault("slide_limit", 6)
    c.setdefault("minutes", 10)
    return c


def _source_path(case: dict, case_dir: Path) -> Path:
    for key in ("material_path", "material", "source", "paper_path", "input_path"):
        val = case.get(key)
        if isinstance(val, dict):
            val = val.get("path") or val.get("file") or val.get("source") or val.get("name")
        if val:
            p = Path(str(val))
            return p if p.is_absolute() else case_dir / p
    raise KeyError("case.source_or_material_path_missing")


def _as_float(value, default: float) -> float:
    try:
        return float(value)
    except Exception:
        import re
        m = re.search(r"-?\d+(?:\.\d+)?", str(value))
        return float(m.group()) if m else default


def _as_int(value, default: int) -> int:
    return int(round(_as_float(value, float(default))))


def _order_profile(case: dict) -> str:
    raw = case.get("page_order_profile") or _audience_raw(case)
    if raw in BASE:
        return raw
    return ORDER_FOR_PERSONA.get(_profile(raw), "review")


def _roles(profile: str, n: int) -> list[str]:
    seq = list(BASE.get(profile, BASE["review"]))
    while len(seq) < n:
        i = seq.index("boundary") if "boundary" in seq else len(seq)
        seq.insert(i, "result")
    while len(seq) > n:
        mids = [i for i, r in enumerate(seq[1:-1], 1) if r == "result"]
        if len(mids) > 1:
            seq.pop(mids[len(mids)//2])
        else:
            mids = [i for i, r in enumerate(seq[1:-1], 1) if r == "method"]
            if mids:
                seq.pop(mids[-1])
            else:
                seq.pop(1)
    return seq


def _sentences(source: str):
    text = read_source_text(source)
    lines = text.splitlines()
    section, out = "", []
    for i, raw in enumerate(lines, 1):
        h = re.match(r"^#{1,4}\s*(.+)$", raw.strip())
        if h:
            section = h.group(1).strip()
            continue
        ph = _plain_heading(raw)
        if ph:
            section = ph
            continue
        if re.match(r"^\s*(?:图|Figure|Fig\.?|表|Table)\s*\d+", raw):
            continue
        for s in sentences(raw):
            s = s.strip()
            if 8 <= len(s) <= 220:
                out.append({"sentence": s, "line": i, "section": section})
    return text, out


def _score(c: dict, role: str, language: str = "zh") -> int:
    sec, s = c["section"], c["sentence"]
    hints = HINTS_EN if is_english_text(s) else HINTS
    score = sum(3 for h in hints.get(role, ()) if h.lower() in s.lower())
    sl = sec.lower()
    if role == "method" and any(k in sl for k in ("方法", "试验设计", "方案", "method", "design", "protocol")):
        score += 8
    if role == "result" and any(k in sl for k in ("结果", "前期证据", "result")):
        score += 8
    if role == "boundary" and any(k in sl for k in ("局限", "讨论", "limitation", "risk")):
        score += 8
    if role == "conclusion" and any(k in sl for k in ("讨论", "结论", "摘要", "试验设计", "discussion", "conclusion", "abstract", "design")):
        score += 4
    if role == "conclusion" and any(k in s.lower() for k in ("拟开展", "本试验", "结论", "支持进一步", "价值", "phase ii", "further evaluation")):
        score += 8
    if role == "conclusion" and any(k in s.lower() for k in ("不能", "尚未", "局限", "偏倚", "风险", "cannot", "not yet", "limitation", "bias", "risk")):
        score -= 12
    if role == "question" and any(k in sl for k in ("引言", "摘要", "introduction", "abstract")): score += 6
    if re.search(r"\d", s): score += 2
    return score


def _kind(c: dict) -> str:
    s, sec = c["sentence"], c["section"]
    sl = s.lower()
    en = is_english_text(s)
    if en:
        limitation = ("cannot", "not significant", "small sample", "single-center", "retrospective",
                      "not validated", "limitation", "bias", "risk", "uncompleted", "insufficient",
                      "not yet", "cannot exclude")
        if any(k in sl for k in limitation):
            return "boundary"
        if any(k in sl for k in HINTS_EN["conclusion"]):
            return "conclusion"
        if any(k in sl for k in HINTS_EN["question"]):
            return "question"
        if "result" in sec.lower() and (any(k in sl for k in HINTS_EN["result"]) or re.search(r"\d", s)):
            return "result"
        if any(k in sl for k in HINTS_EN["method"]) or "method" in sec.lower():
            return "method"
        if any(k in sl for k in HINTS_EN["mechanism"]):
            return "mechanism"
        return "result" if (any(k in sl for k in HINTS_EN["result"]) or re.search(r"\d", s)) else "background"
    limitation = ("不能", "尚未", "局限", "偏倚", "排除", "未外部验证", "未验证", "风险", "不足",
                  "样本量较小", "未达到显著")
    if any(k in s for k in limitation):
        return "boundary"
    if any(k in s for k in HINTS["conclusion"]):
        return "conclusion"
    if any(k in s for k in HINTS["question"]):
        return "question"
    if "结果" in sec and (any(k in s for k in HINTS["result"]) or re.search(r"\d", s)):
        return "result"
    if any(k in s for k in HINTS["method"]) or any(k in sec for k in ("方法", "试验设计", "方案")):
        return "method"
    if any(k in s for k in HINTS["mechanism"]):
        return "mechanism"
    if any(k in s for k in HINTS["result"]) or re.search(r"\d", s):
        return "result"
    return "background"


def _has_data(c: dict) -> bool:
    return bool(re.search(r"\d", c["sentence"]))


def _profile_score(c: dict, profile: str) -> float:
    r = AUDIENCE_RULES[profile]
    k = _kind(c)
    s = r["bias"].get(k, 0)
    if _has_data(c):
        s += r["data_bonus"]
    l = c["sentence"].lower()
    if profile == "mentor" and any(x in l for x in ("样本", "模型", "检测", "对照", "统计", "sample", "model", "detect", "control", "statistical")):
        s += 2
    if profile == "peer" and any(x in l for x in ("对照", "重复", "模型", "通路", "受体", "control", "repeat", "model", "pathway", "receptor")):
        s += 2
    if profile == "reviewer" and any(x in l for x in ("创新", "缓解", "生存", "资助", "可行性", "innovation", "response", "survival", "feasibility")):
        s += 2
    pm = re.search(r"p\s*=\s*([0-9.]+)", c["sentence"])
    if pm:
        pv = float(pm.group(1).rstrip("."))
        s += 3 if pv <= 0.01 else (2 if pv <= 0.05 else -3)
    return s


def _selection_score(c: dict, role: str, profile: str) -> float:
    return _score(c, role) * 1.5 + _profile_score(c, profile) * 2.0


def _refs(c: dict, figures: list[dict], tables: list[dict]) -> list[dict]:
    refs = [{"type": "section", "id": f"S{c['line']}", "locator": f"line:{c['line']}",
             "quote": c["section"] or "正文"}]
    for f in figures + tables:
        if f.get("section") == c["section"] and f["line"] <= c["line"] + 8:
            is_fig = f in figures
            refs.append({"type": "figure" if is_fig else "table",
                         "id": f"{'F' if is_fig else 'T'}{f['id']}", "locator": f"line:{f['line']}",
                         "quote": f["caption"][:80]})
            break
    return refs


def _pool(cand: list[dict], role: str) -> list[dict]:
    def sec_has(c, keys):
        sl = c["section"].lower()
        return any(k in sl for k in keys)
    if role == "method":
        return [c for c in cand if sec_has(c, ("方法", "试验设计", "方案", "method", "design", "protocol"))] or cand
    if role == "result":
        return [c for c in cand if sec_has(c, ("结果", "前期证据", "result"))] or cand
    if role == "boundary":
        return [c for c in cand if sec_has(c, ("局限", "风险", "讨论", "limitation", "risk", "discussion"))] or cand
    if role == "conclusion":
        return [c for c in cand if sec_has(c, ("讨论", "结论", "摘要", "试验设计", "discussion", "conclusion", "abstract", "design"))] or cand
    if role == "question":
        return [c for c in cand if sec_has(c, ("引言", "摘要", "试验设计", "风险", "introduction", "abstract", "design", "risk"))] or cand
    return cand


def _role_candidates(cand: list[dict], role: str) -> list[dict]:
    pool = _pool(cand, role)
    exact = [c for c in pool if _kind(c) == role]
    if role == "question":
        exact = exact or [c for c in pool if _kind(c) in ("question", "background", "boundary")]
    return exact or pool


def _page_policy(profile: str, role: str) -> tuple[str, str]:
    return AUDIENCE_RULES[profile]["page_rules"].get(role, ("本页主张与证据", "背景细节"))


def _point(c: dict, paper: dict, pid: int) -> dict:
    return {"point_id": f"P{pid}", "text": c["sentence"], "kind": _kind(c),
            "source_locator": f"line:{c['line']}",
            "refs": _refs(c, paper["figures"], paper["tables"]),
            "has_data": _has_data(c)}


def _claim_for(primary: dict, profile: str, language: str) -> str:
    text = primary["sentence"].rstrip("。；; .")
    if language == "en":
        lead, tail = CLAIM_EN[profile]
        return f"{lead.capitalize()}: {text}. {tail}"
    r = AUDIENCE_RULES[profile]
    return f"{r['claim_lead']}：{text}；{r['claim_tail']}"


def _selection(case_path: str, audience: str | None = None, language: str | None = None) -> dict:
    case = json.loads(Path(case_path).read_text(encoding="utf-8"))
    constraints = _constraints(case)
    base_raw = _audience_raw(case)
    base_profile = _profile(base_raw, "reviewer")
    requested_raw = audience or base_raw
    profile = _profile(requested_raw, base_profile)
    audience_key = requested_raw if str(requested_raw) in ("mentor", "reviewer", "peer", "lab", "defense", "review") else profile
    language = normalize_language(language or constraints.get("language", "zh"))
    case_dir = Path(case_path).parent
    source_path = _source_path(case, case_dir)
    language_status = "source"
    source_used = source_path
    if language == "en":
        en_path = case_dir / "source_en.md"
        if en_path.exists():
            source_used = en_path
            language_status = "translated_source"
        else:
            language_status = "fallback_source_en_missing"
    text, cand = _sentences(str(source_used))
    paper = parse(text, case.get("case_id") or "case")
    n = _as_int(constraints["slide_limit"], 6)
    minutes = _as_float(constraints["minutes"], 10)
    qna = _as_float(constraints.get("qna_minutes", 0), 0)
    budget = int(minutes * 60 - qna * 60 - 30)
    if budget <= 0:
        raise ValueError("time_budget_insufficient")
    order_key = _order_profile(case)
    roles = list(case.get("page_order") or _roles(order_key, n))
    if len(roles) != n:
        raise ValueError(f"page_order_mismatch:{len(roles)}!={n}")
    pages = []
    used_primary = set()
    for i, role in enumerate(roles, 1):
        ranked_role = sorted(_role_candidates(cand, role),
                             key=lambda c: (-_selection_score(c, role, profile), c["line"]))
        if not ranked_role:
            raise ValueError(f"insufficient_source_for_role:{role}")
        # Different profile chooses a different primary source rank where
        # possible, not just a different support sentence.
        offset = {"mentor": 0, "reviewer": 1, "peer": 2}[profile]
        primary = ranked_role[min(offset, len(ranked_role) - 1)]
        wanted = SUPPORT_KIND[profile].get(role, (role,))
        support_same, support_other = [], []
        for kind in wanted:
            opts = [c for c in cand if c["sentence"] != primary["sentence"] and _kind(c) == kind]
            if not opts:
                continue
            opts.sort(key=lambda c: (0 if c["section"] == primary["section"] else 1,
                                     -_selection_score(c, role, profile), c["line"]))
            if opts[0] in support_same or opts[0] in support_other:
                continue
            (support_same if kind == _kind(primary) else support_other).append(opts[0])
        support = (support_same + support_other if profile == "mentor" else support_other + support_same)
        support += [c for c in ranked_role if c["sentence"] != primary["sentence"]]
        support += [c for c in sorted(cand, key=lambda c: (-_selection_score(c, role, profile), c["line"]))
                    if c["sentence"] != primary["sentence"] and c not in support]
        chosen = [primary]
        for c in support:
            if any(c["sentence"] == x["sentence"] for x in chosen):
                continue
            chosen.append(c)
            if len(chosen) == 3:
                break
        used_primary.add(primary["sentence"])
        points = [_point(c, paper, j + 1) for j, c in enumerate(chosen)]
        selected = points[:2]
        dropped = points[2:]
        claim_exact = primary["sentence"].strip()
        claim = _claim_for(primary, profile, language)
        if language == "en":
            framing, tail = CLAIM_EN[profile]
        else:
            framing, tail = AUDIENCE_RULES[profile]["claim_lead"], AUDIENCE_RULES[profile]["claim_tail"]
        keep_text, drop_text = _page_policy(profile, role)
        kind_label = {"method": "方法细节", "result": "次要结果", "boundary": "边界讨论",
                      "conclusion": "泛化结论", "question": "背景问题", "mechanism": "机制推断"}
        for p in dropped:
            p["reason"] = (f"{AUDIENCE_RULES[profile]['why']} 本页保留{keep_text}；"
                           f"第{p['point_id']}条（{kind_label.get(p['kind'], p['kind'])}）移入备注："
                           f"{AUDIENCE_RULES[profile]['drop_why']}。")
        refs = []
        for pt in selected:
            for r in pt.get("refs", []):
                if r["id"] not in [x["id"] for x in refs]:
                    refs.append(r)
        evidence_ids = [r["id"] for r in refs]
        sep = "｜" if language == "zh" else " | "
        title = f"{role_label(role, language)}{sep}{claim[:22 if language == 'zh' else 48]}"
        if language == "en":
            notes = (f"{role_label(role, language)} page; audience={audience_label(profile, language)}; "
                     f"language={language}. Claim: {claim}. Evidence: "
                     + "; ".join(f"{p['text']} [{p['source_locator']}]" for p in selected))
            if dropped:
                notes += "\nMoved to notes: " + "; ".join(f"{p['text']} [{p['source_locator']}]" for p in dropped)
                notes += "\nDrop reason: " + "; ".join(x["reason"] for x in dropped)
        else:
            notes = (f"{role_label(role, language)}页；受众={audience_label(profile, language)}；"
                     f"语言={language}。主张：{claim}。证据定位："
                     + "；".join(f"{p['text']} [{p['source_locator']}]" for p in selected))
            if dropped:
                notes += "\n移入备注：" + "；".join(f"{p['text']} [{p['source_locator']}]" for p in dropped)
                notes += "\n删除原因：" + "；".join(x["reason"] for x in dropped)
        body = [p["text"] for p in selected]
        pages.append({
            "page": i, "role": role, "title": title,
            "claim": claim_exact,
            "audience_framing": framing,
            "decision_tail": tail,
            "one_sentence_claim": claim,
            "claim_core": primary["sentence"].rstrip("。；; ."),
            "claim_source_locator": f"line:{primary['line']}",
            "claim_point_id": points[0]["point_id"] if points else "",
            "claim_focus": AUDIENCE_RULES[profile]["claim_type"],
            "claim_points": [p["point_id"] for p in selected],
            "body": body,
            "points": points,
            "selected_points": selected,
            "dropped_points": dropped,
            "selection": {
                "profile": profile, "label": AUDIENCE_RULES[profile]["label"],
                "claim_type": AUDIENCE_RULES[profile]["claim_type"],
                "primary": {"point_id": selected[0]["point_id"], "text": selected[0]["text"],
                            "source_locator": selected[0]["source_locator"]} if selected else {},
                "keep": [{"point_id": p["point_id"], "kind": p["kind"],
                          "source_locator": p["source_locator"]} for p in selected],
                "drop": [{"point_id": p["point_id"], "kind": p["kind"], "text": p["text"],
                          "source_locator": p["source_locator"],
                          "reason": p.get("reason", "")} for p in dropped],
                "keep_policy": keep_text, "drop_policy": drop_text,
            },
            "evidence_refs": refs,
            "source_locator": f"line:{primary['line']}",
            "notes": notes,
        })
    wsum = sum(WEIGHT[p["role"]] for p in pages)
    left = budget
    for j, p in enumerate(pages):
        if j == len(pages) - 1:
            sec = left
        else:
            sec = max(20, int(budget * WEIGHT[p["role"]] / wsum))
            left -= sec
        p["seconds"] = sec
    if sum(p["seconds"] for p in pages) > budget:
        raise ValueError("time_budget_exceeded")
    out_audience = _audience_dict(case)
    out_audience.update({"profile": profile, "base_profile": base_profile,
                         "requested_profile": requested_raw, "audience_key": audience_key,
                         "label": audience_label(profile, language),
                         "label_en": audience_label(profile, "en")})
    terms = extract_terms(text)
    return {"case_id": case.get("case_id") or "case", "title": case.get("title") or "",
            "audience": out_audience, "constraints": constraints,
            "language": language, "language_status": language_status,
            "source_file": str(source_used), "page_order_profile": order_key,
            "page_count": len(pages), "budget_seconds": budget,
            "planned_seconds": sum(p["seconds"] for p in pages),
            "profile": profile, "audience_key": audience_key, "profile_rules": {
                "keep": AUDIENCE_RULES[profile]["keep"],
                "drop": AUDIENCE_RULES[profile]["drop"],
                "why": AUDIENCE_RULES[profile]["why"],
                "claim_type": AUDIENCE_RULES[profile]["claim_type"],
                "page_rules": AUDIENCE_RULES[profile]["page_rules"],
            },
            "source_terms": terms, "status": "planned", "pages": pages}


def plan(case_path: str, audience: str | None = None, language: str | None = None) -> dict:
    return _selection(case_path, audience, language)


def plan_all(case_path: str, audiences=("mentor", "reviewer", "peer"), language: str | None = None) -> dict:
    return {a: plan(case_path, a, language) for a in audiences}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--audience", default="", help="mentor / reviewer / peer; empty = case profile")
    ap.add_argument("--language", default="")
    ap.add_argument("--all", action="store_true", help="write a 3-audience JSON map")
    a = ap.parse_args()
    if a.all:
        s = plan_all(a.case, language=a.language or None)
        Path(a.out).write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"case_id": s["mentor"]["case_id"], "audiences": list(s),
                          "pages": s["mentor"]["page_count"]}, ensure_ascii=False))
    else:
        s = plan(a.case, a.audience or None, a.language or None)
        Path(a.out).write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"case_id": s["case_id"], "profile": s["profile"],
                          "pages": s["page_count"], "planned_seconds": s["planned_seconds"],
                          "budget": s["budget_seconds"], "language": s["language"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
