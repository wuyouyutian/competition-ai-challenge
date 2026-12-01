#!/usr/bin/env python3
"""One-command entry for the platform: read /input/case.json, build the graph, write result.json.

Usage:
    python run_case.py --case /input/case.json --out /app/output --work /app/work

它把原本要手敲的七步串成一条命令：

    ingest_corpus → extract_candidates → auto_graph → build_graph
                  → validate_graph → query_graph → render_graph → result.json

为什么需要它：这条链路原来要求执行模型先手写 `work/graph_input.json` 才开始构图，
没有模型介入时脚本只能停在候选阶段，平台上跑一次什么也拿不到。现在 `auto_graph.py`
用「谓词映射 + 形态规则」先把能机械判定的部分填上，每条边都带 source_id /
paragraph_id / quote，可逐条回原文核对；语义判不准的宁可丢弃也不补造，
丢弃项写在图的 `build.dropped` 里等人复核。

状态口径：
  success       图建成、校验无 FAIL、查询全部命中、两篇都至少有一个实体
  partial       图建成但校验有 FAIL、或某篇没有实体、或部分查询未命中
  undetermined  语料读不出（缺文件、段落为空）
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_NAME = "literature-knowledge-graph"
STATUS_ZH = {"success": "成功", "partial": "部分完成",
             "undetermined": "无法判断", "refused": "拒答"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def run(script: str, argv: list[str]) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, str(HERE / script), *argv],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def find_materials(case_path: Path, case: dict) -> dict:
    """在 case.json 里按文件名找三类语料；找不到就扫案例目录。"""
    base = case_path.parent
    found: dict[str, Path] = {}

    def consider(path: Path):
        if not path.is_file():
            return
        name = path.name.lower()
        if name.endswith(".xml"):
            found.setdefault("xml", path)
        elif "manifest" in name:
            found.setdefault("manifest", path)
        elif "secondary" in name:
            found.setdefault("secondary", path)
        elif "primary" in name or name == "material.json":
            found.setdefault("primary", path)
        elif name.endswith((".json", ".pdf", ".md", ".txt")):
            found.setdefault("unknown", path)

    def walk(node):
        if isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
        elif isinstance(node, str):
            p = Path(node)
            consider(p if p.is_absolute() else base / node)

    walk(case)
    for cand in sorted(base.iterdir()) if base.exists() else []:
        consider(cand)
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--no-render", action="store_true", help="跳过 HTML/SVG 渲染（调试用）")
    args = ap.parse_args()

    case = json.loads(args.case.read_text(encoding="utf-8")) if args.case.exists() else {}
    case_id = case.get("case_id") or case.get("id") or case.get("name")
    contract = case.get("output_contract") or {}
    if isinstance(contract, list):
        contract = {k: None for k in contract}
    args.out.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)

    mats = find_materials(args.case, case)
    manifest, primary = mats.get("manifest"), mats.get("primary")
    secondary = mats.get("secondary")

    def write_result(status: str, reason: str, main: dict, evidence: list, uncertainty: dict,
                     artifacts: list[str]) -> int:
        (args.work / "main_result.json").write_text(
            json.dumps(main, ensure_ascii=False, indent=2), encoding="utf-8")
        (args.work / "evidence.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        (args.work / "uncertainty.json").write_text(
            json.dumps(uncertainty, ensure_ascii=False, indent=2), encoding="utf-8")
        values = {k: main.get(k) or main.get(k.replace("_path", "")) for k in contract}
        for k, v in list(values.items()):
            if v is None:
                # 允许契约字段用别名：graph/nodes/edges/query 都映射到实际产物名
                alias = {"graph": "graph_path", "nodes": "node_count", "edges": "edge_count",
                         "query": "queries_path", "queries": "queries_path",
                         "validation": "validation_path", "html": "html_path",
                         "svg": "svg_path", "stats": "stats"}
                values[k] = main.get(alias.get(k, ""), None)
        (args.work / "contract_values.json").write_text(
            json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
        argv = ["--skill", SKILL_NAME, "--input", str(args.case), "--status", status,
                "--reason", reason, "--main", str(args.work / "main_result.json"),
                "--evidence", str(args.work / "evidence.json"),
                "--uncertainty", str(args.work / "uncertainty.json"),
                "--contract-values", str(args.work / "contract_values.json"),
                "--case", str(args.case), "--output", str(args.out / "result.json")]
        for a in artifacts:
            if (args.out / a).exists():
                argv += ["--artifact", a]
        rc, out = run("make_result.py", argv)
        sys.stdout.write(out)
        return rc

    if not manifest or not primary:
        rc = write_result(
            "undetermined", "未找到 corpus-manifest.json 或 primary-material.json，无法构建图谱",
            {}, [], {"items": [{"kind": "missing_material",
                                "detail": "案例目录里没有语料清单或第一篇正文"}],
                     "unreported": ["全部图谱字段"]},
            ["result.json"])
        print("[run_case] 状态 = undetermined（缺语料）")
        return rc or 2

    chunks_json = args.work / "chunks.json"
    argv = ["--manifest", str(manifest), "--primary", str(primary),
            "-o", str(chunks_json)]
    if secondary:
        argv += ["--secondary", str(secondary)]
    rc, out = run("ingest_corpus.py", argv)
    if rc != 0 or not chunks_json.exists():
        rc2 = write_result("undetermined", "语料摄取失败：" + out.strip()[-300:], {}, [],
                           {"items": [{"kind": "ingest_failed", "detail": out.strip()[-300:]}],
                            "unreported": ["全部图谱字段"]}, ["result.json"])
        return rc2 or 2
    chunks = json.loads(chunks_json.read_text(encoding="utf-8")).get("chunks") or []

    cands = args.work / "candidates.json"
    run("extract_candidates.py", [str(chunks_json), "-o", str(cands)])
    graph_input = args.work / "graph_input.json"
    run("auto_graph.py", [str(cands), "-o", str(graph_input), "--chunks", str(chunks_json)])
    graph = args.work / "graph.json"
    rc, out = run("build_graph.py", [str(graph_input), "-o", str(graph)])
    if rc != 0 or not graph.exists():
        rc2 = write_result("undetermined", "构图失败：" + out.strip()[-300:], {}, [],
                           {"items": [{"kind": "build_failed", "detail": out.strip()[-300:]}],
                            "unreported": ["节点/边/查询"]}, ["result.json"])
        return rc2 or 2

    # 主产物放 /app/output，评审与平台都从这里取
    import shutil as _sh
    _sh.copyfile(graph, args.out / "graph.json")

    validation = args.out / "图谱校验报告.md"
    rc, vout = run("validate_graph.py", [str(graph), "-o", str(validation)])
    vjson = args.work / "validation.json"
    run("validate_graph.py", [str(graph), "-o", str(args.work / "validation_dummy.md"),
                              "--json", str(vjson)])
    vsum = json.loads(vjson.read_text(encoding="utf-8")) if vjson.exists() else {}

    queries = args.work / "queries.json"
    spec = None
    for cand in (mats.get("queries"), args.case.parent / "queries_spec.json"):
        if cand and Path(cand).is_file():
            spec = Path(cand)
            break
    if spec:
        run("query_graph.py", [str(graph), "--spec", str(spec), "-o", str(queries)])

    html, svg = args.out / "知识图谱.html", args.out / "知识图谱.svg"
    if not args.no_render:
        run("render_graph.py", [str(graph), "-o", str(html), "--svg", str(svg)])

    g = json.loads(graph.read_text(encoding="utf-8"))
    nodes = g.get("nodes") or []
    edges = g.get("edges") or []
    by_source: dict[str, int] = {}
    for n in nodes:
        by_source[n.get("source_id") or "?"] = by_source.get(n.get("source_id") or "?", 0) + 1

    qdata = json.loads(queries.read_text(encoding="utf-8")) if queries.exists() else {}
    qlist = qdata.get("queries") or []
    # 查询脚本用 found 表示命中（不是 results 非空）
    q_hit = sum(1 for q in qlist if q.get("found"))
    build_meta = json.loads(graph_input.read_text(encoding="utf-8")).get("build") or {}

    evidence = []
    for n in nodes[:20]:
        evidence.append({
            "claim": f"实体「{n.get('name')}」({n.get('type')}) 出现在 {n.get('source_id')} "
                     f"第 {n.get('paragraph_id')} 段",
            "locator": {"paragraph": n.get("paragraph_id"), "chunk": n.get("source_id"),
                        "field": "entity"}})
    for e in edges[:20]:
        evidence.append({
            "claim": f"{e.get('source')} —{e.get('type')}→ {e.get('target')}",
            "locator": {"paragraph": e.get("paragraph_id"), "chunk": e.get("source_id"),
                        "field": "relation"}})

    main = {
        "graph_path": graph.name,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes_by_source": by_source,
        "entity_types": build_meta.get("stats", {}).get("types", {}),
        "relation_types": build_meta.get("stats", {}).get("relation_types", {}),
        "validation_path": validation.name,
        "validation": {k: vsum.get(k) for k in ("fail", "warn") if k in vsum} or None,
        "queries_path": queries.name if queries.exists() else None,
        "queries": qlist,
        "query_hit": f"{q_hit}/{len(qlist)}" if qlist else None,
        "html_path": html.name if html.exists() else None,
        "svg_path": svg.name if svg.exists() else None,
        "dropped_candidates": (build_meta.get("dropped") or [])[:10],
        "extraction_mode": "pattern",
        "corpus": {"manifest": manifest.name, "primary": primary.name,
                   "secondary": secondary.name if secondary else None,
                   "paragraphs": len(chunks)},
    }

    items, unreported = [], []
    fails = int((vsum or {}).get("fail") or 0)
    if fails:
        items.append({"kind": "validation_fail",
                      "detail": f"图谱校验 {fails} 项 FAIL，见 图谱校验报告.md"})
    if secondary and by_source.get("doc2", 0) == 0:
        items.append({"kind": "second_doc_empty",
                      "detail": "第二篇论文没有产出任何实体，跨篇合并无从判断"})
    if qlist and q_hit < len(qlist):
        items.append({"kind": "query_miss",
                      "detail": f"{len(qlist) - q_hit} 条查询未命中，可能是实体命名与查询词不一致"})
    if build_meta.get("dropped"):
        items.append({"kind": "dropped_candidates",
                      "detail": f"{len(build_meta['dropped'])} 条候选被丢弃"
                                f"（谓词无映射或主宾残缺），列在 graph_input.build.dropped"})
    items.append({"kind": "pattern_extraction",
                  "detail": "实体类型与关系类型由谓词映射与形态规则判定，语义是否正确仍需人工复核；"
                            "每条边都带段落 ID 与原文短引"})
    if not spec:
        unreported.append("查询：案例未提供 queries_spec.json，未执行查询")

    status = "success" if (not fails and (not qlist or q_hit == len(qlist))
                           and (not secondary or by_source.get("doc2", 0) > 0)) else "partial"
    reason = "" if status == "success" else "；".join(
        i["detail"] for i in items if i["kind"] != "pattern_extraction") or "部分校验未通过"

    artifacts = ["result.json", graph.name, validation.name]
    if html.exists():
        artifacts.append(html.name)
    if svg.exists():
        artifacts.append(svg.name)
    if queries.exists():
        artifacts.append(queries.name)

    rc = write_result(status, reason, main, evidence,
                      {"items": items, "unreported": unreported}, artifacts)
    print(f"[run_case] case_id={case_id}  节点 {len(nodes)} / 边 {len(edges)}  "
          f"查询命中 {q_hit}/{len(qlist)}  状态 {status}")
    print(f"[run_case] 结果 = {args.out / 'result.json'}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
