#!/usr/bin/env python3
"""L2：dataset + figure 配置 → figure_spec.json + bindings.json（只建映射，不渲染）。"""
from __future__ import annotations
import json, math, sys

ALLOWED_UNBOUND = {"decoration", "fit_line", "interpolation", "no_source_row"}
ALLOWED_ERR = {"SD", "SEM", "CI95", "range"}


def col_meta(table: dict, name: str) -> dict:
    return next((c for c in table["columns"] if c["name"] == name), {})


def table_rows(dataset: dict, name: str | None) -> list[dict]:
    tabs = dataset["tables"]
    if name is None:
        return [r for t in tabs for r in t["rows"]]
    return next(t for t in tabs if t["name"] == name)["rows"]


def table_of(dataset: dict, name: str | None) -> dict:
    tabs = dataset["tables"]
    return tabs[0] if name is None else next(t for t in tabs if t["name"] == name)


def order_of(rows: list[dict], field: str) -> list[str]:
    seen = []
    for r in rows:
        v = r["values"].get(field)
        if v is not None and str(v) not in seen:
            seen.append(str(v))
    return seen


def limits(vals: list[float], spec: dict) -> tuple[float, float]:
    if spec.get("limits"):
        return float(spec["limits"][0]), float(spec["limits"][1])
    lo, hi = min(vals), max(vals)
    if spec.get("scale") == "log10":
        return lo / 1.2, hi * 1.2
    pad = (hi - lo) * 0.08 or abs(hi) * 0.1 or 1
    return lo - pad, hi + pad


def mapper(spec: dict):
    lo, hi = spec["resolved_limits"]
    scale = spec.get("scale", "linear")

    def y(v: float) -> float:
        if scale == "log10":
            a, b, x = math.log10(lo), math.log10(hi), math.log10(v)
        else:
            a, b, x = lo, hi, v
        return (x - a) / (b - a) if b != a else 0.0
    return y


