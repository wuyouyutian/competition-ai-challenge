#!/usr/bin/env python3
"""改一个结果标签后重新导出，检查 SVG/PDF/PNG 三件同步变化。"""
from __future__ import annotations
import hashlib, json, os, re, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from run_ga import run, canonical_png, canonical_pdf  # noqa: E402
from export_assets import export  # noqa: E402


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def main() -> int:
    base = tempfile.mkdtemp(prefix="ga-edit-base-")
    edited = tempfile.mkdtemp(prefix="ga-edit-new-")
    case = os.path.join(ROOT, "examples", "case_full.json")
    res = run(case, base)
    svg_path = os.path.join(base, "graphical_abstract.svg")
    svg = open(svg_path, encoding="utf-8").read()
    # 改“核心结果”面板的 value-1 标签（68.4% -> 68.4%EDITED）。
    pat = re.compile(r'(<text\b[^>]*data-value-label="value-1"[^>]*>)(.*?)(</text>)')
    m = pat.search(svg)
    if not m:
        raise SystemExit("未找到 value-1 结果标签")
    old_label = m.group(2)
    new_label = old_label + "EDITED"
    edited_svg = svg[:m.start(2)] + new_label + svg[m.end(2):]
    new_svg_path = os.path.join(edited, "graphical_abstract.svg")
    open(new_svg_path, "w", encoding="utf-8").write(edited_svg)
    exp = export(new_svg_path, edited, stem="graphical_abstract", dpi=300, width_mm=180)
    new_png = os.path.join(edited, "graphical_abstract.png")
    new_pdf = os.path.join(edited, "graphical_abstract.pdf")
    canonical_png(new_png, 300)
    canonical_pdf(new_pdf)

    base_png = os.path.join(base, "graphical_abstract.png")
    base_pdf = os.path.join(base, "graphical_abstract.pdf")
    from PIL import Image, ImageChops
    with Image.open(base_png) as a, Image.open(new_png) as b:
        a_rgb, b_rgb = a.convert("RGB"), b.convert("RGB")
        same_size = a_rgb.size == b_rgb.size
        diff = ImageChops.difference(a_rgb, b_rgb) if same_size else None
        changed_pixels = 0
        if diff is not None:
            # 差异像素阈值 20，忽略渲染抗锯齿噪声。
            changed_pixels = sum(1 for p in diff.getdata() if max(p) > 20)
    from pypdf import PdfReader
    base_text = "\n".join((pg.extract_text() or "") for pg in PdfReader(base_pdf).pages)
    new_text = "\n".join((pg.extract_text() or "") for pg in PdfReader(new_pdf).pages)
    report = {
        "case": "full",
        "edited_target": "value-1 label",
        "old_label": old_label,
        "new_label": new_label,
        "svg_changed": sha(svg_path) != sha(new_svg_path),
        "svg_bytes_before_after": [os.path.getsize(svg_path), os.path.getsize(new_svg_path)],
        "pdf_changed": sha(base_pdf) != sha(new_pdf),
        "pdf_contains_new_label": new_label in re.sub(r"\s+", "", new_text),
        "pdf_contains_old_sentinel": new_label in re.sub(r"\s+", "", base_text),
        "png_changed_pixels": changed_pixels,
        "png_same_size": same_size,
        "pdf_mode": exp.get("pdf_mode"),
        "renderer": exp.get("renderer"),
    }
    ok = (report["svg_changed"] and report["pdf_changed"] and report["pdf_contains_new_label"]
          and not report["pdf_contains_old_sentinel"] and changed_pixels > 0
          and exp.get("pdf_mode") == "vector")
    report["status"] = "PASS" if ok else "FAIL"
    json.dump(report, open(os.path.join(HERE, "edit_test_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    md = ["# 改标签重导出测试", "", f"- 目标：{report['edited_target']}（{old_label} → {new_label}）",
          f"- SVG 变化：{report['svg_changed']}",
          f"- PDF 变化：{report['pdf_changed']}，含新标签：{report['pdf_contains_new_label']}",
          f"- PNG 变化像素：{report['png_changed_pixels']}，尺寸一致：{report['png_same_size']}",
          f"- 导出模式：pdf_mode={report['pdf_mode']}, renderer={report['renderer']}",
          "", f"结论：**{report['status']}**", ""]
    open(os.path.join(HERE, "edit_test.md"), "w", encoding="utf-8").write("\n".join(md))
    print("\n".join(md))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
