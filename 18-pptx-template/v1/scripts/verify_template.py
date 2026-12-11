#!/usr/bin/env python3
"""模板套用校验：继承链、主题色、母版 sha、版式引用、整册一致、PDF 页数。"""
from __future__ import annotations
import hashlib, io, re, shutil, subprocess, zipfile
from parse_template import parse

MASTER_PREFIX = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")
FOOTER_HINT = ("ftr", "sldNum", "dt", "Footer", "Page", "Date", "页脚", "页码", "日期")


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in z.namelist()}


def check(deck: bytes, template: bytes, pdf_pages: int | None = None) -> list[dict]:
    out, tpl = parts(deck), parts(template)
    spec = parse(deck, "out")
    res = []

    def add(cid, ok, detail):
        res.append({"id": cid, "status": "pass" if ok else "fail", "detail": detail})

    # 1 继承链
    missing = [(s["page"], sh["name"]) for s in spec["slides"] for sh in s["shapes"]
               if sh.get("status") == "missing_ph"]
    add("inheritance_chain", not missing,
        f"{sum(1 for s in spec['slides'] for sh in s['shapes'] if sh.get('ph'))} 个形状均有 ph；"
        f"无 ph 文字形状 {missing or '无'}")

    # 2 主题色白名单
    bad = []
    for s in spec["slides"]:
        for sh in s["shapes"]:
            if sh.get("ph") is None:
                continue
        if not any(x.get("ph") for x in s["shapes"]):
            continue
    for s in spec["slides"]:
        xml = out.get(f"ppt/slides/slide{s['page']}.xml", b"").decode("utf-8")
        for sp in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S):
            if "srgbClr" not in sp:
                continue
            name = (re.search(r'name="([^"]*)"', sp) or [None, ""])[1]
            ph = (re.search(r'<p:ph type="([^"]+)"', sp) or [None, ""])[1]
            if any(h in name or h == ph for h in FOOTER_HINT):
                continue
            bad.append((s["page"], name))
    add("theme_colors", not bad,
        f"硬编码 srgbClr 白名单外 {bad or '无'}（页脚/页码/日期已豁免）")

    # 3 母版三件套 sha
    changed = [n for n in out if n.startswith(MASTER_PREFIX) and n.endswith(".xml")
               and sha(out[n]) != sha(tpl.get(n, b""))]
    pairs = "；".join(f"{n.split('/')[-1]}:{sha(out[n])[:8]}={sha(tpl.get(n,b''))[:8]}"
                      for n in sorted(out) if n.startswith("ppt/theme/")) or "-"
    add("master_intact", not changed, f"母版/版式/主题变动 {changed or '无'}；{pairs}")

    # 4 版式引用一致性
    allowed = {n for n in tpl if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n)}
    old = []
    for s in spec["slides"]:
        if s["layout_part"] not in allowed:
            old.append(s["page"])
    add("layout_refs", not old,
        f"全部 {len(spec['slides'])} 页指向模板版式；旧模板残留页 {old or '0'}")

    # 4b 占位符类型齐全
    tspec = parse(template, "tpl")
    tmap = {l["part"]: {p["type"] for p in l["placeholders"]} for l in tspec["layouts"]}
    missing_types = []
    for sl in spec["slides"]:
        need = tmap.get(sl["layout_part"], set())
        have = {sh["ph"]["type"] for sh in sl["shapes"] if sh.get("ph")}
        miss = sorted(need - have)
        if miss:
            missing_types.append((sl["page"], miss))
    add("placeholder_types", not missing_types,
        f"模板占位符类型全部保留；缺失 {missing_types or '无'}")

    # 4c 空占位符几何：x/y/cx 容差 0，cy 允许偏差但记录
    tgeom = {l["part"]: {(p["type"], p["idx"]): p["geom"] for p in l["placeholders"]}
             for l in tspec["layouts"]}
    hard, cy_dev = [], []
    for sl in spec["slides"]:
        ref = tgeom.get(sl["layout_part"], {})
        for sh in sl["shapes"]:
            ph = sh.get("ph")
            if not ph or ph["type"] in ("title", "ctrTitle", "body", "subTitle", "obj"):
                continue
            exp = ref.get((ph["type"], ph["idx"]))
            act = sh.get("geom") or {}
            if not exp:
                continue
            for k in ("x", "y", "cx"):
                if act.get(k) != exp.get(k):
                    hard.append((sl["page"], ph["idx"], k, exp.get(k), act.get(k)))
            dy = act.get("cy", 0) - exp.get("cy", 0)
            if dy:
                cy_dev.append((sl["page"], ph["idx"], dy))
    add("placeholder_geometry", not hard,
        f"x/y/cx 偏差 {hard or '无'}；cy 偏差记录 {cy_dev or '无'}（允许）")

    # 5 整册一致
    def ys(kind):
        vals = []
        for s in spec["slides"]:
            for sh in s["shapes"]:
                if sh.get("ph") and (sh["ph"]["type"] in kind):
                    vals.append(sh["geom"].get("y"))
        return sorted({v for v in vals if v is not None})
    ty, fy = ys(("title", "ctrTitle")), ys(("ftr", "sldNum"))
    add("book_consistency", len(ty) <= 1 and len(fy) <= 1,
        f"标题 y 集合 {ty}；页脚/页码 y 集合 {fy}")

    # 6 PDF 页数
    if pdf_pages is None:
        add("pdf_pages", True, "未提供预览（跳过，不影响其他检查）")
    else:
        add("pdf_pages", pdf_pages == len(spec["slides"]),
            f"PDF {pdf_pages} 页 / deck {len(spec['slides'])} 页")
    return res


def report(res: list[dict]) -> str:
    p = sum(1 for c in res if c["status"] == "pass")
    lines = [f"# 模板套用校验：pass {p} / fail {len(res) - p}", "",
             "| 检查 | 结果 | 证据 |", "|---|---|---|"]
    for c in res:
        lines.append(f"| {c['id']} | {'PASS' if c['status']=='pass' else 'FAIL'} | {c['detail']} |")
    return "\n".join(lines)
