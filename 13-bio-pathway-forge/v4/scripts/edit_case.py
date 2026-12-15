#!/usr/bin/env python3
"""Starting-figure edit branch (v4).

input_mode=starting_figure: read an editable SVG back into a spec, apply the
explicit edits (rename_label / set_metric / add_edge / remove_edge /
set_compartment), preserve the geometry of untouched entities, re-export and
run the same checks.  A raster starting figure is refused honestly.
"""
from __future__ import annotations

import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from export_assets import export  # noqa: E402
from parse_case import build_encodings, caption, layout, species_of  # noqa: E402
from read_svg_spec import parse_svg  # noqa: E402
from render_svg import build_legend, save as save_svg  # noqa: E402
from verify import check_spec, report  # noqa: E402

ZONES = {"extracellular", "membrane", "intracellular", "nucleus"}
EDGE_TYPES = {"activation", "inhibition", "phosphorylation", "ubiquitination",
              "binding", "recruitment", "transport", "containment"}
DEFAULT_LABEL = {"phosphorylation": "P", "ubiquitination": "Ub", "binding": "结合",
                 "recruitment": "募集", "transport": "转运"}


class EditError(RuntimeError):
    pass


def _find_entity(spec: dict, ref: str) -> dict:
    for e in spec["entities"]:
        if e["id"] == ref:
            return e
    for e in spec["entities"]:
        if e["label"] == ref or e.get("core") == ref:
            return e
    raise EditError(f"edit_target_not_found: entity {ref!r}")


def _find_edge(spec: dict, ref: str) -> dict:
    for ed in spec["edges"]:
        if ed["id"] == ref:
            return ed
    raise EditError(f"edit_target_not_found: edge {ref!r}")


def _migrate_keys(spec: dict, old_label: str, old_core: str,
                  new_label: str, new_core: str) -> None:
    for bucket in ("metrics", "metric_sources"):
        d = spec.get(bucket) or {}
        for old in {old_label, old_core}:
            if old and old in d:
                target = new_core or new_label
                if target not in d or old == new_core:
                    d[target] = d.pop(old)


def _as_number(value):
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return value
    try:
        return float(str(value))
    except (TypeError, ValueError):
        raise EditError(f"edit_value_not_numeric: {value!r}")


