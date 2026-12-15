#!/usr/bin/env python3
"""Source-preserving edit runner (v5).

Supported edit records (JSON list, or one dict):
  {"kind":"data", "row":0, "column":"相对表达量", "value":"13.0"}
  {"kind":"label", "target":"entity"|"relation"|"legend", "id":"E2"|"R1"|"activation", "new":"..."}

Data edits edit the source material cell, rebuild the affected chart, and re-export.
Label edits edit the source material occurrence, rebuild the semantic spec/source spans,
then mutate only the target text in the existing SVG DOM (preserving layout and all
other elements), synchronise semantic source attributes, and re-export SVG/PNG/PDF.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
from lxml import etree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_svg            # noqa: E402
import case_runner          # noqa: E402
import export_assets        # noqa: E402
import parse_material       # noqa: E402
import verify_figure        # noqa: E402

VERSION = "5.0"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _lines_join(lines: list[str]) -> str:
    return "\n".join(lines)


def _replace_material(material: str, old: str, new: str, source: dict | None = None,
                      global_replace: bool = False) -> str:
    if global_replace:
        if old not in material:
            raise ValueError(f"旧文本不在材料中: {old!r}")
        return material.replace(old, new)
    lines = material.splitlines()
    if source:
        ln = int(source.get("line") or 0)
        if 0 < ln <= len(lines):
            line = lines[ln - 1]
            if old in line:
                start = int(source.get("char_start") or 0)
                end = int(source.get("char_end") or len(line))
                # prefer exact span replacement when the old text is the span quote/content
                if 0 <= start <= end <= len(line) and line[start:end] == old:
                    lines[ln - 1] = line[:start] + new + line[end:]
                    return _lines_join(lines)
                idx = line.find(old, max(0, start))
                if idx < 0:
                    idx = line.find(old)
                if idx >= 0:
                    lines[ln - 1] = line[:idx] + new + line[idx + len(old):]
                    return _lines_join(lines)
    if old not in material:
        raise ValueError(f"旧文本不在材料中: {old!r}")
    return material.replace(old, new, 1)


def _rebuild_spec(case: dict, case_path: str, material: str, work_dir: str, tag: str) -> tuple[dict, str]:
    original = case.get("material_path") or case.get("material_file") or case.get("input_path") or "material.txt"
    basename = os.path.basename(original)
    subdir = os.path.join(work_dir, f"edit_source_{tag}")
    os.makedirs(subdir, exist_ok=True)
    edited_path = os.path.join(subdir, basename)
    with open(edited_path, "w", encoding="utf-8") as fh:
        fh.write(material)
    case2 = copy.deepcopy(case)
    for k in ("material_path", "material_file", "input_path"):
        case2.pop(k, None)
    case2["material_path"] = edited_path
    spec = parse_material.build_spec(case2, case_path)
    spec["material"]["path"] = edited_path
    spec["material"]["sha256"] = hashlib.sha256(material.encode("utf-8")).hexdigest()
    spec["source_document"] = parse_material.SourceDocument.from_text(material, edited_path).to_dict()
    spec.setdefault("version", VERSION)
    return spec, edited_path


def _sync_dom_sources(root, spec: dict) -> None:
    """Update semantic elements' source/span attrs after material edit/reparse."""
    def attrs(el, src):
        src = src or {}
        line = src.get("line") or src.get("line_start")
        if line:
            el.set("data-source", f"L{line}")
        if src.get("span_id"):
            el.set("data-span", str(src["span_id"]))
        elif el.get("data-span") is not None:
            del el.attrib["data-span"]
        el.set("data-valid", "1")

    ents = {e["id"]: e for e in spec.get("entities") or []}
    for el in root.iter():
        role = el.get("data-role") or ""
        if role in ("entity", "entity-label"):
            eid = el.get("data-entity")
            if eid in ents:
                attrs(el, ents[eid].get("source"))
        elif role == "entity-type":
            eid = el.get("data-entity")
            if eid in ents:
                ev = (ents[eid].get("type_evidence") or {}).get("source") or ents[eid].get("source")
                attrs(el, ev)
        elif role in ("group", "group-label"):
            gid = el.get("data-group")
            g = next((x for x in spec.get("groups") or [] if x.get("id") == gid), None)
            if g:
                attrs(el, g.get("source"))
        elif role in ("relation", "relation-label"):
            rid = el.get("data-rel")
            r = next((x for x in spec.get("relations") or [] if x.get("id") == rid), None)
            if r:
                attrs(el, r.get("source"))
        elif role in ("legend-mark", "legend-label"):
            key = str(el.get("data-key"))
            item = next((x for x in spec.get("legend") or [] if str(x.get("key")) == key), None)
            if item:
                attrs(el, item.get("source"))


