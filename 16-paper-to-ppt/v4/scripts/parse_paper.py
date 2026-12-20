#!/usr/bin/env python3
"""论文材料 → paper.json：贡献句、章节、图/表编号与标题、表体行列、带单位数值。"""
from __future__ import annotations
import json, re, sys

FIG_RE = re.compile(r"^\s*(?:图|Figure|Fig\.?)\s*(\d+)\s*[：:.\-]?\s*(.+)$")
TAB_RE = re.compile(r"^\s*(?:表|Table)\s*(\d+)\s*[：:.\-]?\s*(.+)$")
HEAD_RE = re.compile(r"^\s*#{1,4}\s*(.+)$")
PLAIN_HEAD_RE = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*[\.、)]?\s*)?"
    r"(摘要|Abstract|引言|Introduction|背景|Background|材料与方法|Materials?\s+and\s+Methods?|"
    r"方法|Methods?|结果|Results?|讨论|Discussion|结论|Conclusions?|局限|Limitations?|参考文献|References?)"
    r"\s*[：:\-]?\s*(.{0,60})$", re.I)
NUM_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(%|％|μmol/L|mmol/L|mg/kg|mg/L|μg/mL|μg/mL|μg|mg|ng|mL|μL|nm|μm|mm|cm|kg|g|倍|℃|个月|周|天|h|min|d|年)")
NUM_PLAIN_RE = re.compile(r"\d+(?:\.\d+)?")
CONTRIB_WORDS = ("提出", "旨在", "我们", "本文", "限制", "亟需", "we ", "We ", "propose")
METHOD_WORDS = ("采用", "构建", "通过", "方法", "合成", "制备", "粒径")
RESULT_WORDS = ("结果", "显示", "提高", "降低", "表明", "达到", "延长", "减少", "提示", "生存")


def sentences(line: str):
    # 英文句点只在后接空白时切句，避免把 68.4% 拆成 68. / 4%
    return [s.strip() for s in re.split(r"(?<=[。；;!?])\s*|(?<=\.)\s+", line) if s.strip()]


def _row_cells(raw: str) -> list[str]:
    body = raw.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|"):
        body = body[:-1]
    return [c.strip() for c in body.split("|")]


def _is_row(raw: str) -> bool:
    st = raw.strip()
    return st.startswith("|") and st.count("|") >= 2


def _is_sep_row(cells: list[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{2,}:?", c or "-") for c in cells)


def _plain_heading(raw: str) -> str | None:
    """Recognise a plain PDF/Word section heading without adding markers."""
    line = raw.strip()
    if not line or len(line) > 90:
        return None
    if line[-1] in "。；;，,？?！!:":
        return None
    m = PLAIN_HEAD_RE.match(line)
    if not m:
        return None
    title = (m.group(1) + (" " + m.group(2).strip() if m.group(2).strip() else "")).strip()
    return title or None


def parse(text: str, case_id: str = "case") -> dict:
    lines = text.splitlines()
    title = next((ln.lstrip("# ").strip() for ln in lines if ln.startswith("#")), "")
    sections, figures, tables, claims, values, all_sentences = [], [], [], [], [], []
    cur = None
    cur_table = None
    for i, raw in enumerate(lines, 1):
        h = HEAD_RE.match(raw)
        if h:
            cur = h.group(1).strip()
            cur_table = None
            sections.append({"title": cur, "line": i})
            continue
        ph = _plain_heading(raw)
        if ph:
            cur = ph
            cur_table = None
            sections.append({"title": cur, "line": i})
            continue
        f = FIG_RE.match(raw)
        if f:
            cur_table = None
            figures.append({"id": int(f.group(1)), "caption": f.group(2).strip(), "line": i,
                            "section": cur})
            continue
        t = TAB_RE.match(raw)
        if t:
            item = {"id": int(t.group(1)), "caption": t.group(2).strip(), "line": i,
                    "section": cur, "rows": []}
            tables.append(item)
            cur_table = item
            continue
        if cur_table is not None and _is_row(raw):
            cells = _row_cells(raw)
            if _is_sep_row(cells):
                continue
            # 表体行：保留行号、原始行与单元格，供严格 line+quote 回查
            cur_table["rows"].append({"line": i, "text": raw.strip(), "cells": cells})
            all_sentences.append({"sentence": raw.strip(), "line": i, "section": cur})
            for m in NUM_RE.finditer(raw):
                values.append({"raw": m.group(0), "value": float(m.group(1)),
                               "unit": m.group(2), "line": i, "quote": raw.strip(),
                               "table": cur_table["id"], "cell": None})
            # 单元格里没有单位的裸数值也逐字记录（unit=""）
            for m in NUM_PLAIN_RE.finditer(raw):
                tok = m.group(0)
                # 已被带单位正则覆盖的 token 不再重复
                dup = any(v["line"] == i and tok in v["raw"] and v["unit"] for v in values)
                if not dup and not any(v["line"] == i and v["raw"] == tok for v in values):
                    values.append({"raw": tok, "value": float(tok), "unit": "",
                                   "line": i, "quote": raw.strip(),
                                   "table": cur_table["id"], "cell": None})
            continue
        if raw.strip() == "":
            cur_table = None
        for s in sentences(raw):
            all_sentences.append({"sentence": s, "line": i, "section": cur})
            for m in NUM_RE.finditer(s):
                values.append({"raw": m.group(0), "value": float(m.group(1)),
                               "unit": m.group(2), "line": i, "quote": s})
            if any(w in s for w in CONTRIB_WORDS) or any(w in s for w in METHOD_WORDS) or \
               any(w in s for w in RESULT_WORDS):
                claims.append({"sentence": s, "line": i, "section": cur})
    if not sections:
        first_line = next(((n, ln.strip()) for n, ln in enumerate(lines, 1) if ln.strip()),
                          (1, "正文"))
        sections.append({"title": first_line[1][:80] or "正文", "line": first_line[0]})
        if not title:
            title = first_line[1][:120]
    return {"case_id": case_id, "title": title, "sections": sections,
            "figures": figures, "tables": tables, "claims": claims,
            "all_sentences": all_sentences, "values": values,
            "chars": len(text), "lines": len(lines)}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("paper")
    ap.add_argument("--out", default="paper.json")
    ap.add_argument("--case-id", default="case")
    a = ap.parse_args()
    spec = parse(open(a.paper, encoding="utf-8").read(), a.case_id)
    json.dump(spec, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps({"sections": len(spec["sections"]), "figures": len(spec["figures"]),
                      "tables": len(spec["tables"]),
                      "table_rows": sum(len(t.get("rows", [])) for t in spec["tables"]),
                      "claims": len(spec["claims"]),
                      "values": len(spec["values"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
