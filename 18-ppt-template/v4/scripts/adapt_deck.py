#!/usr/bin/env python3
"""Adapt an existing deck to a new template while preserving notes and image relationships."""
from __future__ import annotations
import io, re, zipfile
from pathlib import Path
import build_v2

def _parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in z.namelist()}

def _rels(parts: dict[str, bytes], part: str) -> dict[str, str]:
    import posixpath
    d, f = posixpath.split(part)
    rp = posixpath.join(d, "_rels", f + ".rels")
    if rp not in parts:
        return {}
    out = {}
    for m in re.finditer(r'<Relationship\b([^>]*)/>', parts[rp].decode("utf-8")):
        a = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        out[a.get("Id", "")] = posixpath.normpath(posixpath.join(d, a.get("Target", "")))
    return out

def read_deck(old: bytes) -> list[dict]:
    parts = _parts(old)
    nums = sorted(int(m.group(1)) for n in parts for m in [re.search(r"ppt/slides/slide(\d+)\.xml$", n)] if m)
    pages = []
    for num in nums:
        name = f"ppt/slides/slide{num}.xml"
        xml = parts[name].decode("utf-8")
        texts = []
        for sp in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S):
            t = "".join(re.findall(r"<a:t>([^<]*)</a:t>", sp)).strip()
            if t:
                texts.append(t)
        rel = _rels(parts, name)
        notes = ""
        images = []
        for rid, path in rel.items():
            if "notesSlide" in path and path in parts:
                nx = parts[path].decode("utf-8")
                notes = "".join(re.findall(r"<a:t>([^<]*)</a:t>", nx)).strip()
            if path.startswith("ppt/media/") and path in parts:
                images.append({"asset_id": f"old-p{num}-{len(images)+1}", "bytes": parts[path],
                               "part": path, "source_locator": f"old-slide:{num}"})
        unsupported = {
            "tables": len(re.findall(r"<a:tbl>", xml)),
            "charts": len(re.findall(r"<c:chart\b", xml)),
        }
        pages.append({"page": num, "title": texts[0] if texts else f"第 {num} 页",
                      "body": texts[1:], "notes": notes, "images": images,
                      "role": "result" if images else "method",
                      "old_unsupported": unsupported})
    return pages

def adapt(old: bytes, template: bytes) -> tuple[bytes, dict, dict]:
    pages = read_deck(old)
    images = {}
    for p in pages:
        if p["images"]:
            p["asset_id"] = p["images"][0]["asset_id"]
            images[p["asset_id"]] = p["images"][0]["bytes"]
    story = {"constraints": {"slide_limit": len(pages)}, "pages": pages}
    deck, meta = build_v2.build(story, template, images)
    old_assets = sum(len(p["images"]) for p in pages)
    dropped = []
    for p in pages:
        if p["images"] and p["page"] not in meta.get("picture_pages", []):
            dropped.append({"page": p["page"], "count": len(p["images"]),
                            "reason": "template has no usable picture placeholder"})
        elif len(p["images"]) > 1:
            dropped.append({"page": p["page"], "count": len(p["images"]) - 1,
                            "reason": "only the first image is bound to the page picture placeholder"})
        u = p.get("old_unsupported", {})
        if u.get("tables"):
            dropped.append({"page": p["page"], "count": u["tables"],
                            "reason": "old table XML detected; not reconstructed by adaptation"})
        if u.get("charts"):
            dropped.append({"page": p["page"], "count": u["charts"],
                            "reason": "old chart XML detected; native chart is out of scope"})
    meta["old_pages"] = len(pages)
    meta["old_assets"] = old_assets
    meta["old_notes"] = sum(1 for p in pages if p["notes"])
    meta["dropped_content"] = dropped
    return deck, meta, {"pages": len(pages), "notes": meta["old_notes"], "assets": old_assets,
                        "dropped": dropped}

def main() -> int:
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True); ap.add_argument("--template", required=True)
    ap.add_argument("--out", required=True); ap.add_argument("--meta", default="")
    a = ap.parse_args()
    deck, meta, summary = adapt(Path(a.old).read_bytes(), Path(a.template).read_bytes())
    Path(a.out).write_bytes(deck)
    if a.meta:
        Path(a.meta).write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
