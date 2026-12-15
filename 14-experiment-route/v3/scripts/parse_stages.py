#!/usr/bin/env python3
"""Parse a technical-route section into stages with source spans.

Only explicit stage headings and labelled fields are accepted.  A generic
numbered step is *not* a stage; this keeps a pure step-flow case from being
misrepresented as a route.
"""
from __future__ import annotations

import re

from source_contract import attach_source_hash
from typing import Any

STAGE_HEAD = re.compile(
    r"^\s*(?:阶段|Phase|Stage)\s*[一二三四五六七八九十\d]+\s*[:：、.\-]?\s*(.*)$",
    re.IGNORECASE,
)
FIELD = re.compile(
    r"^\s*(目标|目的|方法|手段|输入|输出|依赖|前置|里程碑|交付)\s*[:：]\s*(.*)$"
)
FIELDS = {
    "目标": "goal", "目的": "goal", "方法": "methods", "手段": "methods",
    "输入": "inputs", "输出": "outputs", "依赖": "depends_on",
    "前置": "depends_on", "里程碑": "milestone", "交付": "milestone",
}
ROUTE_CUES = ("技术路线", "研究路线", "阶段目标", "里程碑", "workflow", "roadmap")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(" \t;；。")


def _initial_fields() -> dict[str, str]:
    return {v: "" for v in set(FIELDS.values())}


def parse_stages(text: str, case_id: str = "case") -> dict[str, Any]:
    lines = text.splitlines()
    heads: list[tuple[int, str]] = []
    for i, line in enumerate(lines):
        m = STAGE_HEAD.match(line)
        if m:
            heads.append((i, _clean(m.group(1)) or f"阶段 {len(heads) + 1}"))
    if not heads:
        return {"stages": [], "missing": [], "detected": False}

    stages: list[dict[str, Any]] = []
    for n, (start, label) in enumerate(heads, 1):
        end = heads[n][0] if n < len(heads) else len(lines)
        fields = _initial_fields()
        free: list[str] = []
        for i in range(start + 1, end):
            raw = lines[i]
            if not raw.strip():
                continue
            m = FIELD.match(raw)
            if m:
                key = FIELDS[m.group(1)]
                val = _clean(m.group(2))
                fields[key] = (fields[key] + " " + val).strip() if fields[key] else val
            elif not any(FIELD.match(x) for x in [raw]):
                free.append(_clean(raw))
        if not fields["goal"] and free:
            fields["goal"] = free[0]
        if not fields["methods"] and len(free) > 1:
            fields["methods"] = " ".join(free[1:])
        quote = "\n".join(lines[start:end]).strip()
        stages.append({
            "id": f"T{n}", "order": n, "label": label,
            "goal": fields["goal"], "methods": fields["methods"],
            "inputs": fields["inputs"], "outputs": fields["outputs"],
            "depends_on": fields["depends_on"], "milestone": fields["milestone"],
            "evidence": {"line": start + 1, "end_line": end, "quote": quote},
            # strict line+quote contract: quote must be exact substring of one line,
            # while evidence.quote keeps the complete multi-line block.
            "source_span": {"line": start + 1, "quote": lines[start].strip()},
        })

    missing: list[dict[str, str]] = []
    ids = {s["id"] for s in stages}
    for s in stages:
        for field in ("goal", "methods", "outputs"):
            if not s[field]:
                missing.append({"field": f"stage_{field}:{s['id']}",
                                "reason": f"{s['label']} 未写出{field}"})
        if s["depends_on"]:
            for ref in re.findall(r"(?:T|阶段\s*)(\d+)", s["depends_on"]):
                target = f"T{int(ref)}"
                if target not in ids:
                    missing.append({"field": f"stage_dep:{s['id']}",
                                    "reason": f"依赖 {s['depends_on']} 无对应阶段"})
    for s in stages:
        attach_source_hash(s)
        attach_source_hash({"source_span": s.get("evidence", {})})
    detected = bool(stages) or any(c.lower() in text.lower() for c in ROUTE_CUES)
    return {"stages": stages, "missing": missing, "detected": detected}


def main() -> int:
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("material")
    ap.add_argument("--case-id", default="case")
    a = ap.parse_args()
    text = open(a.material, encoding="utf-8").read()
    print(json.dumps(parse_stages(text, a.case_id), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
