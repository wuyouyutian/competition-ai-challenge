#!/usr/bin/env python3
"""Self-check for the S05 curve-digitizing skill.

All test images are generated synthetically in a temporary directory from known
truth. No binary/image fixtures are stored in the submission package.
"""
from __future__ import annotations

import csv
import json
import math
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


W, H = 800, 600
LEFT, TOP, RIGHT, BOTTOM = 110, 70, 720, 500


def _font(size: int = 12):
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    ):
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def _run(script: Path, image: Path, meta: Path, out: Path):
    return subprocess.run(
        [sys.executable, "-B", str(script), str(image), str(meta), str(out)],
        capture_output=True, text=True, timeout=180,
    )


def _frame(draw: ImageDraw.ImageDraw):
    draw.rectangle([LEFT, TOP, RIGHT, BOTTOM], outline="#222222", width=2)


def _draw_linear_case(path: Path, with_legend: bool = True, jpeg: bool = False):
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    _frame(d)
    small = _font(12)
    x_ticks, y_ticks = [], []
    for v in range(0, 11, 2):
        px = LEFT + (v / 10) * (RIGHT - LEFT)
        x_ticks.append({"value": v, "pixel": px})
        d.line([px, BOTTOM, px, BOTTOM + 7], fill="#222222", width=2)
        d.text((px - 8, BOTTOM + 12), str(v), fill="#222222", font=small)
    for v in range(0, 101, 20):
        py = BOTTOM - (v / 100) * (BOTTOM - TOP)
        y_ticks.append({"value": v, "pixel": py})
        d.line([LEFT - 7, py, LEFT, py], fill="#222222", width=2)
        d.text((LEFT - 38, py - 7), str(v), fill="#222222", font=small)
    xs = [i * 0.1 for i in range(101)]

    def f_a(x):
        return 10 + 7.5 * x + 5 * math.sin(x)

    def f_b(x):
        return 90 - 6 * x + 3 * math.cos(x)

    def f_c(x):
        return 45 + 22 * math.sin(1.4 * x + 0.4)

    series = [
        {"name": "Series A", "color": "#1f77b4", "chart_type": "line", "f": f_a},
        {"name": "Series B", "color": "#ff7f0e", "chart_type": "line", "f": f_b},
        {"name": "Series C", "color": "#2ca02c", "chart_type": "line", "f": f_c},
    ]
    for s in series:
        pts = [(LEFT + (x / 10) * (RIGHT - LEFT), BOTTOM - (s["f"](x) / 100) * (BOTTOM - TOP)) for x in xs]
        d.line(pts, fill=s["color"], width=3, joint="curve")
    legend_box = None
    if with_legend:
        lx0, ly0, lx1, ly1 = 580, 84, 710, 162
        d.rectangle([lx0, ly0, lx1, ly1], fill="white", outline="#bbbbbb", width=1)
        for idx, s in enumerate(series):
            cy = ly0 + 18 + idx * 23
            d.line([lx0 + 10, cy, lx0 + 34, cy], fill=s["color"], width=3)
            d.text((lx0 + 42, cy - 8), s["name"], fill="#111111", font=small)
        legend_box = [lx0, ly0, lx1, ly1]
    d.text((LEFT, 20), "Synthetic linear multi-series", fill="#111111", font=_font(14))
    if jpeg:
        im.save(path, quality=88)
    else:
        im.save(path)
    meta = {
        "case_id": "linear-synthetic",
        "plot_box": [LEFT, TOP, RIGHT, BOTTOM],
        "x_axis": {"label": "Time (s)", "scale": "linear", "ticks": x_ticks},
        "y_axis": {"label": "Value (%)", "scale": "linear", "ticks": y_ticks},
        "series": [{"name": s["name"], "color": s["color"], "chart_type": "line"} for s in series],
    }
    if legend_box is not None:
        meta["legend_box"] = legend_box
    return meta, {s["name"]: s["f"] for s in series}


