#!/usr/bin/env python3
"""Read fixed audience/time/slide count and plan a page order with roles and evidence."""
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
}
WEIGHT = {"question": 1.0, "method": 1.2, "result": 1.4, "boundary": 0.9, "conclusion": 0.8}
HINTS = {
    "question": ("尚未", "不清楚", "缺少", "假设", "问题", "亟需", "有限", "瓶颈"),
    "method": ("收集", "构建", "采用", "检测", "处理", "统计", "模型", "共培养", "样本"),
    "result": ("结果", "显示", "达到", "高于", "低于", "增加", "降低", "延长", "相关", "p=", "HR="),
    "boundary": ("局限", "不能", "尚未", "样本", "偏倚", "排除", "单中心", "回顾性", "体外"),
    "conclusion": ("提示", "新意", "提供", "支持", "价值", "结论", "靶点", "可干预"),
}

def _roles(profile: str, n: int) -> list[str]:
    seq = list(BASE.get(profile, BASE["defense"]))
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

def read_source_text(source: str) -> str:
    p = Path(source)
    if p.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
            return "\n".join((page.extract_text() or "") for page in PdfReader(str(p)).pages)
        except Exception as exc:
            raise ValueError(f"pdf_source_unreadable: {p}: {exc}") from exc
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return p.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return p.read_text(encoding="utf-8", errors="replace")


def _sentences(source: str):
    text = read_source_text(source)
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

def plan(case_path: str, assets_path: str | None = None) -> dict:
    case = json.loads(Path(case_path).read_text(encoding="utf-8"))
    source = str(Path(case_path).parent / case["source"])
    text, cand = _sentences(source)
    paper = parse(text, case["case_id"])
    n = int(case["constraints"]["slide_limit"])
    minutes = float(case["constraints"]["minutes"])
    qna = float(case["constraints"].get("qna_minutes", 0))
    budget = int(minutes * 60 - qna * 60 - 30)
    if budget <= 0:
        raise ValueError("time_budget_insufficient")
    roles = _roles(case["audience"]["profile"], n)
    used = set()
    pages = []
    for i, role in enumerate(roles, 1):
        pool = cand
        if role == "method":
            pool = [c for c in cand if any(k in c["section"] for k in ("方法", "试验设计", "方案"))] or cand
        elif role == "result":
            pool = [c for c in cand if any(k in c["section"] for k in ("结果", "前期证据"))] or cand
        elif role == "boundary":
            pool = [c for c in cand if any(k in c["section"] for k in ("局限", "风险", "讨论"))] or cand
        elif role == "conclusion":
            pool = [c for c in cand if any(k in c["section"] for k in ("讨论", "结论", "摘要", "试验设计"))] or cand
        elif role == "question":
            pool = [c for c in cand if any(k in c["section"] for k in ("引言", "摘要", "试验设计", "风险"))] or cand
        if role == "method":
            def morder(c):
                if any(k in c["sentence"] for k in ("收集", "构建", "检测", "处理", "共培养", "样本")):
                    return 0
                if "统计" in c["sentence"] or "分析" in c["sentence"]:
                    return 2
                return 1
            ranked = sorted(pool, key=lambda c: (morder(c), c["line"], -_score(c, role)))
        else:
            ranked = sorted(pool, key=lambda c: (-_score(c, role), c["line"]))
        pick = next((c for c in ranked if c["sentence"] not in used), None)
        if pick is None:
            raise ValueError(f"insufficient_source_for_role:{role}")
        used.add(pick["sentence"])
        refs = _refs(pick, paper["figures"], paper["tables"])
        title = f"{ROLE_LABEL[role]}｜{pick['sentence'][:12]}"
        ref_ids = "；".join(r["id"] for r in refs)
        pages.append({
            "page": i, "role": role, "title": title,
            "one_sentence_claim": pick["sentence"],
            # v5 evidence contract: body is a source-bound sentence, not a
            # synthetic "证据：..." line; references stay separate in refs/notes.
            "body": [pick["sentence"]],
            "evidence_refs": refs,
            "source_locator": f"line:{pick['line']}",
            "notes": f"{pick['sentence']}（来源 line:{pick['line']}；证据：{ref_ids}）",
        })
    # budget: allocate by role weight; sum must not exceed available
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
    result = {"case_id": case["case_id"], "title": case["title"],
              "audience": case["audience"], "constraints": case["constraints"],
              "page_count": len(pages), "budget_seconds": budget,
              "planned_seconds": sum(p["seconds"] for p in pages),
              "status": "planned", "pages": pages}
    if assets_path:
        import bind_assets
        assets = bind_assets.load(assets_path)
        result["assets"] = {k: {kk: v[kk] for kk in ("asset_id", "kind", "source_locator", "path", "exists",
                                                       "columns", "row_count", "confidence", "basis")}
                            for k, v in assets.items()}
        result["bindings"] = bind_assets.assign(result, assets)
    return result

def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--assets", default="")
    a = ap.parse_args()
    s = plan(a.case, a.assets or None)
    Path(a.out).write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"case_id": s["case_id"], "pages": s["page_count"],
                      "planned_seconds": s["planned_seconds"], "budget": s["budget_seconds"],
                      "bindings": len(s.get("bindings", {}).get("bindings", []))},
                     ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