def apply_edits(spec: dict, edits: list) -> tuple[list[dict], set[str]]:
    records: list[dict] = []
    edited: set[str] = set()
    for idx, ed in enumerate(edits or []):
        if not isinstance(ed, dict):
            raise EditError(f"edit_invalid: item {idx} is not an object")
        op = str(ed.get("op") or "").strip()
        if op == "rename_label":
            ref = str(ed.get("entity") or ed.get("id") or ed.get("target") or "")
            e = _find_entity(spec, ref)
            to = str(ed.get("to") or ed.get("label") or ed.get("value") or "").strip()
            if not to:
                raise EditError(f"edit_invalid: rename_label needs 'to' (item {idx})")
            old_label, old_core = e["label"], e.get("core") or e["label"]
            sp, core = species_of(to)
            e["label"], e["species"], e["core"] = to, sp, core or to
            e["italic"] = e["type"] == "gene"
            _migrate_keys(spec, old_label, old_core, e["label"], e["core"])
            edited.add(e["id"])
            records.append({"index": idx, "op": op, "entity": e["id"],
                            "before": {"label": old_label},
                            "after": {"label": to}})
        elif op == "set_metric":
            ref = str(ed.get("entity") or ed.get("id") or ed.get("target") or "")
            e = _find_entity(spec, ref)
            metric = str(ed.get("metric") or ed.get("name") or "表达量")
            raw = ed.get("value", ed.get("to"))
            value = str(raw) if metric == "时间点" else _as_number(raw)
            key = e.get("core") or e["label"]
            before = ((spec.get("metrics") or {}).get(key) or {}).get(metric)
            spec.setdefault("metrics", {}).setdefault(key, {})[metric] = value
            spec.setdefault("metric_sources", {}).setdefault(key, {})[metric] = {
                "provenance": "edit"}
            edited.add(e["id"])
            records.append({"index": idx, "op": op, "entity": e["id"],
                            "before": {metric: before}, "after": {metric: value}})
        elif op == "add_edge":
            src_e = _find_entity(spec, str(ed.get("from") or ed.get("source") or ""))
            dst_e = _find_entity(spec, str(ed.get("to") or ed.get("target") or ""))
            etype = str(ed.get("type") or "activation")
            if etype not in EDGE_TYPES:
                raise EditError(f"edit_invalid: unknown edge type {etype!r}")
            evidence = str(ed.get("evidence") or "direct")
            if evidence not in {"inferred", "direct", "strong"}:
                evidence = "direct"
            taken = {x["id"] for x in spec["edges"]}
            new_id = str(ed.get("id") or "")
            if not new_id:
                n = len(spec["edges"]) + 1
                while f"edge-{n}" in taken:
                    n += 1
                new_id = f"edge-{n}"
            edge = {"id": new_id, "from": src_e["id"], "to": dst_e["id"],
                    "type": etype, "verb": ed.get("verb"),
                    "evidence": evidence,
                    "label": str(ed.get("label") or DEFAULT_LABEL.get(etype, etype)),
                    "source": {"provenance": "edit"}}
            spec["edges"].append(edge)
            records.append({"index": idx, "op": op, "edge": new_id,
                            "before": None,
                            "after": {"from": edge["from"], "to": edge["to"],
                                      "type": etype, "evidence": evidence}})
        elif op == "remove_edge":
            ref = str(ed.get("id") or ed.get("edge") or ed.get("target") or "")
            edge = _find_edge(spec, ref)
            spec["edges"].remove(edge)
            records.append({"index": idx, "op": op, "edge": edge["id"],
                            "before": {"from": edge["from"], "to": edge["to"],
                                       "type": edge["type"]},
                            "after": None})
        elif op == "set_compartment":
            ref = str(ed.get("entity") or ed.get("id") or ed.get("target") or "")
            e = _find_entity(spec, ref)
            to = str(ed.get("to") or ed.get("compartment") or ed.get("value") or "")
            if to not in ZONES:
                raise EditError(f"edit_invalid: unknown compartment {to!r}")
            before = e.get("compartment")
            e["compartment"] = to
            e.setdefault("compartment_candidates", [])
            if to not in e["compartment_candidates"]:
                e["compartment_candidates"].append(to)
            e["compartment_source"] = {"provenance": "edit"}
            edited.add(e["id"])
            records.append({"index": idx, "op": op, "entity": e["id"],
                            "before": {"compartment": before},
                            "after": {"compartment": to}})
        else:
            raise EditError(f"edit_invalid: unknown op {op!r} (item {idx})")
    return records, edited


def _result_shell(norm: dict, spec: dict, chk: list[dict], exports: dict,
                  records: list[dict], edited: set[str], starting: dict,
                  svg_path: str) -> dict:
    fails = [c for c in chk if c["status"] == "fail"]
    status = "success" if not fails and not spec.get("missing") else "partial"
    boxes = starting.get("boxes") or {}
    return {
        "case_id": spec.get("case_id", norm["case_id"]), "status": status,
        "mode": "bio-pathway-edit", "input_mode": "starting_figure",
        "starting_figure": svg_path, "starting_format": starting.get("format"),
        "figure": {"svg": os.path.join(exports.get("out_dir", ""), "figure.svg"),
                   "png": exports.get("png"), "pdf": exports.get("pdf")},
        "counts": {"entities": len(spec["entities"]), "edges": len(spec["edges"]),
                   "compartments": spec["compartments"],
                   "levels": spec["layout"]["n_levels"],
                   "feedback_edges": spec["layout"]["feedback_edges"]},
        "encodings": spec.get("encodings", {}),
        "checks": {"pass": sum(c["status"] == "pass" for c in chk),
                   "fail": len(fails),
                   "skipped": sum(c["status"] == "skipped" for c in chk),
                   "items": chk},
        "sources": {
            "entities": [{"id": e["id"], **e.get("source", {}),
                          "compartment_source": e.get("compartment_source", {})}
                         for e in spec["entities"]],
            "edges": [{"id": e["id"], **e.get("source", {})} for e in spec["edges"]],
            "metrics": [{"name": k, "metric": m, **s}
                        for k, v in (spec.get("metric_sources") or {}).items()
                        for m, s in v.items()],
            "encodings": [{"key": k, **s} for k, s in (spec.get("encoding_source") or {}).items()],
        },
        "uncertainty": spec.get("missing", []),
        "compartment_conflicts": spec.get("compartment_conflicts", []),
        "exports": exports,
        "edits_applied": len(records),
        "edits_failed": [],
        "edit_records": records,
        "edit": {"edited_entities": sorted(edited),
                 "preserved_entities": sum(1 for k in boxes if k not in edited),
                 "starting_entities": len(boxes),
                 "format": starting.get("format")},
    }


