#!/usr/bin/env python3
"""Inspect slide -> layout -> master relationships and placeholder use."""
from __future__ import annotations
import io, posixpath, re, zipfile

PH_RE = re.compile(r'<p:ph\b([^>]*)/?>')

def _parts(deck: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        return {n: z.read(n) for n in z.namelist()}

def _rels(parts: dict[str, bytes], part: str) -> dict[str, str]:
    d, f = posixpath.split(part)
    name = posixpath.join(d, "_rels", f + ".rels")
    if name not in parts:
        return {}
    out = {}
    for m in re.finditer(r'<Relationship\b([^>]*)/>', parts[name].decode("utf-8")):
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        out[attrs.get("Id", "")] = posixpath.normpath(posixpath.join(d, attrs.get("Target", "")))
    return out

def _phs(xml: str) -> list[dict]:
    out = []
    for m in PH_RE.finditer(xml):
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        out.append({"type": attrs.get("type", "body"), "idx": int(attrs.get("idx", 0))})
    return out

def inspect(deck: bytes) -> dict:
    parts = _parts(deck)
    slides = sorted((int(m.group(1)), n) for n in parts for m in [re.search(r"ppt/slides/slide(\d+)\.xml$", n)] if m)
    rows = []
    for num, name in slides:
        rel = _rels(parts, name)
        layout = next((v for k, v in rel.items() if "slideLayout" in v), "")
        lrel = _rels(parts, layout) if layout else {}
        master = next((v for k, v in lrel.items() if "slideMaster" in v), "")
        lx = parts[layout].decode("utf-8") if layout in parts else ""
        sx = parts[name].decode("utf-8")
        lp, sp = _phs(lx), _phs(sx)
        rows.append({"slide": num, "layout": layout, "master": master,
                     "layout_placeholders": lp, "slide_placeholders": sp,
                     "title_used": any(p["type"] in ("title", "ctrTitle") for p in sp),
                     "body_used": any(p["type"] in ("body", "subTitle", "obj") for p in sp),
                     "picture_used": any(p["type"] == "pic" for p in sp)})
    return {"slides": rows, "slide_count": len(rows)}

def assert_template(deck: bytes) -> dict:
    info = inspect(deck)
    conflicts = []
    for r in info["slides"]:
        if not r["layout"] or not r["master"]:
            conflicts.append({"page": r["slide"], "reason": "slide->layout->master 链不完整"})
        if not r["title_used"]:
            conflicts.append({"page": r["slide"], "reason": "title placeholder 未使用"})
        if not r["body_used"]:
            conflicts.append({"page": r["slide"], "reason": "body placeholder 未使用"})
    return {"status": "PASS" if not conflicts else "FAIL", "conflicts": conflicts, **info}

def main() -> int:
    import argparse, json, sys
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True); ap.add_argument("--out", default="")
    a = ap.parse_args()
    d = open(a.deck, "rb").read()
    info = assert_template(d)
    text = json.dumps(info, ensure_ascii=False, indent=1)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    print(text[:1200])
    return 0 if info["status"] == "PASS" else 1

if __name__ == "__main__":
    sys.exit(main())
