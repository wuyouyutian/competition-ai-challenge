#!/usr/bin/env python3
"""Case entry point: /input/case.json -> /app/output/result.json.

Reads the case manifest, extracts the papers it provides, chunks them per
reference key, extracts CARS move candidates, then — if the model has written
``work/plan.json`` (the semantic step that only a model can do) — builds the
outline and draft, checks that every cited claim is traceable to the source
text, validates structure and citations, and writes one structured result.

Usage:
    python case_runner.py [--case /input/case.json] [--out /app/output]
                          [--work /app/work] [--plan work/plan.json]

Status rules:
    success       草稿生成 + 校验 0 FAIL + 事实性核对 0 FAIL
    partial       有 FAIL，或 plan 未提供（只产出预处理结果）
    undetermined  没有可用材料
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_ROOT / "scripts"
PY = sys.executable
SKILL_NAME = "intro-related-work-writing"

PAPER_EXT = {".pdf", ".md", ".markdown", ".txt"}


def run_script(name: str, argv: list[str]) -> tuple[int, str]:
    proc = subprocess.run([PY, str(SCRIPTS / name), *argv], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def load_json(path: Path | None, default):
    if not path or not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def collect_papers(case_obj: dict, case_dir: Path, input_dir: Path) -> list[dict]:
    """Return [{"path": Path, "key": str|None}] from the manifest or the input dir."""
    papers: list[dict] = []
    bases = [input_dir, case_dir]

    def resolve(value: str) -> Path | None:
        for base in bases:
            cand = (base / value).resolve()
            if cand.is_file():
                return cand
        p = Path(value)
        return p.resolve() if p.is_file() else None

    # 形状 1：papers / materials / sources: [{key, path}] 或 ["a.pdf", ...]
    for field in ("papers", "materials", "sources", "documents", "inputs"):
        items = case_obj.get(field)
        if isinstance(items, dict):
            items = [{"key": k, "path": v} for k, v in items.items()]
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, str):
                path = resolve(item)
                if path:
                    papers.append({"path": path, "key": None})
            elif isinstance(item, dict):
                raw = next((item[k] for k in ("path", "file", "pdf", "source") if item.get(k)), None)
                if isinstance(raw, str) and (path := resolve(raw)):
                    papers.append({"path": path, "key": item.get("key") or item.get("cite_key")})
    # 形状 2：单个 draft/manuscript 字段
    if not papers:
        for field in ("manuscript", "paper", "draft", "pdf", "source"):
            value = case_obj.get(field)
            if isinstance(value, str) and (path := resolve(value)):
                papers.append({"path": path, "key": case_obj.get("cite_key") or case_obj.get("key")})
                break
    # 形状 3：什么都没写，扫输入目录
    if not papers and input_dir.is_dir():
        for path in sorted(input_dir.rglob("*")):
            if path.is_file() and path.suffix.lower() in PAPER_EXT:
                papers.append({"path": path, "key": None})
    return papers


def keys_from_case(case_obj: dict, case_dir: Path) -> tuple[Path | None, list]:
    """Reference metadata: a .bib path, a keys JSON path, or an inline list."""
    for field in ("references", "refs", "bib", "bibliography", "keys"):
        value = case_obj.get(field)
        if isinstance(value, str):
            for base in (case_dir, Path("/input")):
                cand = (base / value).resolve()
                if cand.is_file():
                    return cand, []
        elif isinstance(value, list):
            return None, value
    return None, []


def empty_ctx() -> dict:
    return {"issues": [], "steps": [], "chunks": None, "moves": None, "plan": None,
            "outline": None, "draft": None, "grounding": None, "validation": None,
            "plan_audit": None, "change_report": None, "papers": []}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--plan", help="plan.json 路径（默认找 work/plan.json）")
    args = ap.parse_args()

    out, work = Path(args.out), Path(args.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    case_path = Path(args.case).resolve() if Path(args.case).is_file() else None
    case_obj = load_json(case_path, {}) or {}
    if not isinstance(case_obj, dict):
        case_obj = {}
    case_id = next((str(case_obj[k]).strip() for k in ("case_id", "caseId", "id", "name", "case")
                    if isinstance(case_obj.get(k), str) and case_obj[k].strip()), None)
    case_dir = case_path.parent if case_path else Path("/input")
    ctx = empty_ctx()

    papers = collect_papers(case_obj, case_dir, Path("/input"))
    ctx["papers"] = [{"file": p["path"].name, "key": p["key"]} for p in papers]
    plan_path = Path(args.plan).resolve() if args.plan else (work / "plan.json")
    if not plan_path.exists():
        for field in ("plan", "outline_plan"):
            value = case_obj.get(field)
            if isinstance(value, str) and (case_dir / value).is_file():
                plan_path = (case_dir / value).resolve()
                break
    ctx["plan"] = plan_path if plan_path.exists() else None

    if not papers:
        ctx["issues"].append("没有找到任何论文材料（.pdf/.md/.txt）")
    else:
        # 1) 抽取 -> 分块（带引用键）
        per_key: list[Path] = []
        for i, paper in enumerate(papers):
            stem = f"p{i:02d}_{paper['path'].stem}"
            blocks = work / f"{stem}.blocks.json"
            rc, log = run_script("doc_extract.py", [str(paper["path"]), "-o", str(blocks),
                                                    "--max-chars", "40000", "--quiet"])
            if rc != 0 or not blocks.exists():
                ctx["issues"].append(f"文本抽取失败：{paper['path'].name}｜{log.strip()[-160:]}")
                continue
            chunk_file = work / f"{stem}.chunks.json"
            argv = [str(blocks), "-o", str(chunk_file)]
            if paper["key"]:
                argv += ["--key", str(paper["key"])]
            run_script("chunk_text.py", argv)
            if chunk_file.exists():
                per_key.append(chunk_file)
                ctx["steps"].append(f"chunk:{paper['path'].name}")
        # 合并分块
        merged = {"source": "case", "title": case_obj.get("title"), "chunks": [],
                  "stats": {"chunks": 0, "characters": 0}}
        for path in per_key:
            data = load_json(path, {"chunks": []})
            merged["chunks"].extend(data.get("chunks", []))
        merged["stats"]["chunks"] = len(merged["chunks"])
        merged["stats"]["characters"] = sum(c.get("char_count", 0) for c in merged["chunks"])
        ctx["chunks"] = work / "chunks.json"
        ctx["chunks"].write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        run_script("extract_moves.py", [str(ctx["chunks"]), "-o", str(work / "moves.json")])
        ctx["moves"] = work / "moves.json"

    # 2) 模型写的 plan.json -> 大纲与草稿
    if ctx["plan"]:
        rc, log = run_script("build_outline.py", [str(ctx["plan"]), "-o", str(work / "outline.md"),
                                                  "--draft", str(work / "draft.md")])
        if (work / "draft.md").exists():
            ctx["outline"] = work / "outline.md"
            ctx["draft"] = work / "draft.md"
            ctx["steps"].append("build_outline")
            keys_path, inline_keys = keys_from_case(case_obj, case_dir)
            if inline_keys:
                keys_path = work / "keys.json"
                keys_path.write_text(json.dumps(inline_keys, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
            # 3) 事实性核对 + 结构校验
            if ctx["chunks"]:
                run_script("ground_check.py", ["--draft", str(ctx["draft"]),
                                               "--chunks", str(ctx["chunks"]),
                                               "-o", str(work / "grounding.md"),
                                               "--json", str(work / "grounding.json")])
                ctx["grounding"] = work / "grounding.json"
            argv = [str(ctx["draft"]), "--plan", str(ctx["plan"]),
                    "-o", str(work / "validation.md"), "--json", str(work / "validation.json")]
            if keys_path:
                argv += ["--keys", str(keys_path)]
            if ctx["chunks"]:
                argv += ["--chunks", str(ctx["chunks"])]
            run_script("validate_draft.py", argv)
            ctx["validation"] = work / "validation.json"
            ctx["steps"].append("validate_draft")
            # 3b) 计划审计：相关工作分组、空白推导链、贡献对齐、引用元数据
            argv = [str(ctx["plan"]), "-o", str(work / "plan_audit.md"),
                    "--json", str(work / "plan_audit.json")]
            if ctx["chunks"]:
                argv += ["--chunks", str(ctx["chunks"])]
            run_script("plan_audit.py", argv)
            if (work / "plan_audit.json").exists():
                ctx["plan_audit"] = work / "plan_audit.json"
                ctx["steps"].append("plan_audit")
        else:
            ctx["issues"].append("plan.json 无法生成草稿：" + log.strip()[-200:])

    # 4) 修改记录
    if ctx["draft"]:
        argv = ["--source", str(papers[0]["path"]) if papers else str(args.case),
                "--draft", str(ctx["draft"]),
                "--plan", str(ctx["plan"]),
                "--validation", str(work / "validation.json"),
                "-o", str(work / "change_report.md")]
        if ctx["grounding"]:
            argv += ["--grounding", str(ctx["grounding"])]
        run_script("make_change_report.py", argv)
        if (work / "change_report.md").exists():
            ctx["change_report"] = work / "change_report.md"

    # 5) 状态
    validation = load_json(work / "validation.json", None) or {}
    grounding = load_json(ctx["grounding"], None) or {}
    audit = load_json(ctx.get("plan_audit"), None) or {}
    v_fail = validation.get("fail", 0) if validation else None
    g_fail = (grounding.get("stats") or {}).get("fail", 0)
    a_fail = (audit.get("stats") or {}).get("fail", 0)
    a_warn = (audit.get("stats") or {}).get("warn", 0)
    if not papers:
        status, reason = "undetermined", "没有可用的论文材料，未生成草稿"
    elif not ctx["draft"]:
        status = "partial"
        reason = ("材料已抽取、候选修辞移动已给出，但缺少 work/plan.json："
                  "plan.json 需要模型按 SKILL.md 第 2 步写出声明与证据后才能成稿")
    elif v_fail:
        status, reason = "partial", f"校验有 {v_fail} 项 FAIL，需修复后交付"
    elif g_fail:
        status, reason = "partial", f"事实性核对有 {g_fail} 条声明无法在原文定位"
    elif a_fail:
        status, reason = "partial", f"计划审计有 {a_fail} 项 FAIL（贡献缺证据/数字无出处），需修复"
    else:
        status = "success"
        reason = "草稿已生成，校验 0 FAIL，引用声明均可在原文定位"
        if (grounding.get("stats") or {}).get("weak"):
            reason += f"；另有 {grounding['stats']['weak']} 条弱支撑需人工确认"
        if a_warn:
            reason += f"；计划审计 {a_warn} 项提示（分组/空白推导/元数据）见 plan_audit.md"

    # 6) 产物落盘
    for path in (ctx["draft"], ctx["outline"], ctx["chunks"], ctx["moves"],
                 work / "grounding.md", work / "validation.md", work / "plan_audit.md",
                 work / "change_report.md"):
        if path and Path(path).exists():
            shutil.copyfile(path, out / Path(path).name)

    # 7) 结构化结果
    main_result = {
        "draft_path": "draft.md" if ctx["draft"] else None,
        "outline_path": "outline.md" if ctx["outline"] else None,
        "chunks": (merged.get("stats") if ctx["chunks"] else None),
        "moves": (load_json(ctx["moves"], {}) or {}).get("stats"),
        "plan_blocks": len((load_json(ctx["plan"], {}) or {}).get("blocks", [])),
        "grounding": grounding.get("stats"),
        "validation": {k: validation.get(k) for k in ("fail", "warn")} if validation else None,
        "plan_audit": audit.get("stats"),
        "citations": validation.get("citations") if isinstance(validation, dict) else None,
        "change_report": "change_report.md" if ctx["change_report"] else None,
        "papers": ctx["papers"],
        "steps": ctx["steps"],
        "issues": ctx["issues"],
    }
    (work / "main_result.json").write_text(json.dumps(main_result, ensure_ascii=False, indent=2),
                                           encoding="utf-8")

    # 证据：把每条声明的原文定位转成 evidence item
    evidence = []
    for unit in (grounding.get("units") or []):
        loc = unit.get("locator") or {}
        if loc.get("chunk"):
            evidence.append({"claim": unit["claim"], "locator": {"chunk": loc.get("chunk"),
                                                                 "section": loc.get("section")},
                             "verdict": unit["verdict"]})
    evidence.append({"claim": "草稿文件", "locator": {"field": "draft.md"}})
    (work / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2),
                                        encoding="utf-8")

    unreported = list(ctx["issues"])
    if not ctx["plan"]:
        unreported.append("草稿正文：需要模型写 work/plan.json 后才能生成")
    if papers and any(not p["key"] for p in papers):
        unreported.append("引用键归属：部分材料未给出 key，事实性核对只能按整体比对")
    uncertainty = {"items": [{"kind": "pipeline_issue", "detail": x} for x in ctx["issues"]]
                   or [{"kind": "none", "detail": "未发现缺失项。"}],
                   "unreported": unreported}
    (work / "uncertainty.json").write_text(json.dumps(uncertainty, ensure_ascii=False, indent=2),
                                           encoding="utf-8")

    contract = case_obj.get("output_contract")
    contract = contract if isinstance(contract, dict) else (
        {k: None for k in contract} if isinstance(contract, list) else {})
    values = contract_values(main_result, contract)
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
    argv += ["--input", str(papers[0]["path"]) if papers else str(args.case)]
    for name in ("draft.md", "outline.md", "chunks.json", "moves.json",
                 "grounding.md", "validation.md", "plan_audit.md", "change_report.md"):
        if (out / name).exists():
            argv += ["--artifact", name]
    rc, log = run_script("make_result.py", argv)
    sys.stdout.write(log)

    print(f"[case_runner] case_id = {case_id}")
    print(f"[case_runner] 材料    = {len(papers)} 篇；分块 {main_result['chunks'] and main_result['chunks'].get('chunks')}")
    print(f"[case_runner] 兜底核对 = {grounding.get('stats')}")
    print(f"[case_runner] 状态    = {status}　{reason}")
    print(f"[case_runner] 结果    = {out / 'result.json'}")
    return 0 if rc == 0 else rc


def contract_values(main_result: dict, contract: dict) -> dict:
    flat = {
        "draft_path": main_result.get("draft_path"),
        "draft": main_result.get("draft_path"),
        "outline_path": main_result.get("outline_path"),
        "outline": main_result.get("outline_path"),
        "grounding": main_result.get("grounding"),
        "validation": main_result.get("validation"),
        "citations": main_result.get("citations"),
        "chunks": main_result.get("chunks"),
        "moves": main_result.get("moves"),
        "change_report": main_result.get("change_report"),
    }
    values = {}
    for key in contract:
        if key in flat and flat[key] is not None:
            values[key] = flat[key]
            continue
        low = key.lower()
        for alias, value in flat.items():
            if value is not None and alias.split("_")[0] in low:
                values[key] = value
                break
    return values


if __name__ == "__main__":
    raise SystemExit(main())
