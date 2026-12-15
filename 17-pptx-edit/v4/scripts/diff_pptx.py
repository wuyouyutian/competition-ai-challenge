#!/usr/bin/env python3
"""逐页 diff：按 slideN.xml 的 sha 判变更，输出文本级段落差异。"""
from __future__ import annotations
import re, zipfile, io
from version_store import slide_shas, master_shas


def paragraphs(xml: str) -> list[str]:
    out = []
    for p in re.findall(r"<a:p>.*?</a:p>", xml, re.S):
        out.append("".join(re.findall(r"<a:t>([^<]*)</a:t>", p)))
    return [x for x in out if x]


def text_diff(old: str, new: str) -> dict:
    a, b = paragraphs(old), paragraphs(new)
    added = [x for x in b if x not in a]
    removed = [x for x in a if x not in b]
    changed = min(len(added), len(removed))
    return {"added": added, "removed": removed, "changed": changed,
            "before": len(a), "after": len(b)}


def diff_decks(old: bytes, new: bytes, declared_pages: list[int]) -> dict:
    o, n = slide_shas(old), slide_shas(new)
    changed, unchanged = [], []
    for name in sorted(set(o) | set(n)):
        if name not in o:
            changed.append(name)
        elif name not in n:
            changed.append(name)
        elif o[name] != n[name]:
            changed.append(name)
        else:
            unchanged.append(name)
    changed_pages = sorted(int(re.search(r"slide(\d+)\.xml$", x).group(1)) for x in changed)
    violations = [p for p in changed_pages if p not in set(declared_pages)]
    master_before, master_after = master_shas(old), master_shas(new)
    master_changed = sorted(k for k in set(master_before) | set(master_after)
                            if master_before.get(k) != master_after.get(k))
    details = []
    with zipfile.ZipFile(io.BytesIO(old)) as zo, zipfile.ZipFile(io.BytesIO(new)) as zn:
        for name in changed:
            if name in zo.namelist() and name in zn.namelist():
                d = text_diff(zo.read(name).decode("utf-8"), zn.read(name).decode("utf-8"))
                details.append({"slide": name, **d})
    return {"changed": changed, "changed_pages": changed_pages, "unchanged": unchanged,
            "undeclared_changes": violations, "master_changed": master_changed,
            "text_changes": details,
            "added": [x for x in changed if x not in o],
            "removed": [x for x in changed if x not in n]}
