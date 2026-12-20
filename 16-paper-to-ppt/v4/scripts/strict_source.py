#!/usr/bin/env python3
"""v3 strict line+quote checks: refs / claims / values verbatim on their own line,
plus a coverage audit (every figure/table/section referenced or in missing)."""
from __future__ import annotations
import json
import re

from parse_paper import NUM_PLAIN_RE, NUM_RE


def _lines(source: str) -> list[str]:
    return source.splitlines()


def _ref_item(paper: dict, ref: dict):
    rid = str(ref.get("id", ""))
    if ref.get("type") == "figure":
        m = re.fullmatch(r"F(\d+)", rid)
        if not m:
            return None
        return next((f for f in paper.get("figures", []) if f["id"] == int(m.group(1))), None)
    if ref.get("type") == "table":
        m = re.fullmatch(r"T(\d+)", rid)
        if not m:
            return None
        return next((t for t in paper.get("tables", []) if t["id"] == int(m.group(1))), None)
    return None


def check(storyline: dict, paper: dict, source: str) -> list[dict]:
    lines = _lines(source)
    chk: list[dict] = []

    def add(cid, group, ok, detail):
        chk.append({"id": cid, "group": group,
                    "status": "pass" if ok else "fail", "detail": detail})

    def line_at(n):
        return lines[n - 1] if isinstance(n, int) and 1 <= n <= len(lines) else None

    # 1) claim verbatim on its own claim_line (not anywhere in the source)
    bad_claims, n_claims = [], 0
    for p in storyline.get("pages", []):
        n_claims += 1
        ln = p.get("claim_line")
        claim = p.get("claim") or ""
        text = line_at(ln)
        if text is None or not claim or claim not in text:
            bad_claims.append(f"p{p.get('page')}:L{ln}")
    add("claim_line_verbatim", "line+quote", not bad_claims and n_claims > 0,
        f"{n_claims - len(bad_claims)}/{n_claims} claim 逐字命中 claim_line"
        if not bad_claims else f"claim 不在 claim_line 行内: {bad_claims}")

    # 2) every evidence ref: line is the item/heading line and quote is verbatim in that line
    bad_refs, n_refs = [], 0
    for p in storyline.get("pages", []):
        for r in p.get("evidence_refs", []):
            n_refs += 1
            rid = str(r.get("id", ""))
            ln = r.get("line")
            quote = r.get("quote") or ""
            text = line_at(ln)
            why = None
            if r.get("type") in ("figure", "table"):
                item = _ref_item(paper, r)
                if item is None:
                    why = "missing_item"
                elif item.get("line") != ln:
                    why = f"line_mismatch(item L{item.get('line')})"
                elif not quote or quote not in (text or ""):
                    why = "quote_not_on_line"
                elif not (("图" in (text or "") or "Figure" in (text or "") or "Fig" in (text or ""))
                          if r.get("type") == "figure" else
                          ("表" in (text or "") or "Table" in (text or ""))):
                    why = "line_is_not_caption"
            elif r.get("type") == "section":
                sec = next((s for s in paper.get("sections", []) if s.get("line") == ln), None)
                if sec is None:
                    why = "missing_section"
                elif rid != f"S{ln}":
                    why = "section_id_line_mismatch"
                elif not quote or quote not in (text or ""):
                    why = "quote_not_on_line"
            else:
                why = "unknown_ref_type"
            if why:
                bad_refs.append(f"p{p.get('page')}:{rid}:L{ln}:{why}")
    add("ref_line_quote", "line+quote", not bad_refs and n_refs > 0,
        f"{n_refs - len(bad_refs)}/{n_refs} ref 的 line+quote 逐字命中源行"
        if not bad_refs else f"ref line/quote 不命中: {bad_refs[:6]}")

    # 3) every value on a page is verbatim on its own source line
    bad_vals, n_vals = [], 0
    for p in storyline.get("pages", []):
        for v in p.get("values", []):
            n_vals += 1
            raw = str(v.get("raw", ""))
            ln = v.get("line")
            text = line_at(ln)
            if not raw or text is None or raw not in text:
                bad_vals.append(f"p{p.get('page')}:{raw}@L{ln}")
    add("values_verbatim", "line+quote", not bad_vals,
        f"{n_vals - len(bad_vals)}/{n_vals} page values 逐字命中源行"
        if not bad_vals else f"数值不在其行: {bad_vals[:6]}")

    # 4) table body numbers: every numeric token on a parsed table row is in values verbatim
    need, have = 0, {(v.get("line"), str(v.get("raw"))) for v in paper.get("values", [])}
    missing_rows = []
    for t in paper.get("tables", []):
        for row in t.get("rows", []):
            ln = row.get("line")
            text = line_at(ln) or ""
            toks = [m.group(0) for m in NUM_RE.finditer(text)]
            toks += [m.group(0) for m in NUM_PLAIN_RE.finditer(text)]
            for tok in dict.fromkeys(toks):
                need += 1
                if (ln, tok) not in have:
                    missing_rows.append(f"T{t['id']}:L{ln}:{tok}")
    add("table_values_verbatim", "line+quote", not missing_rows,
        f"{need - len(missing_rows)}/{need} 表体数值逐字在 values（带行号）"
        if not missing_rows else f"表体数值缺失: {missing_rows[:6]}")

    # 5) coverage: every figure/table/section referenced by a page OR recorded in missing
    ref_ids = {r.get("id") for p in storyline.get("pages", []) for r in p.get("evidence_refs", [])}
    miss_fields = [str(m.get("field", "")) for m in storyline.get("missing", [])]

    def covered(i):
        return i in ref_ids or any(f == i or f.endswith(":" + i) for f in miss_fields)

    all_ids = ([f"F{f['id']}" for f in paper.get("figures", [])]
               + [f"T{t['id']}" for t in paper.get("tables", [])]
               + [f"S{s['line']}" for s in paper.get("sections", [])])
    uncovered = [i for i in all_ids if not covered(i)]
    add("material_coverage", "coverage", not uncovered,
        f"{len(all_ids) - len(uncovered)}/{len(all_ids)} 图/表/章节被引用或进 missing"
        if not uncovered else f"未覆盖且未记 missing: {uncovered[:8]}")

    return chk


def report(chk: list[dict]) -> str:
    p = sum(1 for c in chk if c["status"] == "pass")
    f = len(chk) - p
    lines = [f"结论：pass {p} / fail {f}", "", "| 检查 | 分组 | 结果 | 说明 |", "|---|---|---|---|"]
    for c in chk:
        lines.append(f"| {c['id']} | {c['group']} | {'PASS' if c['status'] == 'pass' else 'FAIL'} | {c['detail']} |")
    return "\n".join(lines)


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyline", required=True)
    ap.add_argument("--paper", required=True)
    ap.add_argument("--source", required=True)
    a = ap.parse_args()
    s = json.load(open(a.storyline, encoding="utf-8"))
    p = json.load(open(a.paper, encoding="utf-8"))
    src = open(a.source, encoding="utf-8").read()
    chk = check(s, p, src)
    print(report(chk))
    return 0 if all(c["status"] == "pass" for c in chk) else 1


if __name__ == "__main__":
    raise SystemExit(main())
