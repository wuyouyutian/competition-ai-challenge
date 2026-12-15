#!/usr/bin/env python3
"""证据强度四档、证明闸门、措辞权限。"""
from __future__ import annotations
import re

NON_CLAIM = ("method", "definition", "limitation", "figure", "data")


def _has(pat: str, text: str) -> bool:
    return re.search(pat, text, re.I) is not None


def profile(text: str) -> dict:
    independent = 0
    if _has(r"两批|第一批.*第二批|独立(队列|样本|实验)|independent|validation cohort|second cohort", text):
        independent = 2
    if _has(r"三个|three independent|多中心|multi-?center", text):
        independent = max(independent, 2)
    return {
        "stats": _has(r"p\s*[=<>]\s*0?\.\d+|95%\s*CI|CI\s*[=:]|HR\s*=|OR\s*=|±|significant|显著", text),
        "association": _has(r"associated|correlated|相关|关联|correlation", text),
        "randomized": _has(r"随机|randomi[sz]ed", text),
        "controlled": _has(r"对照|control|placebo|安慰剂", text),
        "dose_dependent": _has(r"剂量依赖|dose[- ]dependent|dose response", text),
        "independent_replications": independent,
        "confound_controlled": _has(r"校正|adjusted|多因素|multivariable|randomi[sz]ed|随机", text),
        "confounded": (False if _has(r"无混杂|未见混杂|no confound", text)
                        else _has(r"混杂|偏倚|confound|未校正|单中心|回顾性|retrospective", text)),
        "mediator_perturbation": _has(r"敲除|抑制剂|拮抗剂|rescue|回补|knockout|inhibitor|antagonist", text),
        "mechanism_words": _has(r"介导|通过|通路|pathway|mediated|dependent on|依赖", text),
        "in_vitro": _has(r"体外|in vitro|细胞系", text),
        "observational": _has(r"观察性|回顾性|队列|observational|retrospective", text),
        "post_hoc": _has(r"post hoc|事后|探索性|exploratory", text),
        "small_n": _has(r"样本量(较)?小|small sample|n\s*=\s*[1-5]\b|每组\s*[1-5]\s*只", text),
        "single_center": _has(r"单中心|single[- ]center", text),
        "hedge": _has(r"提示|可能|或许|不足以|尚未|cannot|may|might|suggest|suggests|preliminary", text),
        "causal_words": _has(r"导致|引起|促进|led to|caused|induced|resulted in", text),
    }


def assess(text: str, unit_type: str) -> dict:
    if unit_type in NON_CLAIM:
        return {"strength": "n/a", "strength_reason": "non_claim",
                "strength_basis": {"quote": text, "markers": []},
                "evidence_profile": profile(text), "hedge": False,
                "cap_reason": None, "secondary_strength": None,
                "wording_permissions": wording_permissions("n/a")}
    p = profile(text)
    markers = []
    strength = "descriptive"
    if p["mechanism_words"] and p["mediator_perturbation"]:
        strength = "mechanistic"; markers += ["mechanism_words", "mediator_perturbation"]
    elif (p["randomized"] or p["controlled"] or p["mediator_perturbation"]) and p["causal_words"]:
        strength = "causal"; markers += ["causal_design", "causal_words"]
    elif p["stats"] or p["association"]:
        strength = "inferential"; markers += ["stats" if p["stats"] else "association"]
    if p["stats"]:
        markers.append("stats")
    cap_reason = None
    if strength in ("causal", "mechanistic") and p["observational"] and not p["randomized"]:
        strength = "inferential"; cap_reason = "observational_no_randomization"
    if strength == "causal" and not (p["controlled"] or p["randomized"]):
        strength = "inferential"; cap_reason = "no_control"
    if p["post_hoc"]:
        strength = "inferential" if strength in ("causal", "mechanistic") else strength
        cap_reason = cap_reason or "post_hoc"
    multi = p["independent_replications"] >= 2 and p["confound_controlled"] and not p["confounded"]
    design = p["randomized"] and p["dose_dependent"]
    proof_allowed = bool((multi or design) and not p["hedge"])
    return {"strength": strength, "strength_reason": "explicit_evidence",
            "strength_basis": {"quote": text, "markers": sorted(set(markers))},
            "evidence_profile": p, "hedge": p["hedge"], "cap_reason": cap_reason,
            "secondary_strength": "causal" if strength == "mechanistic" else None,
            "proof_allowed": proof_allowed,
            "proof_basis": {"independent_replications": p["independent_replications"],
                            "confound_controlled": p["confound_controlled"],
                            "randomized": p["randomized"], "dose_dependent": p["dose_dependent"],
                            "hedge": p["hedge"]},
            "wording_permissions": wording_permissions(strength, proof_allowed)}


def wording_permissions(strength: str, proof_allowed: bool = False) -> dict:
    s = strength
    return {"significant": s in ("inferential", "causal", "mechanistic"),
            "causal": s in ("causal", "mechanistic"),
            "mechanism": s == "mechanistic",
            "proof": bool(proof_allowed),
            "allowed_strength": s}


def _asserts_proof(sentence: str) -> bool:
    for m in re.finditer("证明", sentence):
        prefix = sentence[max(0, m.start() - 8):m.start()]
        if not re.search(r"(不|未|无法|不能|不足以|未能|尚未)$", prefix):
            return True
    return False


def check_wording(sentence: str, unit: dict) -> list[dict]:
    perm = unit.get("wording_permissions") or wording_permissions(unit.get("strength", "n/a"))
    v = []
    if re.search(r"显著", sentence) and not perm["significant"]:
        # “未达到显著/差异无统计学意义”是在报告阴性结果，不是在主张显著。
        if not re.search(r"不显著|未达到显著|未达显著|无显著|无统计学|差异无统计学|not significant", sentence, re.I):
            v.append({"rule": "significant_requires_inferential", "expected": ">=inferential",
                      "actual": unit.get("strength")})
    if re.search(r"导致|促进|引起", sentence) and not perm["causal"]:
        v.append({"rule": "causal_requires_causal", "expected": "causal|mechanistic",
                  "actual": unit.get("strength")})
    if re.search(r"通过.{0,12}介导|经由.{0,12}通路", sentence) and not perm["mechanism"]:
        v.append({"rule": "mechanism_requires_mechanistic", "expected": "mechanistic",
                  "actual": unit.get("strength")})
    if _asserts_proof(sentence) and not perm["proof"]:
        v.append({"rule": "proof_requires_two_independent_or_randomized_dose",
                  "expected": "proof_allowed=true", "actual": "false"})
    return v
