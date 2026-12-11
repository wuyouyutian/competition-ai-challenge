#!/usr/bin/env python3
"""四条版本判据，每条给出可读证据。"""
from __future__ import annotations
import hashlib, json, os
from diff_pptx import diff_decks
from version_store import deck_of, load_manifest, sha_bytes


def check_edit(workdir: str, before: int, after: int) -> list[dict]:
    m = load_manifest(workdir)
    ent = next(x for x in m["versions"] if x["version"] == after)
    old, new = deck_of(workdir, before), deck_of(workdir, after)
    d = diff_decks(old, new, ent["declared_pages"])
    ev_master = "；".join(f"{k}: {v[:10]}→{_master_after(new, k)[:10]}"
                          for k, v in sorted(ent["masters"].items())[:3])
    return [
        {"id": "declared_only", "status": "pass" if not d["undeclared_changes"] else "fail",
         "detail": f"变更页 {d['changed_pages']}；声明页 {sorted(ent['declared_pages'])}；"
                   f"未声明变更 {d['undeclared_changes'] or '无'}"},
        {"id": "master_intact", "status": "pass" if not d["master_changed"] else "fail",
         "detail": f"母版/版式/主题 sha 对比：{ev_master}"},
    ]


def _master_after(deck: bytes, name: str) -> str:
    from version_store import zip_parts
    return sha_bytes(zip_parts(deck)[name])


def check_rollback(workdir: str, version: int, restored: bytes) -> dict:
    m = load_manifest(workdir)
    ent = next(x for x in m["versions"] if x["version"] == version)
    actual = sha_bytes(restored)
    return {"id": "rollback_sha", "status": "pass" if actual == ent["sha"] else "fail",
            "detail": f"v{version} 期望 sha {ent['sha'][:16]}…，实际 {actual[:16]}…"}


def check_delivery(workdir: str) -> dict:
    m = load_manifest(workdir)
    flagged = [x["version"] for x in m["versions"] if x.get("is_delivery")]
    ok = m.get("delivery") in flagged and len(flagged) == 1
    return {"id": "delivery_unique", "status": "pass" if ok else "fail",
            "detail": f"manifest.delivery={m.get('delivery')}；标记为交付版的版本 {flagged}"}


def report(checks: list[dict]) -> str:
    p = sum(1 for c in checks if c["status"] == "pass")
    lines = [f"# 版本校验：pass {p} / fail {len(checks) - p}", "",
             "| 判据 | 结果 | 证据 |", "|---|---|---|"]
    for c in checks:
        lines.append(f"| {c['id']} | {'PASS' if c['status']=='pass' else 'FAIL'} | {c['detail']} |")
    return "\n".join(lines)
