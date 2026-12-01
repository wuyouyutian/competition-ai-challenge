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
        --input paper.pdf \
        --main work/main_result.json \
        --evidence work/evidence.json \
        --uncertainty work/uncertainty.json \
        --status success \
        --output output/result.json

    # material missing / failure:
    python make_result.py --input paper.pdf --status undetermined \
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
            allowed = {"page", "paragraph", "chunk", "table", "figure", "field", "formula", "section", "offset"}
            if not (set(loc) & allowed):
                problems.append(f"evidence[{idx}] locator has no recognized key {sorted(allowed)}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skill", required=True, help="Skill name, e.g. literature-translation")
    ap.add_argument("--input", help="Input case file path or inline label; only the basename is stored")
    ap.add_argument("--case", type=Path,
                    help="case.json：读取 case_id 与 output_contract，并逐项回填")
    ap.add_argument("--contract-values", type=Path,
                    help="JSON: 已产出的 output_contract 字段值 {name: value}")
    ap.add_argument("--main", dest="main_path", type=Path, help="JSON: main_result fragment")
    ap.add_argument("--evidence", type=Path, help="JSON: list of evidence items")
    ap.add_argument("--uncertainty", type=Path, help="JSON: uncertainty fragment")
    ap.add_argument("--status", required=True, choices=sorted(VALID_STATUS))
    ap.add_argument("--reason", default="", help="Why the status is not success")
    ap.add_argument("--unreported", action="append", default=[], help="Item that could not be reported (repeatable)")
    ap.add_argument("--artifact", action="append", default=[], help="Produced artifact path (repeatable)")
    ap.add_argument("--output", required=True, type=Path, help="Where to write result.json")
    args = ap.parse_args()
    if not args.input and not args.case:
        ap.error("需要 --input 或 --case 指定输入")

    case_obj = load_json(args.case, {}) if args.case else {}
    if not isinstance(case_obj, dict):
        case_obj = {}
    case_id = next((str(case_obj[k]).strip() for k in
                    ("case_id", "caseId", "id", "name", "case")
                    if isinstance(case_obj.get(k), str) and case_obj[k].strip()), None)
    contract: dict = {}
    oc = case_obj.get("output_contract")
    if isinstance(oc, dict):
        contract = dict(oc)
    elif isinstance(oc, list):
        contract = {k: None for k in oc if isinstance(k, str)}
    input_ref = args.input or (str(args.case) if args.case else None)

    main_result = load_json(args.main_path, {})
    evidence = load_json(args.evidence, [])
    uncertainty = load_json(args.uncertainty, {})

    if not isinstance(evidence, list):
        raise SystemExit("ERROR: --evidence JSON must be a list")
    if not isinstance(uncertainty, dict):
        raise SystemExit("ERROR: --uncertainty JSON must be an object")
    if not isinstance(main_result, dict):
        raise SystemExit("ERROR: --main JSON must be an object")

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

    # output_contract：逐个字段回填；缺的如实写进 unreported，并把 success 降级
    filled = load_json(args.contract_values, {}) if args.contract_values else {}
    if not isinstance(filled, dict):
        filled = {}
    missing = [k for k in contract if k not in filled]
    status = args.status
    reason = args.reason
    if missing and status == "success":
        status = "partial"
        extra = "output_contract 未回填字段：" + "、".join(missing)
        reason = (reason + "；" + extra) if reason else extra

    unrep = list(args.unreported)
    unrep.extend(uncertainty.get("unreported", []))
    unrep.extend("output_contract 字段未产出：" + k for k in missing)
    uncertainty = dict(uncertainty)
    uncertainty["unreported"] = sorted(set(unrep))

    envelope = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "skill": args.skill,
        "case_id": case_id,
        "output_contract": contract,
        **{k: filled[k] for k in contract if k in filled},
        "input": file_identity(input_ref),
        "run_status": {
            "state": status,
            "label": STATUS_ZH[status],
            "reason": reason,
            "human_takeover": [] if status == "success" else [x for x in (reason, *unrep) if x],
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
    print(f"OK: {args.output}  status={status}  case_id={case_id}  "
          f"contract={len(contract)}（缺 {len(missing)}）  evidence={len(evidence)}  unreported={len(unrep)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
