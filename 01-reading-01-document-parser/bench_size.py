# -*- coding: utf-8 -*-
"""
量安装体积：pip download 到临时目录，统计 wheel 总大小。
不安装、不改当前环境。

对比方案：
  ours         : pymupdf（本工具唯一必需依赖）
  pymupdf4llm  : pymupdf4llm（PyMuPDF 官方 Markdown 转换）
  pdfplumber   : pdfplumber（纯 Python 文本/表格抽取）
  mineru       : magic-pdf（MinerU 核心包，重量级）
  marker       : marker-pdf（重量级）

用法：
  python bench_size.py                # 全跑，可能几分钟
  python bench_size.py --only ours,pymupdf4llm
"""
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import argparse
import os
import re
import shutil
import subprocess
import tempfile

MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"

TARGETS = {
    "ours": ("pymupdf", "本工具（pymupdf）"),
    "pymupdf4llm": ("pymupdf4llm", "pymupdf4llm"),
    "pdfplumber": ("pdfplumber", "pdfplumber"),
    "mineru": ("magic-pdf", "MinerU（magic-pdf）"),
    "marker": ("marker-pdf", "marker-pdf"),
}


def size_of(top):
    total = 0
    n = 0
    for root, _dirs, files in os.walk(top):
        for f in files:
            total += os.path.getsize(os.path.join(root, f))
            n += 1
    return total, n


def wheel_size(pkg, workdir):
    """pip download --no-deps 只下自己；带依赖用 pip download 全量。"""
    d = os.path.join(workdir, re.sub(r"[^A-Za-z0-9]", "_", pkg))
    os.makedirs(d, exist_ok=True)
    env = dict(os.environ)
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    # 只下 wheel、不下源码包，避免触发构建
    p = subprocess.run(
        [sys.executable, "-m", "pip", "download", pkg, "-d", d,
         "-i", MIRROR, "--only-binary=:all:", "--quiet"],
        capture_output=True, timeout=1800, env=env)
    if p.returncode != 0:
        err = (p.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        tail = err[-1][:100] if err else "(no stderr)"
        return None, 0, "失败: " + tail
    total, n = size_of(d)
    return total, n, ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="逗号分隔，例如 ours,pymupdf4llm")
    args = ap.parse_args()

    keys = list(TARGETS)
    if args.only:
        keys = [k.strip() for k in args.only.split(",") if k.strip() in TARGETS]

    work = tempfile.mkdtemp(prefix="benchsize_")
    print("临时下载目录: %s" % work)
    print()
    print("%-16s %-22s %10s %8s" % ("方案", "PyPI 包", "体积", "文件数"))
    print("-" * 62)
    rows = []
    for k in keys:
        pkg, label = TARGETS[k]
        total, n, err = wheel_size(pkg, work)
        if total is None:
            print("%-16s %-22s %10s %8s  %s" % (label, pkg, "—", "—", err))
            rows.append((label, None, 0, err))
        else:
            mb = total / (1024.0 * 1024.0)
            print("%-16s %-22s %8.0f MB %8d" % (label, pkg, mb, n))
            rows.append((label, mb, n, ""))
    print("-" * 62)
    print()
    ok = [r for r in rows if r[1] is not None]
    if ok:
        print("最小: %s (%.0f MB)   最大: %s (%.0f MB)   倍数: %.1fx" % (
            min(ok, key=lambda r: r[1])[0], min(r[1] for r in ok),
            max(ok, key=lambda r: r[1])[0], max(r[1] for r in ok),
            max(r[1] for r in ok) / max(min(r[1] for r in ok), 0.01)))
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
