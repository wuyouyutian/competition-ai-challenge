#!/usr/bin/env python3
"""Build the platform-required structured result envelope for one case run.

A Skill's deterministic scripts produce intermediate artifacts; the model
performs the semantic work and writes three small JSON fragments. This script
assembles them into ONE normalized result that preserves:

  - input identity (name + sha256, so a result can be traced to its input)
  - case identity (case_id and every field named by case.json output_contract)
  - main result (the answer / structured fields required by the task)
  - evidence with source locators (chunk / page / paragraph / field / formula / offset)
  - guard outcome (whether any edit changed numbers, citations or claim strength)
  - run status (success | partial | undetermined | refused) with reason
  - uncertainty and explicitly unreported items

Usage:
    python make_result.py \
        --skill academic-language-polish \
        --input draft.txt --case /input/case.json \
        --main work/main_result.json --evidence work/evidence.json \
        --uncertainty work/uncertainty.json --guard work/guard.json \
        --status success --output output/result.json

    # material missing / failure:
    python make_result.py --skill academic-language-polish --input draft.txt \
        --status undetermined --reason "input has 0 characters" \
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
LOCATOR_KEYS = {
    "page", "paragraph", "paragraph_id", "source_id", "chunk",
    "table", "figure", "field", "formula", "section", "offset", "line",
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


def _dedupe(items: list) -> list:
    seen, out = set(), []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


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
        elif not (set(loc) & LOCATOR_KEYS):
            problems.append(f"evidence[{idx}] locator has no recognized key {sorted(LOCATOR_KEYS)}")
    return problems


def read_case(path: Path | None) -> tuple[str, object]:
    """Return (case_id, output_contract) from case.json; empty values when absent."""
    if path is None or not path.exists():
        return "", {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"ERROR: invalid JSON in {path}: {exc}")
    case_id = data.get("case_id") or data.get("caseId") or data.get("id") or ""
    contract = data.get("output_contract") or data.get("outputContract") or {}
    return str(case_id), contract


def contract_fields(contract) -> list[str]:
    """List field names declared by an output_contract of any common shape."""
    if isinstance(contract, dict):
        inner = contract.get("fields") or contract.get("items") or contract.get("schema")
        if isinstance(inner, (dict, list)):
            return contract_fields(inner)
        return [k for k in contract.keys() if not str(k).startswith("_")]
    if isinstance(contract, list):
        names = []
        for item in contract:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key") or item.get("id")
                if name:
                    names.append(str(name))
        return names
    return []


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skill", required=True, help="Skill name, e.g. academic-language-polish")
    ap.add_argument("--input", required=True, help="Input case file path or inline label; only the basename is stored")
    ap.add_argument("--case", type=Path, help="case.json; its case_id and output_contract fields are carried into result.json")
    ap.add_argument("--main", dest="main_path", type=Path, help="JSON: main_result fragment")
    ap.add_argument("--evidence", type=Path, help="JSON: list of evidence items")
    ap.add_argument("--uncertainty", type=Path, help="JSON: uncertainty fragment")
    ap.add_argument("--guard", type=Path, help="JSON: guard_edits report; a FAIL count blocks status=success")
    ap.add_argument("--status", required=True, choices=sorted(VALID_STATUS))
    ap.add_argument("--reason", default="", help="Why the status is not success")
    ap.add_argument("--unreported", action="append", default=[], help="Item that could not be reported (repeatable)")
    ap.add_argument("--artifact", action="append", default=[], help="Produced artifact path (repeatable)")
    ap.add_argument("--output", required=True, type=Path, help="Where to write result.json")
    args = ap.parse_args()

    main_result = load_json(args.main_path, {})
    evidence = load_json(args.evidence, [])
    uncertainty = load_json(args.uncertainty, {})
    guard = load_json(args.guard, None)

    if not isinstance(evidence, list):
        raise SystemExit("ERROR: --evidence JSON must be a list")
    if not isinstance(uncertainty, dict):
        raise SystemExit("ERROR: --uncertainty JSON must be an object")
    if not isinstance(main_result, dict):
        raise SystemExit("ERROR: --main JSON must be an object")
    if guard is not None and not isinstance(guard, dict):
        raise SystemExit("ERROR: --guard JSON must be an object")

    problems = validate_evidence(evidence)
    if problems:
        print("ERROR: invalid evidence structure:", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        return 2

    status = args.status
    reason = args.reason
    unrep = list(args.unreported)

    # A guard FAIL means an edit changed protected semantics: never report success.
    guard_summary = (guard or {}).get("summary", {}) if isinstance(guard, dict) else {}
    guard_fail = int(guard_summary.get("FAIL", 0) or 0)
    if guard_fail and status == "success":
        status = "partial"
        note = (f"语义守卫报告 {guard_fail} 处受保护变更"
                f"（{guard_summary.get('by_class', {})}），需作者确认")
        reason = f"{reason}；{note}" if reason else note
        unrep.append(note)
    if guard is not None and isinstance(guard, dict):
        main_result = dict(main_result)
        main_result.setdefault("guard", guard_summary)
        main_result.setdefault("guard_edits", guard.get("edits", []))

    case_id, contract = read_case(args.case)
    fields = contract_fields(contract)
    missing_fields = []
    carry: dict = {}
    for name in fields:
        if name in main_result:
            carry[name] = main_result[name]
        elif name != "case_id":
            missing_fields.append(name)
    if missing_fields:
        unrep.extend(f"output_contract 字段未产出：{n}" for n in missing_fields)

    has_main = bool(main_result)
    if status == "success" and not has_main:
        print("ERROR: status=success but main_result is empty", file=sys.stderr)
        return 3
    if status in {"undetermined", "refused"} and has_main and not reason:
        print("ERROR: status needs --reason when a main_result is present", file=sys.stderr)
        return 3

    unrep.extend(uncertainty.get("unreported", []))
    uncertainty = dict(uncertainty)
    uncertainty["unreported"] = sorted(set(x for x in unrep if x))

    envelope = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "skill": args.skill,
        "case_id": case_id,
        "input": file_identity(args.input),
        "run_status": {
            "state": status,
            "label": STATUS_ZH[status],
            "reason": reason,
            "human_takeover": [] if status == "success" else _dedupe([reason, *unrep]),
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
    if contract:
        envelope["output_contract"] = contract
    envelope.update(carry)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: {args.output}  status={status}  case_id={case_id or '-'}  "
          f"evidence={len(evidence)}  unreported={len(uncertainty['unreported'])}  guard_FAIL={guard_fail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
