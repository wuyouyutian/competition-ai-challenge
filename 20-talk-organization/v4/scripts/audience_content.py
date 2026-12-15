#!/usr/bin/env python3
"""v3：同一 unit 的受众化 claim、证据取舍与提问选择。

不是给同一句加受众标签：claim 的判断任务、证据引用的支撑 unit、notes 讲法
都由 audience_profile.role_kind 决定；原句始终保留在 source_claim / locator。
"""
from __future__ import annotations

import re
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from textutil import split_sentences

ROLE_LABEL = {
    "mentor": "组会判断",
    "reviewer": "评审判断",
    "peer": "同行判断",
    "other": "受众判断",
}
ROLE_TAIL = {
    "mentor": "先核对对照、样本量与重复性，再决定是否推进下一步。",
    "reviewer": "按当前证据强度判断结论边界，需补关键限制与统计把握度。",
    "peer": "复现前需确认干预特异性、机制链与独立重复，不能只看单批结果。",
    "other": "保留源文边界，不用超出证据的措辞。",
}
STRENGTH_CN = {
    "descriptive": "描述性",
    "inferential": "推断性",
    "causal": "因果性",
    "mechanistic": "机制性",
    "n/a": "非断言",
}
ROLE_QUESTION_CUES = {
    "mentor": ("下一步", "进度", "新增", "补", "实验", "方法", "对照", "卡点", "计划"),
    "reviewer": ("证据", "强度", "样本", "统计", "效应量", "把握度", "混杂", "资助", "结论", "风险"),
    "peer": ("机制", "通路", "复现", "重复", "rescue", "回补", "介导", "干预", "模型"),
}


def _clause(text: str, max_len: int = 96) -> str:
    s = (text or "").strip()
    if len(s) > max_len:
        s = s[:max_len - 1].rstrip("，；。; ") + "…"
    return s.rstrip("。；; ")


def _first_sentence(text: str) -> str:
    parts = split_sentences(text or "")
    return (parts[0] if parts else (text or "")).strip()


def claim_for_unit(u: dict, profile: dict) -> dict:
    """返回 audience-specific claim + 原句 + 判断类型，保留 source 绑定。"""
    role = profile.get("role_kind") or "other"
    base_full = _first_sentence(u.get("text") or u.get("source_claim") or "")
    base = _clause(base_full, 96)          # 标题/摘要显示可短
    t = u.get("unit_type", "claim")
    strength = STRENGTH_CN.get(u.get("strength", "n/a"), "非断言")
    if role == "mentor":
        if t == "method":
            claim = f"组会方法可行性：{base}；组会重点看对照与关键参数能否支撑下一轮。"
            ctype = "method_feasibility"
        elif t == "limitation":
            claim = f"推进边界：{base}；组会要明确哪项限制决定下一步补实验。"
            ctype = "next_step_boundary"
        elif t == "definition":
            claim = f"术语速记：{base}；组会只补当前判断所需定义。"
            ctype = "term_for_decision"
        else:
            claim = f"组会推进判断：{base}；{ROLE_TAIL[role]}"
            ctype = "method_feasibility"
    elif role == "reviewer":
        if t == "method":
            claim = f"评审方法可审性：{base}；关注对照、样本量与混杂控制。"
            ctype = "method_reviewability"
        elif t == "limitation":
            claim = f"结论强度边界：{base}；评审据此判断资助风险与外推范围。"
            ctype = "evidence_boundary"
        elif t == "definition":
            claim = f"术语定义：{base}；评审首次出现需明确口径。"
            ctype = "term_definition"
        else:
            claim = f"结论强度判断：{base}；当前为{strength}证据，{ROLE_TAIL[role]}"
            ctype = "evidence_strength"
    elif role == "peer":
        if t == "method":
            claim = f"同行方法可复现性：{base}；关注分组、检测窗口与独立重复。"
            ctype = "method_reproducibility"
        elif t == "limitation":
            claim = f"复现边界：{base}；同行据此判断外推与重复条件。"
            ctype = "replication_boundary"
        elif t == "definition":
            claim = f"术语口径：{base}；同行沿用同一术语定义。"
            ctype = "shared_term"
        else:
            claim = f"机制与复现判断：{base}；{ROLE_TAIL[role]}"
            ctype = "mechanism_reproducibility"
    else:
        claim = f"{ROLE_LABEL[role]}：{base}；{ROLE_TAIL[role]}"
        ctype = "generic_judgment"
    return {"claim": claim, "source_claim": base_full, "claim_type": ctype,
            "source_locator": u.get("locator"),
            "source_hash": u.get("source_hash") or u.get("source_sha256"),
            "role": role}


