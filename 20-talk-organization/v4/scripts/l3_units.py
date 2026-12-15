#!/usr/bin/env python3
"""L3：原子 unit、强度标签、依赖、ledger。"""
from __future__ import annotations
import json, os, re, sys
from strength import assess, wording_permissions
from textutil import norm, split_sentences, stable_id

LIMIT = re.compile(r"局限|研究限制|样本量(较)?小|样本量有限|样本量不足|单中心|偏倚|外推|不能排除|不能证明|不能声称|尚未完成|尚缺|数据不足|证据不足|confound|limited by|cannot (exclude|prove|claim)|not powered|small sample|single[- ]center|observational|retrospective", re.I)
DEF = re.compile(r"定义为|是指|称为|简称|defined as|refers to", re.I)
METHOD_CUE = re.compile(r"使用|采用|收集|构建|随机|分组|检测|统计|we (used|enrolled|collected)|randomi[sz]ed|treated|measured", re.I)
RESULT_CUE = re.compile(r"显示|结果|p\s*=|±|CI|HR|OR|%|升高|降低|差异|无统计学|increased|decreased", re.I)
CLAIM_CUE = re.compile(r"提示|支持|表明|认为|假设|可能|因此|suggest|indicate|propose|hypothesi", re.I)
CAP = re.compile(r"^(Figure|Fig\.?|Table|图|表)\s*([0-9]+[A-Za-z]?)\.?", re.I)
SIX = ("off_audience", "time_budget", "redundant", "weak_evidence", "backup_for_qna", "out_of_scope")


def classify_type(section: str, text: str) -> str:
    s = section.lower()
    if LIMIT.search(text):
        return "limitation"
    if DEF.search(text):
        return "definition"
    if any(k in section for k in ("方法", "Method", "method", "设计", "Design")):
        return "method"
    if any(k in section for k in ("结果", "Result", "result")):
        return "result" if RESULT_CUE.search(text) else ("claim" if CLAIM_CUE.search(text) else "result")
    if any(k in section for k in ("讨论", "Discussion", "结论", "Conclusion")):
        return "claim"
    if any(k in section for k in ("局限", "Limitation", "limitation")):
        return "limitation"
    if RESULT_CUE.search(text) and not CLAIM_CUE.search(text):
        return "result"
    return "claim"


def match_questions(text: str, questions: list[dict]) -> list[int]:
    low = text.lower()
    out = []
    for q in questions:
        terms = [t for t in q.get("match_terms", []) if len(t) >= 1]
        if not terms:
            terms = [t for t in re.split(r"[\s，。；、？?]+", q.get("text") or "") if len(t) >= 2]
        hit = any(t.lower() in low for t in terms)
        if not hit and re.search(r"统计|证据|样本|显著|对照|把握度|效应量", q.get("text") or "")                 and re.search(r"p\s*[=<>]|±|CI|HR\s*=|OR\s*=|%", text):
            hit = True
        if hit:
            out.append(q["index"])
    return out


def decide(unit: dict) -> tuple[str, str | None]:
    if unit["unit_type"] == "data" and not unit.get("row_errors"):
        return "include", None
    if unit["criticality"] == "core":
        return "include", None
    if unit["criticality"] == "supporting" and (unit["audience_links"] or unit["unit_type"] in ("method", "definition", "figure")):
        return "backup", "backup_for_qna"
    if unit["unit_type"] in ("claim", "result") and unit["strength"] == "descriptive":
        return "cut", "weak_evidence"
    if unit["criticality"] == "context":
        return "cut", "out_of_scope"
    return "cut", "off_audience"


