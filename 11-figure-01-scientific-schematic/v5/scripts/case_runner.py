#!/usr/bin/env python3
"""单案例入口：case.json -> spec -> SVG -> PNG/PDF -> verify -> result.json。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_svg          # noqa: E402
import export_assets      # noqa: E402
import parse_material     # noqa: E402
import verify_figure      # noqa: E402

SUCCESS_SEMANTICS = "success 只表示材料解析、图稿生成与机械核对完成，不表示图稿具备投稿质量"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _locator(source: dict | None) -> dict:
    source = source or {}
    loc = {"line": source.get("line"), "quote": source.get("quote")}
    for key in ("doc", "span_id", "char_start", "char_end", "span_valid"):
        if key in source:
            loc[key] = source[key]
    return loc


def evidence_list(spec: dict) -> list[dict]:
    ev = []
    for e in spec.get("entities", []):
        ev.append({"id": e["id"], "kind": "entity", "label": e["label"],
                   "type": e.get("type"),
                   "type_evidence": e.get("type_evidence"),
                   "locator": _locator(e.get("source"))})
    for r in spec.get("relations", []):
        ev.append({"id": r["id"], "kind": "relation", "label": f'{r["verb"]}: {r["from"]}->{r["to"]}',
                   "direction": r.get("direction"),
                   "direction_basis": r.get("direction_basis"),
                   "locator": _locator(r.get("source"))})
    table = (spec.get("data") or {}).get("table") or {}
    lm = table.get("line_map") or []
    cells = (spec.get("data") or {}).get("cells") or []
    for ri, row in enumerate(table.get("rows", [])):
        row_cells = [c for c in cells if c.get("row") == ri]
        ev.append({"id": f"T{ri + 1}", "kind": "table_row",
                   "label": " | ".join(row),
                   "locator": {"line": lm[ri] if ri < len(lm) else None,
                               "quote": " | ".join(row),
                               "cells": [{"column": c["column"], "value": c["value"],
                                          "source": c.get("source")} for c in row_cells]}})
    return ev


def conflict_notes(spec: dict) -> list[str]:
    notes = []
    pairs = {}
    for r in spec.get("relations", []):
        pairs.setdefault(tuple(sorted((r["from"], r["to"]))), []).append(r["type"])
    for pair, types in pairs.items():
        if len(set(types)) > 1 and len(types) > 1:
            notes.append(f"实体对 {pair[0]}-{pair[1]} 上存在多种关系 {sorted(set(types))}，已按原文各画一条，需作者确认")
    if spec.get("material_type") == "manuscript_caption" and not spec.get("relations"):
        notes.append("材料判定为文献图注，但未识别出关系动词；如需机制图请在 case.json 提供 workorder 或补充关系描述")
    return notes


SCAN_EXT = (".txt", ".md", ".csv", ".tsv", ".pdf", ".json")
SCAN_SKIP = {"task.md", "case.json", "result.json", "readme.md", "skill.md",
             "result_schema.md", "resources.yaml"}


def _score_spec(spec: dict) -> int:
    if spec.get("material_type") == "data_table":
        return 3 if (spec.get("data") or {}).get("table", {}).get("rows") else 0
    if spec.get("material_type") == "workorder_relation":
        return 4 if spec.get("relations") else (2 if spec.get("entities") else 0)
    if spec.get("material_type") == "manuscript_caption":
        return 2 if len(spec.get("entities", [])) >= 2 else 0
    return 0


def rescue_from_input_dir(case: dict, case_path: str, spec: dict) -> tuple[dict, str | None]:
    """键名全认不出时，扫描 case.json 同目录（通常是 /input）的候选材料，按内容质量择优。"""
    if spec.get("material_type") != "unknown":
        return spec, None
    roots = [os.path.dirname(os.path.abspath(case_path))]
    if os.path.isdir("/input") and os.path.abspath("/input") not in [os.path.abspath(r) for r in roots]:
        roots.append("/input")
    best, best_score, best_path = spec, 0, None
    for root in roots:
        try:
            names = sorted(os.listdir(root))
        except OSError:
            continue
        for name in names:
            if os.path.splitext(name)[1].lower() not in SCAN_EXT:
                continue
            if name.lower() in SCAN_SKIP:
                continue
            path = os.path.join(root, name)
            if not os.path.isfile(path) or os.path.getsize(path) > 2 * 1024 * 1024:
                continue
            try:
                cand = parse_material.build_spec({"case_id": case.get("case_id") or case.get("id"),
                                                  "material_path": path}, case_path)
            except Exception:  # noqa: BLE001
                continue
            score = _score_spec(cand)
            if score > best_score:
                best, best_score, best_path = cand, score, path
    return best, best_path


def decide_status(spec: dict, checks: dict) -> str:
    if spec.get("material_type") == "unknown":
        return "undetermined"
    if spec.get("material_type") == "data_table":
        if not (spec.get("data") or {}).get("table", {}).get("rows"):
            return "undetermined"
    elif not spec.get("entities"):
        # 有材料但抽不到实体：若已明确记录缺口（如图片需 OCR），仍算部分完成
        if any(str(m.get("field", "")).startswith(("image_material", "entity")) for m in spec.get("missing", [])):
            return "partial"
        return "undetermined"
    if checks.get("fail", 0) > 0:
        return "partial"
    if spec.get("missing"):
        return "partial"
    if spec.get("semantic_warnings"):
        return "partial"
    if checks.get("warn", 0) > 0:
        return "partial"
    return "success"


def run(case_path: str, out_dir: str, work_dir: str, dpi_override: int | None = None) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(work_dir, exist_ok=True)
    case = parse_material.load_case(case_path)
    case_dir = os.path.dirname(os.path.abspath(case_path))
    path, inline = parse_material.resolve_material(case, case_dir)
    material_text = inline
    if path and not material_text:
        material_text = parse_material.read_material(path)[0]

    material_txt = os.path.join(work_dir, "material.txt")
    with open(material_txt, "w", encoding="utf-8") as fh:
        fh.write(material_text)

    spec = parse_material.build_spec(case, case_path, inline_text=inline)
    # 仅在完全没有显式材料路径时才允许目录扫描兜底；显式给了空文件不应被别的文件顶替
    spec, rescued = (spec, None) if path else rescue_from_input_dir(case, case_path, spec)
    if rescued:
        path = rescued
        material_text = parse_material.read_material(rescued)[0]
        spec["material"]["path"] = rescued
        with open(material_txt, "w", encoding="utf-8") as fh:
            fh.write(material_text)
    if dpi_override:
        spec["figure"]["dpi"] = int(dpi_override)
    spec["material"]["path"] = path or "(inline)"
    spec_path = os.path.join(work_dir, "spec.json")
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=2)

    if spec.get("material_type") == "unknown" or (
            spec.get("material_type") == "data_table"
            and not (spec.get("data") or {}).get("table", {}).get("rows")):
        result = {
            "case_id": spec.get("case_id", ""),
            "artifacts": {},
            "figure": {},
            "material": {"type": spec.get("material_type"), "path": spec["material"].get("path"),
                         "sha256": spec["material"].get("sha256"), "lines": spec["material"].get("lines")},
            "source_document": spec.get("source_document", {}),
            "semantic_schema": spec.get("semantic_schema"),
            "version": spec.get("version", "5.0"),
            "change_records": spec.get("change_records", []),
            "manual_confirmation": spec.get("manual_confirmation", {}),
            "evidence": [],
            "checks_summary": {"pass": 0, "warn": 0, "fail": 0},
            "run_status": "undetermined",
            "notes": ["材料为空或无法解析为工作单/图注/数据表，未生成图稿", SUCCESS_SEMANTICS],
            "missing": spec.get("missing", []),
            "parser_warnings": spec.get("parser_warnings", []),
            "semantic_warnings": spec.get("semantic_warnings", []),
        }
        with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        return result

    svg_text = build_svg.build(spec)
    # v5: generation event is part of the deterministic change log.
    spec.setdefault("version", "5.0")
    spec.setdefault("change_records", [])
    if not any(r.get("action") == "generate" for r in spec["change_records"]):
        spec["change_records"].append({
            "action": "generate",
            "tool": "editable-figure-forge",
            "version": spec["version"],
            "case_id": spec.get("case_id"),
            "material_sha256": spec.get("material", {}).get("sha256"),
        })
    spec.setdefault("manual_confirmation", {
        "required": False, "confirmed": False, "by": None,
        "note": "未提供人工确认记录；投稿前需作者确认",
    })
    # layout_plan 会在 build 阶段把自适应画布写回 spec；这里同步落盘，
    # 让 spec.json / result.figure.viewBox 与最终 SVG 使用同一尺寸。
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=2)
    svg_path = os.path.join(out_dir, "figure.svg")
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(svg_text)

    meta = export_assets.export(svg_path, out_dir, "figure", int(spec["figure"].get("dpi", 300)),
                                float(spec["figure"].get("physical_width_mm") or 180.0))
    png_path = os.path.join(out_dir, "figure.png")
    pdf_path = os.path.join(out_dir, "figure.pdf")

    res = verify_figure.verify(spec, svg_text, material_text, png_path, pdf_path, meta)
    report_path = os.path.join(out_dir, "verify_report.md")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(verify_figure.render_report(spec, res, meta))

    status = decide_status(spec, res["summary"])
    artifact_hashes = {
        "spec": sha256_file(spec_path),
        "svg": sha256_file(svg_path),
        "png": sha256_file(png_path),
        "pdf": sha256_file(pdf_path),
        "verify_report": sha256_file(report_path),
    }
    notes = []
    notes.append(f"渲染器 {meta.get('renderer')}（{meta.get('pdf_mode')} PDF），"
                 f"PNG {meta.get('png_px')} px / 物理宽 {meta.get('width_mm')} mm")
    if rescued:
        notes.append(f"case.json 未提供可识别材料，已从同目录扫描并选用 {os.path.basename(rescued)}")
    if meta.get("fallback_reason"):
        notes.append(f"渲染器退化为内置实现（{meta['fallback_reason']}），PDF 为位图嵌入")
    notes.extend(conflict_notes(spec))
    if not spec["figure"].get("title"):
        notes.append("图题为空：材料与 case.json 均未提供，未自行编造")
    if spec.get("missing"):
        notes.append(f"存在 {len(spec['missing'])} 项缺失，见 missing 字段")
    notes.append(SUCCESS_SEMANTICS)

    result = {
        "case_id": spec["case_id"],
        "artifacts": {
            "svg": os.path.abspath(svg_path),
            "png": os.path.abspath(png_path),
            "pdf": os.path.abspath(pdf_path),
            "spec": os.path.abspath(spec_path),
            "verify_report": os.path.abspath(report_path),
        },
        "figure": {"kind": spec["figure"]["kind"], "title": spec["figure"].get("title", ""),
                   "dpi": spec["figure"].get("dpi"), "viewBox": spec["figure"].get("viewBox")},
        "material": {"type": spec["material_type"], "path": spec["material"]["path"],
                     "sha256": spec["material"]["sha256"], "lines": spec["material"]["lines"]},
        "source_document": spec.get("source_document", {}),
        "semantic_schema": spec.get("semantic_schema"),
        "version": spec.get("version", "5.0"),
        "change_records": spec.get("change_records", []),
        "manual_confirmation": spec.get("manual_confirmation", {}),
        "artifact_hashes": artifact_hashes,
        "evidence": evidence_list(spec),
        "checks_summary": res["summary"],
        "run_status": status,
        "notes": notes,
        "missing": spec.get("missing", []),
        "parser_warnings": spec.get("parser_warnings", []),
        "semantic_warnings": spec.get("semantic_warnings", []),
    }
    if case.get("output_contract") is not None:
        oc = case["output_contract"]
        result["output_contract"] = oc
        if isinstance(oc, dict):
            for key, meta_v in oc.items():
                if key in result:
                    continue
                if isinstance(meta_v, dict) and "default" in meta_v:
                    result[key] = meta_v["default"]
                elif key in case:
                    result[key] = case[key]
                else:
                    result[key] = None
                    notes.append(f"output_contract 要求字段 {key}，材料与 case.json 未给出，填 null")
    result_path = os.path.join(out_dir, "result.json")
    with open(result_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--dpi", type=int, default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        result = run(args.case, args.out, args.work, args.dpi)
    except Exception as exc:  # noqa: BLE001
        os.makedirs(args.out, exist_ok=True)
        result = {
            "case_id": "",
            "artifacts": {},
            "evidence": [],
            "run_status": "undetermined",
            "notes": [f"运行失败：{type(exc).__name__}: {exc}", SUCCESS_SEMANTICS],
            "missing": [{"field": "run", "reason": traceback.format_exc()[-400:]}],
        }
        with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(json.dumps({"case_id": result["case_id"], "run_status": result["run_status"],
                          "checks": result["checks_summary"],
                          "artifacts": list(result["artifacts"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
