#!/usr/bin/env python3
"""版本层：每次编辑一个快照，记录逐页 sha、母版 sha、操作与交付标记。"""
from __future__ import annotations
import hashlib, json, os, shutil, zipfile

MASTER_PREFIX = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def zip_parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(__import__("io").BytesIO(data)) as z:
        return {n: z.read(n) for n in sorted(z.namelist())}


def slide_shas(data: bytes) -> dict[str, str]:
    return {n: sha_bytes(v) for n, v in zip_parts(data).items()
            if n.startswith("ppt/slides/slide") and n.endswith(".xml")}


def master_shas(data: bytes) -> dict[str, str]:
    return {n: sha_bytes(v) for n, v in zip_parts(data).items()
            if n.startswith(MASTER_PREFIX) and n.endswith(".xml")}


def manifest_path(workdir: str) -> str:
    return os.path.join(workdir, "manifest.json")


def load_manifest(workdir: str) -> dict:
    p = manifest_path(workdir)
    if not os.path.exists(p):
        return {"versions": [], "latest": None, "delivery": None}
    return json.load(open(p, encoding="utf-8"))


def save_manifest(workdir: str, m: dict) -> None:
    json.dump(m, open(manifest_path(workdir), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)


def snapshot(workdir: str, deck: bytes, operation: str, intent: str,
             declared_pages: list[int], is_delivery: bool = False) -> dict:
    m = load_manifest(workdir)
    v = len(m["versions"]) + 1
    d = os.path.join(workdir, "versions", f"v{v}")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "deck.pptx"), "wb").write(deck)
    entry = {"version": v, "sha": sha_bytes(deck), "slides": slide_shas(deck),
             "masters": master_shas(deck), "operation": operation, "intent": intent,
             "declared_pages": sorted(declared_pages), "is_delivery": is_delivery}
    m["versions"].append(entry)
    m["latest"] = v
    if is_delivery:
        m["delivery"] = v
    save_manifest(workdir, m)
    return entry


def deck_of(workdir: str, version: int) -> bytes:
    return open(os.path.join(workdir, "versions", f"v{version}", "deck.pptx"), "rb").read()


def rollback(workdir: str, version: int) -> tuple[bytes, bool]:
    m = load_manifest(workdir)
    entry = next((x for x in m["versions"] if x["version"] == version), None)
    if not entry:
        raise KeyError(f"版本 v{version} 不存在")
    data = deck_of(workdir, version)
    ok = sha_bytes(data) == entry["sha"]
    snap = snapshot(workdir, data, f"rollback v{version}", f"回到 v{version}", [], False)
    return data, ok


def mark_delivery(workdir: str, version: int) -> dict:
    m = load_manifest(workdir)
    for x in m["versions"]:
        x["is_delivery"] = x["version"] == version
    m["delivery"] = version
    m["latest"] = version
    save_manifest(workdir, m)
    return next(x for x in m["versions"] if x["version"] == version)