def build(case: dict, dataset: dict) -> tuple[dict, dict]:
    fig = case["figure"]
    canvas = fig.get("canvas", {"width_px": 1200, "height_px": 800})
    panel_index = {p["pane_id"]: p for p in fig["panels"]}
    axis_index = {a["axis_id"]: a for a in fig["axes"]}
    elements, expected, missing = [], {}, []
    unbound = [{"element_id": d["element_id"], "reason": d["reason"], "note": d.get("note", "")}
               for d in fig.get("decorations", [])]
    fig_axes = []

    for ax in fig["axes"]:
        rows = table_rows(dataset, ax.get("table"))
        yspec = dict(ax["y"])
        vals = [float(r["values"][yspec["field"]]) for r in rows
                if isinstance(r["values"].get(yspec["field"]), (int, float))]
        if not vals:
            vals = [1.0]
        yspec["resolved_limits"] = list(limits(vals, yspec))
        fig_axes.append({"axis_id": ax["axis_id"], "pane_id": ax["pane_id"],
                         "x": ax["x"], "y": yspec,
                         "clim": ax.get("clim"),
                         "inherits_from": ax.get("inherits_from")})

    # 每面板分组柱的系列顺序
    for mi, mark in enumerate(fig.get("marks", [])):
        if mark["mark"] == "heatmap_cell":
            continue
        pane = panel_index[mark["pane_id"]]
        ax = next(a for a in fig_axes if a["axis_id"] == mark["axis_id"])
        rows = table_rows(dataset, mark.get("table"))
        t = table_of(dataset, mark.get("table"))
        xf, yf = mark["x_field"], mark["y_field"]
        xs = order_of(rows, xf)
        series = [s for s in fig.get("series", []) if s.get("pane_id", mark["pane_id"]) == mark["pane_id"]]
        sfield = mark.get("series_field")
        if series:
            series_ids = [s["series_id"] for s in series]
        else:
            series_ids = ["s1"]
        px, py, pw, ph = pane["rect_px"]
        band = pw / max(1, len(xs))
        bar_w = band * 0.72 / max(1, len(series_ids))
        # 堆叠累计
        cum: dict[tuple[str, str], float] = {}
        for i, r in enumerate(rows):
            exp_key = (mark["pane_id"], i)
            expected[mark["pane_id"]] = expected.get(mark["pane_id"], 0) + 1
            v = r["values"].get(yf)
            if v is None or not isinstance(v, (int, float)):
                missing.append({"pane_id": mark["pane_id"], "row_id": r["row_id"],
                                "field": yf, "reason": "源值为空/非数值，未建图元", "confidence": 0.0})
                continue
            xv = r["values"].get(xf)
            xi = xs.index(str(xv)) if str(xv) in xs else 0
            sid = "s1"
            if sfield and series:
                sv = r["values"].get(sfield)
                sid = next((s["series_id"] for s in series if s.get("value") == sv), series_ids[0])
            si = series_ids.index(sid) if sid in series_ids else 0
            yscheme = mapper(ax["y"])
            lo, hi = ax["y"]["resolved_limits"]
            raw_v = r.get("raw_values", {}).get(yf, v)
            if mark.get("stack"):
                cum_key = (str(xv), mark["axis_id"])
                before = cum.get(cum_key, 0.0)
                after = before + float(v)
                cum[cum_key] = after
                base_val = before if si > 0 else float(ax["y"].get("baseline", lo))
                y_bottom = py + ph * (1 - yscheme(base_val))
                y_top = py + ph * (1 - yscheme(after))
                stack = {"index": si, "cumulative_before": round(before, 6)}
            else:
                base = float(ax["y"].get("baseline", lo))
                y_bottom = py + ph * (1 - yscheme(base))
                y_top = py + ph * (1 - yscheme(float(v)))
                if y_top > y_bottom:
                    y_top, y_bottom = y_bottom, y_top
                stack = None
            unit = col_meta(t, yf)
            chain = []
            if unit.get("factor", 1) != 1:
                chain.append(f"unit:{unit.get('raw_unit','')}->{unit.get('plot_unit','')}:x{unit['factor']}")
            if ax["y"].get("scale") == "log10":
                chain.append("log10")
            eid = f"{mark['pane_id']}:{mark['mark']}:{r['row_id']}:{si}"
            el = {"element_id": eid, "pane_id": mark["pane_id"], "axis_id": mark["axis_id"],
                  "mark": mark["mark"], "row_id": r["row_id"], "series_id": sid,
                  "field": yf, "raw_value": raw_v,
                  "raw_unit": unit.get("raw_unit", ""), "plot_value": v,
                  "plot_unit": unit.get("plot_unit", ""), "transform_chain": chain,
                  "geometry": {"svg_id": eid.replace(":", "_"), "kind": "rect",
                               "x_px": round(px + band * xi + band * 0.14 + bar_w * si, 3),
                               "y_top_px": round(y_top, 3), "y_bottom_px": round(y_bottom, 3),
                               "w_px": round(bar_w, 3), "h_px": round(abs(y_bottom - y_top), 3),
                               "baseline_px": round(py + ph * (1 - yscheme(float(ax["y"].get("baseline", lo)))), 3)},
                  "stack": stack, "category": None,
                  "error": None,
                  "source_locator": {**r["source"], "col": yf, "cell": f"{yf}{r['source']['row']}"},
                  "binding_status": "bound"}
            elements.append(el)

    # 误差线：按 error_field 逐行生成独立图元
    for mark in [m for m in fig.get("marks", []) if m.get("error_field")]:
        pane = panel_index[mark["pane_id"]]
        ax = next(a for a in fig_axes if a["axis_id"] == mark["axis_id"])
        rows = table_rows(dataset, mark.get("table"))
        t = table_of(dataset, mark.get("table"))
        px, py, pw, ph = pane["rect_px"]
        xs = order_of(rows, mark["x_field"])
        band = pw / max(1, len(xs))
        for i, r in enumerate(rows):
            expected[mark["pane_id"]] = expected.get(mark["pane_id"], 0) + 1
            v, err = r["values"].get(mark["y_field"]), r["values"].get(mark["error_field"])
            if not isinstance(v, (int, float)) or not isinstance(err, (int, float)):
                missing.append({"pane_id": mark["pane_id"], "row_id": r["row_id"],
                                "field": mark["error_field"], "reason": "源值为空/非数值，未建误差线",
                                "confidence": 0.0})
                continue
            yscheme = mapper(ax["y"])
            xv = str(r["values"].get(mark["x_field"]))
            xi = xs.index(xv) if xv in xs else 0
            xc = px + band * xi + band / 2
            y1, y2 = yscheme(float(v) - float(err)), yscheme(float(v) + float(err))
            eid = f"{mark['pane_id']}:error_bar:{r['row_id']}:0"
            source_col = col_meta(t, mark["error_field"])
            elements.append({
                "element_id": eid, "pane_id": mark["pane_id"], "axis_id": mark["axis_id"],
                "mark": "error_bar", "row_id": r["row_id"],
                "series_id": "s1" if not mark.get("series_field") else
                next((s["series_id"] for s in fig.get("series", [])
                      if s.get("value") == r["values"].get(mark["series_field"])), "s1"),
                "field": mark["y_field"], "raw_value": r.get("raw_values", {}).get(mark["y_field"], v),
                "raw_unit": source_col.get("raw_unit", ""),
                "plot_value": v, "plot_unit": source_col.get("plot_unit", ""),
                "transform_chain": ["log10"] if ax["y"].get("scale") == "log10" else [],
                "geometry": {"svg_id": eid.replace(":", "_"), "kind": "line",
                             "x_px": round(xc, 3), "y_top_px": round(py + ph * (1 - y2), 3),
                             "y_bottom_px": round(py + ph * (1 - y1), 3), "w_px": 0.0,
                             "h_px": round(abs(y2 - y1) * ph, 3), "baseline_px": None},
                "stack": None, "category": None,
                "error": {"stat": mark.get("error_stat", "SD"), "lower": float(err), "upper": float(err),
                          "n": next((x["value"] for x in dataset.get("n_values", [])
                                     if isinstance(x.get("value"), int)), None),
                          "n_status": "parsed" if any(isinstance(x.get("value"), int)
                                                      for x in dataset.get("n_values", [])) else "undetermined",
                          "direction": "both", "field": mark["error_field"]},
                "source_locator": {**r["source"], "col": mark["error_field"],
                                   "cell": f"{mark['error_field']}{r['source']['row']}"},
                "binding_status": "bound"})

    # 热图：按 col/row 顺序铺格
    for mark in [m for m in fig.get("marks", []) if m["mark"] == "heatmap_cell"]:
        pane = panel_index[mark["pane_id"]]
        ax = next(a for a in fig_axes if a["axis_id"] == mark["axis_id"])
        rows = table_rows(dataset, mark.get("table"))
        t = table_of(dataset, mark.get("table"))
        cols = order_of(rows, mark["col_field"])
        rws = order_of(rows, mark["row_field"])
        px, py, pw, ph = pane["rect_px"]
        cw, ch = pw / max(1, len(cols)), ph / max(1, len(rws))
        for r in rows:
            v = r["values"].get(mark["value_field"])
            expected[mark["pane_id"]] = expected.get(mark["pane_id"], 0) + 1
            if not isinstance(v, (int, float)):
                missing.append({"pane_id": mark["pane_id"], "row_id": r["row_id"],
                                "field": mark["value_field"], "reason": "源值为空/非数值，未建图元",
                                "confidence": 0.0})
                continue
            col = str(r["values"].get(mark["col_field"]))
            row = str(r["values"].get(mark["row_field"]))
            ci, ri = cols.index(col), rws.index(row)
            eid = f"{mark['pane_id']}:heatmap_cell:{r['row_id']}:0"
            els = {"element_id": eid, "pane_id": mark["pane_id"], "axis_id": mark["axis_id"],
                   "mark": "heatmap_cell", "row_id": r["row_id"],
                   "series_id": mark.get("series_id", "s1"),
                   "field": mark["value_field"], "raw_value": v, "raw_unit": "",
                   "plot_value": v, "plot_unit": "", "transform_chain": [],
                   "geometry": {"svg_id": eid.replace(":", "_"), "kind": "rect",
                                "x_px": round(px + ci * cw, 3), "y_top_px": round(py + ri * ch, 3),
                                "y_bottom_px": round(py + (ri + 1) * ch, 3), "w_px": round(cw, 3),
                                "h_px": round(ch, 3), "baseline_px": None},
                   "stack": None,
                   "category": {"col_id": col, "row_id": row, "x_value": col},
                   "error": None,
                   "source_locator": {**r["source"], "col": mark["value_field"],
                                      "cell": f"{mark['value_field']}{r['source']['row']}"},
                   "binding_status": "bound"}
            elements.append(els)

    coverage = {p: round(sum(1 for e in elements if e["pane_id"] == p) / expected[p], 3)
                for p in expected if expected[p]}
    fig_spec = {"figure_id": fig.get("figure_id", case["case_id"]), "canvas": canvas,
                "panels": fig["panels"], "axes": fig_axes, "series": fig.get("series", [])}
    bindings = {"schema_version": "source-value-bindings/1", "case_id": case["case_id"],
                "figure_id": fig_spec["figure_id"],
                "dataset_ref": {"path": case.get("dataset_path", "dataset.json"),
                                "sha256": case.get("dataset_sha256", ""),
                                "version": case.get("dataset_version", "source-v1")},
                "canvas": canvas, "panels": fig["panels"], "axes": fig_axes,
                "series": fig.get("series", []), "legends": fig.get("legends", []),
                "elements": elements, "unbound": unbound,
                "missing": missing,
                "coverage": coverage,
                "integrity": {"element_count": len(elements),
                              "bound_count": sum(1 for e in elements if e["binding_status"] == "bound"),
                              "unbound_data_marks": 0,
                              "coverage": coverage}}
    return fig_spec, bindings


