#!/usr/bin/env python3
"""科研图表解析：坐标轴检测、像素标定、曲线与柱形提取。

只用标准库 + Pillow。刻度数值由调用方给出（真实场景来自 OCR，自造图来自真值）；
刻度像素位置、轴类型判定、数据几何全部由本模块从图像中检测。

用法：
  python figure_reader.py IMAGE --ticks ticks.json --out parsed.json
ticks.json 形如：
  {"x": [0, 2, 4], "y_left": [0, 5, 10], "y_right": [50, 60], "kind": "line"}
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import sys
from statistics import median

from PIL import Image

DARK = 128


# ---------------------------------------------------------------- 基础图像
def load_gray(path: str):
    im = Image.open(path).convert("L")
    w, h = im.size
    px = list(im.getdata())
    return [px[y * w:(y + 1) * w] for y in range(h)], w, h


def load_rgb(path: str):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    px = list(im.getdata())
    return [px[y * w:(y + 1) * w] for y in range(h)], w, h


def longest_run(seq, pred):
    best, start = (0, -1, -1), None
    for i, v in enumerate(seq):
        if pred(v):
            if start is None:
                start = i
        elif start is not None:
            if i - start > best[0]:
                best = (i - start, start, i - 1)
            start = None
    if start is not None and len(seq) - start > best[0]:
        best = (len(seq) - start, start, len(seq) - 1)
    return best


def cluster(idx, gap: int = 2):
    out = []
    for i in idx:
        if out and i - out[-1][1] <= gap:
            out[-1] = (out[-1][0], i)
        else:
            out.append((i, i))
    return out


# ---------------------------------------------------------------- 轴检测
def detect_frame(gray, w, h):
    rows, cols = [], []
    for y in range(h):
        run, _, _ = longest_run(gray[y], lambda v: v < DARK)
        if run > 0.30 * w:
            rows.append(y)
    for x in range(w):
        col = [gray[y][x] for y in range(h)]
        run, _, _ = longest_run(col, lambda v: v < DARK)
        if run > 0.30 * h:
            cols.append(x)
    if not rows or not cols:
        return None
    rc, cc = cluster(rows), cluster(cols)
    top, bottom = rc[0][0], rc[-1][-1]
    left, right = cc[0][0], cc[-1][-1]
    if bottom - top < 50 or right - left < 50:
        return None
    return {"left": left, "right": right, "top": top, "bottom": bottom}


def _run_len(gray, x: int, y: int, dx: int, dy: int, limit: int = 12) -> int:
    n = 0
    while (n < limit and 0 <= y < len(gray) and 0 <= x < len(gray[0])
           and gray[y][x] < DARK):
        n += 1
        x += dx
        y += dy
    return n


def detect_ticks(gray, frame, side: str, w: int, h: int):
    """轴外侧找刻度线，按长度保留主刻度（舍弃对数轴的次刻度）。"""
    L, R, T, B = frame["left"], frame["right"], frame["top"], frame["bottom"]
    hits = []
    if side == "bottom":
        for x in range(L + 1, R):
            n = _run_len(gray, x, B + 1, 0, 1)
            if n >= 2:
                hits.append((x, n))
    elif side == "top":
        for x in range(L + 1, R):
            n = _run_len(gray, x, T - 1, 0, -1)
            if n >= 2:
                hits.append((x, n))
    elif side == "left":
        for y in range(T + 1, B):
            n = _run_len(gray, L - 1, y, -1, 0)
            if n >= 2:
                hits.append((y, n))
    else:
        for y in range(T + 1, B):
            n = _run_len(gray, R + 1, y, 1, 0)
            if n >= 2:
                hits.append((y, n))
    if not hits:
        return []
    longest = max(n for _, n in hits)
    keep = [p for p, n in hits if n >= max(3, longest - 1)]
    return [(a + b) / 2 for a, b in cluster(keep, 2) if 0 <= b - a <= 6]


# ---------------------------------------------------------------- 标定
def fit(px, vals, log: bool):
    us = [math.log10(v) for v in vals] if log else list(vals)
    n = len(px)
    mx, mu = sum(px) / n, sum(us) / n
    den = sum((p - mx) ** 2 for p in px)
    if den == 0:
        return None
    k = sum((p - mx) * (u - mu) for p, u in zip(px, us)) / den
    b = mu - k * mx
    resid = math.sqrt(sum((k * p + b - u) ** 2 for p, u in zip(px, us)) / n)
    span = (max(us) - min(us)) or 1.0
    return {"k": k, "b": b, "resid": resid / span}


def axis_scale(px, vals) -> dict:
    """判轴类型：线性 vs 对数，依据是归一化拟合残差与刻度间距比。"""
    order = sorted(range(len(px)), key=lambda i: px[i])
    pxs = [px[i] for i in order]
    vs = [vals[i] for i in order]
    lin = fit(pxs, vs, False)
    lg = fit(pxs, vs, True) if all(v > 0 for v in vs) else None
    diffs = [abs(vs[i + 1] - vs[i]) for i in range(len(vs) - 1)]
    ratios = [max(vs[i], vs[i + 1]) / min(vs[i], vs[i + 1])
              for i in range(len(vs) - 1) if min(vs[i], vs[i + 1]) > 0]
    lin_ratio = (max(diffs) / min(diffs)) if diffs and min(diffs) > 0 else None
    log_ratio = (max(ratios) / min(ratios)) if ratios and min(ratios) > 0 else None
    scale, why = "linear", "刻度不足，默认线性"
    if lin_ratio is not None:
        why = f"相邻刻度差 {[round(d, 4) for d in diffs]}，差值极差比 {lin_ratio:.3f}"
    if lg and lg["resid"] < lin["resid"] * 0.5 and (log_ratio is None or log_ratio < 1.2):
        scale = "log"
        why = (f"相邻刻度比 {[round(r, 3) for r in ratios]}，"
               f"比值极差比 {log_ratio:.3f}，对数拟合残差 {lg['resid']:.4f}"
               f" < 线性 {lin['resid']:.4f}")
    chosen = lg if scale == "log" else lin
    return {"scale": scale, "axis_type": scale, "why": why, "basis": why,
            "k": chosen["k"], "b": chosen["b"],
            "resid": chosen["resid"], "lin_resid": lin["resid"],
            "log_resid": (lg or {}).get("resid")}


def to_data(cal, px: float, scale: str) -> float:
    u = cal["k"] * px + cal["b"]
    return 10 ** u if scale == "log" else u


# ---------------------------------------------------------------- 数据提取
def series_colors(rgb, frame, w, h, min_count: int = 150):
    L, R, T, B = frame["left"], frame["right"], frame["top"], frame["bottom"]
    counts = {}
    for y in range(T + 1, B):
        row = rgb[y]
        for x in range(L + 1, R):
            r, g, b = row[x]
            if max(r, g, b) - min(r, g, b) < 25 or min(r, g, b) > 235:
                continue
            counts[(r, g, b)] = counts.get((r, g, b), 0) + 1
    return [c for c, n in sorted(counts.items(), key=lambda kv: -kv[1])[:6] if n >= min_count]


def extract_line(rgb, frame, color, cal_x, cal_y, scale_y):
    L, R, T, B = frame["left"], frame["right"], frame["top"], frame["bottom"]
    pts, clipped = [], []
    for x in range(L + 1, R):
        ys = [y for y in range(T + 1, B) if rgb[y][x] == color]
        if not ys:
            continue
        y = median(ys)
        xv = to_data(cal_x, x, "linear")
        pts.append((xv, to_data(cal_y, y, scale_y), (x, y)))
        if y <= T + 2 or y >= B - 2:
            clipped.append(xv)
    return pts, clipped


def extract_bars(rgb, frame, color, cal_x, cal_y, scale_y):
    L, R, T, B = frame["left"], frame["right"], frame["top"], frame["bottom"]
    cols = [x for x in range(L + 1, R) if sum(1 for y in range(T + 1, B) if rgb[y][x] == color) > 8]
    bars = []
    for a, b in cluster(cols, 2):
        if b - a < 6:
            continue
        cx = (a + b) // 2
        # 柱顶：边缘列的灰度过渡做亚像素估计
        bar_lum = sum(color) / 3.0
        tops = []
        for dx in (-int((b - a) * 0.25), int((b - a) * 0.25),
                   -int((b - a) * 0.35), int((b - a) * 0.35)):
            x = cx + dx
            ys = [y for y in range(T + 1, B) if rgb[y][x] == color]
            if not ys:
                continue
            y0 = min(ys)
            for y in range(max(T + 1, y0 - 2), y0 + 1):
                lum = sum(rgb[y][x]) / 3.0
                if lum < 250:
                    frac = max(0.0, min(1.0, (255 - lum) / max(255 - bar_lum, 1)))
                    tops.append(y + (1 - frac))
                    break
            else:
                tops.append(float(y0))
        if not tops:
            continue
        top = median(tops)
        bot = max(y for y in range(T + 1, B) if rgb[y][cx] == color)
        val = to_data(cal_y, top, scale_y)
        seg = []
        for y in range(int(top) - 1, T, -1):
            r, g, b = rgb[y][cx]
            if r < 90 and g < 90 and b < 90:
                seg.append(y)
            elif seg:
                break
        err = None
        if seg:
            # 顶帽中心：灰度加权质心，取亚像素位置
            rows, weights = [], []
            for y in range(min(seg), min(seg) + 6):
                mass = 0.0
                for x in range(max(a, cx - 6), min(b, cx + 7)):
                    g = sum(rgb[y][x]) / 3.0
                    if g < 160:
                        mass += (160 - g)
                if mass > 0:
                    rows.append(y)
                    weights.append(mass)
            cap_y = (sum(y * wgt for y, wgt in zip(rows, weights)) / sum(weights)) if rows else min(seg)
            err = abs(to_data(cal_y, cap_y, scale_y) - val)
        bars.append({"x": round(to_data(cal_x, cx, "linear"), 4), "value": round(val, 4),
                     "err": None if err is None else round(err, 4),
                     "read_method": "direct", "err_method": "estimate" if err is not None else None,
                     "evidence": [a, top, b, bot]})
    return bars


def assign_axes(axes, sides, raw):
    """按刻度覆盖比例分配 Y 轴；同分时用数值跨度与轴跨度匹配。"""
    if len(sides) == 1:
        return [sides[0]] * len(raw)

    def coverage(pts, side):
        ticks = axes[side].get("ticks") or []
        if not ticks:
            return 0.0
        lo, hi = min(ticks), max(ticks)
        return sum(1 for _, v in pts if lo - 1e-9 <= v <= hi + 1e-9) / max(len(pts), 1)

    def span(pts):
        vs = [v for _, v in pts]
        return (max(vs) - min(vs)) if vs else 0.0

    if len(raw) == 1:
        return [max(sides, key=lambda s: coverage(raw[0][1], s))]
    best, best_score = tuple(sides[:len(raw)]), -1e9
    for perm in itertools.permutations(sides, len(raw)):
        score = sum(coverage(pts, s) for (_, pts), s in zip(raw, perm))
        for (_, pts), s in zip(raw, perm):
            ticks = axes[s].get("ticks") or [0, 1]
            axis_span = (max(ticks) - min(ticks)) or 1
            score += 0.01 * -abs(span(pts) / axis_span - 1)
        if score > best_score:
            best, best_score = perm, score
    return list(best)


def read_figure(path: str, ticks: dict) -> dict:
    gray, w, h = load_gray(path)
    frame = detect_frame(gray, w, h)
    if not frame:
        return {"status": "failed", "reason": "未检出坐标轴框", "file": os.path.basename(path)}
    out = {"status": "ok", "file": os.path.basename(path), "size": [w, h],
           "frame": frame, "axes": {}, "series": [], "bars": []}

    tick_px = {s: detect_ticks(gray, frame, s, w, h) for s in ("bottom", "left", "right")}

    xs_px, xs_val = tick_px["bottom"], ticks.get("x") or []
    if xs_px and xs_val:
        n = min(len(xs_px), len(xs_val))
        out["axes"]["x"] = axis_scale(xs_px[:n], xs_val[:n])
        out["axes"]["x"].update({"ticks_px": xs_px[:n], "ticks": xs_val[:n],
                                 "count_detected": len(xs_px)})
    else:
        out["axes"]["x"] = {"scale": "unknown", "why": "未同时拿到刻度像素与刻度值"}

    for side, key in (("left", "y_left"), ("right", "y_right")):
        px, vals = tick_px[side], list(ticks.get(key) or [])
        if px and vals:
            vals = vals[::-1]          # 像素自上而下增大，数值自上而下减小
            n = min(len(px), len(vals))
            out["axes"][side] = axis_scale(px[:n], vals[:n])
            out["axes"][side].update({"ticks_px": px[:n], "ticks": vals[:n],
                                      "count_detected": len(px)})
        else:
            out["axes"][side] = {"scale": "unknown", "why": "未同时拿到刻度像素与刻度值"}

    if out["axes"]["x"].get("scale") == "unknown":
        out["status"] = "partial"
        return out

    rgb, _, _ = load_rgb(path)
    colors = series_colors(rgb, frame, w, h)
    out["colors"] = ["#%02X%02X%02X" % c for c in colors]
    kind = ticks.get("kind") or "line"
    cal_x = out["axes"]["x"]
    sides = [s for s in ("left", "right") if out["axes"].get(s, {}).get("scale") != "unknown"]
    if not sides:
        out["status"] = "partial"
        return out

    if kind == "bar":
        cal_y = out["axes"]["left"]
        for c in colors[:2]:
            out["bars"].extend(extract_bars(rgb, frame, c, cal_x, cal_y, cal_y["scale"]))
        out["bars"].sort(key=lambda b: b["x"])
    else:
        raw = []
        for c in colors[:len(sides)]:
            pts0, _ = extract_line(rgb, frame, c, cal_x, out["axes"][sides[0]],
                                   out["axes"][sides[0]]["scale"])
            raw.append((c, [(a, b) for a, b, _ in pts0]))
        for (c, _), side in zip(raw, assign_axes(out["axes"], sides, raw)):
            cal_y = out["axes"][side]
            pts, clipped = extract_line(rgb, frame, c, cal_x, cal_y, cal_y["scale"])
            if len(pts) >= 3:
                out["series"].append({
                    "color": "#%02X%02X%02X" % c, "axis": side, "n": len(pts),
                    "clipped": [round(v, 3) for v in clipped],
                    "read_method": ["estimate" if p[0] in clipped else "interp" for p in pts],
                    "points": [[round(a, 4), round(b, 4)] for a, b, _ in pts],
                    "evidence": [[int(px), int(py)] for _, _, (px, py) in pts]})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--ticks", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    ticks = json.load(open(args.ticks, encoding="utf-8"))
    res = read_figure(args.image, ticks)
    json.dump(res, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"status": res["status"], "series": len(res.get("series", [])),
                      "bars": len(res.get("bars", []))}, ensure_ascii=False))
    return 0 if res["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
