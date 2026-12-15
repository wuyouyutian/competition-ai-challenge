#!/usr/bin/env python3
"""Template checks: inheritance, theme, master sha, layout refs, placeholders, fit, notes, images, PDF."""
from __future__ import annotations
import hashlib, io, re, subprocess, zipfile
from pathlib import Path
from parse_template import parse

MASTER_PREFIX = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")
FOOTER_HINT = ("ftr", "sldNum", "dt", "Footer", "Page", "Date", "页脚", "页码", "日期")
TEXT_TYPES = ("title", "ctrTitle", "body", "subTitle", "obj")

def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()

def parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in z.namelist()}

def _bbox_words(pdf: str) -> list[dict]:
    r = subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        return []
    pages = []
    for pm in re.finditer(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', r.stdout, re.S):
        w, h, body = float(pm.group(1)), float(pm.group(2)), pm.group(3)
        words = []
        for wm in re.finditer(r'<word xMin="([\d.-]+)" yMin="([\d.-]+)" xMax="([\d.-]+)" yMax="([\d.-]+)">', body):
            x0, y0, x1, y1 = map(float, wm.groups())
            words.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1})
        pages.append({"width": w, "height": h, "words": words})
    return pages

def _region_bbox(words: list[dict], rect: tuple[float, float, float, float]) -> tuple[float, float, float, float] | None:
    x, y, cx, cy = rect
    hits = [w for w in words if x <= (w["x0"] + w["x1"]) / 2 <= x + cx
            and y <= (w["y0"] + w["y1"]) / 2 <= y + cy]
    if not hits:
        return None
    return (min(w["x0"] for w in hits), min(w["y0"] for w in hits),
            max(w["x1"] for w in hits), max(w["y1"] for w in hits))

def _rect(sh):
    g = sh["geom"]
    return (g["x"] / 12700, g["y"] / 12700, g["cx"] / 12700, g["cy"] / 12700)


def _descr_geoms(sh):
    """Read the container/fit geometry recorded on an actual picture."""
    m = re.search(r"container_geom=(\d+),(\d+),(\d+),(\d+);fit_geom=(\d+),(\d+),(\d+),(\d+)",
                  sh.get("descr") or "")
    if not m:
        return None
    vals = tuple(map(int, m.groups()))
    return vals[:4], vals[4:]


