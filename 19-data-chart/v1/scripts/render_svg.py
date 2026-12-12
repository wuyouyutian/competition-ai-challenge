#!/usr/bin/env python3
"""L3：bindings → 确定性 SVG；每图元带 data-*，字体记录实际解析结果。"""
from __future__ import annotations
import hashlib, json, os, subprocess, sys
from xml.sax.saxutils import escape, quoteattr

FONT_CHAIN = ["Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Zen Hei", "Noto Sans", "DejaVu Sans"]
PALETTE = ["#440154", "#3B528B", "#21918C", "#5EC962", "#FDE725"]


def resolve_font() -> dict:
    families = []
    try:
        r = subprocess.run(["fc-list", ":lang=zh", "family"], capture_output=True, text=True, timeout=10)
        families = [x.strip() for x in r.stdout.split(",") if x.strip()]
    except Exception:
        families = []
    for cand in FONT_CHAIN:
        if any(cand in f for f in families):
            return {"chain": FONT_CHAIN, "resolved": cand, "source": "fc-list :lang=zh"}
    try:
        r = subprocess.run(["fc-list", "family"], capture_output=True, text=True, timeout=10)
        allf = [x.strip() for x in r.stdout.split(",") if x.strip()]
        for cand in FONT_CHAIN:
            if any(cand in f for f in allf):
                return {"chain": FONT_CHAIN, "resolved": cand, "source": "fc-list family"}
    except Exception:
        pass
    return {"chain": FONT_CHAIN, "resolved": "sans-serif", "source": "fallback: fontconfig unavailable"}


def num(v: float) -> str:
    return f"{v:.3f}"


def heat_color(t: float) -> str:
    t = max(0.0, min(1.0, t))
    pos = t * (len(PALETTE) - 1)
    i = min(int(pos), len(PALETTE) - 2)
    f = pos - i
    a = [int(PALETTE[i][j:j+2], 16) for j in (1, 3, 5)]
    b = [int(PALETTE[i+1][j:j+2], 16) for j in (1, 3, 5)]
    return "#" + "".join(f"{round(a[k] + (b[k]-a[k])*f):02X}" for k in range(3))


