#!/usr/bin/env python3
"""Deck checks: package, 6–12 pages, real refs, claim↔ref support, notes."""
from __future__ import annotations
import hashlib
import io
import re
import zipfile
from xml.etree import ElementTree as ET

from evidence import supports_claim


def jaccard(a: str, b: str) -> float:
    sa, sb = set(a), set(b)
    return len(sa & sb) / max(1, len(sa | sb))


def check(data: bytes, storyline: dict, paper: dict, source: str,
          profile: dict | None = None, data2: bytes | None = None) -> list[dict]:
    chk = []

    def add(cid, group, ok, detail):
        chk.append({"id": cid, "group": group,
                    "status": "pass" if ok else "fail", "detail": detail})

    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        bad = z.testzip()
        names = sorted(z.namelist())
        add("zip_ok", "包", bad is None, f"{len(names)} part，CRC {'正常' if bad is None else bad}")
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
    add("xml_parsable", "包", not parse_bad,
        "全部 XML 可解析" if not parse_bad else f"异常 {parse_bad}")

    slides = [n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)]
    add("slide_count", "结构", len(slides) == storyline["page_count"],
        f"{len(slides)} 页 / 预期 {storyline['page_count']} 页")
    limit = storyline.get("slide_limit")
    min_pages = min(6, int(limit)) if limit and int(limit) > 0 else 6
    max_pages = int(limit) if limit and int(limit) > 0 else 12
    add("page_count_range", "结构", min_pages <= storyline["page_count"] <= max_pages,
        f"{storyline['page_count']} 页（要求 {min_pages}–{max_pages}）")

    figs = {f"F{f['id']}" for f in paper.get("figures", [])}
    tabs = {f"T{t['id']}" for t in paper.get("tables", [])}
    secs = {f"S{x['line']}" for x in paper.get("sections", [])}
    bad_refs = []
    for p in storyline["pages"]:
        for r in p.get("evidence_refs", []):
            pool = figs if r.get("type") == "figure" else tabs if r.get("type") == "table" else secs
            if r.get("id") not in pool:
                bad_refs.append(f"p{p['page']}:{r.get('id')}")
    add("refs_exist", "引用", not bad_refs,
        "图/表/章节编号均存在" if not bad_refs else f"不存在的引用 {bad_refs}")

    # This is the C-gate check: existence alone is not enough; every ref must
    # support the page claim by section, caption overlap, or same-section locality.
    unsupported = []
    ref_count = 0
    for p in storyline["pages"]:
        if not p.get("evidence_refs"):
            unsupported.append(f"p{p['page']}:no_refs")
        for r in p.get("evidence_refs", []):
            ref_count += 1
            ok, score, how = supports_claim(p["claim"], p["claim_line"], r, paper)
            if not ok:
                unsupported.append(f"p{p['page']}:{r.get('id')}({how},score={score:g})")
    add("refs_support_claim", "引用", not unsupported,
        f"{ref_count} 条引用均有章节/标题/邻接支持"
        if not unsupported else f"引用错位或无支持 {unsupported}")

    bad_claim = [p["page"] for p in storyline["pages"] if p["claim"] not in source]
    add("claim_verbatim", "引用", not bad_claim,
        "主张逐字可查" if not bad_claim else f"非原文 {bad_claim}")

    notes = sorted(n for n in names if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n))
    missing = len(notes) < storyline["page_count"]
    dup, empty = [], []
    for n in notes:
        idx = int(re.search(r"notesSlide(\d+)\.xml$", n).group(1))
        text = "".join(re.findall(r"<a:t>([^<]*)</a:t>", z.read(n).decode("utf-8")))
        page = next((p for p in storyline["pages"] if p["page"] == idx), None)
        if not text.strip():
            empty.append(idx)
            continue
        if page:
            body = page["title"] + "".join(page.get("bullets", []))
            if jaccard(text, body) > 0.6:
                dup.append((idx, round(jaccard(text, body), 2)))
    add("notes_present", "备注", not missing, f"{len(notes)} 份备注 / {storyline['page_count']} 页")
    add("notes_not_duplicate", "备注", not dup and not empty,
        "备注未复述正文，Jaccard ≤0.6" if not dup and not empty
        else f"重复 {dup} 空 {empty}")

    if profile is not None:
        tmpl_ok = True
        detail = []
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zz:
                all_slides = [n for n in zz.namelist()
                              if re.match(r"ppt/slides/slide\d+\.xml$", n)]
                for n in all_slides:
                    xml = zz.read(n).decode("utf-8")
                    if "p:ph" not in xml:
                        tmpl_ok = False
                        detail.append(f"{n}:no_placeholder")
        except Exception as exc:
            tmpl_ok = False
            detail.append(str(exc)[:100])
        add("template_placeholders", "模板", tmpl_ok,
            "幻灯片均保留模板占位符" if tmpl_ok else f"占位符异常 {detail}")

    if data2 is not None:
        add("byte_identical", "确定性",
            hashlib.sha256(data).hexdigest() == hashlib.sha256(data2).hexdigest(),
            "两次生成字节一致" if data == data2 else "两次生成不一致")
    return chk


def report(chk: list[dict]) -> str:
    p = sum(1 for c in chk if c["status"] == "pass")
    f = len(chk) - p
    lines = [f"结论：pass {p} / fail {f}", "", "| 检查 | 分组 | 结果 | 说明 |", "|---|---|---|---|"]
    for c in chk:
        lines.append(f"| {c['id']} | {c['group']} | {'PASS' if c['status'] == 'pass' else 'FAIL'} | {c['detail']} |")
    return "\n".join(lines)


def main() -> int:
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--storyline", required=True)
    ap.add_argument("--paper", required=True)
    ap.add_argument("--source", required=True)
    a = ap.parse_args()
    data = open(a.deck, "rb").read()
    s = json.load(open(a.storyline, encoding="utf-8"))
    p = json.load(open(a.paper, encoding="utf-8"))
    src = open(a.source, encoding="utf-8").read()
    chk = check(data, s, p, src)
    print(report(chk))
    return 0 if all(c["status"] == "pass" for c in chk) else 1


if __name__ == "__main__":
    raise SystemExit(main())