def run(case_path: str, source_index_path: str, audience_path: str, constraints_path: str, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    src = json.load(open(source_index_path, encoding="utf-8"))
    aud = json.load(open(audience_path, encoding="utf-8"))
    cons = json.load(open(constraints_path, encoding="utf-8"))
    questions = aud["questions"]
    units, fig_units = [], {}

    # 图/表 unit
    for f in src.get("figures", []):
        u = {"unit_id": stable_id("u", f["caption"], f["locator"]), "unit_type": "figure",
             "text": f["caption"], "locator": f["locator"], "source_refs": [f["locator"]],
             "section_id": f["section_id"], "figure_id": f["figure_id"],
             "label": f.get("label"), "object_type": f.get("object_type", "figure"),
             **assess(f["caption"], "figure")}
        fig_units[f["figure_id"]] = u

    # 真实数据表：每个有效行形成一个 data unit；坏行不造数据，只进报告/uncertainty。
    data_units = []
    table_to_uids = {}
    label_to_table = {}
    for table in src.get("tables", []):
        table_uid = table.get("table_id")
        label = table.get("label") or ""
        if label:
            label_to_table[label] = table_uid
        if table.get("path"):
            label_to_table[os.path.basename(table["path"])] = table_uid
        table_errors = [e for e in table.get("errors", [])
                        if e.get("kind") not in ("type_error", "conflicting_rows")]
        if table_errors:
            continue
        headers = table.get("headers") or []
        for row in table.get("rows", []):
            if row.get("errors"):
                continue
            vals = row.get("values") or {}
            row_text = (table.get("label") or os.path.basename(table.get("path") or "table")) + ": " +                        "; ".join(f"{h}={vals.get(h, '')}" for h in headers if h in vals)
            u = {"unit_id": stable_id("u", row_text, row.get("locator", "")), "unit_type": "data",
                 "text": row_text, "locator": row.get("locator", ""),
                 "source_refs": [row.get("locator", "")],
                 "cell_locators": row.get("cell_locators", {}),
                 "source_hash": table.get("sha256"), "table_id": table_uid,
                 "table_row": row.get("row"), "values": vals, "headers": headers,
                 "figure_id": None, "object_type": "data_row",
                 **assess(row_text, "data")}
            data_units.append(u)
            table_to_uids.setdefault(table_uid, []).append(u["unit_id"])

    # 图表 caption 与数据行建 depends_on：优先 label（如 Table 1）匹配。
    for fu in fig_units.values():
        label = fu.get("label") or ""
        tid = label_to_table.get(label)
        if tid and table_to_uids.get(tid):
            fu["depends_on"] = list(table_to_uids[tid])
            fu["data_refs"] = list(table_to_uids[tid])
            fu["table_id"] = tid

    for sec in src["sections"]:
        for para in sec["paragraphs"]:
            if para.get("is_caption"):
                continue
            sents = para["sentences"]
            locs = para["sentence_locators"]
            # 方法段：整段一个 method unit；限制/定义句单独拆
            if any(k in sec["title"] for k in ("方法", "Method", "method", "设计", "Design")):
                merged, mlocs = [], []
                for s, ln in zip(sents, locs):
                    if LIMIT.search(s) or DEF.search(s):
                        if merged:
                            units.append(_mk("method", " ".join(merged), sec, para, mlocs, "combined"))
                            merged, mlocs = [], []
                        units.append(_mk(classify_type(sec["title"], s), s, sec, para, [ln], "single"))
                    elif METHOD_CUE.search(s) and merged:
                        if re.search(r"随机|分组|randomi", s) and re.search(r"收集|纳入|enroll|recruit", merged[-1], re.I):
                            merged.append(s); mlocs.append(ln)
                        else:
                            units.append(_mk("method", " ".join(merged), sec, para, mlocs, "combined"))
                            merged, mlocs = [s], [ln]
                    else:
                        merged.append(s); mlocs.append(ln)
                if merged:
                    units.append(_mk("method", " ".join(merged), sec, para, mlocs, "combined"))
                continue
            for s, ln in zip(sents, locs):
                m = re.match(r"(.+?)[，,](?:但|然而|不过)(.+)", s)
                if m and LIMIT.search(m.group(2)):
                    units.append(_mk(classify_type(sec["title"], m.group(1)), m.group(1), sec, para, [ln + "#a"], "contrast_left"))
                    units.append(_mk("limitation", m.group(2), sec, para, [ln + "#b"], "contrast_right"))
                else:
                    units.append(_mk(classify_type(sec["title"], s), s, sec, para, [ln], "single"))

    # 去重
    dedup, by_norm = [], {}
    for u in units:
        key = norm(u["text"])
        if key in by_norm:
            old = by_norm[key]
            old["source_refs"] = sorted(set(old["source_refs"] + u["source_refs"]))
            old["merged_count"] = old.get("merged_count", 1) + 1
            continue
        by_norm[key] = u; dedup.append(u)
    units = dedup + list(fig_units.values()) + data_units
    for u in units:
        if not u.get("source_hash"):
            u["source_hash"] = src.get("sha256")

    # 依赖：正文引用图/表；图表再携带其数据行引用。
    for u in units:
        if u["unit_type"] == "figure":
            if "depends_on" not in u:
                u["depends_on"] = []
            continue
        deps = []
        for m in re.finditer(r"(?:Figure|Fig\.?|图|Table|表)\s*([0-9]+[A-Za-z]?)", u["text"], re.I):
            fid = f"fig:{m.group(1)}"
            if fid in fig_units:
                deps.append(fig_units[fid]["unit_id"])
        u["depends_on"] = sorted(set(deps))
        data_refs = []
        if u["unit_type"] == "data":
            data_refs.append(u["unit_id"])
        for d in u["depends_on"]:
            du = next((x for x in units if x["unit_id"] == d), None)
            if du and du.get("data_refs"):
                data_refs.extend(du["data_refs"])
        if data_refs:
            u["data_refs"] = sorted(set(data_refs))

    # 听众链接与 criticality
    decision_terms = [t for t in re.split(r"[\s，。；、]+", aud.get("decision", {}).get("value") or "") if len(t) >= 2]
    for u in units:
        u["audience_links"] = match_questions(u["text"], questions)
        if any(t in u["text"] for t in decision_terms):
            u.setdefault("audience_links", []).append("decision")
        if u["unit_type"] == "figure":
            u["criticality"] = "supporting"
        elif u["unit_type"] == "limitation" and u["audience_links"]:
            u["criticality"] = "core"
        elif u["unit_type"] in ("claim", "result") and u["strength"] in ("inferential", "causal", "mechanistic") and u["audience_links"]:
            u["criticality"] = "core"
        elif u["audience_links"] or u["unit_type"] in ("method", "definition"):
            u["criticality"] = "supporting"
        else:
            u["criticality"] = "context"
        u["degradation_rank"] = {"core": 0, "supporting": 1, "context": 2}[u["criticality"]]

    # 背景/术语角色：摘要/引言的 claim 是背景候选；明确“定义”句是术语解释候选。
    # 这里只做分类，不决定是否上页；是否上页由 L4 根据听众画像和时长决定。
    BACKGROUND_SECTION = re.compile(r"摘要|Abstract|引言|Introduction|背景|Background|前言|Foreword", re.I)
    for u in units:
        if u["unit_type"] == "definition":
            u["page_role"] = "background"
            u["term_explain"] = True
        elif u["unit_type"] == "claim" and BACKGROUND_SECTION.search(u.get("section_title") or ""):
            u["page_role"] = "background"
            u["term_explain"] = False
        else:
            u["page_role"] = "main"
            u["term_explain"] = False

    # 被核心 unit 引用的图升级
    core_deps = {d for u in units if u["criticality"] == "core" for d in u.get("depends_on", [])}
    for u in units:
        if u["unit_type"] == "figure" and u["unit_id"] in core_deps:
            u["criticality"] = "core"; u["degradation_rank"] = 0

    # ledger 决策
    rows = []
    for u in units:
        d, reason = decide(u)
        u["decision"] = d; u["reason_code"] = reason
        u["critical_omission"] = False
        rows.append({"unit_id": u["unit_id"], "unit_type": u["unit_type"],
                     "decision": d, "reason_code": reason,
                     "criticality": u["criticality"], "degradation_rank": u["degradation_rank"],
                     "audience_links": u["audience_links"], "source_locator": u["locator"],
                     "strength": u["strength"], "page_role": u["page_role"],
                     "term_explain": u["term_explain"], "critical_omission": False})

    candidates = len(units)
    ledger = {"case_id": src["case_id"], "candidates": candidates, "rows": len(rows),
              "ledger_coverage": round(len(rows) / candidates, 6) if candidates else 0.0,
              "reason_codes": list(SIX), "reason_distribution": {k: sum(1 for r in rows if r["reason_code"] == k) for k in SIX},
              "unclassified": [r["unit_id"] for r in rows if r["decision"] in ("cut", "backup") and r["reason_code"] not in SIX],
              "rows": rows}
    claims = [{"claim_id": u["unit_id"], "unit_id": u["unit_id"], "text": u["text"],
               "strength": u["strength"], "locator": u["locator"],
               "evidence": u.get("depends_on", [])} for u in units if u["unit_type"] in ("claim", "result")]
    report = {"case_id": src["case_id"], "candidates": candidates,
              "by_type": {t: sum(1 for u in units if u["unit_type"] == t) for t in ("claim", "method", "result", "limitation", "definition", "figure", "data")},
              "table_errors": sum(len(t.get("errors", [])) for t in src.get("tables", [])),
              "by_page_role": {r: sum(1 for u in units if u["page_role"] == r) for r in ("background", "main")},
              "by_strength": {s: sum(1 for u in units if u["strength"] == s) for s in ("descriptive", "inferential", "causal", "mechanistic", "n/a")},
              "ledger_coverage": ledger["ledger_coverage"],
              "reason_distribution": ledger["reason_distribution"],
              "critical_omissions": sum(1 for r in rows if r["critical_omission"]),
              "unclassified": ledger["unclassified"],
              "constraints": cons}
    for name, obj in (("units.json", units), ("cut_ledger.json", ledger), ("claims.json", claims), ("l3_report.json", report)):
        json.dump(obj, open(os.path.join(outdir, name), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    return report


def _mk(utype: str, text: str, sec: dict, para: dict, locs: list[str], mode: str) -> dict:
    loc = locs[0] if len(locs) == 1 else f"{locs[0]}-{locs[-1]}"
    a = assess(text, utype)
    return {"unit_id": stable_id("u", text, loc), "unit_type": utype, "text": text,
            "locator": loc, "source_refs": locs, "section_id": sec["section_id"],
            "section_title": sec["title"], "segmentation": mode, **a}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case_json"); ap.add_argument("--source-index", required=True)
    ap.add_argument("--audience", required=True); ap.add_argument("--constraints", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(json.dumps(run(a.case_json, a.source_index, a.audience, a.constraints, a.out), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
