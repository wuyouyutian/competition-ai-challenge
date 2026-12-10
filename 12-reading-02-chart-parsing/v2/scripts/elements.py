#!/usr/bin/env python3
"""图面要素检测：图例、子图编号/面板数、显著性标记、比例尺。

这些要素不参与数值换算，但决定"提得全"：缺了要在结果里写未检出，不能当没有。
所有检测都返回 bbox 与置信度，供人工复核。
"""
from __future__ import annotations

import os
import sys
from statistics import median

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from figure_reader import DARK, cluster, load_gray, load_rgb, longest_run  # noqa: E402
from tick_ocr import FONT  # noqa: E402


def _components(mask, w, h, min_area=8, max_area=5000):
    """4 邻域连通域，返回 [(x0,y0,x1,y1,area)]。"""
    seen = bytearray(w * h)
    out = []
    for y in range(h):
        row = y * w
        for x in range(w):
            i = row + x
            if not mask[i] or seen[i]:
                continue
            stack = [i]
            seen[i] = 1
            xs, ys = [], []
            while stack:
                j = stack.pop()
                jy, jx = divmod(j, w)
                xs.append(jx)
                ys.append(jy)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = jx + dx, jy + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        k = ny * w + nx
                        if mask[k] and not seen[k]:
                            seen[k] = 1
                            stack.append(k)
            area = len(xs)
            if min_area <= area <= max_area:
                out.append((min(xs), min(ys), max(xs), max(ys), area))
    return out


