#!/usr/bin/env python3
"""三份模板材料：新建六页、缺占位符、旧 deck 改造。"""
from __future__ import annotations
import io, os, re, shutil, subprocess, sys, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "..", "skill-pptx", "scripts"))
from build_pptx import DEFAULT_SPEC, build  # noqa: E402
from build_storyline import build as story_build  # noqa: E402
from fill_template import adapt_deck, build_deck, parts_of, zip_parts  # noqa: E402
from parse_paper import parse as paper_parse  # noqa: E402
from verify_template import check, report  # noqa: E402

TPL = os.path.join(tempfile.mkdtemp(prefix="tplsrc-"), "template.pptx")
sys.path.insert(0, os.path.join(ROOT, "examples"))
import make_template  # noqa: E402
make_template.main(TPL)


def title_only(tpl: bytes) -> bytes:
    """去掉 Content 版式与 Title 的 subTitle，制造缺 body 的模板。"""
    parts = parts_of(tpl)
    for n in [n for n in parts if "slideLayout2" in n]:
        del parts[n]
    lay = parts["ppt/slideLayouts/slideLayout1.xml"].decode("utf-8")
    lay = re.sub(r'<p:sp>(?:(?!</p:sp>).)*?name="Subtitle".*?</p:sp>', "", lay, flags=re.S)
    parts["ppt/slideLayouts/slideLayout1.xml"] = lay.encode("utf-8")
    rel = parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"].decode("utf-8")
    rel = re.sub(r'<Relationship Id="rId2"[^>]*/>', "", rel)
    parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = rel.encode("utf-8")
    ct = parts["[Content_Types].xml"].decode("utf-8")
    ct = re.sub(r'<Override PartName="/ppt/slideLayouts/slideLayout2\.xml"[^/]*/>', "", ct)
    parts["[Content_Types].xml"] = ct.encode("utf-8")
    return zip_parts(parts)


def pdf_count(path: str) -> int | None:
    if not shutil.which("soffice"):
        return None
    out = tempfile.mkdtemp(prefix="pdf-")
    r = subprocess.run(["soffice", "--headless", "--norestore", "--convert-to", "pdf",
                        "--outdir", out, path], capture_output=True, timeout=180)
    if r.returncode != 0:
        return None
    from pypdf import PdfReader
    return len(PdfReader(os.path.join(out, os.path.splitext(os.path.basename(path))[0] + ".pdf")).pages)


def main() -> int:
    tpl = open(TPL, "rb").read()
    work = tempfile.mkdtemp(prefix="tpl-")
    rows, total_fail = [], 0

    # A 新建 6 页
    pages = [
        {"layout": "Title Slide", "title": "pH 响应纳米载体", "body": ["模板套用示例"]},
        {"layout": "Content", "title": "研究问题", "body": ["肿瘤微环境限制药物渗透"]},
        {"layout": "Content", "title": "方法路线", "body": ["共沉淀法构建载体", "静脉注射递送阿霉素"]},
        {"layout": "Content", "title": "抑瘤效果", "body": ["肿瘤抑制率提高 68.4%", "IC50 降至 0.42 μmol/L"]},
        {"layout": "Content", "title": "生存获益", "body": ["中位生存期延长 5.2 个月"]},
        {"layout": "Content", "title": "结论", "body": ["pH 响应载体具备开发价值"]},
    ]
    deck, info = build_deck(tpl, pages)
    fb = info["fallback"]
    p = os.path.join(work, "a.pptx"); open(p, "wb").write(deck)
    res = check(deck, tpl, pdf_count(p))
    fails = sum(1 for c in res if c["status"] == "fail"); total_fail += fails
    rows.append(("A 新建六页", len(res) - fails, fails, len(fb), f"unused {len(info['unused'])}"))

    # A 负控：移动一个 pic 占位符，几何检查应失败
    import zipfile, io
    bad = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    x = parts["ppt/slides/slide2.xml"].decode("utf-8")
    x = x.replace('<a:off x="838200" y="4600000"/>', '<a:off x="848200" y="4600000"/>', 1)
    parts["ppt/slides/slide2.xml"] = x.encode("utf-8")
    with zipfile.ZipFile(bad, "w") as z:
        for n in sorted(parts):
            z.writestr(n, parts[n])
    res_neg = check(bad.getvalue(), tpl, None)
    neg = next(c for c in res_neg if c["id"] == "placeholder_geometry")
    rows.append(("A 负控（挪框 10000 EMU）", "-", "FAIL" if neg["status"] == "fail" else "PASS", "-", neg["detail"][:60]))

    # B 缺占位符
    deck_b, info_b = build_deck(title_only(tpl), pages)
    fb_b = info_b["fallback"]
    p = os.path.join(work, "b.pptx"); open(p, "wb").write(deck_b)
    res_b = check(deck_b, title_only(tpl), pdf_count(p))
    fails = sum(1 for c in res_b if c["status"] == "fail"); total_fail += fails
    rows.append(("B 缺占位符", len(res_b) - fails, fails, len(fb_b), f"unused {len(info_b['unused'])}"))

    # C 旧 deck 改造
    text = open(os.path.join(ROOT, "..", "skill-pptx", "examples", "paper.md"), encoding="utf-8").read()
    old = build(story_build(paper_parse(text, "demo"), text), DEFAULT_SPEC)
    deck_c, info_c, n = adapt_deck(old, tpl)
    fb_c = info_c["fallback"]
    p = os.path.join(work, "c.pptx"); open(p, "wb").write(deck_c)
    res_c = check(deck_c, tpl, pdf_count(p))
    fails = sum(1 for c in res_c if c["status"] == "fail"); total_fail += fails
    old_pages = next(c["detail"] for c in res_c if c["id"] == "layout_refs")
    residue = re.search(r"旧模板残留页 (\S+)", old_pages)
    rows.append(("C 旧 deck 改造", len(res_c) - fails, fails, len(fb_c),
                 f"unused {len(info_c['unused'])}；旧模板残留 {residue.group(1) if residue else '?'}"))

    lines = ["# 模板材料自测", "", "| 材料 | pass | fail | fallback | 其他 |", "|---|---|---|---|---|"]
    lines += [f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} |" for r in rows]
    lines += ["", f"结论：**{'PASS' if total_fail == 0 else 'FAIL'}**", "",
              report(res), "", report(res_b), "", report(res_c), ""]
    open(os.path.join(HERE, "e2e.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines[:12]))
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
