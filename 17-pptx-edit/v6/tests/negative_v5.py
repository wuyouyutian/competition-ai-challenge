#!/usr/bin/env python3
"""Gate 1 negative controls: eight required mutations plus a number mutation."""
from __future__ import annotations
import copy
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(HERE))
import evidence_audit
import fixtures_v5


def failed_checks(res: dict) -> list[str]:
    return [k for k, v in res["failures"].items() if v]


def main() -> int:
    source, story = fixtures_v5.make_negative_story()
    with tempfile.TemporaryDirectory(prefix="pptx-v5-neg-") as td:
        sp = Path(td) / "source.md"
        sp.write_text(source, encoding="utf-8")
        base_contract = evidence_audit.build_contract(story, sp)
        base = evidence_audit.audit(base_contract, sp)
        mutations = []

        def add(name, expected, fn):
            c = copy.deepcopy(base_contract)
            fn(c)
            r = evidence_audit.audit(c, sp)
            actual = failed_checks(r)
            mutations.append({"name": name, "expected_check": expected,
                              "base_status": base["status"], "status": r["status"],
                              "actual_failed_checks": actual,
                              "caught": expected in actual and r["status"] == "FAIL"})
            return r

        add("alter_claim", "claim_line_quote",
            lambda c: c["pages"][0]["claim"].update(text=c["pages"][0]["claim"]["text"] + "改"))
        add("wrong_line", "claim_line_quote",
            lambda c: c["pages"][0]["claim"].update(line=c["pages"][0]["claim"]["line"] + 1))
        add("wrong_quote", "claim_line_quote",
            lambda c: c["pages"][0]["claim"].update(quote="不存在的引文"))
        def swap(c):
            refs = c["pages"][0]["refs"]
            # keep line/quote from F1 but claim the table id T1 with figure type
            refs[0].update(id="T1", type="figure", line=1, quote="Figure 1. 负控图一标题。")
        add("swap_figure_table", "ref_type_id", swap)
        add("delete_notes", "notes_present",
            lambda c: c["pages"][0]["notes"].update(text=""))
        add("forge_source", "source_identity",
            lambda c: c["source"].update(sha256="0" * 64))
        add("body_wrong_quote", "body_line_quote",
            lambda c: c["pages"][0]["body"][0].update(quote="不存在的正文引文"))
        add("notes_wrong_line", "notes_line_quote",
            lambda c: c["pages"][0]["notes"].update(line=99999))
        add("number_wrong_quote", "number_line_quote",
            lambda c: c["pages"][0]["numbers"][0].update(quote="99999"))
        report = {"schema": "pptx-negative/v5", "base_status": base["status"],
                  "all_caught": base["pass"] and all(m["caught"] for m in mutations),
                  "mutations": mutations}
        (HERE / "negative_v5_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"base_status": base["status"], "all_caught": report["all_caught"],
                          "mutations": [{k: m[k] for k in ("name", "expected_check", "caught")} for m in mutations]},
                         ensure_ascii=False))
        return 0 if report["all_caught"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
