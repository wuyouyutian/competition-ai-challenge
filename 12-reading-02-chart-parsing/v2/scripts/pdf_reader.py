#!/usr/bin/env python3
"""矢量 PDF 图表解析：直接读绘图指令，不做栅格化。

- 路径：pypdf 取内容流，解析 m/l/c/re/h 与颜色、线宽、cm 变换；
- 文字：pdftotext -bbox 取词框（字体子集由 text 层处理，不把文字当路径）；
- 嵌入位图：检测到 /Image XObject 时标记 has_images，由入口回退到位图链路。

坐标单位是 PDF pt，y 轴向上。
"""
from __future__ import annotations

import math
import os
import re
import subprocess
import sys

from pypdf import PdfReader

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from figure_reader import axis_scale, to_data  # noqa: E402

TOKEN = re.compile(rb"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?|[A-Za-z*'\"]+|\[|\]")
PAINT = {b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*"}


def _mul(a, b):
    """矩阵乘法：a 作用在 b 之后（PDF 行向量约定）。"""
    return (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3],
            a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5])


def _pt(m, x, y):
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def strip_text(data: bytes) -> bytes:
    """去掉 BT..ET 与 BI..EI，避免字符串里的数字混进路径解析。"""
    data = re.sub(rb"BT.*?ET", b" ", data, flags=re.S)
    data = re.sub(rb"BI.*?EI", b" ", data, flags=re.S)
    return data


def parse_paths(data: bytes, page_h: float):
    """返回描边/填充路径记录：points、bbox、color、kind、lw。"""
    out = []
    stack = []
    st = {"ctm": (1, 0, 0, 1, 0, 0), "stroke": (0, 0, 0), "fill": (0, 0, 0), "lw": 1.0}
    path, cur, start = [], None, None
    nums = []
    for tok in TOKEN.findall(strip_text(data)):
        if re.match(rb"^[-+]?\d*\.?\d", tok):
            nums.append(float(tok))
            continue
        op = tok
        try:
            if op == b"q":
                stack.append(dict(st))
            elif op == b"Q":
                if stack:
                    st = stack.pop()
            elif op == b"cm" and len(nums) >= 6:
                st["ctm"] = _mul(tuple(nums[-6:]), st["ctm"])
            elif op == b"w" and nums:
                st["lw"] = nums[-1]
            elif op in (b"RG", b"rg") and len(nums) >= 3:
                key = "stroke" if op == b"RG" else "fill"
                st[key] = tuple(nums[-3:])
            elif op in (b"G", b"g") and nums:
                key = "stroke" if op == b"G" else "fill"
                st[key] = (nums[-1],) * 3
            elif op == b"m" and len(nums) >= 2:
                p = _pt(st["ctm"], nums[-2], nums[-1])
                path.append([p])
                cur = start = p
            elif op == b"l" and len(nums) >= 2:
                p = _pt(st["ctm"], nums[-2], nums[-1])
                if not path:
                    path.append([p])
                else:
                    path[-1].append(p)
                cur = p
            elif op == b"c" and len(nums) >= 6:
                p = _pt(st["ctm"], nums[-2], nums[-1])
                if path:
                    path[-1].append(p)
                cur = p
            elif op == b"re" and len(nums) >= 4:
                x, y, w, h = nums[-4:]
                pts = [_pt(st["ctm"], x, y), _pt(st["ctm"], x + w, y),
                       _pt(st["ctm"], x + w, y + h), _pt(st["ctm"], x, y + h)]
                path.append(pts)
            elif op == b"h":
                if path and path[-1]:
                    path[-1].append(path[-1][0])
                    cur = path[-1][0]
            elif op in PAINT:
                for sub in path:
                    if not sub:
                        continue
                    xs = [p[0] for p in sub]
                    ys = [p[1] for p in sub]
                    is_stroke = op in (b"S", b"s", b"B", b"B*", b"b", b"b*")
                    out.append({
                        "points": sub,
                        "bbox": (min(xs), min(ys), max(xs), max(ys)),
                        "color": st["stroke"] if is_stroke else st["fill"],
                        "kind": "stroke" if is_stroke else "fill",
                        "lw": st["lw"],
                    })
                path, cur, start = [], None, None
            elif op == b"n":
                path, cur, start = [], None, None
        finally:
            nums = []
    return out


def gray(c) -> bool:
    return max(c) - min(c) < 0.05


def read_words(pdf_path: str, page_h: float):
    """pdftotext -bbox 的词框；y 转成 PDF 坐标（自下而上）。"""
    try:
        html = subprocess.run(["pdftotext", "-bbox", pdf_path, "-"],
                              capture_output=True, check=True).stdout.decode("utf-8", "replace")
    except Exception:
        return []
    words = []
    for m in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>',
                         html, flags=re.S):
        x0, y0, x1, y1, txt = float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)), m.group(5)
        words.append({"text": txt, "bbox": (x0, page_h - y1, x1, page_h - y0),
                      "x": (x0 + x1) / 2, "y": page_h - (y0 + y1) / 2})
    return words