def render(bindings: dict, spec: dict) -> tuple[str, dict]:
    font = resolve_font()
    W, H = bindings["canvas"]["width_px"], bindings["canvas"]["height_px"]
    panels = {p["pane_id"]: p for p in bindings["panels"]}
    axes = {a["axis_id"]: a for a in bindings["axes"]}
    series = {s["series_id"]: s for s in bindings.get("series", [])}
    overrides = spec.get("element_styles", {})
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
           f'<title>{escape(bindings.get("figure_id", "figure"))}</title>',
           f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF"/>']
    # 面板框与字母
    for pid in sorted(panels):
        p = panels[pid]
        x, y, w, h = p["rect_px"]
        out.append(f'<rect id="panel_{pid}" x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" '
                   f'fill="none" stroke="#D0D0D0" stroke-width="1"/>')
        out.append(f'<text id="panel_label_{pid}" x="{num(x+8)}" y="{num(y+26)}" font-size="20" '
                   f'font-family={quoteattr(", ".join(FONT_CHAIN))} data-font-resolved={quoteattr(font["resolved"])} '
                   f'fill="#111111">{escape(p.get("label", pid))}</text>')
    # 轴标签（含单位，供 L4 标注检查）
    for aid in sorted(axes):
        ax = axes[aid]
        p = panels[ax["pane_id"]]
        x, y, w, h = p["rect_px"]
        ylab = f'{ax["y"].get("field", "value")} ({ax["y"].get("unit", "")})'
        out.append(f'<text id="axis_y_{aid}" data-axis="{escape(aid)}" data-role="axis_label" '
                   f'data-orientation="y" data-unit={quoteattr(str(ax["y"].get("unit", "")))} '
                   f'x="{num(x+4)}" y="{num(y+h/2)}" font-size="14" text-anchor="start" '
                   f'font-family={quoteattr(", ".join(FONT_CHAIN))} data-font-resolved={quoteattr(font["resolved"])} '
                   f'fill="#333333">{escape(ylab)}</text>')
        xlab = f'{ax["x"].get("field", "x")} ({ax["x"].get("unit", "")})'
        out.append(f'<text id="axis_x_{aid}" data-axis="{escape(aid)}" data-role="axis_label" '
                   f'data-orientation="x" data-unit={quoteattr(str(ax["x"].get("unit", "")))} '
                   f'x="{num(x+w/2)}" y="{num(y+h+22)}" font-size="14" text-anchor="middle" '
                   f'font-family={quoteattr(", ".join(FONT_CHAIN))} data-font-resolved={quoteattr(font["resolved"])} '
                   f'fill="#333333">{escape(xlab)}</text>')
    # 图例
    out.append('<g id="legend-layer">')
    for lg in sorted(bindings.get("legends", []), key=lambda z: z["legend_id"]):
        lx, ly = W - 230, 30
        for j, ent in enumerate(sorted(lg.get("entries", []), key=lambda z: z.get("order", 0))):
            sid = ent["series_id"]
            color = series.get(sid, {}).get("color") or "#4C72B0"
            yy = ly + j * 22
            out.append(f'<g id="legend_{escape(lg["legend_id"])}_{escape(sid)}" data-legend-id="{escape(lg["legend_id"])}" '
                       f'data-series-id="{escape(sid)}" data-role="legend_entry">'
                       f'<rect x="{num(lx)}" y="{num(yy)}" width="12" height="12" fill="{color}"/>'
                       f'<text x="{num(lx+18)}" y="{num(yy+11)}" font-size="14" '
                       f'font-family={quoteattr(", ".join(FONT_CHAIN))} data-font-resolved={quoteattr(font["resolved"])} '
                       f'fill="#333333">{escape(ent.get("label", sid))}</text></g>')
    out.append('</g>')
    out.append('<g id="data-layer">')
    for e in sorted(bindings["elements"], key=lambda x: x["element_id"]):
        g = e["geometry"]
        sid = g["svg_id"]
        common = (f'id="{escape(sid)}" data-pane="{escape(e["pane_id"])}" data-axis="{escape(e["axis_id"])}" '
                  f'data-row="{escape(e["row_id"])}" data-field="{escape(e["field"])}" '
                  f'data-value="{num(float(e["plot_value"]))}" data-mark="{escape(e["mark"])}" '
                  f'data-raw-value="{num(float(e["raw_value"])) if isinstance(e["raw_value"], (int,float)) else escape(str(e["raw_value"]))}" '
                  f'data-transform="{escape("|".join(e["transform_chain"]))}"')
        if e["mark"] == "bar":
            color = overrides.get(e["element_id"], {}).get("color") \
                or series.get(e["series_id"], {}).get("color") or "#4C72B0"
            extra = ""
            if e.get("stack"):
                extra = f' data-stack-index="{e["stack"]["index"]}" data-cumulative-before="{num(e["stack"]["cumulative_before"])}" data-y-bottom="{num(g["y_bottom_px"])}" data-y-top="{num(g["y_top_px"])}"'
            out.append(f'<rect {common}{extra} x="{num(g["x_px"])}" y="{num(g["y_top_px"])}" '
                       f'width="{num(g["w_px"])}" height="{num(g["h_px"])}" fill="{color}" stroke="none"/>')
        elif e["mark"] == "error_bar":
            x = g["x_px"]
            out.append(f'<line {common} x1="{num(x)}" y1="{num(g["y_top_px"])}" x2="{num(x)}" '
                       f'y2="{num(g["y_bottom_px"])}" stroke="#333333" stroke-width="1.5"/>')
            for yy in (g["y_top_px"], g["y_bottom_px"]):
                out.append(f'<line x1="{num(x-4)}" y1="{num(yy)}" x2="{num(x+4)}" y2="{num(yy)}" '
                           f'stroke="#333333" stroke-width="1.5"/>')
        elif e["mark"] == "heatmap_cell":
            ax = axes[e["axis_id"]]
            clim = ax.get("clim") or {}
            lo, hi = clim.get("min", 0), clim.get("max", 1)
            t = (float(e["plot_value"]) - lo) / (hi - lo) if hi != lo else 0
            out.append(f'<rect {common} x="{num(g["x_px"])}" y="{num(g["y_top_px"])}" '
                       f'width="{num(g["w_px"])}" height="{num(g["h_px"])}" fill="{heat_color(t)}" '
                       f'stroke="#FFFFFF" stroke-width="1"/>')
    out.append('</g>')
    out.append('</svg>')
    svg = "\n".join(out) + "\n"
    meta = {"schema": "source-value-svg/1", "case_id": bindings["case_id"],
            "figure_id": bindings.get("figure_id", ""), "width_px": W, "height_px": H,
            "dpi": 96, "font": font, "elements": len(bindings["elements"]),
            "sha256": hashlib.sha256(svg.encode("utf-8")).hexdigest(),
            "timestamp": None, "random_ids": False}
    return svg, meta


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--bindings", required=True)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--meta", default="")
    a = ap.parse_args()
    b = json.load(open(a.bindings, encoding="utf-8"))
    s = json.load(open(a.spec, encoding="utf-8"))
    svg, meta = render(b, s)
    open(a.out, "w", encoding="utf-8").write(svg)
    if a.meta:
        json.dump(meta, open(a.meta, "w", encoding="utf-8"), ensure_ascii=False,
                  indent=1, sort_keys=True)
    print(json.dumps({"bytes": len(svg.encode("utf-8")), "sha256": meta["sha256"][:16],
                      "font": meta["font"]["resolved"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
