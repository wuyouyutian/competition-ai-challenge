#!/usr/bin/env python3
"""Audience-aware page planning: choose claims/evidence, not just compress text.

The three audience profiles below are selection rules, not writing styles:
mentor keeps method/data, reviewer keeps conclusion/evidence strength,
peer keeps mechanism/reproducibility. Every page has up to three source
points; two are shown and the third moves to notes with its source locator.
"""
from __future__ import annotations
import json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_paper import parse, sentences

ROLE_LABEL = {"question": "问题", "method": "方法", "result": "关键结果",
              "boundary": "边界", "conclusion": "结论"}
BASE = {
    "lab": ["question", "method", "result", "result", "result", "boundary", "conclusion"],
    "defense": ["question", "method", "method", "result", "result", "result", "boundary", "conclusion"],
    "review": ["question", "method", "result", "boundary", "conclusion"],
    "mentor": ["question", "method", "method", "result", "result", "boundary", "conclusion"],
    "reviewer": ["question", "method", "result", "result", "boundary", "conclusion"],
    "peer": ["question", "method", "result", "result", "boundary", "conclusion"],
}
ALIASES = {"lab": "peer", "defense": "reviewer", "review": "reviewer",
           "mentor": "mentor", "reviewer": "reviewer", "peer": "peer"}
WEIGHT = {"question": 1.0, "method": 1.2, "result": 1.4, "boundary": 0.9, "conclusion": 0.8}
HINTS = {
    "question": ("尚未", "不清楚", "缺少", "假设", "问题", "亟需", "有限", "瓶颈"),
    "method": ("收集", "构建", "采用", "检测", "处理", "统计", "模型", "共培养", "样本", "终点", "入组"),
    "result": ("结果", "显示", "达到", "高于", "低于", "增加", "降低", "延长", "相关", "p=", "HR=", "缓解率"),
    "boundary": ("局限", "不能", "尚未", "样本", "偏倚", "排除", "单中心", "回顾性", "体外", "风险"),
    "conclusion": ("提示", "新意", "提供", "支持", "价值", "结论", "靶点", "可干预", "拟开展", "资助"),
    "mechanism": ("机制", "通过", "调控", "介导", "通路", "受体", "代谢", "免疫", "促进", "抑制"),
    "background": ("重要", "不清楚", "亟需", "背景", "意义", "领域"),
}

# Per-page keep/drop rules. The first element is what the profile keeps on the
# page; the second is what is moved to notes when a third source point exists.
AUDIENCE_RULES = {
    "mentor": {
        "label": "导师",
        "role": "导师/课题负责人",
        "decision": "判断方法是否扎实、数据是否足够支撑下一步实验",
        "bias": {"method": 7, "result": 3, "boundary": 2, "question": 1,
                 "mechanism": 2, "conclusion": -2, "background": -4},
        "data_bonus": 3,
        "keep": ("method", "data", "result", "boundary"),
        "drop": ("background", "motivation", "generic conclusion"),
        "why": "导师要方法细节与数据；泛化动机和空泛结论让位给可复核的方法、样本和数值。",
        "drop_why": "该点判断价值低于本页保留的两条证据",
        "page_rules": {
            "question": ("问题定义、决策点和已知缺口", "领域背景铺陈"),
            "method": ("样本、模型、检测、统计和对照", "结果解释与外推"),
            "result": ("数值、效应量、对照和重复性", "临床/机制外推"),
            "boundary": ("样本限制、偏倚和下一步补实验", "泛化意义"),
            "conclusion": ("下一步实验与决策", "空泛价值表述"),
        },
    },
    "reviewer": {
        "label": "评审",
        "role": "基金/答辩评审",
        "decision": "判断结论强度、创新点、证据缺口与可行性",
        "bias": {"conclusion": 7, "result": 5, "boundary": 4, "question": 3,
                 "method": 1, "mechanism": 0, "background": -3},
        "data_bonus": 2,
        "keep": ("conclusion", "result", "boundary", "innovation", "feasibility"),
        "drop": ("protocol detail", "method implementation", "background"),
        "why": "评审要结论先行、创新点和证据强度；方法实现细节让位给结论、效应量和限制。",
        "drop_why": "该点不改变结论或证据强度判断",
        "page_rules": {
            "question": ("问题、创新点和资助/答辩决策", "背景铺陈"),
            "method": ("设计、终点、样本量和可行性", "实验操作细节"),
            "result": ("效应量、临床/统计意义", "单细胞机制细节"),
            "boundary": ("限制、外推风险和证据缺口", "方法细节"),
            "conclusion": ("结论、创新点和资助决策", "方法细节"),
        },
    },
    "peer": {
        "label": "同行",
        "role": "同领域同行",
        "decision": "判断机制是否成立、实验是否可复现",
        "bias": {"mechanism": 7, "method": 4, "result": 3, "boundary": 2,
                 "question": 2, "conclusion": -1, "background": -3},
        "data_bonus": 1,
        "keep": ("mechanism", "method", "result", "reproducibility", "control"),
        "drop": ("clinical implication", "funding", "generic conclusion"),
        "why": "同行要机制与可复现；临床推广、资助意义和空泛结论让位给机制、对照和参数。",
        "drop_why": "该点不服务于机制/复现判断",
        "page_rules": {
            "question": ("机制缺口和可检验假设", "领域背景"),
            "method": ("模型、对照、参数和复现步骤", "临床推广"),
            "result": ("机制读数和重复实验", "临床意义"),
            "boundary": ("机制边界、对照缺口和失败模式", "资助/推广"),
            "conclusion": ("机制结论和可复现实验", "空泛价值"),
        },
    },
}