def _draw_log_case(path: Path):
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    _frame(d)
    small = _font(12)
    x_ticks, y_ticks = [], []
    for v in range(0, 11, 2):
        px = LEFT + (v / 10) * (RIGHT - LEFT)
        x_ticks.append({"value": v, "pixel": px})
        d.line([px, BOTTOM, px, BOTTOM + 7], fill="#222222", width=2)
        d.text((px - 8, BOTTOM + 12), str(v), fill="#222222", font=small)
    for v in [1, 10, 100, 1000]:
        py = BOTTOM - (math.log10(v) / 3) * (BOTTOM - TOP)
        y_ticks.append({"value": v, "pixel": py})
        d.line([LEFT - 7, py, LEFT, py], fill="#222222", width=2)
        d.text((LEFT - 42, py - 7), str(v), fill="#222222", font=small)

    def f(x):
        return 2.0 * 10 ** (x / 6.0)

    xs = [i * 0.1 for i in range(101)]
    d.line([(LEFT + (x / 10) * (RIGHT - LEFT), BOTTOM - (math.log10(f(x)) / 3) * (BOTTOM - TOP))
            for x in xs], fill="#2ca02c", width=3)
    im.save(path)
    meta = {
        "case_id": "log-synthetic",
        "plot_box": [LEFT, TOP, RIGHT, BOTTOM],
        "x_axis": {"label": "x", "scale": "linear", "ticks": x_ticks},
        "y_axis": {"label": "y", "scale": "log", "ticks": y_ticks},
        "series": [{"name": "log-series", "color": "#2ca02c", "chart_type": "line"}],
    }
    return meta, {"log-series": f}


def _draw_height_case(path: Path):
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    _frame(d)
    small = _font(12)
    x_ticks, y_ticks = [], []
    for v in range(0, 11, 2):
        px = LEFT + (v / 10) * (RIGHT - LEFT)
        x_ticks.append({"value": v, "pixel": px})
        d.line([px, BOTTOM, px, BOTTOM + 7], fill="#222222", width=2)
        d.text((px - 8, BOTTOM + 12), str(v), fill="#222222", font=small)
    for v in [0, 0.25, 0.5, 0.75, 1.0]:
        py = BOTTOM - v * (BOTTOM - TOP)
        y_ticks.append({"value": v, "pixel": py})
        d.line([LEFT - 7, py, LEFT, py], fill="#222222", width=2)
        d.text((LEFT - 40, py - 7), f"{v:g}", fill="#222222", font=small)

    def f(x):
        return 0.15 + 0.6 * math.sin(x / 10 * math.pi * 1.2) ** 2

    xs = [i * 0.1 for i in range(101)]
    d.line([(LEFT + (x / 10) * (RIGHT - LEFT), BOTTOM - f(x) * (BOTTOM - TOP))
            for x in xs], fill="#9467bd", width=3)
    im.save(path)
    meta = {
        "case_id": "height-fraction-synthetic",
        "plot_box": [LEFT, TOP, RIGHT, BOTTOM],
        "x_axis": {"label": "x", "scale": "linear", "ticks": x_ticks},
        "y_axis": {"label": "relative height", "scale": "height_fraction", "ticks": y_ticks},
        "series": [{"name": "height-series", "color": "#9467bd", "chart_type": "line"}],
    }
    return meta, {"height-series": f}


def _draw_bar_case(path: Path):
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    _frame(d)
    small = _font(12)
    x_ticks, y_ticks = [], []
    for v in range(0, 11, 2):
        px = LEFT + (v / 10) * (RIGHT - LEFT)
        x_ticks.append({"value": v, "pixel": px})
        d.line([px, BOTTOM, px, BOTTOM + 7], fill="#222222", width=2)
        d.text((px - 8, BOTTOM + 12), str(v), fill="#222222", font=small)
    for v in range(0, 101, 20):
        py = BOTTOM - (v / 100) * (BOTTOM - TOP)
        y_ticks.append({"value": v, "pixel": py})
        d.line([LEFT - 7, py, LEFT, py], fill="#222222", width=2)
        d.text((LEFT - 38, py - 7), str(v), fill="#222222", font=small)

    def px(x):
        return LEFT + (x / 10) * (RIGHT - LEFT)

    def py(y):
        return BOTTOM - (y / 100) * (BOTTOM - TOP)

    values = {
        "Bar A": {1: 30, 3: 55, 5: 42, 7: 70, 9: 48},
        "Bar B": {2: 45, 4: 35, 6: 60, 8: 25, 10: 52},
    }
    colors = {"Bar A": "#1f77b4", "Bar B": "#ff7f0e"}
    for name, vals in values.items():
        for x, y in vals.items():
            d.rectangle([px(x) - 14, py(y), px(x) + 14, BOTTOM], fill=colors[name])
    im.save(path)
    meta = {
        "case_id": "bar-synthetic",
        "plot_box": [LEFT, TOP, RIGHT, BOTTOM],
        "x_axis": {"label": "category position", "scale": "linear", "ticks": x_ticks},
        "y_axis": {"label": "Response", "scale": "linear", "ticks": y_ticks},
        "series": [
            {"name": "Bar A", "color": colors["Bar A"], "chart_type": "bar"},
            {"name": "Bar B", "color": colors["Bar B"], "chart_type": "bar"},
        ],
    }
    return meta, values


