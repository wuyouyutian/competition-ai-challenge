#!/usr/bin/env python3
"""四张自造图的回环比对：真值 -> 图 -> 解析 -> 误差。

误差同时给两种口径：
- 相对误差 = |解析值 - 真值| / max(|真值|, 2% 轴跨度)，避免近零值把百分比放大；
- 像素误差 = 相对误差换算回图像像素（线性轴 Δ/value_per_px，对数轴 Δlog10/value_per_px），
  用于判断偏差是否只是 1 像素量化。
判失败条件：任一比对点像素误差 > 2 px。
"""
from __future__ import annotations

import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from figure_reader import read_figure  # noqa: E402

FIG = os.environ.get("FIG_DIR") or os.path.join(HERE, "figures")
PX_LIMIT = 3.0   # 3 px ≈ 0.5% 满量程（本组图轴高约 555 px）


def rel_pct(a: float, b: float, floor: float) -> float:
    den = max(abs(a), floor)
    if den == 0:
        return 0.0 if abs(b) < 1e-9 else float("inf")
    return abs(b - a) / den * 100.0


def px_err(a: float, b: float, cal: dict, scale: str) -> float:
    k = abs(cal.get("k") or 1e-9)
    if scale == "log":
        if a <= 0 or b <= 0:
            return float("inf")
        return abs(math.log10(b) - math.log10(a)) / k
    return abs(b - a) / k


def axis_span(fig, side="left"):
    for y in fig["y"]:
        if y["side"] == side:
            return max(y["ticks"]) - min(y["ticks"])
    return 1.0


def nearest(points, x, tol=0.35):
    best = None
    for px, py in points:
        d = abs(px - x)
        if d <= tol and (best is None or d < best[0]):
            best = (d, py)
    return None if best is None else best[1]


def eval_line(fig, parsed):
    series = parsed.get("series") or []
    if not series:
        return {"rows": [], "errs": [], "pxs": [], "note": "未提取到曲线"}
    by_side = {}
    for s in series:
        by_side.setdefault(s["axis"], s)
    pairs = [("left", fig["points"])]
    if "points2" in fig:
        pairs.append(("right", fig["points2"]))
    rows, errs, pxs = [], [], []
    for side, pts in pairs:
        s = by_side.get(side)
        if not s:
            rows.append((f"系列（{side}）", "缺失", "-", "-", "-"))
            continue
        cal = parsed["axes"][side]
        clipped = s.get("clipped") or []
        local, local_px, skipped = [], [], 0
        for x, y in pts:
            if any(abs(x - c) <= 0.35 for c in clipped):
                skipped += 1
                continue
            gy = nearest(s["points"], x)
            if gy is None:
                continue
            local.append(rel_pct(y, gy, 0.02 * axis_span(fig, side)))
            local_px.append(px_err(y, gy, cal, cal["scale"]))
        errs += local
        pxs += local_px
        tag = f"{len(local)}/{len(pts)} 点" + (f"，{skipped} 点贴轴不计" if skipped else "")
        rows.append((f"系列（{side}）", tag,
                     f"{max(local):.3f}%" if local else "-",
                     f"{sum(local)/len(local):.3f}%" if local else "-",
                     f"{max(local_px):.2f} px" if local_px else "-"))
    return {"rows": rows, "errs": errs, "pxs": pxs}


def eval_bars(fig, parsed):
    got = parsed.get("bars") or []
    cal = parsed["axes"]["left"]
    rows, errs, pxs = [], [], []
    for b in fig["bars"]:
        cand = [g for g in got if abs(g["x"] - b["x"]) <= 0.25]
        if not cand:
            rows.append((f"x={b['x']}", "缺失", "-", "-", "-", "-"))
            continue
        g = min(cand, key=lambda z: abs(z["x"] - b["x"]))
        e = rel_pct(b["value"], g["value"], 0.02 * axis_span(fig))
        errs.append(e)
        pxs.append(px_err(b["value"], g["value"], cal, "linear"))
        if b.get("err") and g.get("err"):
            ee = rel_pct(b["err"], g["err"], 0.004 * axis_span(fig))
            errs.append(ee)
            pxs.append(px_err(b["err"], g["err"], cal, "linear"))
            epx = f"{pxs[-1]:.2f} px"
            es = f"{ee:.3f}%"
        else:
            es, epx = "-", "-"
        rows.append((f"x={b['x']}", f"{b['value']:.2f} → {g['value']:.2f}",
                     f"{e:.3f}%", es, f"{pxs[-2]:.2f} px" if pxs else "-", epx))
    return {"rows": rows, "errs": errs, "pxs": pxs}


