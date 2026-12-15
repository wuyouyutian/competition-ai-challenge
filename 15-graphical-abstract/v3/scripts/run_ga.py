#!/usr/bin/env python3
"""端到端：解析 → 渲染 → 导出 PNG/PDF → 严格自检 → result.json + panel_map.json。"""
from __future__ import annotations
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from build_ga import save as save_svg  # noqa: E402
from export_assets import export  # noqa: E402
from parse_ga import parse  # noqa: E402
from verify_ga import check, report, capability_gate  # noqa: E402


def canonical_png(path: str, dpi: int = 300):
    from PIL import Image
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        rgb.save(path, "PNG", optimize=True, compress_level=9, dpi=(dpi, dpi))


def canonical_pdf(path: str):
    """固定 PDF metadata（含日期），保证跨进程字节一致；失败不再静默伪装成功。"""
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(path)
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.add_metadata({
        "/Producer": "graphical-abstract-forge",
        "/Creator": "graphical-abstract-forge",
        "/CreationDate": "D:20260101000000Z",
        "/ModDate": "D:20260101000000Z",
    })
    with open(path, "wb") as fh:
        writer.write(fh)


def run(case_path: str, out_dir: str) -> dict:
    case = json.load(open(case_path, encoding="utf-8"))
    mat = case["material_path"]
    mat = mat if os.path.isabs(mat) else os.path.join(os.path.dirname(os.path.abspath(case_path)), mat)
    text = open(mat, encoding="utf-8").read()
    spec = parse(text, case.get("case_id", "case"))
    os.makedirs(out_dir, exist_ok=True)
    panel_map_path = os.path.join(out_dir, "panel_map.json")
    json.dump(spec, open(panel_map_path, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)

    svg_path = os.path.join(out_dir, "graphical_abstract.svg")
    meta = save_svg(spec, svg_path, os.path.join(out_dir, "render_meta.json"))
    svg = open(svg_path, encoding="utf-8").read()
    exp = export(svg_path, out_dir, stem="graphical_abstract", dpi=int(case.get("dpi", 300)),
                 width_mm=float(case.get("width_mm", 180)))
    png_path = os.path.join(out_dir, "graphical_abstract.png")
    pdf_path = os.path.join(out_dir, "graphical_abstract.pdf")
    canonical_png(png_path, int(case.get("dpi", 300)))
    canonical_pdf(pdf_path)
    exp.update({"png_path": png_path, "pdf_path": pdf_path, "svg_path": svg_path,
                "dpi": int(case.get("dpi", 300))})

    # 主入口不把同进程二次 build 当作复现证据；跨进程复现由 tests/e2e.py 负责。
    chk = check(spec, svg, meta, text, svg2=None, exports=exp)
    gate = capability_gate(chk, require_export=True)
    if not gate["ok"]:
        chk.append({"id": "capability_gate", "group": "能力门",
                    "status": "fail", "detail": f"关键能力未触发: {gate}"})
    fails = [c for c in chk if c["status"] == "fail"]
    sources = []
    for p in spec["panels"]:
        if not p["missing"]:
            sources.append({"kind": "panel", "id": p["id"], "panel": p["id"], "role": p["role"],
                            "line": p["evidence"]["line"], "quote": p["evidence"]["quote"],
                            "source_hash": p["evidence"].get("source_hash")})
    for e in spec.get("entities", []):
        sources.append({"kind": "entity", "id": e["id"], "panel": e["panel"], "role": e["role"],
                        "line": e["source"]["line"], "quote": e["source"]["quote"]})
    for r in spec.get("relations", []):
        sources.append({"kind": "relation", "id": r["id"], "panel": r["panel"], "role": r["role"],
                        "line": r["source"]["line"], "quote": r["source"]["quote"]})
    for v in spec.get("values", []):
        sources.append({"kind": "value", "id": v["id"], "panel": v["panel"], "role": v["role"],
                        "line": v["source"]["line"], "quote": v["source"]["quote"]})
    values = [{"id": v["id"], "panel": v["panel"], "role": v["role"], "raw": v["raw"],
               "value": v["value"], "unit": v["unit"], "status": v["status"],
               "reason": v["reason"], "source_line": v["source"]["line"],
               "quote": v["source"]["quote"], "source_hash": v["source"].get("source_hash"),
               "source": v["source"]}
              for v in spec.get("values", [])]
    result = {
        "case_id": spec["case_id"],
        "status": "success" if not fails else "partial",
        "figure": {"svg": svg_path, "png": png_path, "pdf": pdf_path},
        "panel_map": panel_map_path,
        "panels": len(spec["panels"]),
        "checks": {"pass": len(chk) - len(fails), "fail": len(fails), "items": chk},
        "capability_gate": gate,
        "sources": sources,
        "entities": spec.get("entities", []),
        "relations": spec.get("relations", []),
        "values": values,
        "uncertainty": spec["missing"],
        "source_hash_algo": spec.get("source_hash_algo", "sha256(quote)"),
        "candidates": spec.get("candidates", {}),
        "undetermined_values": [v for v in values if v.get("status") == "undetermined"],
        "change_records": [
            {"what": "方法参数不参与视觉编码", "reason": "approach 面板的规模/浓度/时长只随文字展示，避免冒充结果"},
            {"what": "数值统一 3 位小数格式", "reason": "保证两次渲染字节级一致"},
            {"what": "逐实体/关系/数值写入 line+quote 来源", "reason": "每个图元可回溯到源材料行"},
            {"what": f"画布缩放 {meta['scale']}", "reason": "面板宽度超出 1160 px 时按比例收缩，字号不低于 8 pt"},
            {"what": "通用中英文候选抽取与召回账本", "reason": "去掉固定领域词表；候选出现但漏抽时进入 missing 并触发校验 FAIL"},
            {"what": "source_hash=sha256(quote)", "reason": "逐项来源哈希可在修改后独立复核"},
            {"what": "实体节点、关系箭头与数值条绑定 data-source", "reason": "真图中的每个节点/箭头/数值仍可回到源行"},
        ],
        "exports": {"dpi": exp.get("dpi", 300), "renderer": exp.get("renderer"),
                    "pdf_mode": exp.get("pdf_mode"),
                    "png_bytes": os.path.getsize(png_path),
                    "pdf_bytes": os.path.getsize(pdf_path),
                    "svg_bytes": os.path.getsize(svg_path),
                    "png_px": exp.get("png_px"), "png_dpi": exp.get("png_dpi"),
                    "fallback_reason": exp.get("fallback_reason", "")},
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