def has_images(pdf_path: str) -> bool:
    try:
        page = PdfReader(pdf_path).pages[0]
        xo = page.get("/Resources", {}).get("/XObject")
        if not xo:
            return False
        for _, ref in xo.items():
            obj = ref.get_object()
            if obj.get("/Subtype") == "/Image":
                return True
    except Exception:
        return False
    return False


def parse_num(text: str):
    t = text.strip().replace(",", "").replace("−", "-").replace("–", "-")
    try:
        return float(t)
    except ValueError:
        return None


def word_ticks(words, frame, side: str, vals):
    """用文字层里的刻度标签中心定位，避开次刻度与贴轴合并。"""
    if not vals:
        return []
    pool = []
    for w in words:
        v = parse_num(w["text"])
        if v is None:
            continue
        x0, y0, x1, y1 = w["bbox"]
        if side == "bottom" and y1 < frame["bottom"] + 2 and x0 >= frame["left"] - 30 and x1 <= frame["right"] + 30:
            pool.append((v, w["x"]))
        elif side == "left" and x1 < frame["left"] + 2 and y0 >= frame["bottom"] - 30 and y1 <= frame["top"] + 30:
            pool.append((v, w["y"]))
        elif side == "right" and x0 > frame["right"] - 2 and y0 >= frame["bottom"] - 30 and y1 <= frame["top"] + 30:
            pool.append((v, w["y"]))
    out = []
    for v in vals:
        cand = [(abs(v - pv), pos) for pv, pos in pool if abs(v - pv) <= max(1e-9, abs(v) * 1e-6)]
        if not cand:
            return []
        out.append(min(cand)[1])
    return out


