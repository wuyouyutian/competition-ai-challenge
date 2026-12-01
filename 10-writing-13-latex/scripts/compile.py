#!/usr/bin/env python3
"""Compile a LaTeX project — including the bibliography pass — and report honestly.

Usage:
    python compile.py main.tex -o compile_report.md [--engine xelatex]
                     [--passes 3] [--bibtool auto|bibtex|biber|none] [--json compile.json]

Design notes:
  * A stale PDF from an earlier run is deleted before compiling, so "PDF exists"
    never doubles as proof that this run compiled.
  * When the source declares \\bibliography{...} or \\addbibresource{...}, the
    bibliography tool runs between engine passes. Without that step every \\cite
    prints as "[?]" while the engine still exits 0.
  * SUCCESS requires: engine exit 0 on every pass, a freshly written PDF, and no
    "Citation ... undefined" / "There were undefined references" in the log.
    A PDF with unresolved citations is reported as PARTIAL, not SUCCESS.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

ENGINE_ORDER = ["xelatex", "pdflatex", "lualatex", "tectonic"]
ENGINE_ARGS = {
    "xelatex": ["-interaction=nonstopmode", "-halt-on-error"],
    "pdflatex": ["-interaction=nonstopmode", "-halt-on-error"],
    "lualatex": ["-interaction=nonstopmode", "-halt-on-error"],
    "tectonic": ["--keep-intermediates"],
}
BIB_DECL = re.compile(r"\\bibliography\s*\{([^}]*)\}")
ADD_BIB_DECL = re.compile(r"\\addbibresource\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}")
UNDEF_CITE = re.compile(r"Citation [`'\"]([^'\"`]+)['\"`](?:\s+on page\s+\d+)?\s+undefined")
UNDEF_REF = re.compile(r"Reference [`'\"]([^'\"`]+)['\"`](?:\s+on page\s+\d+)?\s+undefined")
UNDEF_ANY = re.compile(r"There were undefined references")
BLG_WARN = re.compile(r"^Warning--(.+)$", re.M)


def find_engine(preferred: str | None = None) -> str | None:
    if preferred:
        return shutil.which(preferred)
    for name in ENGINE_ORDER:
        found = shutil.which(name)
        if found:
            return name
    return None


def detect_bib(tex_text: str) -> tuple[str | None, list[str]]:
    """Return (tool, basenames) for the bibliography step declared in the source."""
    m = ADD_BIB_DECL.search(tex_text)
    if m:
        names = [Path(n.strip()).stem for n in m.group(1).split(",") if n.strip()]
        return "biber", names
    m = BIB_DECL.search(tex_text)
    if m:
        names = [n.strip() for n in m.group(1).split(",") if n.strip()]
        return "bibtex", names
    return None, []


def run(cmd: list[str], cwd: Path) -> tuple[int, str]:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def read_log(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def unresolved(log_text: str) -> tuple[list[str], list[str]]:
    cites = sorted(set(UNDEF_CITE.findall(log_text)))
    refs = sorted(set(UNDEF_REF.findall(log_text)))
    return cites, refs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tex", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--engine")
    ap.add_argument("--passes", type=int, default=3,
                    help="engine 最少运行遍数（有参考文献时建议 3：compile→bib→compile→compile）")
    ap.add_argument("--bibtool", choices=["auto", "bibtex", "biber", "none"], default="auto")
    ap.add_argument("--json", type=Path, help="同时写一份机器可读的编译摘要")
    args = ap.parse_args()

    tex = args.tex.resolve()
    tex_text = tex.read_text(encoding="utf-8", errors="replace")
    lines = ["# LaTeX 编译报告", "", f"主文件：`{tex}`", ""]
    summary: dict[str, object] = {
        "tex": str(tex),
        "engine": None,
        "bib_tool": None,
        "bib_ok": None,
        "passes": 0,
        "pdf": None,
        "undefined_citations": [],
        "undefined_refs": [],
        "state": None,
    }

    engine = find_engine(args.engine)
    tool, bib_names = detect_bib(tex_text)
    if "\\cite" not in tex_text and "\\nocite" not in tex_text:
        # 正文没有任何引用：即使声明了 \bibliography 也不需要 bibtex 轮次
        tool, bib_names = None, []
    if args.bibtool != "auto":
        tool = None if args.bibtool == "none" else args.bibtool
    summary["bib_tool"] = tool

    if not engine:
        lines += [
            "## 结果：未找到 TeX 引擎", "",
            "本机未安装 xelatex / pdflatex / lualatex / tectonic，因此**没有实际编译**，也未生成 PDF。", "",
            "### 在有 TeX 环境的机器上运行", "",
            "```bash",
            "# 中文文档推荐：TeX Live / MiKTeX + xelatex",
            f'cd "{tex.parent}"',
        ]
        if tool:
            lines += [
                f"xelatex -interaction=nonstopmode {tex.name}",
                f"{tool} {tex.stem}",
                f"xelatex -interaction=nonstopmode {tex.name}",
                f"xelatex -interaction=nonstopmode {tex.name}",
            ]
        else:
            lines += [f"xelatex -interaction=nonstopmode {tex.name}"]
        lines += ["", "# 或使用 tectonic（自动下载依赖）", f"tectonic {tex.name}", "```", "",
                  "已交付的 `.tex` 与 `.bib` 可直接用于上述命令；静态检查结果见 `lint_report.md`。"]
        summary["state"] = "ENGINE_NOT_FOUND"
        _emit(lines, summary, args)
        return

    lines += [f"## 使用引擎：{engine}", ""]
    summary["engine"] = engine

    # 编译前删掉旧 PDF：否则"PDF 存在"可能只是上一轮的残留
    stale = tex.with_suffix(".pdf")
    if stale.exists():
        stale.unlink()
        lines += ["- 已删除上一轮的旧 PDF，避免把残留产物当成本轮结果", ""]

    log_path = tex.with_suffix(".log")
    started = time.time()
    ok = True
    total = max(args.passes, 3 if tool else 2)
    for i in range(total):
        if tool and i == 1:
            # bibtex/biber 读的是主文件的 .aux（其中 ibdata 指向 .bib），
            # 所以命令用 tex.stem；这里只是逐个确认声明的 .bib 确实存在。
            missing = [n for n in (bib_names or [tex.stem])
                       if not (tex.parent / (n if n.endswith(".bib") else n + ".bib")).exists()]
            bibfile = tex.parent / (missing[0] if missing else "refs.bib")
            if missing:
                lines += [f"### 参考文献：`.bib` 缺失（{bibfile.name}）", "",
                          "`.tex` 声明了参考文献，但同目录没有对应的 `.bib`，"
                          "因此**未运行 " + tool + "**，引用会排成 [?]。", ""]
                summary["bib_ok"] = False
                ok = False
            else:
                rc, out = run([tool, tex.stem], tex.parent)
                blg = tex.parent / f"{tex.stem}.blg"
                warns = BLG_WARN.findall(read_log(blg))
                # bibtex: 0 正常、1 有警告、≥2 有错误
                summary["bib_ok"] = rc in (0, 1)
                verdict = "成功" if rc == 0 else ("有警告" if rc == 1 else "失败")
                lines += [f"### 参考文献：{tool} {tex.stem}", "",
                          f"- 返回码：{rc}（{verdict}）",
                          f"- 警告：{len(warns)} 条"]
                for w in warns[:5]:
                    lines.append(f"  - {w.strip()}")
                if rc >= 2:
                    ok = False
                    lines += ["", "```text", out[-1500:], "```"]
                lines.append("")
        rc, out = run([engine, *ENGINE_ARGS.get(engine, []), tex.name], tex.parent)
        summary["passes"] = i + 1
        if rc != 0:
            lines += [f"### 第 {i + 1} 遍编译失败（exit {rc}）", "", "```text", out[-2500:], "```", ""]
            ok = False
            break

    log_text = read_log(log_path)
    cites, refs = unresolved(log_text)
    summary["undefined_citations"] = cites
    summary["undefined_refs"] = refs
    pdf = tex.with_suffix(".pdf")
    fresh = pdf.exists() and pdf.stat().st_mtime >= started - 2
    summary["pdf"] = str(pdf) if fresh else None

    if cites or refs or UNDEF_ANY.search(log_text):
        ok = False
        lines += ["### 未解析的引用", ""]
        if cites:
            lines.append(f"- 未定义的引用键：{cites}")
        if refs:
            lines.append(f"- 未定义的交叉引用：{refs}")
        if not (cites or refs):
            lines.append("- 日志里有 `There were undefined references`，但未解析出具体键名")
        lines += ["", "PDF 里这些位置会显示 `[?]` 或 `??`，因此**不能记为 SUCCESS**。", ""]

    if fresh:
        lines += [f"### 已生成 PDF", "", f"- 路径：`{pdf}`", f"- 编译遍数：{summary['passes']}", ""]
    else:
        lines += ["### 未生成 PDF", "",
                  "引擎没有产出新的 PDF（可能被 `-halt-on-error` 中止，或输出被重定向到别处）。", ""]

    state = "SUCCESS" if (ok and fresh) else ("PARTIAL" if fresh else "FAILED")
    summary["state"] = state
    lines += [f"状态：`{state}`"]
    if state == "PARTIAL":
        lines += ["", "含义：PDF 已生成，但引用/交叉引用未完全解析或参考文献步骤未成功；"
                      "这不是可投稿的成品，需修复后重编。"]
    _emit(lines, summary, args)


def _emit(lines: list[str], summary: dict, args) -> None:
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Compile report -> {args.output} ({summary['state']})")


if __name__ == "__main__":
    main()
