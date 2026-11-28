#!/usr/bin/env python3
"""Query a literature knowledge graph and return subgraphs with evidence.

Supports three query modes plus a batch spec:
  --name X        neighborhood: the entity matching X (name or alias) and its
                  immediate neighbours + edges.
  --type T        all nodes of type T and the edges between them.
  --path A B      shortest paths (up to --max-depth) between entities A and B.
  --spec FILE     batch: run every query in FILE and write queries.json.

Every returned node/edge is annotated with its evidence: source_id (paper),
paragraph_id (JATS id) and the original quote. Relations with no resolvable
evidence are reported under `undetermined`, never silently asserted.

Batch spec shape:
    {"queries": [
       {"id":"q1","question":"...","type":"neighborhood","name":"LDED"},
       {"id":"q2","question":"...","type":"type_filter","node_type":"指标"},
       {"id":"q3","question":"...","type":"path","source":"LDED","target":"耐腐蚀性"}
    ]}

Output (queries.json) embeds into result.json main_result.queries.
"""

from __future__ import annotations

import argparse
import json
from collections import deque
from pathlib import Path


def key_of(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


def find_nodes(graph: dict, name: str) -> list[dict]:
    k = key_of(name)
    return [n for n in graph["nodes"] if k == key_of(n.get("name", "")) or k in {key_of(a) for a in n.get("aliases", [])}]


def _node_evidence(n: dict) -> list[dict]:
    return [
        {"what": "node", "name": n.get("name", ""), "source_id": s.get("source_id", ""),
         "paragraph_id": s.get("paragraph_id", ""), "quote": s.get("quote", "")}
        for s in n.get("sources", [])
    ]


def _edge_evidence(e: dict) -> dict:
    return {"what": "edge", "type": e.get("type", ""),
            "source_id": e.get("source_id", ""), "paragraph_id": e.get("paragraph_id", ""),
            "quote": e.get("quote") or e.get("evidence", "")}


def neighborhood(graph: dict, name: str, node_ids: set[str]) -> dict:
    hits = find_nodes(graph, name)
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    evidence: list[dict] = []
    for n in hits:
        nodes[n["id"]] = n
        evidence.extend(_node_evidence(n))
        for e in graph["edges"]:
            if e["source"] == n["id"] or e["target"] == n["id"]:
                other = e["source"] if e["target"] == n["id"] else e["target"]
                if other in node_ids:
                    nodes.setdefault(other, next(x for x in graph["nodes"] if x["id"] == other))
                edges.append(e)
                evidence.append(_edge_evidence(e))
    return _result(nodes, edges, evidence, f"邻域查询：{name}")


def type_filter(graph: dict, node_type: str, node_ids: set[str]) -> dict:
    nodes = {n["id"]: n for n in graph["nodes"] if n.get("type") == node_type}
    edges = [e for e in graph["edges"] if e["source"] in nodes and e["target"] in nodes]
    evidence: list[dict] = []
    for n in nodes.values():
        evidence.extend(_node_evidence(n))
    for e in edges:
        evidence.append(_edge_evidence(e))
    return _result(nodes, edges, evidence, f"类型过滤：{node_type}")


def shortest_paths(graph: dict, a: str, b: str, max_depth: int) -> dict:
    by_id = {n["id"]: n for n in graph["nodes"]}
    adj: dict[str, list[str]] = {n["id"]: [] for n in graph["nodes"]}
    edge_by_pair: dict[tuple[str, str], dict] = {}
    for e in graph["edges"]:
        adj[e["source"]].append(e["target"])
        adj[e["target"]].append(e["source"])
        edge_by_pair[(e["source"], e["target"])] = e
        edge_by_pair[(e["target"], e["source"])] = e
    starts = [n["id"] for n in find_nodes(graph, a)]
    targets = set(n["id"] for n in find_nodes(graph, b))
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    evidence: list[dict] = []
    found = False
    for s in starts:
        q = deque([(s, [s])])
        seen = {s}
        while q:
            cur, path = q.popleft()
            if cur in targets:
                found = True
                for i in range(len(path)):
                    nodes.setdefault(path[i], by_id[path[i]])
                    evidence.extend(_node_evidence(by_id[path[i]]))
                for i in range(len(path) - 1):
                    e = edge_by_pair.get((path[i], path[i + 1]))
                    if e:
                        edges.append(e)
                        evidence.append(_edge_evidence(e))
                break
            if len(path) >= max_depth:
                continue
            for nb in adj[cur]:
                if nb not in seen:
                    seen.add(nb)
                    q.append((nb, path + [nb]))
        if found:
            break
    if not found:
        return {"label": f"路径查询：{a} → {b}", "found": False,
                "result": {"nodes": [], "edges": []},
                "evidence": [{"what": "query", "note": f"未找到 {a} 与 {b} 之间的证据路径"}],
                "undetermined": [{"what": "query", "note": f"路径不可判定：{a} → {b}"}]}
    return _result(nodes, edges, evidence, f"路径查询：{a} → {b}", found)


def _result(nodes: dict, edges: list[dict], evidence: list[dict], label: str, found: bool = True) -> dict:
    undetermined = [e for e in evidence if not (e.get("source_id") or e.get("paragraph_id") or e.get("quote"))]
    evidence = [e for e in evidence if e.get("source_id") or e.get("paragraph_id") or e.get("quote")]
    return {
        "label": label,
        "found": found,
        "result": {
            "nodes": sorted(nodes.values(), key=lambda n: n.get("id", "")),
            "edges": _dedup_edges(edges),
        },
        "evidence": _dedup_evidence(evidence),
        "undetermined": _dedup_evidence(undetermined),
    }


def _dedup_edges(edges: list[dict]) -> list[dict]:
    seen, out = set(), []
    for e in edges:
        k = (e.get("source"), e.get("target"), e.get("type"))
        if k in seen:
            continue
        seen.add(k)
        out.append(e)
    return out


def _dedup_evidence(items: list[dict]) -> list[dict]:
    seen, out = set(), []
    for it in items:
        k = json.dumps(it, ensure_ascii=False, sort_keys=True)
        if k in seen:
            continue
        seen.add(k)
        out.append(it)
    return out


def run_spec(graph: dict, spec: dict, max_depth: int) -> list[dict]:
    node_ids = {n["id"] for n in graph["nodes"]}
    out = []
    for q in spec.get("queries", []):
        qtype = q.get("type", "neighborhood")
        if qtype == "neighborhood":
            r = neighborhood(graph, q.get("name", ""), node_ids)
        elif qtype == "type_filter":
            r = type_filter(graph, q.get("node_type", ""), node_ids)
        elif qtype == "path":
            r = shortest_paths(graph, q.get("source", ""), q.get("target", ""), max_depth)
        else:
            r = {"label": qtype, "found": False, "result": {"nodes": [], "edges": []},
                 "evidence": [], "undetermined": [{"what": "query", "note": f"unknown type {qtype}"}]}
        out.append({"id": q.get("id", f"q{len(out)+1}"), "question": q.get("question", ""),
                    "query_type": qtype, "params": {k: v for k, v in q.items() if k not in ("id", "question", "type")}, **r})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path, help="graph.json")
    ap.add_argument("--name")
    ap.add_argument("--type", dest="node_type")
    ap.add_argument("--path", nargs=2, metavar=("A", "B"))
    ap.add_argument("--max-depth", type=int, default=6)
    ap.add_argument("--spec", type=Path, help="batch query spec JSON")
    ap.add_argument("-o", "--output", type=Path)
    args = ap.parse_args()

    graph = json.loads(args.input.read_text(encoding="utf-8"))
    results: list[dict] = []

    if args.spec:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
        results = run_spec(graph, spec, args.max_depth)
    elif args.name:
        results = [{"id": "q1", "question": f"与 {args.name} 相关的实体和关系？", "query_type": "neighborhood",
                    **neighborhood(graph, args.name, {n['id'] for n in graph['nodes']})}]
    elif args.node_type:
        results = [{"id": "q1", "question": f"所有类型为 {args.node_type} 的实体及其关系？", "query_type": "type_filter",
                    **type_filter(graph, args.node_type, {n['id'] for n in graph['nodes']})}]
    elif args.path:
        results = [{"id": "q1", "question": f"{args.path[0]} 与 {args.path[1]} 之间是否存在证据支持的路径？", "query_type": "path",
                    **shortest_paths(graph, args.path[0], args.path[1], args.max_depth)}]
    else:
        raise SystemExit("query_graph.py: pass --name, --type, --path, or --spec")

    payload = {"queries": results}
    out = args.output or args.input.with_name("queries.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    n_found = sum(1 for r in results if r.get("found"))
    print(f"Queries: {len(results)} run / {n_found} found -> {out}")


if __name__ == "__main__":
    main()
