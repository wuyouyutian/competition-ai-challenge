"""稳定的句子切分与文本小工具。"""
from __future__ import annotations
import hashlib, re

ABBR = {"fig.", "figs.", "et al.", "e.g.", "i.e.", "vs.", "dr.", "no.", "approx.", "ref."}


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    out, buf = [], ""
    i = 0
    while i < len(text):
        ch = text[i]
        buf += ch
        if ch in "。！？":
            out.append(buf.strip()); buf = ""; i += 1; continue
        if ch in ".!?":
            nxt = text[i + 1] if i + 1 < len(text) else " "
            prev = buf.lower()
            if ch == "." and (nxt.isdigit() or any(prev.endswith(a) for a in ABBR)):
                i += 1; continue
            if nxt.isspace() or i + 1 == len(text):
                out.append(buf.strip()); buf = ""; i += 1; continue
        if ch == "；":
            out.append(buf.strip()); buf = ""; i += 1; continue
        i += 1
    if buf.strip():
        out.append(buf.strip())
    return [s for s in out if s]


def norm(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def stable_id(prefix: str, text: str, locator: str = "") -> str:
    h = hashlib.sha1((norm(text) + "|" + locator).encode("utf-8")).hexdigest()[:10]
    return f"{prefix}:{h}"
