#!/usr/bin/env python3
"""Case entry point: /input/case.json -> /app/output/result.json.

Reads the case manifest, locates the materials it declares (or scans /input when
the manifest is silent), runs

    md_to_latex -> make_bib -> lint_tex -> compile -> render_preview

and writes one structured result per case. The result carries ``case_id`` and
every field the case's ``output_contract`` asks for; fields that could not be
produced are listed in ``uncertainty.unreported`` instead of being invented.

Nothing is fabricated: a missing material, a failed conversion, an absent TeX
engine or unresolved citations all lower the status to partial/undetermined and
say why.

Usage:
    python case_runner.py [--case /input/case.json] [--out /app/output]
                          [--work /app/work] [--template PATH] [--draft PATH]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_ROOT / "scripts"
PY = sys.executable
SKILL_NAME = "latex-writing-compilation"

DRAFT_EXT = {".md", ".markdown", ".txt"}
TEX_EXT = {".tex", ".latex"}
PDF_EXT = {".pdf"}
DOCX_EXT = {".docx", ".doc"}
BIB_EXT = {".bib"}
JSON_EXT = {".json"}
TPL_EXT = {".tex", ".cls"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".eps", ".svg"}


# ---------------------------------------------------------------- utilities

def run_script(name: str, argv: list[str]) -> tuple[int, str]:
    proc = subprocess.run([PY, str(SCRIPTS / name), *argv], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def safe_copy(src, dst) -> bool:
    """复制文件；源与目标相同（或内容一致）时直接跳过，绝不自己覆盖自己。

    重复运行、以及 case.json 把输出路径也写进材料字段时，都会踩到这种情况。
    """
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        return False
    if dst.exists() and dst.stat().st_size == src.stat().st_size:
        if dst.read_bytes() == src.read_bytes():
            return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    return True


def _is_artifact_dir(path: Path, work: Path, out: Path | None) -> bool:
    """判断某个路径是不是本工具自己的产物目录（work/out/output）。"""
    try:
        rp = path.resolve()
    except OSError:
        return False
    for d in [work] + ([out] if out else []):
        try:
            d = d.resolve()
        except OSError:
            continue
        if rp == d or d in rp.parents:
            return True
    return rp.name in {"work", "out", "output", "outputs"}


def iter_strings(obj, prefix=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from iter_strings(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_strings(v, prefix)
    elif isinstance(obj, str):
        yield prefix, obj


def resolve_path(value: str, bases: list[Path]) -> Path | None:
    for base in bases:
        cand = (base / value).resolve()
        if cand.is_file():
            return cand
        if Path(value).is_file():
            return Path(value).resolve()
    return None


# ---------------------------------------------------------------- discovery

def discover(case_obj: dict, case_path: Path | None, input_dir: Path,
             work: Path) -> dict:
    """Find draft / references / template / figures declared by the case.

    Keys are hints, suffixes are facts: an explicit ``draft``/``manuscript`` key
    wins, otherwise the first Markdown/PDF/TeX file found is used and the choice
    is recorded in ``found_by`` so the result can be audited.
    """
    # 注意：不要把 work 放进搜索路径——上一轮生成的 main.tex/refs.bib 会被当成输入材料，
    # 重复运行时就会把产物复制到自己身上（SameFileError）。
    bases = [b for b in (input_dir, case_path.parent if case_path else input_dir) if b]
    mats: dict[str, object] = {"draft": None, "draft_kind": None, "refs_json": None,
                               "bib": None, "template": None, "figures": [],
                               "found_by": {}}

    def take(path: Path, key: str) -> None:
        suffix = path.suffix.lower()
        if suffix == ".json" and ("ref" in key or "bib" in key) and not mats["refs_json"]:
            mats["refs_json"] = path
            mats["found_by"]["refs_json"] = f"case 字段 {key}"
        elif suffix in BIB_EXT and not mats["bib"]:
            mats["bib"] = path
            mats["found_by"]["bib"] = f"case 字段 {key}"
        elif suffix in TPL_EXT and ("template" in key or "class" in key or suffix == ".cls"):
            if not mats["template"]:
                mats["template"] = path
                mats["found_by"]["template"] = f"case 字段 {key}"
        elif suffix in TEX_EXT and ("draft" in key or "manuscript" in key or "source" in key):
            if not mats["draft"]:
                mats["draft"] = path
                mats["draft_kind"] = "tex"
                mats["found_by"]["draft"] = f"case 字段 {key}"
        elif suffix in DRAFT_EXT and not mats["draft"]:
            mats["draft"] = path
            mats["draft_kind"] = "markdown"
            mats["found_by"]["draft"] = f"case 字段 {key}"
        elif suffix in PDF_EXT and not mats["draft"] and "fig" not in key:
            mats["draft"] = path
            mats["draft_kind"] = "pdf"
            mats["found_by"]["draft"] = f"case 字段 {key}"
        elif suffix in DOCX_EXT and not mats["draft"]:
            mats["draft"] = path
            mats["draft_kind"] = "docx"
            mats["found_by"]["draft"] = f"case 字段 {key}"
        elif suffix in IMG_EXT:
            mats["figures"].append(path)

    # 1) 按 case.json 的显式字段找（output_contract 里的是产物路径，不是材料）
    for key, value in iter_strings(case_obj):
        if not isinstance(value, str) or not value.strip():
            continue
        if key.lower().startswith("output_contract"):
            continue
        suffix = Path(value).suffix.lower()
        if suffix not in (DRAFT_EXT | TEX_EXT | PDF_EXT | DOCX_EXT | BIB_EXT | JSON_EXT | TPL_EXT | IMG_EXT):
            continue
        found = resolve_path(value.strip(), bases)
        if found:
            take(found, key.lower())

    # 2) 清单没写清楚就扫输入目录
    for directory in (input_dir, case_path.parent if case_path else input_dir):
        if not directory.is_dir() or mats["draft"]:
            break
        for path in sorted(directory.rglob("*")):
            if not path.is_file() or path == case_path:
                continue
            if {"work", "out", "output", "outputs"} & {p.lower() for p in path.parts[:-1]}:
                continue
            suffix = path.suffix.lower()
            key = path.stem.lower()
            if suffix in DRAFT_EXT | PDF_EXT | DOCX_EXT | TEX_EXT | BIB_EXT:
                take(path, key)
    if not mats["draft"]:
        for path in sorted(input_dir.rglob("*")):
            if path.is_file() and path.suffix.lower() in IMG_EXT:
                mats["figures"].append(path)
    return mats


# ---------------------------------------------------------------- pipeline

def prepare_markdown(draft: Path, kind: str, work: Path) -> tuple[Path | None, str]:
    """Return (markdown_path, note). PDF/DOCX go through doc_extract first."""
    if kind == "markdown":
        target = work / "draft.md"
        safe_copy(draft, target)
        return target, "Markdown 原样读取"
    if kind == "pdf":
        target = work / "draft.md"
        rc, out = run_script("doc_extract.py", [str(draft), "-o", str(work / "draft.blocks.json"),
                                                "--md", str(target), "--quiet"])
        if target.exists():
            return target, "PDF 文本经 doc_extract 抽取"
        return None, f"PDF 文本抽取失败：{out.strip()[-300:]}"
    if kind == "docx":
        target = work / "draft.md"
        pandoc = shutil.which("pandoc")
        if pandoc:
            proc = subprocess.run([pandoc, str(draft), "-t", "markdown", "-o", str(target)],
                                  capture_output=True, text=True)
            if proc.returncode == 0 and target.exists():
                return target, "DOCX 经 pandoc 转换"
        try:
            import docx  # type: ignore
            document = docx.Document(str(draft))
            parts = [p.text.strip() for p in document.paragraphs if p.text.strip()]
            target.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
            return target, "DOCX 经 python-docx 抽取"
        except Exception as exc:
            return None, f"DOCX 无法读取（缺 pandoc / python-docx）：{exc}"
    return None, f"不支持的草稿类型：{kind}"


def build_settings(case_obj: dict, template: Path | None) -> dict:
    """Collect typesetting metadata the case provides."""
    keys = ("title", "author", "affiliation", "email", "keywords", "documentclass",
            "class_options", "bibliographystyle", "cjk", "language", "journal")
    settings = {}
    for obj in (case_obj, case_obj.get("settings") if isinstance(case_obj, dict) else None,
                case_obj.get("metadata") if isinstance(case_obj, dict) else None):
        if not isinstance(obj, dict):
            continue
        for key in keys:
            if key in obj and obj[key] not in (None, "", [], {}):
                settings.setdefault(key, obj[key])
    if "cjk" not in settings and isinstance(settings.get("language"), str):
        settings["cjk"] = settings["language"].lower().startswith(("zh", "chi", "cn"))
    if template:
        settings["template"] = str(template)
    return settings


def empty_ctx() -> dict:
    return {"steps": [], "issues": [], "warnings": [], "tex": None, "bib": None, "pdf": None,
            "cites": False, "lint": None, "compile": None, "preview": None,
            "draft_md": None, "draft_note": "", "change_report": None}


def compile_case(mats: dict, settings: dict, work: Path) -> dict:
    """Run the pipeline and return everything the result needs."""
    ctx = empty_ctx()

    draft = mats["draft"]
    kind = mats["draft_kind"]
    if kind == "tex":
        ctx["tex"] = work / "main.tex"
        safe_copy(draft, ctx["tex"])
        ctx["draft_note"] = "输入本身就是 .tex，直接复用原文，不重新生成"
        if mats["bib"]:
            ctx["bib"] = work / "refs.bib"
            safe_copy(mats["bib"], ctx["bib"])
    else:
        md, note = prepare_markdown(draft, kind, work)
        ctx["draft_note"] = note
        ctx["draft_md"] = md
        if md is None:
            ctx["issues"].append(note)
            return ctx
        settings_path = work / "settings.json"
        if settings:
            settings_path.write_text(json.dumps(settings, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
        ctx["tex"] = work / "main.tex"
        argv = [str(md), "-o", str(ctx["tex"])]
        if settings:
            argv += ["--settings", str(settings_path)]
        if mats["template"]:
            argv += ["--template", str(mats["template"])]
        argv += ["--base-dir", str(draft.parent)]
        rc, out = run_script("md_to_latex.py", argv)
        warn_file = ctx["tex"].with_suffix(".warnings.json")
        if warn_file.exists():
            try:
                ctx["warnings"] = json.loads(warn_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                ctx["warnings"] = []
        if rc != 0 or not ctx["tex"].exists():
            ctx["issues"].append("Markdown 转 LaTeX 失败：" + out.strip()[-300:])
            return ctx
        ctx["steps"].append("md_to_latex")

        # 参考文献库
        if mats["bib"]:
            ctx["bib"] = work / "refs.bib"
            safe_copy(mats["bib"], ctx["bib"])
        elif mats["refs_json"]:
            ctx["bib"] = work / "refs.bib"
            rc, out = run_script("make_bib.py", [str(mats["refs_json"]), "-o", str(ctx["bib"])])
            if rc == 0 and ctx["bib"].exists():
                ctx["steps"].append("make_bib")
            else:
                ctx["bib"] = None
                ctx["issues"].append("参考文献 JSON 转 .bib 失败：" + out.strip()[-200:])
        # 图片随工程一起放，保证相对路径有效
        for fig in mats["figures"]:
            try:
                rel = fig.relative_to(draft.parent)
            except ValueError:
                rel = Path(fig.name)
            target = work / rel
            if not target.exists():
                safe_copy(fig, target)

        if ctx["draft_md"]:
            preview = work / "preview.html"
            rc, _ = run_script("render_preview.py", [str(ctx["draft_md"]), "-o", str(preview)])
            if rc == 0 and preview.exists():
                ctx["preview"] = preview
                ctx["steps"].append("render_preview")

    try:
        ctx["cites"] = "\\cite{" in Path(ctx["tex"]).read_text(encoding="utf-8", errors="replace")
    except Exception:
        ctx["cites"] = False

    # 静态检查
    lint_md = work / "lint_report.md"
    lint_json = work / "lint.json"
    argv = [str(ctx["tex"]), "-o", str(lint_md), "--json", str(lint_json)]
    if ctx["bib"]:
        argv += ["--bib", str(ctx["bib"])]
    run_script("lint_tex.py", argv)
    ctx["lint"] = load_json(lint_json, None)
    if ctx["lint"] is None:
        ctx["issues"].append("静态检查未产出结果")
    else:
        ctx["steps"].append("lint_tex")

    # 编译（含 bibtex 轮次）
    compile_md = work / "compile_report.md"
    compile_json = work / "compile.json"
    rc, out = run_script("compile.py", [str(ctx["tex"]), "-o", str(compile_md),
                                        "--json", str(compile_json),
                                        "--diagnose", str(work / "diagnose.md"),
                                        "--repro", str(work / "reproduce.md")])
    ctx["compile"] = load_json(compile_json, None)
    if ctx["compile"] is None:
        ctx["issues"].append("编译未产出结果：" + out.strip()[-200:])
        ctx["compile"] = {"state": "FAILED", "pdf": None, "engine": None}
    else:
        ctx["steps"].append("compile")
        ctx["pdf"] = Path(ctx["compile"]["pdf"]) if ctx["compile"].get("pdf") else None

    ctx["change_report"] = write_change_report(mats, ctx, work)
    if ctx["change_report"]:
        ctx["steps"].append("change_report")
    return ctx


def write_change_report(mats: dict, ctx: dict, work: Path) -> Path | None:
    """把「改了什么 / 检查结果 / 人工确认项」落成可核验记录。"""
    if not ctx.get("tex"):
        return None
    out = work / "change_report.md"
    argv = ["--source", str(mats["draft"]), "--tex", str(ctx["tex"]), "-o", str(out)]
    if (mats.get("draft_kind") == "tex" and mats.get("draft")
            and Path(mats["draft"]).suffix.lower() in TEX_EXT):
        argv += ["--baseline", str(mats["draft"])]
    if (work / "lint.json").exists():
        argv += ["--lint", str(work / "lint.json")]
    if (work / "compile.json").exists():
        argv += ["--compile", str(work / "compile.json")]
    rc, log = run_script("make_change_report.py", argv)
    return out if rc == 0 and out.exists() else None


def decide_status(ctx: dict) -> tuple[str, str]:
    if ctx.get("tex") is None:
        return "undetermined", "没有可用的草稿或草稿无法转换，未生成 LaTeX 源码"
    comp = ctx.get("compile") or {}
    state = comp.get("state")
    lint = ctx.get("lint") or {}
    if state == "ENGINE_NOT_FOUND":
        return "partial", ("已生成 .tex 与静态检查报告，但运行环境没有 TeX 引擎，未实际编译、未生成 PDF")
    if state == "SUCCESS" and lint.get("fail", 1) == 0:
        return "success", "编译成功且无静态检查 FAIL"
    bits = []
    if state == "FAILED":
        n = comp.get("error_count") or 0
        causes = comp.get("causes") or []
        if n:
            head = causes[0] if causes else None
            hint = ""
            if head:
                pkg = head.get("package")
                hint = f"，首因缺少宏包 {pkg}" if pkg else ""
            bits.append(f"编译未通过：{n} 条错误归并为 {len(causes)} 个根因{hint}")
        else:
            bits.append("编译状态 FAILED")
    elif state != "SUCCESS":
        bits.append(f"编译状态 {state}")
    if lint.get("fail", 0):
        bits.append(f"静态检查 {lint['fail']} 项 FAIL")
    if comp.get("undefined_citations"):
        bits.append(f"未解析引用 {len(comp['undefined_citations'])} 个")
    if comp.get("undefined_refs"):
        bits.append(f"未解析交叉引用 {len(comp['undefined_refs'])} 个")
    return "partial", "；".join(bits) + "，需修复后重编"


def _sanitize(obj):
    """去掉摘要里的绝对路径，只留文件名。"""
    if isinstance(obj, dict):
        clean = {}
        for k, v in obj.items():
            if k in ("tex", "bib") and isinstance(v, str):
                clean[k] = Path(v).name
            elif k == "pdf" and isinstance(v, str):
                clean[k] = Path(v).name
            else:
                clean[k] = _sanitize(v)
        return clean
    if isinstance(obj, list):
        return [_sanitize(x) for x in obj]
    return obj


def contract_values(ctx: dict, contract: dict, out: Path) -> dict:
    """Map produced artifacts onto whatever field names the contract uses."""
    def rel(p):
        return p.name if p else None

    flat = {
        "tex_path": rel(ctx["tex"]), "main_tex": rel(ctx["tex"]), "tex": rel(ctx["tex"]),
        "bib_path": rel(ctx["bib"]), "bib": rel(ctx["bib"]),
        "pdf_path": rel(ctx["pdf"]), "pdf": rel(ctx["pdf"]),
        "lint": _sanitize(ctx.get("lint")), "lint_report": "lint_report.md",
        "compile": _sanitize(ctx.get("compile")), "compile_report": "compile_report.md",
        "preview": "preview.html" if ctx.get("preview") else None,
        "preview_html": "preview.html" if ctx.get("preview") else None,
        "draft": "draft.md" if ctx.get("draft_md") else None,
        "source_markdown": "draft.md" if ctx.get("draft_md") else None,
        "result_json": "result.json",
    }
    aliases = ["tex", "bib", "pdf", "lint", "compile", "preview", "draft", "result"]
    values = {}
    for key in contract:
        if key in flat and flat[key] is not None:
            values[key] = flat[key]
            continue
        low = key.lower()
        for alias in aliases:
            if alias in low:
                for candidate, value in flat.items():
                    if value is not None and alias in candidate:
                        values[key] = value
                        break
                break
    return values


def evidence_items(ctx: dict) -> list[dict]:
    items = []
    if ctx.get("draft_md"):
        items.append({"claim": "草稿已读入并转换为 Markdown",
                      "locator": {"chunk": "draft.md", "field": "draft"}})
    if ctx.get("tex"):
        items.append({"claim": "生成的 LaTeX 主文件",
                      "locator": {"field": "main.tex"}})
    if ctx.get("bib"):
        items.append({"claim": "参考文献库",
                      "locator": {"field": "refs.bib"}})
    lint = ctx.get("lint") or {}
    if lint:
        items.append({"claim": f"静态检查 {lint.get('fail', 0)} FAIL / {lint.get('warn', 0)} WARN",
                      "locator": {"field": "lint_report.md"}})
    comp = ctx.get("compile") or {}
    if comp:
        items.append({"claim": f"编译状态 {comp.get('state')}，PDF {'已生成' if comp.get('pdf') else '未生成'}",
                      "locator": {"field": "compile_report.md"}})
    if ctx.get("change_report"):
        items.append({"claim": "改动内容、检查结果与人工确认项",
                      "locator": {"field": "change_report.md"}})
    if comp.get("error_count"):
        items.append({"claim": f"编译报错 {comp['error_count']} 条，归并为 "
                               f"{len(comp.get('causes') or [])} 个根因（含文件:行号）",
                      "locator": {"field": "diagnose.md"}})
    if comp.get("engine") or comp.get("engine_version"):
        items.append({"claim": "复现记录：引擎/发行版/宏包版本/命令/轮次/输入校验",
                      "locator": {"field": "reproduce.md"}})
    return items


def uncertainty(ctx: dict, mats: dict, settings: dict) -> tuple[list[dict], list[str]]:
    items, unreported = [], []
    comp = ctx.get("compile") or {}
    lint = ctx.get("lint") or {}
    if comp.get("state") == "ENGINE_NOT_FOUND":
        items.append({"kind": "no_engine",
                      "detail": "运行环境没有 xelatex/pdflatex/tectonic，未实际编译；已给出安装与命令。"})
    if comp.get("state") == "FAILED":
        head = (comp.get("causes") or [{}])[0]
        where = "、".join((head.get("lines") or [])[:3]) or "见 diagnose.md"
        items.append({"kind": "compile_failed",
                      "detail": f"源码未编译通过：{comp.get('error_count') or 0} 条错误，"
                                f"首个根因在 {where}；逐条错误与修复建议见 diagnose.md"})
    for cite in comp.get("undefined_citations") or []:
        items.append({"kind": "undefined_citation", "detail": f"引用键未在 .bib 中定义：{cite}"})
    for ref in comp.get("undefined_refs") or []:
        items.append({"kind": "undefined_ref", "detail": f"交叉引用未定义：{ref}"})
    for finding in (lint.get("findings") or [])[:10]:
        if finding.get("severity") == "FAIL":
            items.append({"kind": "lint_fail",
                          "detail": f"{finding.get('category')}：{finding.get('message')}"})
    if not mats.get("template"):
        unreported.append("模板适配：案例未提供模板文件，按默认 article 生成，模板必填项未核对")
    if not settings.get("author"):
        unreported.append("作者与单位：材料未提供，结果中 \\author 为空")
    if not mats.get("bib") and not mats.get("refs_json") and ctx.get("cites"):
        unreported.append("参考文献库：材料未提供 .bib/refs.json，引用无法解析")
    for issue in ctx.get("issues") or []:
        items.append({"kind": "pipeline_issue", "detail": issue})
    for warn in ctx.get("warnings") or []:
        if warn.get("kind") == "missing_figure":
            items.append({"kind": "missing_figure",
                          "detail": f"图片缺失，已用占位框代替（未伪造图像）：{warn.get('path')}"})
        elif warn.get("kind") == "missing_footnote":
            items.append({"kind": "missing_footnote",
                          "detail": f"脚注定义缺失，已插入待补说明：{warn.get('path')}"})
    if not items:
        items.append({"kind": "none", "detail": "未发现缺失或失败项。"})
    return items, unreported


# ------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--draft", help="直接指定草稿，绕过 case.json 的发现逻辑")
    ap.add_argument("--template", help="直接指定模板")
    args = ap.parse_args()

    out, work = Path(args.out), Path(args.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    case_path = Path(args.case) if Path(args.case).is_file() else None
    case_obj = load_json(case_path, {}) if case_path else {}
    if not isinstance(case_obj, dict):
        case_obj = {}
    case_id = next((str(case_obj[k]).strip() for k in ("case_id", "caseId", "id", "name", "case")
                    if isinstance(case_obj.get(k), str) and case_obj[k].strip()), None)

    mats = discover(case_obj, case_path, Path("/input"), work)
    if args.draft:
        p = Path(args.draft).resolve()
        mats["draft"], mats["draft_kind"] = p, {".pdf": "pdf", ".docx": "docx",
                                                ".doc": "docx"}.get(p.suffix.lower(), "markdown")
        mats["found_by"]["draft"] = "命令行 --draft 指定"
    if args.template:
        mats["template"] = Path(args.template).resolve()
        mats["found_by"]["template"] = "命令行 --template 指定"

    settings = build_settings(case_obj, mats.get("template"))
    if mats["draft"]:
        ctx = compile_case(mats, settings, work)
    else:
        ctx = empty_ctx()
        ctx["issues"].append("未找到草稿：case.json 与输入目录里都没有可用的 .md/.txt/.pdf/.docx/.tex")
    status, reason = decide_status(ctx)

    # 产物落盘：/app/output 下可直接打开
    for key in ("tex", "bib", "pdf", "preview"):
        src = ctx.get(key)
        if src and Path(src).exists():
            safe_copy(src, out / Path(src).name)
    for name in ("lint_report.md", "compile_report.md", "change_report.md", "draft.md",
                 "diagnose.md", "reproduce.md"):
        if (work / name).exists():
            safe_copy(work / name, out / name)

    contract = case_obj.get("output_contract") if isinstance(case_obj.get("output_contract"), dict) else (
        {k: None for k in case_obj.get("output_contract", [])} if isinstance(case_obj.get("output_contract"), list) else {})
    values = contract_values(ctx, contract, out)

    main_result = {
        "tex_path": Path(ctx["tex"]).name if ctx.get("tex") else None,
        "bib_path": Path(ctx["bib"]).name if ctx.get("bib") else None,
        "pdf_path": Path(ctx["pdf"]).name if ctx.get("pdf") else None,
        "draft_note": ctx.get("draft_note"),
        "steps": ctx.get("steps") or [],
        "lint": {k: (ctx.get("lint") or {}).get(k) for k in ("fail", "warn", "cite_keys", "labels", "figures")},
        "diagnose": "diagnose.md",
        "reproduce": "reproduce.md",
        "compile": {
            **{k: (ctx.get("compile") or {}).get(k)
               for k in ("state", "engine", "bib_tool", "bib_ok", "passes",
                         "error_count", "engine_version", "distribution")},
            # 只存文件名：结果文件不记录作者机器的绝对路径
            "pdf": Path(ctx["pdf"]).name if ctx.get("pdf") else None,
        },
        "undefined_citations": (ctx.get("compile") or {}).get("undefined_citations") or [],
        "undefined_refs": (ctx.get("compile") or {}).get("undefined_refs") or [],
        "change_report": "change_report.md" if ctx.get("change_report") else None,
        "template": mats["template"].name if mats.get("template") else None,
        "found_by": mats.get("found_by") or {},
    }
    (work / "main_result.json").write_text(json.dumps(main_result, ensure_ascii=False, indent=2),
                                           encoding="utf-8")
    items, unreported = uncertainty(ctx, mats, settings)
    (work / "uncertainty.json").write_text(json.dumps({"items": items, "unreported": unreported},
                                                      ensure_ascii=False, indent=2), encoding="utf-8")
    (work / "evidence.json").write_text(json.dumps(evidence_items(ctx), ensure_ascii=False, indent=2),
                                        encoding="utf-8")
    (work / "contract_values.json").write_text(json.dumps(values, ensure_ascii=False, indent=2),
                                               encoding="utf-8")

    argv = ["--skill", SKILL_NAME, "--status", status, "--reason", reason,
            "--main", str(work / "main_result.json"),
            "--evidence", str(work / "evidence.json"),
            "--uncertainty", str(work / "uncertainty.json"),
            "--contract-values", str(work / "contract_values.json"),
            "--output", str(out / "result.json")]
    if case_path:
        argv += ["--case", str(case_path)]
    argv += ["--input", str(mats["draft"]) if mats.get("draft") else str(args.case)]
    for name in ("main.tex", "refs.bib", "main.pdf", "preview.html",
                 "lint_report.md", "compile_report.md", "change_report.md",
                 "diagnose.md", "reproduce.md"):
        if (out / name).exists():
            argv += ["--artifact", name]
    rc, log = run_script("make_result.py", argv)
    sys.stdout.write(log)

    print(f"[case_runner] case_id = {case_id}")
    print(f"[case_runner] 草稿    = {mats.get('draft')}（{mats.get('draft_kind')}，"
          f"{mats.get('found_by', {}).get('draft', '未找到')}）")
    print(f"[case_runner] 状态    = {status}　{reason}")
    print(f"[case_runner] 结果    = {out / 'result.json'}")
    return 0 if rc == 0 else rc


if __name__ == "__main__":
    raise SystemExit(main())