def _sync_dom_texts(root, spec: dict) -> None:
    """Keep all semantic text derivations coherent after a source-level label edit."""
    ents = {e["id"]: e for e in spec.get("entities") or []}
    rels = {r["id"]: r for r in spec.get("relations") or []}
    legs = {str(x.get("key")): x for x in spec.get("legend") or []}
    title_els = [el for el in root.iter() if (el.get("data-role") or "") == "title"]
    if len(title_els) == 1 and spec.get("figure", {}).get("title"):
        title_els[0].text = spec["figure"]["title"]
    for el in root.iter():
        role = el.get("data-role") or ""
        if role in ("entity-label", "group-label"):
            e = ents.get(el.get("data-entity"))
            if e and e.get("label"):
                el.text = e["label"]
        elif role == "relation-label":
            r = rels.get(el.get("data-rel"))
            if r and r.get("verb"):
                el.text = r["verb"]
        elif role == "legend-label":
            item = legs.get(str(el.get("data-key")))
            if item:
                old_txt = "".join(el.itertext())
                count = ""
                if "（" in old_txt and old_txt.endswith("）"):
                    count = old_txt[old_txt.rfind("（"):]
                el.text = str(item.get("label", "")) + count


def _edit_svg_label(svg_text: str, spec: dict, edit: dict) -> tuple[str, dict]:
    root = etree.fromstring(svg_text.encode("utf-8"))
    target = edit.get("target")
    tid = str(edit.get("id", ""))
    new = str(edit.get("new", ""))
    old = str(edit.get("old", ""))
    changed = []
    if target == "entity":
        for el in root.iter():
            if (el.get("data-role") or "") in ("entity-label", "group-label") and el.get("data-entity") == tid:
                old_txt = "".join(el.itertext())
                if not old:
                    old = old_txt
                el.text = new if el.get("data-role") == "entity-label" else new
                changed.append({"role": el.get("data-role"), "old": old_txt, "new": new})
    elif target == "relation":
        for el in root.iter():
            if (el.get("data-role") or "") == "relation-label" and el.get("data-rel") == tid:
                old_txt = "".join(el.itertext())
                el.text = new
                changed.append({"role": "relation-label", "old": old_txt, "new": new})
    elif target == "legend":
        for el in root.iter():
            if (el.get("data-role") or "") == "legend-label" and str(el.get("data-key")) == tid:
                old_txt = "".join(el.itertext())
                # preserve count suffix if present
                count = None
                if "（" in old_txt and old_txt.endswith("）"):
                    count = old_txt[old_txt.rfind("（"):]
                el.text = new + (count or "")
                changed.append({"role": "legend-label", "old": old_txt, "new": el.text})
    elif target == "value":
        for el in root.iter():
            if (el.get("data-role") or "") == "value-label" and el.get("data-row") == tid:
                old_txt = "".join(el.itertext())
                el.text = new
                changed.append({"role": "value-label", "old": old_txt, "new": new})
    else:
        raise ValueError(f"不支持的 label target: {target!r}")
    if not changed:
        raise ValueError(f"SVG 中找不到编辑目标 {target}:{tid}")
    _sync_dom_texts(root, spec)
    _sync_dom_sources(root, spec)
    return etree.tostring(root, encoding="unicode"), changed[0] if len(changed) == 1 else {
        "changes": changed, "old": changed[0]["old"], "new": changed[0]["new"]}