def _read_csv(path: Path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _svg_checks(svg_path: Path):
    text = svg_path.read_text(encoding="utf-8")
    root = ET.fromstring(text)
    tags = [el.tag.split("}")[-1].lower() for el in root.iter()]
    return {
        "text": tags.count("text"),
        "path": tags.count("path"),
        "polyline": tags.count("polyline"),
        "rect": tags.count("rect"),
        "image": tags.count("image"),
        "base64": len(re.findall(r"data:image|base64", text, flags=re.I)),
        "text_content": [el.text for el in root.iter() if el.tag.split("}")[-1].lower() == "text" and el.text],
    }


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    script = root / "digitize.py"
    failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="s05-self-check-") as td:
        td = Path(td)

        # 1) Linear, three overlapping colours + legend + PNG input.
        img = td / "linear.png"
        meta, truth = _draw_linear_case(img, with_legend=True, jpeg=False)
        req = td / "linear.json"
        req.write_text(json.dumps(meta), encoding="utf-8")
        out = td / "linear_out"
        proc = _run(script, img, req, out)
        if proc.returncode != 0:
            failures.append("linear-run")
            print("linear: FAILED rc", proc.returncode, proc.stderr[-400:])
        else:
            r = json.loads((out / "result.json").read_text(encoding="utf-8"))
            rows = _read_csv(out / "data.csv")
            by = {}
            for row in rows:
                by.setdefault(row["series"], []).append((float(row["x"]), float(row["y"])))
            max_errors = {}
            for name, f in truth.items():
                errs = [abs(y - f(x)) for x, y in by.get(name, []) if 0 <= x <= 10]
                max_errors[name] = max(errs) if errs else 1e9
            cal = r["calibration"]
            # Pixel->value slope/intercept error: expected x slope = 10/(R-L),
            # y slope = -100/(B-T).
            slope_x_err = abs(cal["x"]["slope"] - 10.0 / (RIGHT - LEFT))
            slope_y_err = abs(cal["y"]["slope"] + 100.0 / (BOTTOM - TOP))
            sv = _svg_checks(out / "figure.svg")
            print(f"linear: status={r['status']} rows={len(rows)} series={list(by)} "
                  f"max_err={max_errors} slope_err=({slope_x_err:.2e},{slope_y_err:.2e}) "
                  f"svg_tags=text:{sv['text']},path:{sv['path']},image:{sv['image']}")
            if r["status"] != "ok" or set(by) != set(truth):
                failures.append("linear-status-series")
            if max_errors and max(max_errors.values()) > 1.2:
                failures.append("linear-data-error")
            if slope_x_err > 1e-6 or slope_y_err > 1e-6:
                failures.append("linear-calibration")
            if sv["image"] != 0 or sv["base64"] != 0 or sv["text"] < 4:
                failures.append("linear-svg-raster-or-text")
            if sv["path"] + sv["polyline"] < len(truth):
                failures.append("linear-svg-vector-data")
            if rows:
                if list(rows[0].keys()) != ["series", "x", "y"]:
                    failures.append("linear-csv-header")
            if not r["checks"].get("csv_header_ok") or not r["checks"].get("svg_no_raster_embedding"):
                failures.append("linear-checks")

        # 2) JPEG variant of the same linear figure.
        img_jpg = td / "linear.jpg"
        _draw_linear_case(img_jpg, with_legend=True, jpeg=True)
        out_jpg = td / "linear_jpg_out"
        proc_jpg = _run(script, img_jpg, req, out_jpg)
        if proc_jpg.returncode != 0:
            failures.append("jpeg-run")
            print("jpeg: FAILED", proc_jpg.returncode, proc_jpg.stderr[-300:])
        else:
            rj = json.loads((out_jpg / "result.json").read_text(encoding="utf-8"))
            rows_j = _read_csv(out_jpg / "data.csv")
            by_j = {}
            for row in rows_j:
                by_j.setdefault(row["series"], []).append((float(row["x"]), float(row["y"])))
            jerr = max((abs(y - truth[name](x)) for name, pts in by_j.items() for x, y in pts if name in truth and 0 <= x <= 10), default=1e9)
            print(f"jpeg: status={rj['status']} rows={len(rows_j)} max_err={jerr:.3f}")
            if rj["status"] != "ok" or jerr > 1.5:
                failures.append("jpeg-data")

        # 3) Log y axis.
        img_log = td / "log.png"
        meta_log, truth_log = _draw_log_case(img_log)
        req_log = td / "log.json"
        req_log.write_text(json.dumps(meta_log), encoding="utf-8")
        out_log = td / "log_out"
        proc_log = _run(script, img_log, req_log, out_log)
        if proc_log.returncode != 0:
            failures.append("log-run")
            print("log: FAILED", proc_log.returncode, proc_log.stderr[-400:])
        else:
            rl = json.loads((out_log / "result.json").read_text(encoding="utf-8"))
            rows_l = _read_csv(out_log / "data.csv")
            f = truth_log["log-series"]
            ed = [abs(math.log10(float(row["y"])) - math.log10(f(float(row["x"]))))
                  for row in rows_l if 0 <= float(row["x"]) <= 10]
            max_d = max(ed) if ed else 1e9
            print(f"log: status={rl['status']} rows={len(rows_l)} max_log10_err={max_d:.4f} "
                  f"y_scale={rl['calibration']['y']['scale']}")
            if rl["status"] != "ok" or max_d > 0.03 or rl["calibration"]["y"]["scale"] != "log":
                failures.append("log-data")

        # 4) Height-fraction y axis.
        img_h = td / "height.png"
        meta_h, truth_h = _draw_height_case(img_h)
        req_h = td / "height.json"
        req_h.write_text(json.dumps(meta_h), encoding="utf-8")
        out_h = td / "height_out"
        proc_h = _run(script, img_h, req_h, out_h)
        if proc_h.returncode != 0:
            failures.append("height-run")
            print("height: FAILED", proc_h.returncode, proc_h.stderr[-400:])
        else:
            rh = json.loads((out_h / "result.json").read_text(encoding="utf-8"))
            rows_h = _read_csv(out_h / "data.csv")
            f = truth_h["height-series"]
            eh = [abs(float(row["y"]) - f(float(row["x"]))) for row in rows_h if 0 <= float(row["x"]) <= 10]
            max_h = max(eh) if eh else 1e9
            print(f"height: status={rh['status']} rows={len(rows_h)} max_err={max_h:.4f} "
                  f"y_scale={rh['calibration']['y']['scale']}")
            if rh["status"] != "ok" or max_h > 0.02 or rh["calibration"]["y"]["scale"] != "height_fraction":
                failures.append("height-data")

        # 5) Vertical bars, two grouped colours.
        img_b = td / "bar.png"
        meta_b, truth_b = _draw_bar_case(img_b)
        req_b = td / "bar.json"
        req_b.write_text(json.dumps(meta_b), encoding="utf-8")
        out_b = td / "bar_out"
        proc_b = _run(script, img_b, req_b, out_b)
        if proc_b.returncode != 0:
            failures.append("bar-run")
            print("bar: FAILED", proc_b.returncode, proc_b.stderr[-400:])
        else:
            rb = json.loads((out_b / "result.json").read_text(encoding="utf-8"))
            rows_b = _read_csv(out_b / "data.csv")
            by_b = {}
            for row in rows_b:
                by_b.setdefault(row["series"], []).append((float(row["x"]), float(row["y"])))
            print(f"bar: status={rb['status']} rows={len(rows_b)} points={ {k: len(v) for k, v in by_b.items()} }")
            if rb["status"] != "ok":
                failures.append("bar-status")
            for name, vals in truth_b.items():
                got = by_b.get(name, [])
                if len(got) != len(vals):
                    failures.append(f"bar-count-{name}")
                    continue
                # Match each bar by nearest x; check expected y at that x.
                for exp_x, exp_y in vals.items():
                    nearest = min(got, key=lambda p: abs(p[0] - exp_x))
                    if abs(nearest[0] - exp_x) > 0.2 or abs(nearest[1] - exp_y) > 0.6:
                        failures.append(f"bar-value-{name}")
            svb = _svg_checks(out_b / "figure.svg")
            print(f"       svg_tags=rect:{svb['rect']},path:{svb['path']},image:{svb['image']}")
            if svb["image"] != 0 or svb["base64"] != 0:
                failures.append("bar-svg-raster")
            # 2 frame/legend rects + 1 background + 10 bar rects at minimum.
            if svb["rect"] < 10:
                failures.append("bar-svg-rect-data")

        # 6) A real gap in a line must remain a gap (no interpolation).
        img_g = td / "gap.png"
        im_g = Image.new("RGB", (W, H), "white")
        dg = ImageDraw.Draw(im_g)
        _frame(dg)
        x_ticks_g, y_ticks_g = [], []
        for v in range(0, 11, 2):
            pxg = LEFT + (v / 10) * (RIGHT - LEFT)
            x_ticks_g.append({"value": v, "pixel": pxg})
            dg.line([pxg, BOTTOM, pxg, BOTTOM + 7], fill="#222222", width=2)
            dg.text((pxg - 8, BOTTOM + 12), str(v), fill="#222222", font=_font(12))
        for v in range(0, 101, 20):
            pyg = BOTTOM - (v / 100) * (BOTTOM - TOP)
            y_ticks_g.append({"value": v, "pixel": pyg})
            dg.line([LEFT - 7, pyg, LEFT, pyg], fill="#222222", width=2)
            dg.text((LEFT - 38, pyg - 7), str(v), fill="#222222", font=_font(12))
        pts_g = []
        for i in range(101):
            x = i * 0.1
            if 4.0 < x < 6.0:
                continue
            pts_g.append((LEFT + (x / 10) * (RIGHT - LEFT), BOTTOM - ((20 + 5 * x) / 100) * (BOTTOM - TOP)))
        dg.line(pts_g[:41], fill="#1f77b4", width=3)
        dg.line(pts_g[41:], fill="#1f77b4", width=3)
        im_g.save(img_g)
        meta_g = {
            "case_id": "gap-synthetic",
            "plot_box": [LEFT, TOP, RIGHT, BOTTOM],
            "x_axis": {"label": "x", "scale": "linear", "ticks": x_ticks_g},
            "y_axis": {"label": "y", "scale": "linear", "ticks": y_ticks_g},
            "series": [{"name": "gap", "color": "#1f77b4", "chart_type": "line"}],
        }
        req_g = td / "gap.json"
        req_g.write_text(json.dumps(meta_g), encoding="utf-8")
        out_g = td / "gap_out"
        proc_g = _run(script, img_g, req_g, out_g)
        if proc_g.returncode != 0:
            failures.append("gap-run")
            print("gap: FAILED", proc_g.returncode, proc_g.stderr[-300:])
        else:
            rg = json.loads((out_g / "result.json").read_text(encoding="utf-8"))
            rows_g = _read_csv(out_g / "data.csv")
            inside_gap = [row for row in rows_g if 4.15 < float(row["x"]) < 5.85]
            print(f"gap: status={rg['status']} segments={rg['series'][0]['segments']} inside_gap={len(inside_gap)}")
            if inside_gap or rg["series"][0]["segments"] < 2:
                failures.append("gap-preservation")

        # 7) Frame detection fallback when meta gives limits but no plot box.
        img_f = td / "frame.png"
        meta_f, truth_f = _draw_linear_case(img_f, with_legend=False, jpeg=False)
        meta_f.pop("plot_box", None)
        meta_f["x_axis"].pop("ticks", None)
        meta_f["x_axis"]["limits"] = [0, 10]
        meta_f["y_axis"].pop("ticks", None)
        meta_f["y_axis"]["limits"] = [0, 100]
        req_f = td / "frame.json"
        req_f.write_text(json.dumps(meta_f), encoding="utf-8")
        out_f = td / "frame_out"
        proc_f = _run(script, img_f, req_f, out_f)
        if proc_f.returncode != 0:
            failures.append("frame-run")
            print("frame: FAILED", proc_f.returncode, proc_f.stderr[-400:])
        else:
            rf = json.loads((out_f / "result.json").read_text(encoding="utf-8"))
            print(f"frame: status={rf['status']} box={rf['plot_box']['pixels']} "
                  f"method={rf['calibration']['x']['method']}")
            if rf["plot_box"]["pixels"] != [LEFT, TOP, RIGHT, BOTTOM]:
                failures.append("frame-box")
            if rf["status"] != "ok":
                failures.append("frame-status")

        # 8) Missing input must fail honestly.
        out_m = td / "missing_out"
        proc_m = _run(script, td / "missing.png", req, out_m)
        if not (out_m / "result.json").exists():
            failures.append("missing-no-result")
        else:
            rm = json.loads((out_m / "result.json").read_text(encoding="utf-8"))
            print(f"missing: status={rm.get('status')} rc={proc_m.returncode}")
            if rm.get("status") != "failed" or proc_m.returncode == 0:
                failures.append("missing-status")

    if failures:
        print("SELF-CHECK FAILED:", ", ".join(failures))
        return 1
    print("SELF-CHECK PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
