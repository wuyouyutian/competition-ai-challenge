#!/usr/bin/env python3
"""统一入口：按扩展名选矢量或位图链路。

read_chart(path, ticks) -> dict（含 renderer 字段）
  - .pdf：先走矢量解析；失败或检测到嵌入位图时，用 pdftoppm 渲染后走位图链路，
    renderer 标为 bitmap-fallback，并保留 fallback_reason，不静默降级。
  - 其他：位图链路，renderer=bitmap。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from figure_reader import read_figure, read_figure_panels  # noqa: E402
from pdf_reader import read_pdf  # noqa: E402


def render_pdf(pdf_path: str, dpi: int = 150) -> str:
    out = os.path.join(tempfile.mkdtemp(prefix="pdfrender-"), "page")
    subprocess.run(["pdftoppm", "-png", "-r", str(dpi), "-singlefile", pdf_path, out],
                   check=True, capture_output=True)
    return out + ".png"


def read_chart(path: str, ticks: dict, dpi: int = 150) -> dict:
    if not os.path.exists(path):
        return {"status": "failed", "reason": "文件不存在", "file": path,
                "renderer": "none", "axes": {}, "series": [], "bars": []}
    if path.lower().endswith(".pdf"):
        res = read_pdf(path, ticks)
        needs_fallback = res.get("status") == "failed" or res.get("renderer") == "bitmap-fallback"
        if not needs_fallback:
            res["renderer"] = "vector"
            return res
        reason = res.get("reason", "矢量解析失败")
        png = render_pdf(path, dpi)
        bmp = read_figure_panels(png, ticks)
        bmp["renderer"] = "bitmap-fallback"
        bmp["fallback_reason"] = reason
        bmp["source_pdf"] = os.path.basename(path)
        return bmp
    res = read_figure_panels(path, ticks)
    res["renderer"] = "bitmap"
    return res


if __name__ == "__main__":
    import json
    ticks = json.load(open(sys.argv[2], encoding="utf-8"))
    out = read_chart(sys.argv[1], ticks)
    print(json.dumps({"status": out["status"], "renderer": out["renderer"],
                      "series": len(out.get("series", [])), "bars": len(out.get("bars", []))},
                     ensure_ascii=False))
