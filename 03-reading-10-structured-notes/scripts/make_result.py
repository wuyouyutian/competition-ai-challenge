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
    ap.add_argument("--input", required=True, help="Input case file path or inline label; only the basename is stored")
    ap.add_argument("--main", dest="main_path", type=Path, help="JSON: main_result fragment")
    ap.add_argument("--evidence", type=Path, help="JSON: list of evidence items")
    ap.add_argument("--uncertainty", type=Path, help="JSON: uncertainty fragment")
    ap.add_argument("--status", required=True, choices=sorted(VALID_STATUS))
    ap.add_argument("--reason", default="", help="Why the status is not success")
    ap.add_argument("--unreported", action="append", default=[], help="Item that could not be reported (repeatable)")
    ap.add_argument("--artifact", action="append", default=[], help="Produced artifact path (repeatable)")
    ap.add_argument("--output", required=True, type=Path, help="Where to write result.json")
    ap.add_argument("--case", type=Path, default=None,
                    help="case.json：读 case_id 与 output_contract，并把契约字段按同名键回填")
    ap.add_argument("--case-id", default=None, help="直接给 case_id（优先于 --case 里的值）")
    args = ap.parse_args()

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

    unrep = list(args.unreported)
    unrep.extend(uncertainty.get("unreported", []))
    uncertainty = dict(uncertainty)
    uncertainty["unreported"] = sorted(set(unrep))

    case_id, contract, case_meta = None, {}, {}
    if args.case and args.case.exists():
        try:
            case = json.loads(args.case.read_text(encoding="utf-8-sig"))
            case_id = case.get("case_id") or case.get("id")
            contract = case.get("output_contract") or {}
            case_meta = {k: case[k] for k in ("title", "year", "doi") if isinstance(case.get(k), str)}
        except (OSError, json.JSONDecodeError) as exc:
            print(f"ERROR: cannot read --case {args.case.name}: {exc}", file=sys.stderr)
            return 2
    if args.case_id:
        case_id = args.case_id

    envelope = {
        "schema_version": "1.0",
        "case_id": case_id,
        "output_contract": contract,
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

    # 契约字段回填：平台给的字段名千变万化，按名字里的关键词映射到本 Skill 的产物
    for key in contract:
        low = key.lower()
        value = None
        if "html" in low:
            value = next((a for a in envelope["artifacts"] if a.endswith(".html")), None)
        elif "note" in low or "笔记" in key or "markdown" in low or "md" in low:
            value = next((a for a in envelope["artifacts"] if a.endswith(".md")), None)
        elif "json" in low:
            value = next((a for a in envelope["artifacts"] if a.endswith(".json") and "result" not in a), None)
        elif "section" in low or "章节" in key:
            value = next((a for a in envelope["artifacts"] if "section" in a), None)
        elif "count" in low or "数量" in key or "条数" in key:
            value = len(evidence)
        elif "case" in low or "标识" in key:
            value = case_id
        if value is not None:
            envelope[key] = value
    if case_meta:
        envelope.setdefault("main_result", {})
        for k, v in case_meta.items():
            envelope["main_result"].setdefault("case_" + k, v)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: {args.output}  status={args.status}  evidence={len(evidence)}  unreported={len(unrep)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
