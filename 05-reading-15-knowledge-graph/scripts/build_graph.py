#!/usr/bin/env python3
"""Normalize, deduplicate and build a literature knowledge graph with evidence.

Input `graph_input.json` (written by the model after reading the source):
    {
      "title": "...", "source": "corpus",
      "entities": [
        {"name": "...", "type": "方法", "aliases": [...], "description": "...",
         "source_id": "doc1", "paragraph_id": "p0003", "quote": "原文短引",
         "merged_from": ["...", "..."], "merge_basis": "...", "conflicts": ["..."]}
      ],
      "relations": [
        {"source": "...", "target": "...", "type": "导致", "confidence": 0.9,
         "evidence": "原文短引", "source_id": "doc1", "paragraph_id": "p0003",
         "quote": "原文短引"}
      ]
    }

Every substantive node/edge must carry source_id + paragraph_id (JATS id, not
a PDF page number) and a short original quote. Cross-paper merges must record
`merged_from` and `merge_basis`; entities that must NOT be merged are kept
separate and may carry `conflicts`.

Usage:
    python build_graph.py graph_input.json -o graph.json
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

VALID_TYPES = {
    "材料", "方法", "现象", "性能", "指标", "概念", "作者", "文献", "机构",
    "任务", "结论", "其他",
}
VALID_RELATIONS = {
    "使用", "表征", "导致", "提升", "降低", "关联", "组成", "测量", "提出",
    "比较", "适用于", "优于", "支持", "矛盾",
}


def key_of(name: str) -> str:
    return re.sub(r"[\s\-_·]+", "", name.strip()).lower()


def _loc(raw: dict) -> dict:
    """Extract one {source_id, paragraph_id, quote} from a raw entity/relation."""
    sid = str(raw.get("source_id", "")).strip()
    pid = str(raw.get("paragraph_id", "")).strip()
    quote = str(raw.get("quote") or raw.get("evidence", "")).strip()
    return {"source_id": sid, "paragraph_id": pid, "quote": quote[:400]}


def _merge_sources(a: list[dict], b: list[dict]) -> list[dict]:
    seen: set[tuple[str, str]] = set()
    out: list[dict] = []
    for loc in a + b:
        key = (loc.get("source_id", ""), loc.get("paragraph_id", ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(loc)
    return out


def normalize(data: dict) -> dict:
    nodes: list[dict] = []
    by_key: dict[str, dict] = {}
    for raw in data.get("entities", []):
        name = str(raw.get("name", "")).strip()
        if not name:
            continue
        etype = raw.get("type") or "其他"
        aliases = [str(a).strip() for a in raw.get("aliases", []) if str(a).strip()]
        keys = {key_of(name)} | {key_of(a) for a in aliases}
        loc = _loc(raw)
        matched = next((by_key[k] for k in keys if k in by_key), None)
        if matched:
            for alias in [name] + aliases:
                if alias not in matched["aliases"] and alias != matched["name"]:
                    matched["aliases"].append(alias)
                by_key[key_of(alias)] = matched
            if raw.get("description") and not matched.get("description"):
                matched["description"] = raw["description"]
            if loc["source_id"] or loc["paragraph_id"]:
                matched["sources"] = _merge_sources(matched["sources"], [loc])
            if name != matched["name"] and name not in matched["merged_from"]:
                matched["merged_from"].append(name)
            if raw.get("merge_basis") and not matched.get("merge_basis"):
                matched["merge_basis"] = raw["merge_basis"]
            if raw.get("conflicts"):
                for c in raw["conflicts"]:
                    if c not in matched["conflicts"]:
                        matched["conflicts"].append(c)
            for k in keys:
                by_key[k] = matched
            continue
        node = {
            "name": name,
            "type": etype,
            "aliases": aliases,
            "description": raw.get("description", ""),
            "sources": [loc] if (loc["source_id"] or loc["paragraph_id"]) else [],
            "merged_from": [str(x).strip() for x in raw.get("merged_from", []) if str(x).strip()],
            "merge_basis": str(raw.get("merge_basis", "")).strip(),
            "conflicts": [str(x).strip() for x in raw.get("conflicts", []) if str(x).strip()],
        }
        nodes.append(node)
        for k in keys:
            by_key[k] = node

    edges: list[dict] = []
    seen_edges: set[tuple[str, str, str]] = set()
    dangling = 0
    for raw in data.get("relations", []):
        src = by_key.get(key_of(str(raw.get("source", ""))))
        tgt = by_key.get(key_of(str(raw.get("target", ""))))
        if not src or not tgt or src is tgt:
            dangling += 1
            continue
        rtype = raw.get("type") or "关联"
        dedup_key = (key_of(src["name"]), key_of(tgt["name"]), rtype)
        if dedup_key in seen_edges:
            continue
        seen_edges.add(dedup_key)
        confidence = raw.get("confidence", 0.7)
        try:
            confidence = max(0.0, min(1.0, float(confidence)))
        except (TypeError, ValueError):
            confidence = 0.5
        loc = _loc(raw)
        quote = loc["quote"] or str(raw.get("evidence", ""))[:400]
        edges.append(
            {
                "source_name": src["name"],
                "target_name": tgt["name"],
                "type": rtype,
                "confidence": round(confidence, 2),
                "evidence": quote,
                "quote": quote,
                "source_id": loc["source_id"],
                "paragraph_id": loc["paragraph_id"],
            }
        )

    return {"nodes": nodes, "edges": edges, "dangling": dangling,
            "unknown_types": sorted({n["type"] for n in nodes if n["type"] not in VALID_TYPES}),
            "unknown_relations": sorted({e["type"] for e in edges if e["type"] not in VALID_RELATIONS})}


def communities(nodes: list[dict], edges: list[dict], iterations: int = 30) -> None:
    labels = {i: i for i in range(len(nodes))}
    adjacency: dict[int, set[int]] = defaultdict(set)
    for edge in edges:
        src = next(i for i, n in enumerate(nodes) if n["name"] == edge["source_name"])
        tgt = next(i for i, n in enumerate(nodes) if n["name"] == edge["target_name"])
        adjacency[src].add(tgt)
        adjacency[tgt].add(src)
    rng = random.Random(42)
    for _ in range(iterations):
        changed = False
        order = list(range(len(nodes)))
        rng.shuffle(order)
        for i in order:
            neighbors = adjacency[i]
            if not neighbors:
                continue
            counts = Counter(labels[j] for j in neighbors)
            best = min(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0]
            if labels[i] != best:
                labels[i] = best
                changed = True
        if not changed:
            break
    groups = {}
    for i, label in labels.items():
        groups.setdefault(label, []).append(i)
    for group_id, (_, members) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1])), start=1):
        for i in members:
            nodes[i]["community"] = group_id


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path)
    args = ap.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    result = normalize(data)
    nodes, edges = result["nodes"], result["edges"]
    for i, node in enumerate(nodes):
        node["id"] = f"n{i+1:03d}"
        node["sources"] = sorted(node["sources"], key=lambda s: (s["source_id"], s["paragraph_id"]))
    communities(nodes, edges)
    ids = {n["name"]: n["id"] for n in nodes}
    in_deg, out_deg = Counter(), Counter()
    for i, edge in enumerate(edges):
        edge["id"] = f"e{i+1:03d}"
        edge["source"] = ids[edge.pop("source_name")]
        edge["target"] = ids[edge.pop("target_name")]
        edge["weight"] = round(edge["confidence"] * (1 + min(3, len(edge["evidence"]) // 60) * 0.1), 3)
        out_deg[edge["source"]] += 1
        in_deg[edge["target"]] += 1
    for node in nodes:
        node["in_degree"] = in_deg[node["id"]]
        node["out_degree"] = out_deg[node["id"]]
        node["degree"] = node["in_degree"] + node["out_degree"]

    stats = {
        "nodes": len(nodes),
        "edges": len(edges),
        "node_types": dict(Counter(n["type"] for n in nodes).most_common()),
        "relation_types": dict(Counter(e["type"] for e in edges).most_common()),
        "communities": len({n["community"] for n in nodes}),
        "isolated_nodes": sum(1 for n in nodes if n["degree"] == 0),
        "top_hubs": [{"name": n["name"], "degree": n["degree"]} for n in sorted(nodes, key=lambda n: -n["degree"])[:8]],
        "avg_confidence": round(sum(e["confidence"] for e in edges) / len(edges), 3) if edges else 0,
        "dropped_dangling_relations": result["dangling"],
        "merged_nodes": sum(1 for n in nodes if n["merged_from"]),
        "conflicted_nodes": sum(1 for n in nodes if n["conflicts"]),
        "documents": len({s["source_id"] for n in nodes for s in n["sources"] if s["source_id"]}),
    }
    graph = {
        "source": data.get("source", ""),
        "title": data.get("title", ""),
        "nodes": nodes,
        "edges": edges,
        "warnings": {
            "unknown_node_types": result["unknown_types"],
            "unknown_relation_types": result["unknown_relations"],
        },
        "stats": stats,
    }
    out = args.output or args.input.with_name("graph.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Graph built: {stats['nodes']} nodes / {stats['edges']} edges / {stats['communities']} communities -> {out}")


if __name__ == "__main__":
    main()
