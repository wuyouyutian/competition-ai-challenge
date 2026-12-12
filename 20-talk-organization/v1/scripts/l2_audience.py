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
    out = {"audience_id": hashlib.sha1(json.dumps(case.get("audience"), ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:10],
           "case_id": case["case_id"], **audience, "questions": questions,
           "complete": not uncertainty, "uncertainty": uncertainty,
           "source_doc": src.get("doc_id"), "source_sha256": src.get("sha256")}
    json.dump(out, open(os.path.join(outdir, "audience.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    return {"case_id": case["case_id"], "complete": out["complete"],
            "fields": {f: audience[f]["status"] for f in FIELDS},
            "questions": len(questions), "uncertainty": len(uncertainty)}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case_json"); ap.add_argument("--source-index", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(json.dumps(run(a.case_json, a.source_index, a.out), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
