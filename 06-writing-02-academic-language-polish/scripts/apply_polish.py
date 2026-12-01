#!/usr/bin/env python3
"""Apply model-proposed edits to the original text with an auditable changelog.

Usage:
    python apply_polish.py --original draft.txt --edits edits.json \
        -o polished.txt --changelog changelog.json [--recheck] [--guard guard.json]

edits.json format:
    [{"id":"i001","type":"冗余精简","old":"in order to","new":"to",
      "reason":"冗词精简","occurrence":1,
      "allow_change":[], "allow_reason":""}]

  type          modification label (语法/术语统一/语气语域/冗余精简/长句拆分/
                标点格式/中译英改写/需作者确认); kept verbatim in the changelog and report.
  occurrence    1-based index of the match to replace; defaults to the first.
  allow_change  optional list of protected classes the author explicitly releases
                (num/unit/cite/xref/hedge/neg); forwarded to guard_edits.py.

Each applied change records its character offset, paragraph index and line number,
plus before/after context, so a third party can locate and judge it.

--recheck re-runs analyze_style.py on the polished text and writes
polished_report.json next to the polished file.
--guard runs guard_edits.py on the requested edits and records its summary in the
changelog; a non-zero FAIL count is printed loudly but does not abort this step.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

KEEP_FIELDS = ("type", "allow_change", "allow_reason", "rule", "locator")


def keep(edit: dict) -> dict:
    """Copy id and optional metadata, dropping unset values."""
    out = {k: edit.get(k) for k in ("id", *KEEP_FIELDS) if edit.get(k) is not None}
    return out


def paragraph_of(text: str, pos: int) -> int:
    """1-based index of the blank-line separated block containing pos."""
    return text[:pos].count("\n\n") + 1


def line_of(text: str, pos: int) -> int:
    return text[:pos].count("\n") + 1


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--original", type=Path, required=True)
    ap.add_argument("--edits", type=Path, required=True)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--changelog", type=Path)
    ap.add_argument("--recheck", action="store_true")
    ap.add_argument("--guard", type=Path, help="write guard_edits report here and record its summary")
    args = ap.parse_args()

    text = args.original.read_text(encoding="utf-8", errors="replace")
    edits = json.loads(args.edits.read_text(encoding="utf-8"))
    if not isinstance(edits, list):
        raise SystemExit("apply_polish.py: edits.json must be a list")

    planned: list[dict] = []
    failed: list[dict] = []
    for edit in edits:
        old, new = edit.get("old", ""), edit.get("new", "")
        if not old:
            failed.append({**keep(edit), "old": old, "error": "empty `old`"})
            continue
        start = 0
        matches = []
        while True:
            idx = text.find(old, start)
            if idx < 0:
                break
            matches.append(idx)
            start = idx + 1
        if not matches:
            failed.append({**keep(edit), "old": old, "error": "not found in original"})
            continue
        try:
            occurrence = int(edit.get("occurrence", 1))
        except (TypeError, ValueError):
            occurrence = 1
        if occurrence < 1 or occurrence > len(matches):
            failed.append({**keep(edit), "old": old,
                           "error": f"occurrence {occurrence} out of range ({len(matches)} matches)"})
            continue
        planned.append({**edit, "pos": matches[occurrence - 1], "matches": len(matches)})

    planned.sort(key=lambda e: e["pos"])
    applied: list[dict] = []
    cursor = 0
    output_parts: list[str] = []
    for edit in planned:
        pos = edit["pos"]
        if pos < cursor:
            failed.append({**keep(edit), "old": edit.get("old", ""), "error": "overlapping edit skipped"})
            continue
        old = edit["old"]
        new = edit.get("new", "")
        output_parts.append(text[cursor:pos])
        output_parts.append(new)
        entry = {
            "id": edit.get("id", ""),
            "type": edit.get("type", ""),
            "old": old,
            "new": new,
            "reason": edit.get("reason", ""),
            "occurrence": edit.get("occurrence", 1),
            "offset": pos,
            "paragraph": paragraph_of(text, pos),
            "line": line_of(text, pos),
            "before_context": text[max(0, pos - 60):pos] + "【" + old + "】" + text[pos + len(old):pos + len(old) + 60],
            "after_context": text[max(0, pos - 60):pos] + "【" + new + "】" + text[pos + len(old):pos + len(old) + 60],
        }
        if edit.get("allow_change"):
            entry["allow_change"] = edit["allow_change"]
            if edit.get("allow_reason"):
                entry["allow_reason"] = edit["allow_reason"]
        applied.append(entry)
        cursor = pos + len(old)
    output_parts.append(text[cursor:])
    polished = "".join(output_parts)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(polished, encoding="utf-8")

    changelog = {
        "original": args.original.name,
        "output": args.output.name,
        "requested": len(edits),
        "applied": len(applied),
        "failed": len(failed),
        "by_type": {},
        "changes": applied,
        "failures": failed,
    }
    for entry in applied:
        label = entry.get("type") or "未标注"
        changelog["by_type"][label] = changelog["by_type"].get(label, 0) + 1

    if args.guard:
        guard_script = Path(__file__).resolve().with_name("guard_edits.py")
        cmd = [sys.executable, str(guard_script), "--original", str(args.original),
               "--edits", str(args.edits), "-o", str(args.guard)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode not in (0, 1):
            print(proc.stdout, proc.stderr, file=sys.stderr)
        try:
            guard = json.loads(args.guard.read_text(encoding="utf-8"))
            changelog["guard"] = guard.get("summary", {})
        except (OSError, json.JSONDecodeError):
            changelog["guard"] = {"error": "guard report unreadable"}

    if args.changelog:
        args.changelog.parent.mkdir(parents=True, exist_ok=True)
        args.changelog.write_text(json.dumps(changelog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Applied {len(applied)}/{len(edits)} edits -> {args.output}")
    if changelog.get("guard", {}).get("FAIL"):
        print(f"WARNING: guard reports {changelog['guard']['FAIL']} FAIL "
              f"({changelog['guard'].get('by_class', {})}); review before marking success.",
              file=sys.stderr)

    if args.recheck:
        analyzer = Path(__file__).resolve().with_name("analyze_style.py")
        report = args.output.with_name("polished_report.json")
        subprocess.run([sys.executable, str(analyzer), str(args.output), "-o", str(report)], check=True)
        print(f"Recheck report -> {report}")


if __name__ == "__main__":
    main()
