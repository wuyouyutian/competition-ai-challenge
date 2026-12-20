#!/usr/bin/env python3
"""v3 D-gate: strict line+quote on all fixtures + wrong-line / wrong-quote negatives."""
from __future__ import annotations
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
from build_storyline import build as build_story  # noqa: E402
from parse_paper import parse  # noqa: E402
from strict_source import check as strict_check  # noqa: E402

FIXTURES = [
    ("paper", "examples/paper.md"),
    ("short", "examples/cases/short.md"),
    ("multi", "examples/cases/multi.md"),
    ("limited", "examples/cases/limited.md"),
    ("table_body", "examples/cases/table_body.md"),
]


def counts(story, paper, text):
    chk = strict_check(story, paper, text)
    fail = [c["id"] for c in chk if c["status"] != "pass"]
    n_refs = sum(len(p.get("evidence_refs", [])) for p in story["pages"])
    n_claims = len(story["pages"])
    n_vals = sum(len(p.get("values", [])) for p in story["pages"])
    n_rows = sum(len(t.get("rows", [])) for t in paper.get("tables", []))
    ids = ([f"F{f['id']}" for f in paper.get("figures", [])]
           + [f"T{t['id']}" for t in paper.get("tables", [])]
           + [f"S{s['line']}" for s in paper.get("sections", [])])
    return {"report": chk, "fail_ids": fail, "refs": n_refs if not fail else None,
            "claims": n_claims, "values": n_vals, "table_rows": n_rows,
            "coverage_items": len(ids)}


def main() -> int:
    results = {}
    total = {"refs": 0, "claims": 0, "values": 0, "coverage_items": 0, "table_rows": 0}
    all_fail = []
    for name, rel in FIXTURES:
        text = (ROOT / rel).read_text(encoding="utf-8")
        paper = parse(text, name)
        story = build_story(paper, text)
        c = counts(story, paper, text)
        ok = not c["fail_ids"]
        results[name] = {"fixture": rel, "ok": ok, "fail_ids": c["fail_ids"],
                         "page_count": story["page_count"], "refs": c["refs"],
                         "claims": c["claims"], "values": c["values"],
                         "table_rows": c["table_rows"], "coverage_items": c["coverage_items"]}
        if not ok:
            all_fail.append(f"{name}:{c['fail_ids']}")
        else:
            for k in ("refs", "claims", "values", "coverage_items", "table_rows"):
                total[k] += c[k]

    # --- negative 1: wrong line (ref.line + 1) must FAIL ---
    base_text = (ROOT / "examples" / "paper.md").read_text(encoding="utf-8")
    paper = parse(base_text, "base")
    story = build_story(paper, base_text)
    bad_line = copy.deepcopy(story)
    done = False
    for p in bad_line["pages"]:
        for r in p["evidence_refs"]:
            if r.get("type") in ("figure", "table"):
                r["line"] = int(r["line"]) + 1
                done = True
                break
        if done:
            break
    chk = strict_check(bad_line, paper, base_text)
    neg_line_fail = [c["id"] for c in chk if c["status"] != "pass"]

    # --- negative 2: quote exists in source but not on its line ---
    bad_quote = copy.deepcopy(story)
    other_line_text = base_text.splitlines()[0]  # "# 一种 pH 响应..." exists in source, not on caption line
    done = False
    for p in bad_quote["pages"]:
        for r in p["evidence_refs"]:
            if r.get("type") in ("figure", "table"):
                r["quote"] = other_line_text
                done = True
                break
        if done:
            break
    chk2 = strict_check(bad_quote, paper, base_text)
    neg_quote_fail = [c["id"] for c in chk2 if c["status"] != "pass"]

    # --- negative 3: unreferenced figure neither in refs nor in missing -> coverage FAIL ---
    paper2 = copy.deepcopy(paper)
    paper2["figures"].append({"id": 99, "caption": "未引用的附加图", "line": 1, "section": "摘要"})
    chk3 = strict_check(story, paper2, base_text)
    neg_cov_fail = [c["id"] for c in chk3 if c["status"] != "pass"]

    report = {
        "fixtures": results,
        "totals": total,
        "all_fixtures_pass": not all_fail,
        "neg_wrong_line": {"status": "FAIL" if neg_line_fail else "PASS_WRONG",
                           "fail_ids": neg_line_fail},
        "neg_wrong_quote": {"status": "FAIL" if neg_quote_fail else "PASS_WRONG",
                            "fail_ids": neg_quote_fail},
        "neg_uncovered_item": {"status": "FAIL" if neg_cov_fail else "PASS_WRONG",
                               "fail_ids": neg_cov_fail},
    }
    (HERE / "strict_e2e.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = ["# v3 strict line+quote gate", ""]
    for name, r in results.items():
        lines.append(f"- {name}: ok={r['ok']} pages={r['page_count']} refs={r['refs']} "
                     f"claims={r['claims']} values={r['values']} "
                     f"table_rows={r['table_rows']} coverage={r['coverage_items']} "
                     f"fail={r['fail_ids']}")
    lines += [
        f"- totals: refs={total['refs']}, claims={total['claims']}, values={total['values']}, "
        f"coverage_items={total['coverage_items']}, table_rows={total['table_rows']}",
        f"- wrong-line negative: {report['neg_wrong_line']['status']} {neg_line_fail}",
        f"- wrong-quote-on-other-line negative: {report['neg_wrong_quote']['status']} {neg_quote_fail}",
        f"- uncovered-item negative: {report['neg_uncovered_item']['status']} {neg_cov_fail}",
    ]
    (HERE / "strict_e2e.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    ok = (not all_fail and bool(neg_line_fail) and bool(neg_quote_fail) and bool(neg_cov_fail))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