def _apply_one_material_edit(material: str, spec: dict, edit: dict):
    kind = edit.get("kind")
    if kind == "data":
        ri = int(edit.get("row", 0))
        col = str(edit.get("column", ""))
        new = str(edit.get("value", ""))
        table = (spec.get("data") or {}).get("table") or {}
        cols = table.get("columns") or []
        if ri < 0 or ri >= len(table.get("rows") or []) or col not in cols:
            raise ValueError(f"data edit 行列不存在: row={ri}, column={col}")
        ci = cols.index(col)
        old = str(table["rows"][ri][ci])
        cell = next((c for c in (spec.get("data") or {}).get("cells") or []
                     if c.get("row") == ri and c.get("column") == col), None)
        src = (cell or {}).get("source") if cell else None
        if src:
            material = _replace_material(material, old, new, source=src, global_replace=False)
        else:
            lines = material.splitlines()
            ln = int((table.get("line_map") or [])[ri] if ri < len(table.get("line_map") or []) else ri + 2)
            if 0 < ln <= len(lines):
                # replace the field occurrence on that physical line (bounded fallback)
                old_line = lines[ln - 1]
                idx = old_line.rfind(old)
                if idx >= 0:
                    lines[ln - 1] = old_line[:idx] + new + old_line[idx + len(old):]
                    material = _lines_join(lines)
        return material, {"kind": "data", "row": ri, "column": col, "old": old, "new": new}
    if kind == "label":
        target = edit.get("target")
        tid = str(edit.get("id", ""))
        new = str(edit.get("new", ""))
        if target == "entity":
            e = next((x for x in spec.get("entities") or [] if x.get("id") == tid), None)
            if not e:
                raise ValueError(f"entity {tid} 不存在")
            old = e.get("label", "")
            material = _replace_material(material, old, new, source=e.get("source"), global_replace=True)
        elif target == "relation":
            r = next((x for x in spec.get("relations") or [] if x.get("id") == tid), None)
            if not r:
                raise ValueError(f"relation {tid} 不存在")
            old = r.get("verb", "")
            material = _replace_material(material, old, new, source=r.get("source"), global_replace=False)
        elif target == "legend":
            item = next((x for x in spec.get("legend") or [] if str(x.get("key")) == tid), None)
            if not item:
                raise ValueError(f"legend {tid} 不存在")
            old = str(item.get("label", ""))
            material = _replace_material(material, old, new, source=item.get("source"), global_replace=True)
        else:
            raise ValueError(f"不支持的 label target: {target!r}")
        return material, {"kind": "label", "target": target, "id": tid,
                          "old": old, "new": new}
    raise ValueError(f"未知 edit kind: {kind!r}")