def _support_rank(u: dict, profile: dict, primary_id: str) -> tuple:
    role = profile.get("role_kind") or "other"
    t = u.get("unit_type")
    links = len(u.get("audience_links") or [])
    if role == "mentor":
        pref = {"result": 0, "data": 0.8, "method": 1, "claim": 2, "limitation": 3, "definition": 4}
    elif role == "reviewer":
        pref = {"limitation": 0, "data": 0.8, "result": 1, "claim": 2, "method": 3, "definition": 4}
    elif role == "peer":
        pref = {"method": 0, "data": 1.5, "result": 2, "claim": 3, "limitation": 4, "definition": 4}
    else:
        pref = {"result": 0, "data": 0.8, "claim": 1, "method": 2, "limitation": 3, "definition": 4}
    return (pref.get(t, 9), 0 if u.get("unit_id") != primary_id else 1,
            -links, -len(u.get("depends_on") or []), u.get("locator", ""))


def support_refs(primary: dict, profile: dict, units: list[dict], limit: int = 1) -> list[dict]:
    """按受众选不同的支撑 unit；返回真实 source locator，不虚构图/数据。"""
    role = profile.get("role_kind") or "other"
    pool = []
    for u in units:
        if u.get("unit_type") == "figure":
            continue
        if u.get("unit_id") == primary.get("unit_id"):
            continue
        if not (u.get("text") or "").strip():
            continue
        # 证据支撑必须与源材料 locator 不同；同文去重后的 unit 仍可做支撑。
        pool.append(u)
    pool.sort(key=lambda u: _support_rank(u, profile, primary.get("unit_id")))
    # 不同受众优先不同 unit_type，排序首项通常已不同；取前 limit 个。
    out = []
    for u in pool[:limit]:
        out.append({"kind": "support", "id": u.get("locator"), "unit_id": u.get("unit_id"),
                    "unit_type": u.get("unit_type"), "quote": u.get("text", ""),
                    "source_hash": u.get("source_hash") or u.get("source_sha256")})
    # 至少保留一个与 primary 不同的 source locator；若没有则空。
    return out


def question_for_unit(u: dict, aud: dict, profile: dict) -> dict:
    role = profile.get("role_kind") or "other"
    qs = aud.get("questions") or []
    if not qs:
        return {"text": aud.get("decision", {}).get("value") or "本页要回答什么？",
                "source_ref": aud.get("decision", {}).get("source_ref")}
    links = [x for x in (u.get("audience_links") or []) if isinstance(x, int)]
    cues = ROLE_QUESTION_CUES.get(role, ())

    def qscore(q):
        text = q.get("text") or ""
        return sum(1 for c in cues if c in text), (1 if q.get("index") in links else 0)

    ranked = sorted(qs, key=lambda q: (qscore(q)[0], qscore(q)[1], -q.get("index", 0)), reverse=True)
    chosen = ranked[0]
    # 有 audience_links 时，同分优先 linked；不丢失源问题的 source_ref。
    if links:
        linked = [q for q in qs if q.get("index") in links]
        if linked:
            best_linked = max(linked, key=lambda q: qscore(q)[0])
            if not cues or qscore(best_linked)[0] >= qscore(chosen)[0]:
                chosen = best_linked
    return {"text": chosen.get("text"), "source_ref": chosen.get("source_ref")}