def read_pdf(path: str, ticks: dict) -> dict:
    reader = PdfReader(path)
    page = reader.pages[0]
    w = float(page.mediabox.width)
    h = float(page.mediabox.height)
    data = page.get_contents().get_data()
    paths = parse_paths(data, h)
    out = {"status": "ok", "renderer": "vector", "file": os.path.basename(path),
           "size_pt": [w, h], "has_images": has_images(path), "axes": {}, "series": [], "bars": [],
           "words": read_words(path, h)}
    if out["has_images"]:
        out["renderer"] = "bitmap-fallback"
        out["status"] = "partial"
        out["reason"] = "PDF 内含嵌入位图，矢量层不足以还原曲线，需回退位图链路"
        return out

    strokes = [p for p in paths if p["kind"] == "stroke"]
    fills = [p for p in paths if p["kind"] == "fill"]
    long_h = [p for p in strokes if (p["bbox"][2] - p["bbox"][0]) > 0.3 * w and (p["bbox"][3] - p["bbox"][1]) < 2]
    long_v = [p for p in strokes if (p["bbox"][3] - p["bbox"][1]) > 0.3 * h and (p["bbox"][2] - p["bbox"][0]) < 2]
    if not long_h or not long_v:
        out.update(status="failed", reason="未找到轴框线段")
        return out
    bottom = min(long_h, key=lambda p: p["bbox"][1])["bbox"][1]
    top = max(long_h, key=lambda p: p["bbox"][3])["bbox"][3]
    left = min(long_v, key=lambda p: p["bbox"][0])["bbox"][0]
    right = max(long_v, key=lambda p: p["bbox"][2])["bbox"][2]
    frame = {"left": left, "right": right, "top": top, "bottom": bottom}
    out["frame"] = frame

    def ticks_at(side):
        got = []
        for p in strokes:
            x0, y0, x1, y1 = p["bbox"]
            lw = max(x1 - x0, y1 - y0)
            if not (1.5 <= lw <= 10):
                continue
            pos = None
            if side == "bottom" and abs(x1 - x0) < 1 and abs(y1 - bottom) < 0.6:
                pos = (x0 + x1) / 2
            elif side == "left" and abs(y1 - y0) < 1 and abs(x1 - left) < 0.6:
                pos = (y0 + y1) / 2
            elif side == "right" and abs(y1 - y0) < 1 and abs(x0 - right) < 0.6:
                pos = (y0 + y1) / 2
            if pos is not None:
                got.append((pos, lw))
        if not got:
            return []
        maxlen = max(l for _, l in got)
        keep = sorted(p for p, l in got if l >= maxlen - 0.9)   # 主刻度比次刻度长
        uniq = []
        for v in keep:
            if not uniq or v - uniq[-1] > 0.8:
                uniq.append(v)
        return uniq

    tick_px = {s: ticks_at(s) for s in ("bottom", "left", "right")}
    for side, key in (("bottom", "x"), ("left", "y_left"), ("right", "y_right")):
        vv = ticks.get(key) or []
        if len(tick_px[side]) != len(vv):
            wt = word_ticks(out["words"], frame, side, vv)
            if len(wt) == len(vv) and vv:
                tick_px[side] = wt
    xs, xv = tick_px["bottom"], list(ticks.get("x") or [])
    if xs and xv:
        n = min(len(xs), len(xv))
        out["axes"]["x"] = axis_scale(xs[:n], xv[:n])
        out["axes"]["x"].update({"ticks_px": xs[:n], "ticks": xv[:n], "count_detected": len(xs)})
    else:
        out["axes"]["x"] = {"scale": "unknown", "why": "未同时拿到刻度位置与刻度值"}

    for side, key in (("left", "y_left"), ("right", "y_right")):
        ps, vals = tick_px[side], list(ticks.get(key) or [])
        if ps and vals:
            n = min(len(ps), len(vals))
            out["axes"][side] = axis_scale(ps[:n], vals[:n])
            out["axes"][side].update({"ticks_px": ps[:n], "ticks": vals[:n],
                                      "count_detected": len(ps)})
        else:
            out["axes"][side] = {"scale": "unknown", "why": "未同时拿到刻度位置与刻度值"}

    if out["axes"]["x"].get("scale") == "unknown":
        out["status"] = "partial"
        return out

    cal_x = out["axes"]["x"]
    sides = [s for s in ("left", "right") if out["axes"].get(s, {}).get("scale") != "unknown"]
    col = lambda c: "#%02X%02X%02X" % tuple(int(round(v * 255)) for v in c)

    if ticks.get("kind") == "bar":
        cal_y = out["axes"]["left"]
        for p in fills:
            x0, y0, x1, y1 = p["bbox"]
            if gray(p["color"]) or (x1 - x0) < 2 or (y1 - y0) < 2:
                continue
            if not (left - 1 <= x0 and x1 <= right + 1 and bottom - 1 <= y0 and y1 <= top + 1):
                continue
            cx = (x0 + x1) / 2
            val = to_data(cal_y, y1, cal_y["scale"])
            err = None
            for s in strokes:
                sx0, sy0, sx1, sy1 = s["bbox"]
                if abs((sx0 + sx1) / 2 - cx) < 1.0 and sy1 > y1 - 0.5 and (sy1 - sy0) > 1:
                    err = abs(to_data(cal_y, sy1, cal_y["scale"]) - val)
                    break
            out["bars"].append({"x": round(to_data(cal_x, cx, "linear"), 4),
                                "value": round(val, 4),
                                "err": None if err is None else round(err, 4),
                                "read_method": "direct",
                                "err_method": "direct" if err is not None else None,
                                "evidence": [round(v, 2) for v in (x0, y1, x1, y0)]})
        out["bars"].sort(key=lambda b: b["x"])
    else:
        cand = []
        for p in strokes:
            x0, y0, x1, y1 = p["bbox"]
            if gray(p["color"]) or len(p["points"]) < 5:
                continue
            if (x1 - x0) < 5 or (y1 - y0) < 1:
                continue
            if not (left - 1 <= x0 and x1 <= right + 1 and bottom - 1 <= y0 and y1 <= top + 1):
                continue
            cand.append(p)
        # 按颜色分组，一条曲线的多段合并
        groups = {}
        for p in cand:
            groups.setdefault(col(p["color"]), []).append(p)
        for c, ps in groups.items():
            pts = []
            for p in sorted(ps, key=lambda q: q["bbox"][0]):
                for x, y in p["points"]:
                    pts.append((to_data(cal_x, x, "linear"), y))
            if len(pts) < 3:
                continue
            # 轴归属：单轴直接归左；双轴按绘制顺序（先画左轴、后画右轴），
            # 覆盖面测试在这里不可用——每条轴都覆盖整个画布高度。
            idx = list(groups).index(c)
            best_side = sides[idx] if len(sides) > 1 and idx < len(sides) else sides[0]
            cy = out["axes"][best_side]
            data_pts = [[round(x, 4), round(to_data(cy, y, cy["scale"]), 4)] for x, y in pts]
            out["series"].append({"color": c, "axis": best_side, "n": len(data_pts),
                                  "read_method": ["direct"] * len(data_pts),
                                  "points": data_pts,
                                  "evidence": [[round(x, 2), round(y, 2)] for x, y in pts]})
    return out


if __name__ == "__main__":
    import json
    res = read_pdf(sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8")))
    print(json.dumps({k: res[k] for k in ("status", "renderer")}, ensure_ascii=False))