def run_edit(case: dict, out_dir: str) -> dict:
    norm = case["_normalized"]
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    if norm.get("starting_kind") == "raster":
        result = {
            "case_id": norm["case_id"], "status": "error",
            "input_mode": "starting_figure_raster",
            "error": ("starting_figure_raster: 位图不是可编辑源文件，拒绝编辑；"
                      "不做 OCR 假装"),
            "figure": {}, "counts": {}, "edits_applied": 0, "edits_failed": [],
            "checks": {"pass": 0, "fail": 0, "skipped": 0, "items": []},
        }
        with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=1)
        return result

    svg_in = norm["starting_figure"]
    with open(svg_in, encoding="utf-8") as fh:
        svg_text = fh.read()
    parsed = parse_svg(svg_text)
    spec = parsed["spec"]
    starting = parsed["starting"]
    spec["case_id"] = norm["case_id"]
    if case.get("title"):
        spec["title"] = str(case["title"])
    if not spec.get("title"):
        spec["title"] = norm.get("title") or norm["case_id"]

    records, edited = apply_edits(spec, norm.get("edits") or [])

    spec["encodings"] = build_encodings(spec)
    for k in spec["encodings"]:
        if k not in (spec.get("encoding_source") or {}):
            spec.setdefault("encoding_source", {})[k] = {
                "provenance": "edit" if records else "starting_svg"}
    spec["layout"] = layout(spec)
    spec["caption"] = caption(spec)
    spec["legend_items"] = build_legend(spec)

    boxes = starting.get("boxes") or {}
    spec["fixed_boxes"] = {
        k: {kk: vv for kk, vv in v.items() if kk in ("x", "y", "w", "h", "cx", "cy", "scale")}
        for k, v in boxes.items() if k not in edited}
    spec["edit"] = {
        "starting_figure": svg_in,
        "format": starting.get("format"),
        "edited_entities": sorted(edited),
        "starting_boxes": {k: {"x": v["x"], "y": v["y"], "w": v["w"], "h": v["h"],
                               "data_source": v.get("data_source", "")}
                           for k, v in boxes.items()},
        "records": records,
    }
    spec["material"] = {"source": "starting_figure", "path": svg_in,
                        "chars": len(svg_text), "lines": len(svg_text.splitlines())}

    svg_path = os.path.join(out_dir, "figure.svg")
    save_svg(spec, svg_path)
    with open(svg_path, encoding="utf-8") as fh:
        svg = fh.read()
    dpi = int(case.get("dpi", 300))
    width_mm = float(case.get("width_mm", 180))
    exp = export(svg_path, out_dir, stem="figure", dpi=dpi, width_mm=width_mm)
    exports = {"png": os.path.join(out_dir, "figure.png"),
               "pdf": os.path.join(out_dir, "figure.pdf"),
               "dpi": exp.get("dpi", dpi), "renderer": exp.get("renderer"),
               "out_dir": out_dir}
    chk = check_spec(spec, svg, exports, norm.get("text", ""),
                     input_mode="starting_figure")
    result = _result_shell(norm, spec, chk, exports, records, edited, starting, svg_in)
    with open(os.path.join(out_dir, "spec.json"), "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "verify_report.md"), "w", encoding="utf-8") as fh:
        fh.write(report(spec, chk, {"exports": exports}))
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    return result


def main() -> int:
    import argparse
    from load_case import CaseInputError, load_case

    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    a = ap.parse_args()
    try:
        case = load_case(a.case)
        res = run_edit(case, a.out)
    except (EditError, CaseInputError, FileNotFoundError) as exc:
        err = {"case_id": "", "status": "error", "input_mode": "starting_figure",
               "error": str(exc)}
        print(json.dumps(err, ensure_ascii=False))
        return 1
    print(json.dumps({"case_id": res["case_id"], "status": res["status"],
                      "input_mode": res.get("input_mode"),
                      "edits_applied": res.get("edits_applied", 0),
                      "edits_failed": res.get("edits_failed", []),
                      "pass": res["checks"]["pass"], "fail": res["checks"]["fail"],
                      "skipped": res["checks"]["skipped"]}, ensure_ascii=False))
    if res.get("status") == "error":
        return 1
    return 0 if res["checks"]["fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