def run_edit(case_path: str, out_dir: str, work_dir: str,
             edits: list[dict], base_out: str | None = None,
             base_work: str | None = None) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(work_dir, exist_ok=True)
    base_out = base_out or os.path.join(work_dir, "base_out")
    base_work = base_work or os.path.join(work_dir, "base_work")
    if not os.path.exists(os.path.join(base_out, "figure.svg")):
        case_runner.run(case_path, base_out, base_work)
    base_spec = json.load(open(os.path.join(base_work, "spec.json"), encoding="utf-8"))
    material = open(os.path.join(base_work, "material.txt"), encoding="utf-8").read()
    svg_text = open(os.path.join(base_out, "figure.svg"), encoding="utf-8").read()
    case = parse_material.load_case(case_path)
    spec = copy.deepcopy(base_spec)
    records = []
    svg_dirty = False
    for idx, edit in enumerate(edits):
        new_material, rec = _apply_one_material_edit(material, spec, edit)
        # rebuild spec/source spans from edited material
        spec2, edited_path = _rebuild_spec(case, case_path, new_material, work_dir, str(idx))
        if edit.get("kind") == "label":
            # direct DOM edit: preserve existing layout; update source attrs from new spec
            try:
                svg_text, dom_change = _edit_svg_label(svg_text, spec2, edit)
            except Exception:
                # fall back to regenerating only if DOM target unavailable
                svg_text = build_svg.build(spec2)
                dom_change = {"fallback": "regenerated", "old": rec.get("old"), "new": rec.get("new")}
            svg_dirty = True
        else:
            # data edit: rerun generator; the domain/geometry must recompute
            svg_text = build_svg.build(spec2)
            dom_change = {"fallback": "rebuilt-chart"}
            svg_dirty = True
        material = new_material
        spec = spec2
        rec.update({
            "index": idx,
            "material_sha256_after": hashlib.sha256(material.encode("utf-8")).hexdigest(),
            "dom_change": dom_change,
            "source_span_after": spec.get("source_document"),
        })
        records.append(rec)
    # write final spec/material/svg
    spec["version"] = VERSION
    spec.setdefault("change_records", [])
    for rec in records:
        spec["change_records"].append({
            "action": "edit",
            "tool": "editable-figure-forge",
            "version": VERSION,
            "kind": rec.get("kind"),
            "target": rec.get("target") or (f"row:{rec.get('row')},col:{rec.get('column')}"
                                             if rec.get("kind") == "data" else None),
            "old": rec.get("old"),
            "new": rec.get("new"),
            "material_sha256_after": rec.get("material_sha256_after"),
        })
    spec["manual_confirmation"] = {
        "required": True, "confirmed": False, "by": None,
        "note": "已应用编辑并重导出；请作者确认编辑后的科学含义与排版",
    }
    spec_path = os.path.join(work_dir, "spec.json")
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(work_dir, "material.txt"), "w", encoding="utf-8") as fh:
        fh.write(material)
    svg_path = os.path.join(out_dir, "figure.svg")
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(svg_text)
    meta = export_assets.export(svg_path, out_dir, "figure", int(spec["figure"].get("dpi", 300)),
                                float(spec["figure"].get("physical_width_mm") or 180.0))
    png_path = os.path.join(out_dir, "figure.png")
    pdf_path = os.path.join(out_dir, "figure.pdf")
    res = verify_figure.verify(spec, svg_text, material, png_path, pdf_path, meta)
    report_path = os.path.join(out_dir, "verify_report.md")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(verify_figure.render_report(spec, res, meta))
    status = case_runner.decide_status(spec, res["summary"])
    artifact_hashes = {
        "spec": sha256_file(spec_path), "svg": sha256_file(svg_path),
        "png": sha256_file(png_path), "pdf": sha256_file(pdf_path),
        "verify_report": sha256_file(report_path),
    }
    edit_report = {
        "version": VERSION,
        "case_id": spec.get("case_id"),
        "records": records,
        "artifact_hashes": artifact_hashes,
        "checks_summary": res["summary"],
        "run_status": status,
    }
    edit_report_path = os.path.join(out_dir, "edit_report.json")
    with open(edit_report_path, "w", encoding="utf-8") as fh:
        json.dump(edit_report, fh, ensure_ascii=False, indent=2)
    result = {
        "case_id": spec["case_id"],
        "artifacts": {
            "svg": os.path.abspath(svg_path), "png": os.path.abspath(png_path),
            "pdf": os.path.abspath(pdf_path), "spec": os.path.abspath(spec_path),
            "verify_report": os.path.abspath(report_path),
            "edit_report": os.path.abspath(edit_report_path),
        },
        "figure": {"kind": spec["figure"]["kind"], "title": spec["figure"].get("title", ""),
                   "dpi": spec["figure"].get("dpi"), "viewBox": spec["figure"].get("viewBox")},
        "material": {"type": spec["material_type"], "path": spec["material"]["path"],
                     "sha256": spec["material"]["sha256"], "lines": spec["material"]["lines"]},
        "source_document": spec.get("source_document", {}),
        "semantic_schema": spec.get("semantic_schema"),
        "version": spec.get("version", VERSION),
        "change_records": spec.get("change_records", []),
        "manual_confirmation": spec.get("manual_confirmation", {}),
        "edit_records": records,
        "artifact_hashes": artifact_hashes,
        "evidence": case_runner.evidence_list(spec),
        "checks_summary": res["summary"],
        "run_status": status,
        "notes": [
            "v5 source-preserving edit: source material + spec spans updated; output re-exported",
            case_runner.SUCCESS_SEMANTICS,
        ],
        "missing": spec.get("missing", []),
        "parser_warnings": spec.get("parser_warnings", []),
        "semantic_warnings": spec.get("semantic_warnings", []),
    }
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--base-out", default=None)
    ap.add_argument("--base-work", default=None)
    ap.add_argument("--edits", required=True, help="JSON file containing a list of edit records")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    edits = json.load(open(args.edits, encoding="utf-8"))
    if isinstance(edits, dict):
        edits = [edits]
    res = run_edit(args.case, args.out, args.work, edits, args.base_out, args.base_work)
    print(json.dumps({"case_id": res["case_id"], "run_status": res["run_status"],
                      "checks": res["checks_summary"], "edit_records": len(res.get("edit_records", []))},
                     ensure_ascii=False))
    return 0 if res["checks_summary"]["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