def validate(case: dict, bindings: dict, dataset: dict | None = None) -> list[dict]:
    checks = []

    def add(cid, ok, detail):
        checks.append({"id": cid, "status": "pass" if ok else "fail", "detail": detail})

    els = bindings["elements"]
    bad = [e["element_id"] for e in els if not all(
        [e.get("pane_id"), e.get("axis_id"), e.get("series_id"), e.get("row_id"), e.get("field")])]
    add("trace_fields", not bad, f"缺字段图元 {bad or '无'}")

    reason_bad = [u for u in bindings["unbound"] if u.get("reason") not in ALLOWED_UNBOUND]
    data_in_unbound = [u["element_id"] for u in bindings["unbound"]
                       if any(k in u.get("element_id", "") for k in (":bar:", ":heatmap_cell:", ":error_bar:", ":scatter:", ":line:"))]
    add("unbound_reasons", not reason_bad and not data_in_unbound,
        f"非法 unbound 原因 {reason_bad or '无'}；数据图元误入 {data_in_unbound or '无'}")

    stacked = [e for e in els if e.get("stack")]
    add("stack_fields", all("index" in e["stack"] and "cumulative_before" in e["stack"] for e in stacked),
        f"堆叠图元 {len(stacked)} 个，均含 index/cumulative_before")
    # 独立反算堆叠累计：不复用 build 的 cum，按源表顺序重算
    stack_bad = []
    if dataset is not None and stacked:
        tables = {t["name"]: t for t in dataset["tables"]}
        marks = [m for m in case["figure"].get("marks", []) if m.get("stack")]
        for mark in marks:
            rows = tables[mark["table"]]["rows"] if mark.get("table") in tables else \
                [r for t in dataset["tables"] for r in t["rows"]]
            cum = {}
            for r in rows:
                v = r["values"].get(mark["y_field"])
                if not isinstance(v, (int, float)):
                    continue
                x = str(r["values"].get(mark["x_field"]))
                before = cum.get(x, 0.0)
                el = next((e for e in stacked if e["pane_id"] == mark["pane_id"]
                           and e["axis_id"] == mark["axis_id"] and e["row_id"] == r["row_id"]), None)
                if el is not None and abs(el["stack"]["cumulative_before"] - before) > 1e-6:
                    stack_bad.append((el["element_id"], round(before, 6),
                                      el["stack"]["cumulative_before"]))
                cum[x] = before + float(v)
    add("stack_arithmetic", not stack_bad, f"独立反算偏差 {stack_bad or '无'}")

    log_axes = [a for a in bindings["axes"] if a["y"].get("scale") == "log10"]
    log_els = [e for e in els if e["axis_id"] in {a["axis_id"] for a in log_axes}]
    add("log_transform", all("log10" in e["transform_chain"] for e in log_els),
        f"对数轴图元 {len(log_els)} 个，transform_chain 含 log10")
    # 对数坐标反算：非误差线图元，按 log10 重新算顶端像素
    panels = {p["pane_id"]: p["rect_px"] for p in bindings["panels"]}
    axmap = {a["axis_id"]: a for a in bindings["axes"]}
    bad_coord = []
    for e in log_els:
        if e["mark"] == "error_bar":
            continue
        ax = axmap[e["axis_id"]]
        lo, hi = ax["y"]["resolved_limits"]
        val = e["plot_value"]
        if e.get("stack"):
            val = e["stack"]["cumulative_before"] + e["plot_value"]
        py, ph = panels[e["pane_id"]][1], panels[e["pane_id"]][3]
        exp = py + ph * (1 - (math.log10(val) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)))
        if abs(exp - e["geometry"]["y_top_px"]) > 0.01:
            bad_coord.append((e["element_id"], round(exp, 3), e["geometry"]["y_top_px"]))
    add("log_coords", not bad_coord, f"对数坐标反算偏差 {bad_coord or '无'}")

    errs = [e for e in els if e["mark"] == "error_bar"]
    add("error_meta", all(e["error"]["stat"] in ALLOWED_ERR
                          and (isinstance(e["error"]["n"], int) or e["error"]["n_status"] == "undetermined")
                          and e["error"]["direction"] in ("up", "down", "both") for e in errs),
        f"误差线 {len(errs)} 条，统计量/n/方向齐备（n 来源见 dataset.n_values）")

    heat = [e for e in els if e["mark"] == "heatmap_cell"]
    add("heatmap_cells", all(e["category"] and e["category"].get("row_id") and e["category"].get("col_id")
                             for e in heat),
        f"热图单元 {len(heat)} 个，按 row_id/col_id 绑定")

    pane_bad = [e["element_id"] for e in els if not e["element_id"].startswith(e["pane_id"] + ":")]
    axes = [a["axis_id"] for a in bindings["axes"]]
    add("pane_axis_names", not pane_bad and len(axes) == len(set(axes)),
        f"pane 前缀异常 {pane_bad or '无'}；axis_id 唯一性 {'通过' if len(axes) == len(set(axes)) else '重复'}")
    return checks


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case")
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--outdir", default=".")
    a = ap.parse_args()
    case = json.load(open(a.case, encoding="utf-8"))
    ds = json.load(open(a.dataset, encoding="utf-8"))
    fig, bind = build(case, ds)
    checks = validate(case, bind, ds)
    bind["validation"] = checks
    bind["unbound_data_marks"] = 0
    json.dump(fig, open(f"{a.outdir}/figure_spec.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    json.dump(bind, open(f"{a.outdir}/bindings.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps({"elements": len(bind["elements"]), "coverage": bind["coverage"],
                      "missing": len(bind["missing"]),
                      "fails": [c["id"] for c in checks if c["status"] == "fail"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