def find_legend(rgb, gray, w, h, frame, series_colors, max_swatch=34):
    """图例块：与系列同色的小色块，按行聚成条目。"""
    L, R, T, B = frame["left"], frame["right"], frame["top"], frame["bottom"]
    want = set(series_colors)
    hits = []
    for (x0, y0, x1, y1, area) in _components(
            [1 if (min(rgb[y][x]) < 240 and rgb[y][x] in want) else 0
             for y in range(h) for x in range(w)], w, h, 12, 2000):
        bw, bh = x1 - x0 + 1, y1 - y0 + 1
        if not (8 <= bw <= max_swatch and bh <= 14 and 0.6 <= bw / max(bh, 1) <= 10):
            continue
        # 图例块右侧应有文字；数据线旁边通常没有成块文字
        tx0, tx1 = min(x1 + 3, w - 1), min(x1 + 42, w)
        ty0, ty1 = max(y0 - 3, 0), min(y1 + 3, h)
        text_px = sum(1 for y in range(ty0, ty1) for x in range(tx0, tx1) if gray[y][x] < 160)
        if text_px < 6:
            continue
        inside = (L - 40 <= x0 <= R + 40) and (T - 40 <= y0 <= B + 40)
        hits.append({"bbox": [x0, y0, x1, y1], "area": area, "in_axes": inside})
    # 图例的色块左边缘对齐：只保留同一 x 上出现 >=2 次的组
    aligned = []
    for hit in hits:
        same = [h for h in hits if abs(h["bbox"][0] - hit["bbox"][0]) <= 3]
        ys = {round((h["bbox"][1] + h["bbox"][3]) / 2) for h in same}
        if len(ys) >= 2:
            aligned.append(hit)
    hits = aligned
    rows = {}
    for hit in hits:
        cy = (hit["bbox"][1] + hit["bbox"][3]) / 2
        key = next((k for k in rows if abs(k - cy) < 8), cy)
        rows.setdefault(key, []).append(hit)
    entries = []
    for cy, group in sorted(rows.items()):
        group.sort(key=lambda g: g["bbox"][0])
        first = group[0]["bbox"]
        ccol = rgb[(first[1] + first[3]) // 2][(first[0] + first[2]) // 2]
        b0 = group[0]["bbox"]
        gaps = sum(1 for x in range(b0[0] + 1, b0[2] - 1)
                   if gray[(b0[1] + b0[3]) // 2][x] > 230)
        entries.append({"y": round(cy, 1), "swatches": group[:3], "n": len(group),
                        "color": "#%02X%02X%02X" % tuple(ccol),
                        "dash": "dashed" if gaps >= 4 else "solid"})
    return {"detected": bool(entries), "entries": entries, "count": len(entries)}


def count_panels(gray, w, h):
    """面板数：长竖线与长横线聚类；单面板 2 竖线，并排双面板 3–4 竖线。"""
    xs, ys = [], []
    for x in range(w):
        run, _, _ = longest_run([gray[y][x] for y in range(h)], lambda v: v < DARK)
        if run > 0.6 * h and sum(1 for y in range(h) if gray[y][x] < DARK) <= 0.9 * h:
            xs.append(x)
    for y in range(h):
        run, _, _ = longest_run(gray[y], lambda v: v < DARK)
        if run > 0.3 * w:
            ys.append(y)
    vx = [ (a + b) / 2 for a, b in cluster(xs, 3)]
    hy = [ (a + b) / 2 for a, b in cluster(ys, 3)]
    n = len(vx)
    panels = max(1, n // 2 if n % 2 == 0 else n - 1)
    return {"detected": panels > 1, "panels": panels,
            "vertical_spines": [round(v, 1) for v in vx],
            "horizontal_spines": [round(v, 1) for v in hy]}


def _star_templates():
    out = []
    for size in (8, 10, 12, 14, 16):
        f = ImageFont.truetype(FONT, size)
        im = Image.new("L", (40, 40), 255)
        ImageDraw.Draw(im).text((5, 5), "*", font=f, fill=0)
        bbox = Image.eval(im, lambda v: 255 - v).getbbox()
        if bbox:
            out.append((im.crop(bbox), size))
    return out


def _norm_patch(im, box=(12, 12)):
    return [1 - v / 255 for v in im.convert("L").resize(box).getdata()]


def _patch_from_mask(mask, w, x0, y0, x1, y1):
    im = Image.new("L", (x1 - x0 + 1, y1 - y0 + 1))
    im.putdata([255 - 255 * mask[(y * w + x)]
                for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)])
    return im


def find_significance(gray, w, h, frame):
    """显著性标记：图内孤立的小号 '*'，相邻的合并成 *** 组。"""
    L, R, T, B = frame["left"], frame["right"], frame["top"], frame["bottom"]
    mask = [0] * (w * h)
    for y in range(T + 1, B):
        base = y * w
        for x in range(L + 1, R):
            mask[base + x] = 1 if gray[y][x] < DARK else 0
    tmpl = [(s, _norm_patch(t)) for t, s in _star_templates()]
    stars = []
    for (x0, y0, x1, y1, area) in _components(mask, w, h, 6, 260):
        bw, bh = x1 - x0 + 1, y1 - y0 + 1
        if not (3 <= bw <= 18 and 4 <= bh <= 22):
            continue
        patch = _norm_patch(_patch_from_mask(mask, w, x0, y0, x1, y1))
        best = min((sum(abs(a - b) for a, b in zip(patch, ref)) / len(ref), s)
                   for s, ref in tmpl)
        if best[0] < 0.28:
            stars.append({"bbox": [x0, y0, x1, y1], "score": round(best[0], 3), "size": best[1]})
    groups = []
    for st in sorted(stars, key=lambda z: (z["bbox"][1], z["bbox"][0])):
        placed = False
        for g in groups:
            if abs(g["bbox"][1] - st["bbox"][1]) < 8 and st["bbox"][0] - g["bbox"][2] < 12:
                g["bbox"][2] = max(g["bbox"][2], st["bbox"][2])
                g["bbox"][1] = min(g["bbox"][1], st["bbox"][1])
                g["bbox"][3] = max(g["bbox"][3], st["bbox"][3])
                g["count"] += 1
                placed = True
                break
        if not placed:
            groups.append({"bbox": list(st["bbox"]), "count": 1})
    return {"detected": bool(groups), "groups": groups, "count": len(groups)}


def find_scale_bar(gray, frame, w, h):
    """比例尺：图内一条孤立水平实心粗线，长度 >= 18 px，排除轴线与误差线。"""
    L, R, T, B = frame["left"], frame["right"], frame["top"], frame["bottom"]
    best = None
    for y in range(T + 8, B - 4):
        x = L + 4
        while x < R - 4:
            if gray[y][x] < 90 and gray[y - 1][x] < 90 and gray[y + 1][x] < 90:
                x0 = x
                while x < R - 4 and gray[y][x] < 90:
                    x += 1
                x1 = x - 1
                length = x1 - x0 + 1
                thick = sum(1 for yy in range(y - 3, y + 4)
                            if 0 <= yy < h and gray[yy][(x0 + x1) // 2] < 90)
                if length >= 18 and 2 <= thick <= 7 and (best is None or length > best["length_px"]):
                    best = {"bbox": [x0, y - 2, x1, y + 2], "length_px": length,
                            "thickness_px": thick}
            else:
                x += 1
    return {"detected": best is not None, **(best or {})}


def detect_elements(png_path, frame, series_colors):
    gray, w, h = load_gray(png_path)
    rgb, _, _ = load_rgb(png_path)
    return {
        "legend": find_legend(rgb, gray, w, h, frame, series_colors),
        "panels": count_panels(gray, w, h),
        "significance": find_significance(gray, w, h, frame),
        "scale_bar": find_scale_bar(gray, frame, w, h),
    }


if __name__ == "__main__":
    import json
    path = sys.argv[1]
    gray, w, h = load_gray(path)
    rgb, _, _ = load_rgb(path)
    from figure_reader import detect_frame
    fr = detect_frame(gray, w, h)
    cols = [(rgb[y][x]) for y in range(fr["top"] + 5, fr["bottom"] - 5, 7)
            for x in range(fr["left"] + 5, fr["right"] - 5, 7)]
    print(json.dumps(detect_elements(path, fr, set(cols)), ensure_ascii=False)[:800])
