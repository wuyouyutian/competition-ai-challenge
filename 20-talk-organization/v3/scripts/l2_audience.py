#!/usr/bin/env python3
"""L2：听众画像；每个字段带 source_ref，缺项 undetermined。"""
from __future__ import annotations
import hashlib, json, os, re, sys

FIELDS = ("role", "prior_knowledge", "decision", "terminology_tolerance")


def _field(raw, path: str):
    if isinstance(raw, dict) and raw.get("value"):
        return {"value": raw["value"], "source_ref": raw.get("source_ref") or path, "status": "supported"}
    if isinstance(raw, str) and raw.strip():
        return {"value": raw.strip(), "source_ref": path, "status": "supported"}
    return {"value": None, "source_ref": None, "status": "undetermined"}


def _text(aud: dict, key: str) -> str:
    return ((aud.get(key) or {}).get("value") or "").strip()


def derive_audience_profile(aud: dict) -> dict:
    """把 role/prior/terminology 从描述变成可执行规划参数。

    只做确定性归纳，不补造听众事实；每条结论都能回到 audience 字段。
    """
    role = _text(aud, "role")
    prior = _text(aud, "prior_knowledge")
    term = _text(aud, "terminology_tolerance")

    if re.search(r"评审|评委|基金|答辩|委员会|审稿|review|panel|committee|defense|thesis", role, re.I):
        role_kind = "reviewer"
    elif re.search(r"导师|课题组|组会|实验室|同一实验室|mentor|supervisor|laboratory|lab|group meeting", role, re.I):
        role_kind = "mentor"
    elif re.search(r"同行|同领域|会议|学术会议|peer|colleague|conference", role, re.I):
        role_kind = "peer"
    else:
        role_kind = "other"

    # 否定词优先：明确“不熟悉/基础薄弱”时不因句中出现“熟悉”而误判为高先验。
    low_prior = re.search(r"不熟悉|不了解|基础薄弱|较弱|较低|低|首次接触|需要.*背景|unfamiliar|limited|low", prior, re.I)
    high_prior = re.search(r"熟悉|扎实|高|具备.*基础|同实验室|不需要.*基础|无需.*基础|expert|familiar", prior, re.I)
    if low_prior:
        prior_level = "low"
    elif high_prior:
        prior_level = "high"
    elif prior:
        prior_level = "medium"
    else:
        prior_level = "unknown"

    # 术语容忍度是显式输入：共享/可直接用 -> shared；要求首次定义/低容忍 -> explain。
    explain_term = re.search(r"低|首次.*定义|需给定义|需要解释|解释术语|避免.*缩写|通俗|lay|explain", term, re.I)
    shared_term = re.search(r"高|直接|可直接|共享|shared|无需解释|不必解释|不解释|术语.*熟悉|high", term, re.I)
    if explain_term:
        terminology_mode = "explain"
    elif shared_term:
        terminology_mode = "shared"
    elif term:
        terminology_mode = "selective"
    else:
        terminology_mode = "unknown"

    # 背景页预算：导师高先验最多 1 页；评审低先验 2 页；其余至少 1 页。
    if role_kind == "mentor":
        background_target = 1
    elif role_kind == "reviewer" and prior_level in ("low", "medium", "unknown"):
        background_target = 2
    elif prior_level == "low":
        background_target = 2
    else:
        background_target = 1

    term_target = {"shared": 0, "selective": 1, "explain": 2}.get(terminology_mode, 1)
    return {
        "role_kind": role_kind,
        "prior_level": prior_level,
        "terminology_mode": terminology_mode,
        "background_target": background_target,
        "terminology_target": term_target,
        "conclusion_first": role_kind == "reviewer" or prior_level == "low",
        "explain_terms": terminology_mode != "shared",
        "basis": {
            "role": role,
            "prior_knowledge": prior,
            "terminology_tolerance": term,
        },
        "source_refs": {
            "role": aud.get("role", {}).get("source_ref"),
            "prior_knowledge": aud.get("prior_knowledge", {}).get("source_ref"),
            "terminology_tolerance": aud.get("terminology_tolerance", {}).get("source_ref"),
        },
    }


def run(case_path: str, source_index_path: str, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    case = json.load(open(case_path, encoding="utf-8"))
    src = json.load(open(source_index_path, encoding="utf-8"))
    raw = case.get("audience") or {}
    audience = {f: _field(raw.get(f), f"case:audience.{f}") for f in FIELDS}
    questions = []
    for i, q in enumerate(raw.get("questions") or []):
        if isinstance(q, str):
            q = {"text": q, "source_ref": f"case:audience.questions[{i}]"}
        questions.append({"index": i, "text": q.get("text", ""),
                          "source_ref": q.get("source_ref", f"case:audience.questions[{i}]"),
                          "match_terms": q.get("match_terms", []),
                          "status": "supported" if q.get("text") else "undetermined"})
    if not questions:
        questions = [{"index": 0, "text": None, "source_ref": None,
                      "match_terms": [], "status": "undetermined"}]
    uncertainty = []
    for f, v in audience.items():
        if v["status"] != "supported":
            uncertainty.append({"kind": "audience_field", "field": f,
                                "reason": "案例未给听众画像字段，未做模板化推断"})
    for q in questions:
        if q["status"] != "supported":
            uncertainty.append({"kind": "audience_question", "index": q["index"],
                                "reason": "案例未给听众关注点，未套用通用质疑"})
    profile = derive_audience_profile(audience)
    out = {"audience_id": hashlib.sha1(json.dumps(case.get("audience"), ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:10],
           "case_id": case["case_id"], **audience, "questions": questions,
           "audience_profile": profile,
           "complete": not uncertainty, "uncertainty": uncertainty,
           "source_doc": src.get("doc_id"), "source_sha256": src.get("sha256")}
    json.dump(out, open(os.path.join(outdir, "audience.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    return {"case_id": case["case_id"], "complete": out["complete"],
            "fields": {f: audience[f]["status"] for f in FIELDS},
            "questions": len(questions), "uncertainty": len(uncertainty),
            "audience_profile": profile}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case_json"); ap.add_argument("--source-index", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(json.dumps(run(a.case_json, a.source_index, a.out), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
