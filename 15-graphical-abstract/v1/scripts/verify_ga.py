#!/usr/bin/env python3
"""图形摘要自检：要素、逐字证据、数值可追溯、字号/溢出、图例覆盖、字节级确定性。"""
from __future__ import annotations

import re

W, H = 1200, 700


def check(spec: dict, svg: str, meta: dict, source: str, svg2: str | None = None) -> list[dict]:
    chk = []

    def add(cid, group, ok, detail):
        chk.append({"id": cid, "group": group, "status": "pass" if ok else "fail", "detail": detail})

    roles = [p["role"] for p in spec["panels"]]
    declared = {m["role"] for m in spec["missing"] if m.get("role")}
    missing_panels = {p["role"] for p in spec["panels"] if p["missing"]}
    add("elements_four", "要素", len(roles) == 4 and roles == ["problem", "approach", "finding", "implication"],
        f"面板角色 {roles}")
    add("missing_declared", "要素", missing_panels == declared,
        f"缺失面板 {sorted(missing_panels)}，missing 声明 {sorted(declared)}")

    bad_points = [p["id"] for p in spec["panels"]
                  if not p["missing"] and p["point"] and p["point"] not in source]
    add("point_verbatim", "证据", not bad_points, f"要点逐字可查" if not bad_points else f"非原文 {bad_points}")

    ok_vals = [v for p in spec["panels"] for v in p["values"] if v["status"] == "ok"]
    bad_vals = [v["raw"] for v in ok_vals if v["raw"] not in source]
    drawn = svg.count('data-value="')
    add("value_traceable", "数值", not bad_vals,
        f"{len(ok_vals)} 个可画数值均在原文" if not bad_vals else f"查无来源 {bad_vals}")
    add("value_drawn_count", "数值", drawn == len(ok_vals),
        f"图上数值 {drawn} 个，可追溯数值 {len(ok_vals)} 个")

    add("font_min", "版式", meta["min_font"] >= 8.0, f"最小字号 {meta['min_font']} pt（阈值 8）")
    # 文字不超框：按同一套换行规则估算每行宽度与总高度
    from build_ga import wrap, tw
    panel_w = 248 * meta["scale"]
    over = []
    for p in spec["panels"]:
        if p["missing"]:
            continue
        lines = wrap(p["point"], meta["min_font"], panel_w - 28 * meta["scale"], 6)
        if any(tw(ln, meta["min_font"]) > panel_w - 26 * meta["scale"] for ln in lines):
            over.append(f"{p['id']} 宽度超框")
        if len(lines) * 18 * meta["scale"] > 240 * meta["scale"]:
            over.append(f"{p['id']} 行数超框")
    add("text_fit", "版式", not over, "文字未超框" if not over else "；".join(over))
    add("canvas_fit", "版式", meta["scale"] <= 1.0, f"缩放系数 {meta['scale']}")
    right = (40 + meta["panels"] * 248 + max(0, meta["panels"] - 1) * 18) * meta["scale"]
    add("canvas_no_overflow", "版式", right <= W,
        f"内容右缘 {round(right, 1)} / 画布 {W}")

    legend_n = svg.count('data-legend="')
    channels = "长度=数值" in svg and "颜色=数值" in svg
    add("legend_covers", "图例", legend_n == len(ok_vals) and channels,
        f"图例 {legend_n} 条 / 数值 {len(ok_vals)} 个；通道说明 {'齐全' if channels else '缺'}")

    missing_ok = all("材料未提供" in svg for p in spec["panels"] if p["missing"])
    add("no_fabrication", "要素", missing_ok, "缺失面板未编造内容")

    if svg2 is not None:
        add("byte_identical", "确定性", svg == svg2,
            "两次渲染字节级一致" if svg == svg2 else "两次渲染不一致")
    return chk


def report(spec: dict, chk: list[dict], meta: dict) -> str:
    p = sum(1 for c in chk if c["status"] == "pass")
    f = len(chk) - p
    lines = [f"# 图形摘要校验：{spec.get('case_id', '')}", "",
             f"- 结论：**pass {p} / fail {f}**",
             f"- 面板 {len(spec['panels'])}，缩放 {meta['scale']}，最小字号 {meta['min_font']} pt", "",
             "| 检查 | 分组 | 结果 | 说明 |", "|---|---|---|---|"]
    for c in chk:
        lines.append(f"| {c['id']} | {c['group']} | {'PASS' if c['status']=='pass' else 'FAIL'} | {c['detail']} |")
    lines += ["", "## 面板与数值", "", "| 面板 | 角色 | 要点 | 数值 |", "|---|---|---|---|"]
    for pnl in spec["panels"]:
        vals = "；".join(f"{v['raw']}（{v['status']}）" for v in pnl["values"]) or "—"
        pt = "材料未提供" if pnl["missing"] else pnl["point"][:40]
        lines.append(f"| {pnl['id']} | {pnl['role_cn']} | {pt} | {vals} |")
    lines.append("")
    return "\n".join(lines)
