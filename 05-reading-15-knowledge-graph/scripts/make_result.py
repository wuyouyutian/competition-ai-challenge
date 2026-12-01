#!/usr/bin/env python3
"""Build the platform-required structured result envelope for one case run.

A Skill's deterministic scripts produce intermediate artifacts; the model
performs the semantic work and writes three small JSON fragments. This script
assembles them into ONE normalized result that preserves:

  - input identity (name + sha256, so a result can be traced to its input)
  - main result (the answer / structured fields required by the task)
  - evidence with source locators (chunk / page / paragraph / field / formula)
  - run status (success | partial | undetermined | refused) with reason
  - uncertainty and explicitly unreported items

Usage:
    python make_result.py \
        --input corpus-manifest.json \
        --main work/main_result.json \
        --evidence work/evidence.json \
        --uncertainty work/uncertainty.json \
        --status success \
        --output output/result.json

    # material missing / failure:
    python make_result.py --input corpus-manifest.json --status undetermined \
        --reason "PDF text extraction returned 0 characters" \
        --unreported "main result" --output output/result.json

Exit codes: 0 success; 2 invalid spec; 3 status contradicts payload.
Only Python 3.9+ standard library is required.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

VALID_STATUS = {"success", "partial", "undetermined", "refused"}
STATUS_ZH = {
    "success": "成功",
    "partial": "部分完成",
    "undetermined": "无法判断",
    "refused": "拒答",
}


def load_json(path: Path | None, default):
    if path is None:
        return default
    if not path.exists():
        raise SystemExit(f"ERROR: fragment not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"ERROR: invalid JSON in {path}: {exc}")


def file_identity(path: str) -> dict:
    """Identify the input by name and content hash; never store a private path."""
    p = Path(path)
    ident = {"identifier": p.name if path else "", "kind": "file"}
    if p.exists() and p.is_file():
        ident["bytes"] = p.stat().st_size
        h = hashlib.sha256()
        with p.open("rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
        ident["sha256"] = h.hexdigest()
    else:
        ident["kind"] = "inline_or_missing"
        ident["note"] = "Input is inline text or the referenced file was not present at run time; identifier is the supplied label."
    return ident


def validate_evidence(items: list) -> list[str]:
    problems = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            problems.append(f"evidence[{idx}] is not an object")
            continue
        if not str(item.get("claim", "")).strip():
            problems.append(f"evidence[{idx}] missing 'claim'")
        loc = item.get("locator")
        if not isinstance(loc, dict) or not loc:
            problems.append(f"evidence[{idx}] missing non-empty 'locator'")
        else:
            allowed = {"page", "paragraph", "paragraph_id", "source_id", "chunk", "table", "figure", "field", "formula", "section", "offset"}
            if not (set(loc) & allowed):
                problems.append(f"evidence[{idx}] locator has no recognized key {sorted(allowed)}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skill", required=True, help="Skill name, e.g. literature-translation")
    ap.add_argument("--input", required=True, help="Input case file path or inline label; only the basename is stored")
    ap.add_argument("--main", dest="main_path", type=Path, help="JSON: main_result fragment")
    ap.add_argument("--evidence", type=Path, help="JSON: list of evidence items")
    ap.add_argument("--uncertainty", type=Path, help="JSON: uncertainty fragment")
    ap.add_argument("--queries", type=Path, help="JSON: query results from query_graph.py (merged into main_result.queries)")
    ap.add_argument("--status", required=True, choices=sorted(VALID_STATUS))
    ap.add_argument("--reason", default="", help="Why the status is not success")
    ap.add_argument("--unreported", action="append", default=[], help="Item that could not be reported (repeatable)")
    ap.add_argument("--artifact", action="append", default=[], help="Produced artifact path (repeatable)")
    ap.add_argument("--case", type=Path,
                    help="case.json：从中取 case_id 与 output_contract（平台要求回填）")
    ap.add_argument("--contract-values", type=Path,
                    help="JSON：契约字段 -> 实际产出值，逐项回填到顶层同名键")
    ap.add_argument("--output", required=True, type=Path, help="Where to write result.json")
    args = ap.parse_args()

    main_result = load_json(args.main_path, {})
    evidence = load_json(args.evidence, [])
    uncertainty = load_json(args.uncertainty, {})
    queries = load_json(args.queries, None)

    if not isinstance(evidence, list):
        raise SystemExit("ERROR: --evidence JSON must be a list")
    if not isinstance(uncertainty, dict):
        raise SystemExit("ERROR: --uncertainty JSON must be an object")
    if not isinstance(main_result, dict):
        raise SystemExit("ERROR: --main JSON must be an object")

    if queries is not None:
        if not isinstance(queries, dict) or not isinstance(queries.get("queries"), list):
            raise SystemExit("ERROR: --queries JSON must be {\"queries\": [...]}")
        main_result = dict(main_result)
        main_result.setdefault("queries", queries["queries"])

    problems = validate_evidence(evidence)
    if problems:
        print("ERROR: invalid evidence structure:", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        return 2

    # Status must be consistent with the payload.
    has_main = bool(main_result)
    if args.status == "success" and not has_main:
        print("ERROR: status=success but main_result is empty", file=sys.stderr)
        return 3
    if args.status in {"undetermined", "refused"} and has_main and not args.reason:
        print("ERROR: status needs --reason when a main_result is present", file=sys.stderr)
        return 3

    unrep = list(args.unreported)
    unrep.extend(uncertainty.get("unreported", []))
    uncertainty = dict(uncertainty)
    uncertainty["unreported"] = sorted(set(unrep))

    # 平台信封：case_id 与 output_contract 必须原样出现，契约字段逐个回填
    case_obj = {}
    if args.case and args.case.exists():
        try:
            case_obj = json.loads(args.case.read_text(encoding="utf-8"))
        except Exception:
            case_obj = {}
    case_id = case_obj.get("case_id") or case_obj.get("id") or case_obj.get("name")
    contract = case_obj.get("output_contract") or {}
    if isinstance(contract, list):
        contract = {k: None for k in contract}
    values = {}
    if args.contract_values and args.contract_values.exists():
        try:
            values = json.loads(args.contract_values.read_text(encoding="utf-8"))
        except Exception:
            values = {}
    missing = [k for k in contract if values.get(k) is None]
    if missing:
        uncertainty = dict(uncertainty)
        uncertainty["unreported"] = sorted(set(list(uncertainty.get("unreported") or []) + 
                                              [f"output_contract 字段未产出：{k}" for k in missing]))

    envelope = {
        "schema_version": "1.0",
        "case_id": case_id,
        "output_contract": contract,
        **{k: values.get(k) for k in contract},
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "skill": args.skill,
        "input": file_identity(args.input),
        "run_status": {
            "state": args.status,
            "label": STATUS_ZH[args.status],
            "reason": args.reason,
            "human_takeover": [] if args.status == "success" else [x for x in (args.reason, *unrep) if x],
        },
        "main_result": main_result,
        "evidence": {
            "count": len(evidence),
            "items": evidence,
            "note": "Each locator points back to the source material; no claim is asserted without one.",
        },
        "uncertainty": uncertainty,
        "artifacts": sorted(set(args.artifact)),
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: {args.output}  status={args.status}  evidence={len(evidence)}  unreported={len(unrep)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