def check(deck: bytes, template: bytes, pdf_pages: int | None = None,
          pdf_path: str | None = None, expected_assets: int = 0) -> list[dict]:
    out, tpl = parts(deck), parts(template)
    spec = parse(deck, "out")
    res = []

    def add(cid, ok, detail):
        res.append({"id": cid, "status": "pass" if ok else "fail", "detail": detail})

    # 1 inheritance chain
    missing = [(s["page"], sh["name"]) for s in spec["slides"] for sh in s["shapes"]
               if sh.get("status") == "missing_ph"]
    add("inheritance_chain", not missing,
        f"{sum(1 for s in spec['slides'] for sh in s['shapes'] if sh.get('ph'))} 个带 ph 形状（含 table/chart 容器）均有 ph；"
        f"无 ph 文字形状 {missing or '无'}")

    # 2 theme colors: only text shapes; free decorations allowed
    bad = []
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
    add("theme_colors", not bad, f"硬编码 srgbClr 白名单外 {bad or '无'}（页脚/页码/日期已豁免）")

    # 3 master/layout/theme sha
    changed = [n for n in out if n.startswith(MASTER_PREFIX) and n.endswith(".xml")
               and sha(out[n]) != sha(tpl.get(n, b""))]
    pairs = "；".join(f"{n.split('/')[-1]}:{sha(out[n])[:8]}={sha(tpl.get(n,b''))[:8]}"
                      for n in sorted(out) if n.startswith("ppt/theme/")) or "-"
    add("master_intact", not changed, f"母版/版式/主题变动 {changed or '无'}；{pairs}")

    # 4 layout refs
    allowed = {n for n in tpl if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n)}
    old = [s["page"] for s in spec["slides"] if s["layout_part"] not in allowed]
    add("layout_refs", not old, f"全部 {len(spec['slides'])} 页指向模板版式；旧模板残留页 {old or '0'}")

    # 5 placeholder types: every type on the selected layout must be present,
    # including pic/tbl/chart; asset_not_supplied is allowed only as an EMPTY object.
    tspec = parse(template, "tpl")
    tmap = {l["part"]: {p["type"] for p in l["placeholders"]} for l in tspec["layouts"]}
    missing_types = []
    for sl in spec["slides"]:
        need = tmap.get(sl["layout_part"], set())
        have = {sh["ph"]["type"] for sh in sl["shapes"] if sh.get("ph")}
        miss = sorted(need - have)
        if miss:
            missing_types.append((sl["page"], miss))
    native_tables = sum(out.get(f"ppt/slides/slide{s['page']}.xml", b"").decode("utf-8").count("<a:tbl>")
                        for s in spec["slides"])
    native_charts = sum(out.get(f"ppt/slides/slide{s['page']}.xml", b"").decode("utf-8").count("<c:chart")
                        for s in spec["slides"])
    add("placeholder_types", not missing_types,
        f"模板占位符类型缺失 {missing_types or '无'}；native_table={native_tables}；native_chart={native_charts}")

    # 6 geometry of non-text placeholders. Empty placeholders must match the
    # layout exactly; an actual picture is checked against its recorded fit box
    # and must remain inside the recorded container.
    tgeom = {l["part"]: {(p["type"], p["idx"]): p["geom"] for p in l["placeholders"]}
             for l in tspec["layouts"]}
    hard, fit_records = [], []
    for sl in spec["slides"]:
        ref = tgeom.get(sl["layout_part"], {})
        for sh in sl["shapes"]:
            ph = sh.get("ph")
            if not ph or ph["type"] in TEXT_TYPES:
                continue
            exp = ref.get((ph["type"], ph["idx"]))
            act = sh.get("geom") or {}
            if not exp:
                continue
            if ph["type"] == "pic":
                dg = _descr_geoms(sh)
                if dg is None:
                    # Empty p:pic placeholder: exact geometry.
                    for k in ("x", "y", "cx", "cy"):
                        if act.get(k) != exp.get(k):
                            hard.append((sl["page"], "pic", ph["idx"], k, exp.get(k), act.get(k)))
                    continue
                container, fit = dg
                fit_records.append((sl["page"], ph["idx"], container, fit))
                exp_tuple = (exp["x"], exp["y"], exp["cx"], exp["cy"])
                if tuple(container) != exp_tuple:
                    hard.append((sl["page"], "pic", ph["idx"], "container_geom", exp_tuple, container))
                for k, ev, av in zip(("x", "y", "cx", "cy"), fit, (act.get("x"), act.get("y"), act.get("cx"), act.get("cy"))):
                    if av != ev:
                        hard.append((sl["page"], "pic", ph["idx"], "fit_" + k, ev, av))
                x, y, cx, cy = container
                ox, oy, ncx, ncy = fit
                if not (ox >= x and oy >= y and ox + ncx <= x + cx and oy + ncy <= y + cy):
                    hard.append((sl["page"], "pic", ph["idx"], "outside_container", container, fit))
                continue
            for k in ("x", "y", "cx", "cy"):
                if act.get(k) != exp.get(k):
                    hard.append((sl["page"], ph["type"], ph["idx"], k, exp.get(k), act.get(k)))
    add("placeholder_geometry", not hard,
        f"几何偏差 {hard or '无'}；p:pic fit 记录 {fit_records or '无'}")

    # 7 book consistency
    def ys(kind):
        vals = []
        for s in spec["slides"]:
            for sh in s["shapes"]:
                if sh.get("ph") and sh["ph"]["type"] in kind:
                    vals.append(sh["geom"].get("y"))
        return sorted({v for v in vals if v is not None})
    ty, by = ys(("title", "ctrTitle")), ys(("body", "subTitle", "obj"))
    add("book_consistency", len(ty) == 1 and len(by) <= 2,
        f"标题 y 集合 {ty}；正文 y 集合 {by}（Title Slide 与 Content 允许两种正文基线）")

    # 8 notes
    notes = [n for n in out if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n)]
    notes_text = []
    for n in notes:
        notes_text.append("".join(re.findall(r"<a:t>([^<]*)</a:t>", out[n].decode("utf-8"))).strip())
    add("notes_present", len(notes) == len(spec["slides"]) and all(notes_text),
        f"notes {len(notes)} 页 / deck {len(spec['slides'])} 页；非空 {sum(1 for x in notes_text if x)}")

    # 9 text fit / page bounds
    if pdf_path and Path(pdf_path).exists():
        pages = _bbox_words(pdf_path)
        overflow = []
        for i, p in enumerate(pages, 1):
            for w in p["words"]:
                if w["x0"] < -1 or w["y0"] < -1 or w["x1"] > p["width"] + 1 or w["y1"] > p["height"] + 1:
                    overflow.append(i)
                    break
        add("text_fit", not overflow, f"PDF 文字边界越界页 {overflow or '无'}")
    else:
        add("text_fit", False, "未提供 PDF，无法检查文字边界")

    # 10 title/body bbox overlap: EVERY page, actual rendered PDF bboxes.
    if pdf_path and Path(pdf_path).exists():
        pages = _bbox_words(pdf_path)
        overlap = []
        for idx, sl in enumerate(spec["slides"], 1):
            if idx > len(pages):
                overlap.append((idx, "PDF 页数不足", None, None))
                continue
            tshape = next((s for s in sl["shapes"] if s.get("ph") and s["ph"]["type"] in ("title", "ctrTitle")), None)
            bshape = next((s for s in sl["shapes"] if s.get("ph") and s["ph"]["type"] in ("body", "subTitle", "obj")), None)
            if not (tshape and bshape and tshape.get("geom") and bshape.get("geom")):
                overlap.append((idx, "缺少 title/body 占位符", None, None))
                continue
            tb = _region_bbox(pages[idx - 1]["words"], _rect(tshape))
            bb = _region_bbox(pages[idx - 1]["words"], _rect(bshape))
            if not tb or not bb:
                overlap.append((idx, "title/body 文字未落在对应区域", tb, bb))
            elif not (tb[2] <= bb[0] + 1 or bb[2] <= tb[0] + 1 or tb[3] <= bb[1] + 1 or bb[3] <= tb[1] + 1):
                overlap.append((idx, "title/body bbox 相交", tb, bb))
        add("title_body_overlap", not overlap, f"PDF 全部 {len(spec['slides'])} 页 bbox 交叠 {overlap or '无'}")
    else:
        add("title_body_overlap", False, "未提供 PDF，无法检查 Title/Body 重叠")

    # 11 images: p:pic count + PDF image count (not just placeholder)
    pics = []
    pdf_imgs = 0
    for n in out:
        if re.match(r"ppt/slides/slide\d+\.xml$", n):
            pics += re.findall(r"<p:pic>.*?</p:pic>", out[n].decode("utf-8"), re.S)
    actual_pics = sum(1 for p in pics if "<a:blip" in p)
    empty_pics = len(pics) - actual_pics
    has_pdf = bool(pdf_path and Path(pdf_path).exists())
    if has_pdf:
        r = subprocess.run(["pdfimages", "-list", pdf_path], capture_output=True, text=True, timeout=60)
        pdf_imgs = sum(1 for line in r.stdout.splitlines()
                       if line.split() and line.split()[0].isdigit() and len(line.split()) >= 5)
    if not has_pdf:
        ok_img = False
        detail = f"PPTX p:pic 总 {len(pics)}（actual {actual_pics} / empty {empty_pics}）；期望资产 {expected_assets}；未提供 PDF，无法核实图片导出"
    else:
        ok_img = actual_pics >= expected_assets and pdf_imgs >= expected_assets
        detail = f"PPTX p:pic 总 {len(pics)}（actual {actual_pics} / empty {empty_pics}）；PDF 图像对象 {pdf_imgs}；期望资产 {expected_assets}"
    add("image_objects", ok_img, detail)

    # 12 PDF pages
    if has_pdf:
        from pypdf import PdfReader
        pdf_pages = len(PdfReader(pdf_path).pages)
    if pdf_pages is None:
        add("pdf_pages", False, "未提供 PDF，无法检查页数")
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


def main() -> int:
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--template", required=True)
    ap.add_argument("--pdf", default="")
    ap.add_argument("--expected-assets", type=int, default=0)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    res = check(Path(a.deck).read_bytes(), Path(a.template).read_bytes(),
                pdf_path=a.pdf or None, expected_assets=a.expected_assets)
    payload = {"status": "PASS" if all(c["status"] == "pass" for c in res) else "FAIL",
               "checks": res}
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(json.dumps({"status": payload["status"],
                      **{c["id"]: c["status"] for c in res}}, ensure_ascii=False))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
