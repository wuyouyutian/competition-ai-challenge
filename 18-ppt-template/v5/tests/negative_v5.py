#!/usr/bin/env python3
"""Gate 1 negative controls: each named mutation must make its check ID FAIL."""
from __future__ import annotations
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import evidence_audit
import fixtures_v5

NEG_SOURCE = """# 负控材料

## 结果
Figure 1. 负控图一标题。
Table 1. 负控表一标题。
关键结果为 420±85 mm³，p=0.012。

## 结论
该结果支持后续验证。
"""


def main() -> int:
    td = Path("/tmp/v5-negative")
    td.mkdir(parents=True, exist_ok=True)
    src = td / "source.md"
    src.write_text(NEG_SOURCE, encoding="utf-8")
    story = fixtures_v5.make_negative_story(NEG_SOURCE, b"")
    contract = evidence_audit.build_contract(story, src)
    base = evidence_audit.audit(contract, src)
    mutations = []

    def add(name, cid, fn):
        c = copy.deepcopy(contract)
        fn(c)
        r = evidence_audit.audit(c, src)
        mutations.append({
            "name": name, "expected_check": cid,
            "base_status": base["status"],
            "status": r["status"],
            "actual_failed_checks": sorted(k for k, v in r["failures"].items() if v),
            "caught": bool(r["failures"][cid]),
            "detail": r["failures"][cid][:1],
        })

    add("alter_claim", "claim_line_quote",
        lambda c: c["pages"][0]["claim"].__setitem__("text", c["pages"][0]["claim"]["text"] + " 虚构"))
    add("wrong_line", "claim_line_quote",
        lambda c: c["pages"][0]["claim"].__setitem__("line", c["pages"][0]["claim"]["line"] + 1))
    add("wrong_quote", "claim_line_quote",
        lambda c: c["pages"][0]["claim"].__setitem__("quote", "不存在的引文"))
    add("swap_figure_table", "ref_type_id",
        lambda c: c["pages"][0]["refs"][0].update({"id": "T1", "type": "table"}))
    add("delete_notes", "notes_present",
        lambda c: c["pages"][0]["notes"].__setitem__("text", ""))
    add("forge_source", "source_identity",
        lambda c: c["source"].__setitem__("sha256", "0" * 64))
    # extra explicit quote/line corruption for body and notes
    add("body_wrong_quote", "body_line_quote",
        lambda c: c["pages"][0]["body"][0].__setitem__("quote", "不存在的正文引文"))
    add("notes_wrong_line", "notes_line_quote",
        lambda c: c["pages"][0]["notes"].__setitem__("line", 99999))

    report = {"schema": "pptx-negative/v5", "base_status": base["status"],
              "all_caught": all(x["caught"] for x in mutations),
              "mutations": mutations}
    out = ROOT / "tests" / "negative_v5_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"base_status": base["status"], "all_caught": report["all_caught"],
                      "mutations": [{k: x[k] for k in ("name", "expected_check", "caught")}
                                    for x in mutations]}, ensure_ascii=False))
    # base should pass all except maybe no; assert base PASS
    return 0 if base["pass"] and report["all_caught"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