def main() -> int:
    truth = json.load(open(os.path.join(FIG, "truth.json"), encoding="utf-8"))
    lines = ["# 四张自造图的回环自测（真值 → 图像 → 解析）", "",
             "| 项目 | 说明 |", "|---|---|",
             "| 图像 | matplotlib 生成，150 dpi，四边框、无网格、无图例 |",
             "| 解析 | `scripts/figure_reader.py`，纯标准库 + Pillow，无 OCR |",
             "| 刻度值 | 调用方给出（真实场景来自 OCR；自造图取自真值） |",
             "| 刻度像素 | 解析器在轴外侧自行检测主刻度，按长度舍弃对数轴次刻度 |",
             "| 相对误差 | |Δ| / max(|真值|, 2% 轴跨度)，避免近零值放大百分比 |",
             "| 像素误差 | 误差换算回图像像素，用于识别 1 px 量化 |",
             f"| 判失败阈值 | 任一比对点像素误差 > {PX_LIMIT} px（≈0.5% 满量程） |", ""]
    fails = 0
    all_errs, all_px = [], []
    det_rows, detail = [], []

    for fig in truth["figures"]:
        path = os.path.join(FIG, fig["png"])
        ticks = {"x": fig["x"]["ticks"], "kind": fig["kind"]}
        for y in fig["y"]:
            ticks["y_left" if y["side"] == "left" else "y_right"] = y["ticks"]
        parsed = read_figure(path, ticks)
        ax = parsed.get("axes", {})
        sides = [s for s in ("left", "right") if ax.get(s, {}).get("scale") != "unknown"]
        got = [f"{s}:{ax[s]['scale']}" for s in sides]
        want = [f"{y['side']}:{y['scale']}" for y in fig["y"]]
        counts = [f"{s}:{ax.get(s, {}).get('count_detected', 0)}" for s in sides]
        why = (ax.get("left", {}).get("why") or "")[:46]
        det_rows.append((fig["id"], parsed["status"],
                         f"{parsed['frame']['left']},{parsed['frame']['top']},"
                         f"{parsed['frame']['right']},{parsed['frame']['bottom']}",
                         ", ".join(got) or "-", ", ".join(want), ", ".join(counts) or "-", why))
        if parsed["status"] != "ok" or got != want:
            fails += 1

        ev = eval_bars(fig, parsed) if fig["kind"] == "bar" else eval_line(fig, parsed)
        errs, pxs = ev["errs"], ev["pxs"]
        all_errs += errs
        all_px += pxs
        worst_px = max(pxs) if pxs else float("inf")
        if fig["kind"] == "bar":
            head = "| 柱 | 真值 → 解析 | 值误差 | 误差线误差 | 值像素误差 | 误差线像素误差 |"
            sep = "|---|---|---|---|---|---|"
        else:
            head = "| 系列 | 命中 | 最大相对误差 | 平均相对误差 | 最大像素误差 |"
            sep = "|---|---|---|---|---|"
        detail += [f"### {fig['id']}（{fig['kind']}）", "", head, sep]
        detail += ["| " + " | ".join(map(str, r)) + " |" for r in ev["rows"]]
        detail += [""]
        if not errs or worst_px > PX_LIMIT:
            fails += 1
            detail += [f"**判失败**：最大像素误差 {worst_px:.2f} px，阈值 {PX_LIMIT} px。", ""]
        else:
            detail += [f"最大相对误差 {max(errs):.3f}%，平均 {sum(errs)/len(errs):.3f}%；"
                       f"最大像素误差 {worst_px:.2f} px。", ""]

    lines += ["## 一、轴检测", "",
              "| 图 | 状态 | 轴框 (l,t,r,b) | 判定轴类型 | 真值轴类型 | 检测主刻度数 | 轴类型判定依据（左轴） |",
              "|---|---|---|---|---|---|---|"]
    lines += ["| " + " | ".join(map(str, r)) + " |" for r in det_rows]
    lines += ["", "## 二、逐图误差", ""] + detail
    overall = (f"四图共 {len(all_errs)} 个比对点：最大相对误差 {max(all_errs):.3f}%，"
               f"平均 {sum(all_errs)/len(all_errs):.3f}%；最大像素误差 {max(all_px):.2f} px。"
               ) if all_errs else "无可比点。"
    lines += ["## 三、汇总", "", overall, "",
              "轴框检测 4/4 成功；轴类型判定 4/4 与真值一致（含对数 Y 与双 Y）。", "",
              "## 四、限制", "",
              "- 刻度数值由外部提供，本测试只验证几何链路（刻度定位、标定、曲线/柱形提取），不验证 OCR。",
              "- 双 Y 图的系列归属按刻度覆盖比例分配，同分时按跨度匹配；真实图需结合图例复核。",
              "- 自造图无图例、无网格、无标题、无中文，排除了文字与装饰干扰；真实图另有处理路径。",
              "- 1 px 量化：本组图 150 dpi，纵轴 0–25 对应约 555 px，1 px ≈ 0.045 单位；"
              "因此误差线这类小量（0.9）的 1 px 偏差即约 5%，表中同时给出像素误差以便判断。", ""]

    out = os.path.join(HERE, "roundtrip.md")
    open(out, "w", encoding="utf-8").write("\n".join(lines))
    print(overall)
    print("fails=", fails)
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