# When equally role-compatible sentences are close in score, each audience
# starts from a different one. This prevents three profiles from receiving
# the same deck just because the source has several equivalent result lines.
# What kind of second source point supports the claim for each profile. The
# claim itself is still the strongest role-compatible sentence.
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


def _roles(profile: str, n: int) -> list[str]:
    seq = list(BASE.get(profile, BASE["reviewer"]))
    # keep question, method, at least one result, boundary, conclusion
    while len(seq) < n:
        i = seq.index("boundary") if "boundary" in seq else len(seq)
        seq.insert(i, "result")
    while len(seq) > n:
        # drop a middle result first, then a second method, never the ends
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
    text = Path(source).read_text(encoding="utf-8")
    lines = text.splitlines()
    section, out = "", []
    for i, raw in enumerate(lines, 1):
        h = re.match(r"^#{1,4}\s*(.+)$", raw.strip())
        if h:
            section = h.group(1).strip()
            continue
        if re.match(r"^\s*(?:图|Figure|Fig\.?|表|Table)\s*\d+", raw):
            continue
        for s in sentences(raw):
            s = s.strip()
            if 8 <= len(s) <= 180:
                out.append({"sentence": s, "line": i, "section": section})
    return text, out


def _score(c: dict, role: str) -> int:
    sec = c["section"]
    s = c["sentence"]
    score = sum(3 for h in HINTS.get(role, ()) if h in s)
    if role == "method" and any(k in sec for k in ("方法", "试验设计", "方案")): score += 8
    if role == "result" and "结果" in sec: score += 8
    if role == "boundary" and ("局限" in sec or "讨论" in sec): score += 8
    if role == "conclusion" and ("讨论" in sec or "结论" in sec or "摘要" in sec or "试验设计" in sec): score += 4
    if role == "conclusion" and any(k in s for k in ("拟开展", "本试验", "结论", "支持进一步", "价值")): score += 8
    if role == "conclusion" and any(k in s for k in ("不能", "尚未", "局限", "偏倚", "风险")):
        score -= 12
    if role == "question" and ("引言" in sec or "摘要" in sec): score += 6
    if re.search(r"\d", s): score += 2
    return score


def _kind(c: dict) -> str:
    """One source sentence gets one role for audience selection.

    Boundary/conclusion/question are checked before method/result because
    they carry a different rhetorical function even when they also contain
    a number (e.g. '42 例回顾性队列不能支持因果结论').
    """
    s, sec = c["sentence"], c["section"]
    # A result sentence can mention a retrospective cohort ("42 例回顾性
    # 队列显示...p=0.041"); that is still a result. Only explicit limitation
    # wording (不能/尚未/偏倚/未验证/排除) makes it a boundary point.
    limitation = ("不能", "尚未", "局限", "偏倚", "排除", "未外部验证", "未验证", "风险", "不足",
                  "样本量较小", "未达到显著")
    if any(k in s for k in limitation):
        return "boundary"
    if any(k in s for k in HINTS["conclusion"]):
        return "conclusion"
    if any(k in s for k in HINTS["question"]):
        return "question"
    # A numeric sentence under 结果 is a result even if it contains a method
    # noun such as 终点/体积; otherwise a data point is mislabeled as method.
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
    # Prefer method/data sentences that mention an operational noun.
    if profile == "mentor" and any(x in c["sentence"] for x in ("样本", "模型", "检测", "对照", "统计")):
        s += 2
    if profile == "peer" and any(x in c["sentence"] for x in ("对照", "重复", "模型", "通路", "受体")):
        s += 2
    if profile == "reviewer" and any(x in c["sentence"] for x in ("创新", "缓解", "生存", "资助", "可行性")):
        s += 2
    # Strong effects should not be dropped just to make audiences look
    # different; a non-significant p-value is a real selection penalty.
    pm = re.search(r"p\s*=\s*([0-9.]+)", c["sentence"])
    if pm:
        pv = float(pm.group(1))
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
    if role == "method":
        return [c for c in cand if any(k in c["section"] for k in ("方法", "试验设计", "方案"))] or cand
    if role == "result":
        return [c for c in cand if any(k in c["section"] for k in ("结果", "前期证据"))] or cand
    if role == "boundary":
        return [c for c in cand if any(k in c["section"] for k in ("局限", "风险", "讨论"))] or cand
    if role == "conclusion":
        return [c for c in cand if any(k in c["section"] for k in ("讨论", "结论", "摘要", "试验设计"))] or cand
    if role == "question":
        return [c for c in cand if any(k in c["section"] for k in ("引言", "摘要", "试验设计", "风险"))] or cand
    return cand


