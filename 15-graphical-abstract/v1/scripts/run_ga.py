#!/usr/bin/env python3
"""端到端：解析 → 渲染 → 导出 PNG/PDF → 自检 → result.json。"""
from __future__ import annotations
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from build_ga import save as save_svg  # noqa: E402
from export_assets import export  # noqa: E402
from parse_ga import parse  # noqa: E402
from verify_ga import check, report  # noqa: E402


def canonical_png(path: str, dpi: int = 300):
    from PIL import Image
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        rgb.save(path, "PNG", optimize=True, compress_level=9, dpi=(dpi, dpi))


def canonical_pdf(path: str):
    """去掉 PDF 的生成时间戳，保证两次导出字节一致。"""
    try:
        from pypdf import PdfReader, PdfWriter
        reader = PdfReader(path)
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        writer.add_metadata({"/Producer": "graphical-abstract-forge", "/Creator": "graphical-abstract-forge"})
        with open(path, "wb") as fh:
            writer.write(fh)
    except Exception:
        pass


def run(case_path: str, out_dir: str) -> dict:
    case = json.load(open(case_path, encoding="utf-8"))
    mat = case["material_path"]
    mat = mat if os.path.isabs(mat) else os.path.join(os.path.dirname(os.path.abspath(case_path)), mat)
    text = open(mat, encoding="utf-8").read()
    spec = parse(text, case.get("case_id", "case"))
    os.makedirs(out_dir, exist_ok=True)
    svg_path = os.path.join(out_dir, "graphical_abstract.svg")
    meta = save_svg(spec, svg_path, os.path.join(out_dir, "render_meta.json"))
    svg = open(svg_path, encoding="utf-8").read()
    exp = export(svg_path, out_dir, stem="graphical_abstract", dpi=int(case.get("dpi", 300)),
                 width_mm=float(case.get("width_mm", 180)))
    png_path = os.path.join(out_dir, "graphical_abstract.png")
    pdf_path = os.path.join(out_dir, "graphical_abstract.pdf")
    canonical_png(png_path, int(case.get("dpi", 300)))
    canonical_pdf(pdf_path)
    chk = check(spec, svg, meta, text, build_again(text, case.get("case_id", "case")))
    fails = [c for c in chk if c["status"] == "fail"]
    sources = [{"panel": p["id"], "role": p["role"], "line": p["evidence"]["line"],
                "quote": p["evidence"]["quote"]}
               for p in spec["panels"] if not p["missing"]]
    values = [{"panel": p["id"], "role": p["role"], "raw": v["raw"], "value": v["value"],
               "unit": v["unit"], "status": v["status"], "source_line": p["evidence"]["line"]}
              for p in spec["panels"] for v in p["values"]]
    result = {
        "case_id": spec["case_id"],
        "status": "success" if not fails else "partial",
        "figure": {"svg": svg_path, "png": png_path, "pdf": pdf_path},
        "panels": len(spec["panels"]),
        "checks": {"pass": len(chk) - len(fails), "fail": len(fails), "items": chk},
        "sources": sources,
        "values": values,
        "uncertainty": spec["missing"],
        "change_records": [
            {"what": "方法参数不参与视觉编码", "reason": "approach 面板的规模/浓度/时长只随文字展示，避免冒充结果"},
            {"what": "数值统一 3 位小数格式", "reason": "保证两次渲染字节级一致"},
            {"what": f"画布缩放 {meta['scale']}", "reason": "面板宽度超出 1160 px 时按比例收缩，字号不低于 8 pt"},
        ],
        "exports": {"dpi": exp.get("dpi", 300), "renderer": exp.get("renderer"),
                    "png_bytes": os.path.getsize(png_path)},
        "render_meta": meta,
    }
    json.dump(result, open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    open(os.path.join(out_dir, "verify_report.md"), "w", encoding="utf-8").write(report(spec, chk, meta))
    return result


def build_again(text: str, case_id: str) -> str:
    from build_ga import build
    return build(parse(text, case_id))["svg"]


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    r = run(a.case, a.out)
    print(json.dumps({"case_id": r["case_id"], "status": r["status"],
                      "pass": r["checks"]["pass"], "fail": r["checks"]["fail"]},
                     ensure_ascii=False))
    return 0 if r["checks"]["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
