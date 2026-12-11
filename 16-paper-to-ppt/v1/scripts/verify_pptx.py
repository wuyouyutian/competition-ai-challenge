#!/usr/bin/env python3
"""pptx 自检：包完整性、XML 可解析、引用存在、字号、配色、确定性。"""
from __future__ import annotations
import hashlib
import io
import re
import zipfile
from xml.etree import ElementTree as ET


def jaccard(a: str, b: str) -> float:
    sa, sb = set(a), set(b)
    return len(sa & sb) / max(1, len(sa | sb))


def check(data: bytes, storyline: dict, paper: dict, source: str,
          spec: dict, data2: bytes | None = None) -> list[dict]:
    chk = []

    def add(cid, group, ok, detail):
        chk.append({"id": cid, "group": group, "status": "pass" if ok else "fail", "detail": detail})

    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        bad = z.testzip()
        names = sorted(z.namelist())
        add("zip_ok", "包", bad is None, f"{len(names)} 个 part，CRC {'正常' if bad is None else bad}")
    except Exception as exc:
        add("zip_ok", "包", False, str(exc)[:120])
        return chk

    parse_bad = []
    for n in names:
        if n.endswith((".xml", ".rels")):
            try:
                ET.fromstring(z.read(n))
            except Exception:
                parse_bad.append(n)
    add("xml_parsable", "包", not parse_bad, "全部 XML 可解析" if not parse_bad else f"异常 {parse_bad}")

    slides = [n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)]
    add("slide_count", "结构", len(slides) == storyline["page_count"],
        f"{len(slides)} 页 / 预期 {storyline['page_count']} 页")

    figs = {f"F{f['id']}" for f in paper["figures"]}
    tabs = {f"T{t['id']}" for t in paper["tables"]}
    secs = {f"S{x['line']}" for x in paper["sections"]}
    bad_refs = []
    for p in storyline["pages"]:
        for r in p["evidence_refs"]:
            pool = figs if r["type"] == "figure" else tabs if r["type"] == "table" else secs
            if r["id"] not in pool:
                bad_refs.append(r["id"])
    add("refs_exist", "引用", not bad_refs, "图/表编号均存在" if not bad_refs else f"不存在 {bad_refs}")

    bad_claim = [p["page"] for p in storyline["pages"] if p["claim"] not in source]
    add("claim_verbatim", "引用", not bad_claim, "主张逐字可查" if not bad_claim else f"非原文 {bad_claim}")

    # 正文字号下限 14 pt；页脚引用行不参与（属元数据，另行检查可读性）
    sizes = []
    for n in slides:
        xml = z.read(n).decode("utf-8")
        for sp in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S):
            if 'name="Footer' in sp:
                continue
            sizes += [int(x) for x in re.findall(r'sz="(\d+)"', sp)]
    add("font_min", "版式", bool(sizes) and min(sizes) >= 1400,
        f"正文最小字号 {min(sizes)/100 if sizes else 0} pt（下限 14）")

    slide_xml = "".join(z.read(n).decode("utf-8") for n in slides)
    add("colors_spec", "版式", spec["colors"]["primary"] in slide_xml and spec["colors"]["text"] in slide_xml,
        "标题/正文字色与 spec 一致")

    notes = sorted(n for n in names if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n))
    missing_notes = len(notes) < storyline["page_count"]
    dup, empty = [], []
    for n in notes:
        idx = int(re.search(r"notesSlide(\d+)\.xml$", n).group(1))
        text = "".join(re.findall(r"<a:t>([^<]*)</a:t>", z.read(n).decode("utf-8")))
        page = next((p for p in storyline["pages"] if p["page"] == idx), None)
        if not text.strip():
            empty.append(idx)
            continue
        if page:
            body = page["title"] + "".join(page["bullets"])
            if jaccard(text, body) > 0.6:
                dup.append((idx, round(jaccard(text, body), 2)))
    add("notes_present", "备注", not missing_notes,
        f"{len(notes)} 份备注 / {storyline['page_count']} 页")
    add("notes_not_duplicate", "备注", not dup and not empty,
        f"Jaccard 均 ≤0.6（重复 {dup}）" if dup or empty else "备注未复述正文，Jaccard ≤0.6")

    if data2 is not None:
        add("byte_identical", "确定性", hashlib.sha256(data).hexdigest() == hashlib.sha256(data2).hexdigest(),
            "两次生成字节一致" if data == data2 else "两次生成不一致")
    return chk


def report(chk: list[dict]) -> str:
    p = sum(1 for c in chk if c["status"] == "pass")
    f = len(chk) - p
    lines = [f"结论：pass {p} / fail {f}", "", "| 检查 | 分组 | 结果 | 说明 |", "|---|---|---|---|"]
    for c in chk:
        lines.append(f"| {c['id']} | {c['group']} | {'PASS' if c['status']=='pass' else 'FAIL'} | {c['detail']} |")
    return "\n".join(lines)
