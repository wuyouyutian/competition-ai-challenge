#!/usr/bin/env python3
"""规则式编辑指令：压缩 / 拆分 / 换受众 / 加页 / 回退。不调用任何模型。"""
from __future__ import annotations
import re
from edits import compress_body, get_part, rewrite, split_body_bullets

TERM_MAP = {"we show": "结果显示", "we propose": "本项目提出", "our ": "本项目的",
            "we ": "本项目", "我们": "本项目"}


def parse(text: str, story: dict) -> dict:
    t = text.strip()
    m = re.search(r"压缩第\s*(\d+)\s*页", t)
    if m:
        return {"action": "compress", "page": int(m.group(1))}
    m = re.search(r"(方法|第\s*(\d+)\s*页).*?(\d+)\s*条", t)
    if m:
        page = int(m.group(2)) if m.group(2) else _page_of_kind(story, ("approach", "method"))
        return {"action": "split", "page": page, "n": int(m.group(3))}
    if "评审" in t or "受众" in t:
        return {"action": "audience"}
    if "回退" in t:
        m = re.search(r"v(\d+)", t)
        return {"action": "rollback", "version": int(m.group(1)) if m else None}
    if "加页" in t or "插入" in t:
        return {"action": "add_page"}
    return {"action": "unknown", "text": t}


def _page_of_kind(story: dict, kinds) -> int:
    for p in story["pages"]:
        if p["kind"] in kinds:
            return p["page"]
    return 1


def apply(deck: bytes, story: dict, ins: dict, glossary: list[str]) -> dict:
    pages = {p["page"] for p in story["pages"]}
    if ins["action"] in ("compress", "split") and ins["page"] not in pages:
        return {"deck": deck, "declared": [], "error": f"第 {ins['page']} 页不存在"}
    if ins["action"] == "compress":
        name = f"ppt/slides/slide{ins['page']}.xml"
        xml = get_part(deck, name).decode("utf-8")
        out = rewrite(deck, {name: compress_body(xml).encode("utf-8")})
        return {"deck": out, "declared": [ins["page"]],
                "missing_terms": _missing_terms(out, glossary), "term_check": "not_applicable"}
    if ins["action"] == "split":
        name = f"ppt/slides/slide{ins['page']}.xml"
        xml = get_part(deck, name).decode("utf-8")
        out = rewrite(deck, {name: split_body_bullets(xml, ins["n"]).encode("utf-8")})
        return {"deck": out, "declared": [ins["page"]],
                "missing_terms": _missing_terms(out, glossary), "term_check": "not_applicable"}
    if ins["action"] == "audience":
        changes = {}
        for p in story["pages"]:
            name = f"ppt/slides/slide{p['page']}.xml"
            xml = get_part(deck, name).decode("utf-8")
            new = xml
            for a, b in TERM_MAP.items():
                new = new.replace(a, b)
            if new != xml:
                changes[name] = new.encode("utf-8")
        out = rewrite(deck, changes) if changes else deck
        declared = sorted(int(re.search(r"slide(\d+)", k).group(1)) for k in changes)
        return {"deck": out, "declared": declared,
                "missing_terms": _missing_terms(out, glossary), "term_check": "required"}
    return {"deck": deck, "declared": [], "error": f"未支持的动作 {ins['action']}"}


def _missing_terms(deck: bytes, glossary: list[str]) -> list[str]:
    import io, zipfile
    text = ""
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        for n in sorted(z.namelist()):
            if n.startswith("ppt/slides/slide") and n.endswith(".xml"):
                text += z.read(n).decode("utf-8")
    return [g for g in glossary if g not in text]