def _role_candidates(cand: list[dict], role: str) -> list[dict]:
    """Keep the page's narrative role: a result page must claim a result.

    Some short synthetic sources have no explicit 'question' sentence; in that
    case the question page falls back to background/boundary material rather
    than turning into a result page.
    """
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


def _selection(case_path: str, audience: str | None = None) -> dict:
    case = json.loads(Path(case_path).read_text(encoding="utf-8"))
    base_profile = _profile(case.get("audience", {}).get("profile"), "reviewer")
    profile = _profile(audience, base_profile)
    source = str(Path(case_path).parent / case["source"])
    text, cand = _sentences(source)
    paper = parse(text, case["case_id"])
    n = int(case["constraints"]["slide_limit"])
    minutes = float(case["constraints"]["minutes"])
    qna = float(case["constraints"].get("qna_minutes", 0))
    budget = int(minutes * 60 - qna * 60 - 30)
    if budget <= 0:
        raise ValueError("time_budget_insufficient")
    # Page order follows the case's original profile, so the 3x3 audience
    # matrix keeps roles fixed and changes only claim/evidence selection.
    roles = _roles(base_profile, n)
    # Claims are unique across pages; supporting points may be reused when a
    # short source has fewer sentences than pages. Reuse is source-bound and
    # does not fabricate a new claim.
    used_claims: set[str] = set()
    pages = []
    for i, role in enumerate(roles, 1):
        available = [c for c in cand if c["sentence"] not in used_claims]
        # The claim must fit the page role; support points may come from a
        # wider pool, but the claim never turns a result page into a
        # conclusion page just to satisfy an audience profile.
        role_pool = _role_candidates(cand, role)
        ranked_role = sorted(role_pool, key=lambda c: (-_selection_score(c, role, profile), c["line"]))
        ranked_role = [c for c in ranked_role if c["sentence"] not in used_claims]
        if not ranked_role:
            ranked_role = sorted(available, key=lambda c: (-_selection_score(c, role, profile), c["line"]))
        if not ranked_role:
            raise ValueError(f"insufficient_source_for_role:{role}")
        # The strongest role-compatible sentence is the claim; audience
        # profiles affect its focus/order and the retained support point.
        # Do not rotate in a weak sentence just to force a visible difference.
        primary = ranked_role[0]
        # Second point is profile-specific: mentor adds data/method, reviewer
        # adds a limitation/effect, peer adds mechanism/replication. Prefer a
        # sentence from the same section before reaching into another section.
        wanted = SUPPORT_KIND[profile].get(role, (role,))
        # Pick at most one support point per preferred kind, so the page
        # carries complementary evidence (data + method, limitation +
        # conclusion, mechanism + replication) rather than two near-duplicates.
        support_same_kind = []
        support_other_kind = []
        for kind in wanted:
            opts = [c for c in cand if c["sentence"] != primary["sentence"]
                    and _kind(c) == kind]
            if not opts:
                continue
            opts.sort(key=lambda c: (0 if c["section"] == primary["section"] else 1,
                                     -_selection_score(c, role, profile), c["line"]))
            if opts[0] in support_same_kind or opts[0] in support_other_kind:
                continue
            if kind == _kind(primary):
                support_same_kind.append(opts[0])
            else:
                support_other_kind.append(opts[0])
        # A different kind first makes the two retained points complementary
        # (result + mechanism, boundary + next experiment), rather than two
        # near-duplicate sentences of the same kind. Mentor keeps the data
        # series first, because two comparable numbers are the method/data
        # evidence the mentor needs.
        support = (support_same_kind + support_other_kind
                   if profile == "mentor" else support_other_kind + support_same_kind)
        support += [c for c in ranked_role if c["sentence"] != primary["sentence"]]
        support += [c for c in sorted(available, key=lambda c: (-_selection_score(c, role, profile), c["line"]))
                    if c["sentence"] != primary["sentence"] and c not in support]
        chosen = [primary]
        for c in support:
            if any(c["sentence"] == x["sentence"] for x in chosen):
                continue
            chosen.append(c)
            if len(chosen) == 3:
                break
        used_claims.add(primary["sentence"])
        points = [_point(c, paper, j + 1) for j, c in enumerate(chosen)]
        claim_point = points[0]
        selected = points[:2]
        dropped = points[2:]  # third point goes to notes when present
        # A page claim may be a selection of two source sentences. The claim
        # always starts with the role-compatible primary point; reviewer
        # distinction comes from the selected limitation/support and the
        # focus label, not from turning a result page into a boundary claim.
        focus = {"mentor": "方法与数据", "reviewer": "结论与证据", "peer": "机制与复现"}[profile]
        if len(selected) >= 2:
            a = selected[0]["text"].rstrip("。；; ")
            b = selected[1]["text"].rstrip("。；; ")
            claim_text = a + "；" + b
        else:
            claim_text = claim_point["text"].rstrip("。；; ")
        # The focus label is the page-level selection statement; the two
        # source sentences after it are the retained points. A source with
        # only one suitable sentence still has a different audience focus,
        # but we never invent a second sentence.
        claim_text = f"{focus}：{claim_text}"
        keep_text, drop_text = _page_policy(profile, role)
        kind_label = {"method": "方法细节", "result": "次要结果", "boundary": "边界讨论",
                      "conclusion": "泛化结论", "question": "背景问题", "mechanism": "机制推断"}
        base_reason = f"{AUDIENCE_RULES[profile]['why']} 本页保留{keep_text}；删去{drop_text}。"
        for p in dropped:
            p["reason"] = (f"{AUDIENCE_RULES[profile]['why']} 本页保留{keep_text}；"
                           f"第{p['point_id']}条（{kind_label.get(p['kind'], p['kind'])}）移入备注："
                           f"{AUDIENCE_RULES[profile]['drop_why']}。")
        refs = []
        for pt in selected:
            for r in pt["refs"]:
                if r["id"] not in [x["id"] for x in refs]:
                    refs.append(r)
        # A page's evidence line names the selected points' source ids.
        evidence_ids = [r["id"] for r in refs]
        title = f"{ROLE_LABEL[role]}｜{claim_text[:18]}"
        notes = (f"{ROLE_LABEL[role]}页；受众={AUDIENCE_RULES[profile]['label']}。"
                 f"先给判断，再指向证据落点；被追问时按 {chosen[0]['line']} 行回查，不口头补数字。")
        if dropped:
            notes += "\n删去：" + "；".join(
                f"{p['text']} [{p['source_locator']}]" for p in dropped)
            notes += "\n删去原因：" + "；".join(x["reason"] for x in dropped)
        pages.append({
            "page": i, "role": role, "title": title,
            "one_sentence_claim": claim_text,
            "claim_point_id": claim_point["point_id"],
            "claim_points": [p["point_id"] for p in selected],
            "claim_focus": focus,
            "body": [p["text"] for p in selected] + ["证据：" + "；".join(evidence_ids)],
            "points": points,
            "selected_points": selected,
            "dropped_points": dropped,
            "selection": {
                "profile": profile, "label": AUDIENCE_RULES[profile]["label"],
                "keep": [{"point_id": p["point_id"], "kind": p["kind"],
                          "source_locator": p["source_locator"]} for p in selected],
                "drop": [{"point_id": p["point_id"], "kind": p["kind"],
                          "text": p["text"], "source_locator": p["source_locator"],
                          "reason": p.get("reason", base_reason)} for p in dropped],
                "keep_policy": keep_text, "drop_policy": drop_text, "reason": base_reason,
            },
            "evidence_refs": refs,
            "source_locator": f"line:{chosen[0]['line']}",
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
    out_audience = dict(case.get("audience") or {})
    out_audience["profile"] = profile
    out_audience["base_profile"] = base_profile
    out_audience["label"] = AUDIENCE_RULES[profile]["label"]
    return {"case_id": case["case_id"], "title": case["title"],
            "audience": out_audience, "constraints": case["constraints"],
            "page_count": len(pages), "budget_seconds": budget,
            "planned_seconds": sum(p["seconds"] for p in pages),
            "profile": profile, "profile_rules": {
                "keep": AUDIENCE_RULES[profile]["keep"],
                "drop": AUDIENCE_RULES[profile]["drop"],
                "why": AUDIENCE_RULES[profile]["why"],
                "page_rules": AUDIENCE_RULES[profile]["page_rules"],
            },
            "status": "planned", "pages": pages}


def plan(case_path: str, audience: str | None = None) -> dict:
    return _selection(case_path, audience)


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--audience", default="", help="mentor / reviewer / peer; empty = case profile")
    a = ap.parse_args()
    s = plan(a.case, a.audience or None)
    Path(a.out).write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"case_id": s["case_id"], "profile": s["profile"],
                      "pages": s["page_count"], "planned_seconds": s["planned_seconds"],
                      "budget": s["budget_seconds"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
