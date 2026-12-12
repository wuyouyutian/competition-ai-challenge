#!/usr/bin/env python3
"""L4：SVG 回读、三层对账、标注检查、导出占位。"""
from __future__ import annotations
import json, math, sys
from xml.etree import ElementTree as ET

NS = "{http://www.w3.org/2000/svg}"
TOL = 1e-3


def f3(v: float) -> str:
    return f"{float(v):.3f}"


def check(svg: str, bindings: dict, case: dict | None = None, dataset: dict | None = None) -> list[dict]:
    root = ET.fromstring(svg)
    res = []

    def add(cid, ok, detail, expected=None, actual=None):
        item = {"id": cid, "status": "pass" if ok else "fail", "detail": detail}
        if expected is not None:
            item["expected"] = expected
        if actual is not None:
            item["actual"] = actual
        res.append(item)

    # 1 data-* 回读
    marks = [e for e in root.iter() if e.get("data-mark")]
    by_id = {e.get("id"): e for e in marks}
    want = {b["geometry"]["svg_id"]: b for b in bindings["elements"]}
    missing = sorted(set(want) - set(by_id))
    extra = sorted(set(by_id) - set(want))
    add("data_count", len(marks) == len(want), f"SVG 图元 {len(marks)} / 绑定 {len(want)}；缺 {missing or '无'}；多 {extra or '无'}",
        str(len(want)), str(len(marks)))

    attr_bad, value_bad, geo_bad = [], [], []
    for sid, b in want.items():
        e = by_id.get(sid)
        if e is None:
            continue
        for attr, key in (("data-pane", "pane_id"), ("data-axis", "axis_id"),
                          ("data-row", "row_id"), ("data-field", "field")):
            if e.get(attr) != b.get(key):
                attr_bad.append((sid, attr, b.get(key), e.get(attr)))
        if abs(float(e.get("data-value", "nan")) - float(b["plot_value"])) > TOL:
            value_bad.append((sid, f3(b["plot_value"]), e.get("data-value")))
        g, mark = b["geometry"], b["mark"]
        if mark in ("bar", "heatmap_cell"):
            got = (e.get("x"), e.get("y"), e.get("width"), e.get("height"))
            exp = (f3(g["x_px"]), f3(g["y_top_px"]), f3(g["w_px"]), f3(g["h_px"]))
            if any(abs(float(a) - float(c)) > TOL for a, c in zip(got, exp)):
                geo_bad.append((sid, exp, got))
        elif mark == "error_bar":
            got = (e.get("x1"), e.get("y1"), e.get("y2"))
            exp = (f3(g["x_px"]), f3(g["y_top_px"]), f3(g["y_bottom_px"]))
            if any(abs(float(a) - float(c)) > TOL for a, c in zip(got, exp)):
                geo_bad.append((sid, exp, got))
        if b.get("stack"):
            if abs(float(e.get("data-y-bottom", "nan")) - g["y_bottom_px"]) > TOL:
                geo_bad.append((sid, ("data-y-bottom", f3(g["y_bottom_px"])), e.get("data-y-bottom")))
    add("data_fields", not attr_bad, f"pane/axis/row/field 不一致 {attr_bad or '无'}")
    add("data_values", not value_bad, f"data-value 与绑定价不一致 {value_bad or '无'}")
    add("data_geometry", not geo_bad, f"几何属性与绑定价不一致 {geo_bad or '无'}")
    add("stale_binding", not geo_bad,
        f"几何与绑定不一致，疑似手改导致 {geo_bad or '无'}" if geo_bad else "无手改导致的几何漂移")

    conflicts = []
    if dataset:
        rows = {r["row_id"]: r for t in dataset["tables"] for r in t["rows"]}
        for sid, exp, act in value_bad:
            b = want[sid]
            src = rows.get(b["row_id"], {}).get("values", {}).get(b["field"])
            if not isinstance(src, (int, float)) or abs(float(act) - float(src)) > TOL:
                conflicts.append((sid, src, act))
    add("source_value_conflict", not conflicts,
        f"图与源数据不一致（疑似手改，不是数据错） {conflicts or '无'}")

    # 2 三层对账
    data_err = None
    if case and dataset:
        marks_cfg = [m for m in case["figure"].get("marks", []) if m.get("stack")]
        tables = {t["name"]: t for t in dataset["tables"]}
        errs = []
        for m in marks_cfg:
            rows = tables.get(m["table"], {}).get("rows", [])
            cum = {}
            for r in rows:
                v = r["values"].get(m["y_field"])
                if not isinstance(v, (int, float)):
                    continue
                x = str(r["values"].get(m["x_field"]))
                before = cum.get(x, 0.0)
                el = next((b for b in bindings["elements"]
                           if b["pane_id"] == m["pane_id"] and b["axis_id"] == m["axis_id"]
                           and b["row_id"] == r["row_id"]), None)
                if el and el.get("stack"):
                    errs.append(abs(el["stack"]["cumulative_before"] - before))
                cum[x] = before + float(v)
        data_err = round(max(errs), 6) if errs else 0.0
        add("recon_data", data_err <= 1e-6, f"源表重算 vs build 累计，最大误差 {data_err}")
    else:
        add("recon_data", True, "未提供 case/dataset，跳过源表重算")

    # log 坐标反算
    panels = {p["pane_id"]: p for p in bindings["panels"]}
    axes = {a["axis_id"]: a for a in bindings["axes"]}
    log_err = []
    for b in bindings["elements"]:
        if b["mark"] == "error_bar" or "log10" not in b["transform_chain"]:
            continue
        ax, p = axes[b["axis_id"]], panels[b["pane_id"]]
        lo, hi = ax["y"]["resolved_limits"]
        val = b["plot_value"] + (b["stack"]["cumulative_before"] if b.get("stack") else 0)
        exp = p["rect_px"][1] + p["rect_px"][3] * (1 - (math.log10(val) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)))
        log_err.append(abs(exp - b["geometry"]["y_top_px"]))
    add("recon_log", max(log_err, default=0) <= 0.01, f"log10 坐标反算最大偏差 {round(max(log_err, default=0), 6)} px")

    # y_bottom 反算
    geom_err, worst = [], None
    for b in bindings["elements"]:
        if not b.get("stack"):
            continue
        ax, p = axes[b["axis_id"]], panels[b["pane_id"]]
        lo, hi = ax["y"]["resolved_limits"]
        el = by_id.get(b["geometry"]["svg_id"])
        y = float(el.get("data-y-bottom")) if el is not None and el.get("data-y-bottom") else b["geometry"]["y_bottom_px"]
        t = 1 - (y - p["rect_px"][1]) / p["rect_px"][3]
        got = 10 ** (math.log10(lo) + t * (math.log10(hi) - math.log10(lo))) if ax["y"].get("scale") == "log10" else lo + t * (hi - lo)
        want_v = b["stack"]["cumulative_before"] if b["stack"]["index"] > 0 else float(ax["y"].get("baseline", lo))
        e = abs(got - want_v)
        geom_err.append(e)
        if worst is None or e > worst[1]:
            worst = (b["element_id"], e, round(want_v, 6), round(got, 6))
    det = f"y_bottom 反算最大误差 {round(max(geom_err, default=0), 6)}（值单位）"
    if worst and worst[1] > 1e-4:
        det += f"；最差 {worst[0]} 期望 {worst[2]} 实际 {worst[3]}"
    add("recon_geometry", max(geom_err, default=0) <= 1e-4, det,
        str(worst[2]) if worst else None, str(worst[3]) if worst else None)

    # 3 标注
    unit_bad = []
    for aid, ax in axes.items():
        unit = str(ax["y"].get("unit", ""))
        if not unit:
            continue
        el = next((e for e in root.iter() if e.get("data-axis") == aid
                   and e.get("data-orientation") == "y" and e.get("data-role") == "axis_label"), None)
        if el is None:
            unit_bad.append((aid, unit, "missing label"))
        elif el.get("data-unit") != unit or unit not in ("".join(el.itertext())):
            unit_bad.append((aid, unit, el.get("data-unit")))
    add("label_units", not unit_bad, f"轴单位不一致 {unit_bad or '无'}", "axis.unit", str(unit_bad))

    legend_bad = []
    for lg in bindings.get("legends", []):
        want_s = {x["series_id"] for x in lg.get("entries", [])}
        got_s = {e.get("data-series-id") for e in root.iter()
                 if e.get("data-legend-id") == lg["legend_id"]}
        if want_s - got_s:
            legend_bad.append((lg["legend_id"], sorted(want_s - got_s)))
    add("legend_coverage", not legend_bad, f"图例缺条目 {legend_bad or '无'}")

    W, H = bindings["canvas"]["width_px"], bindings["canvas"]["height_px"]
    overflow = []
    for e in root.iter():
        if e.tag != NS + "text":
            continue
        x, y = float(e.get("x", 0)), float(e.get("y", 0))
        fs = float(e.get("font-size", 12))
        txt = "".join(e.itertext())
        w = sum(1.0 if ord(ch) > 127 else 0.55 for ch in txt) * fs
        anchor = e.get("text-anchor", "start")
        left = x - w if anchor == "end" else x - w / 2 if anchor == "middle" else x
        if left < 0 or left + w > W or y < fs or y > H:
            overflow.append((e.get("id", "text"), round(left, 1), round(left + w, 1), y))
    add("text_bbox", not overflow, f"文字溢出 {overflow or '无'}")

    # 4 导出
    add("export_check", True, "not_applicable：本轮只交付 SVG，无 PNG/PDF 导出件，导出检查留到 L5",
        "至少一种导出件", "none")
    return res


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--bindings", required=True)
    ap.add_argument("--case", default="")
    ap.add_argument("--dataset", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    svg = open(a.svg, encoding="utf-8").read()
    b = json.load(open(a.bindings, encoding="utf-8"))
    case = json.load(open(a.case, encoding="utf-8")) if a.case else None
    ds = json.load(open(a.dataset, encoding="utf-8")) if a.dataset else None
    checks = check(svg, b, case, ds)
    if a.out:
        json.dump(checks, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    fails = [c for c in checks if c["status"] == "fail"]
    print(json.dumps({"checks": len(checks), "fails": [c["id"] for c in fails]}, ensure_ascii=False))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
