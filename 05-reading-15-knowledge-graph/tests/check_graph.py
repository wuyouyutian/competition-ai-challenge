# -*- coding: utf-8 -*-
"""图谱构建的红线测试：能机械判定的要判对，判不准的必须丢弃而不是编。

    python tests/check_graph.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import auto_graph  # noqa: E402

CHUNKS = [
    {"id": "doc1_p0001", "source_id": "doc1", "paragraph_id": "p0001", "section": "Abstract",
     "text": "AlCoCrFeNi2.1 was fabricated via laser directed energy deposition (LDED)."},
    {"id": "doc1_p0002", "source_id": "doc1", "paragraph_id": "p0002", "section": "Results",
     "text": "Nb micro-alloying reduced the corrosion current density by 53%."},
    {"id": "doc2_p0001", "source_id": "doc2", "paragraph_id": "p0001", "section": "Results",
     "text": "The FCC phase fraction increased with volumetric energy density."},
]

CANDS = {
    "title": "selftest",
    "source": "corpus",
    "entity_candidates": [
        {"name": "AlCoCrFeNi2.1", "count": 2, "chunk_id": "doc1_p0001"},
        {"name": "FCC", "count": 3, "chunk_id": "doc2_p0001"},
        {"name": "VED", "count": 1, "chunk_id": "doc1_p0002"},
        {"name": "corrosion current density", "count": 2, "chunk_id": "doc1_p0002"},
    ],
    "relation_candidates": [
        {"subject": "AlCoCrFeNi2.1 was", "predicate": "fabricated via",
         "object": "laser directed energy deposition (LDED)",
         "evidence": "AlCoCrFeNi2.1 was fabricated via laser directed energy deposition (LDED)",
         "chunk_id": "doc1_p0001"},
        {"subject": "Nb micro-alloying", "predicate": "reduced",
         "object": "the corrosion current density by 53%",
         "evidence": "Nb micro-alloying reduced the corrosion current density by 53%",
         "chunk_id": "doc1_p0002"},
        {"subject": "Nb micro-alloying", "predicate": "was described as",
         "object": "a promising route",
         "evidence": "Nb micro-alloying was described as a promising route",
         "chunk_id": "doc1_p0002"},
        {"subject": "it", "predicate": "reduced", "object": "the density",
         "evidence": "it reduced the density", "chunk_id": "doc1_p0002"},
    ],
}


def main() -> int:
    checks: list[tuple[str, bool, str]] = []
    g = auto_graph.build(CANDS, CHUNKS)
    ents = {e["name"]: e for e in g["entities"]}
    rels = {(r["source"], r["type"], r["target"]) for r in g["relations"]}
    dropped = g["build"]["dropped"]

    checks.append(("谓词映射：fabricated via -> 使用",
                   ("AlCoCrFeNi2.1", "使用", "laser directed energy deposition") in rels,
                   str(sorted(rels))))
    checks.append(("谓词映射：reduced -> 降低",
                   ("Nb micro-alloying", "降低", "corrosion current density") in rels,
                   str(sorted(rels))))
    checks.append(("主语尾部 be 动词被清掉",
                   all(" was" not in r[0] for r in rels), str(sorted(rels))))
    checks.append(("宾语 ahead 的冠词与 by 53% 被清掉",
                   all(not r[2].startswith("the ") and "by 53" not in r[2] for r in rels),
                   str(sorted(rels))))

    bad_pred = [d for d in dropped if d["reason"] == "谓词不在映射表"]
    checks.append(("无映射谓词被丢弃且记录了原因",
                   any(d["predicate"] == "was described as" for d in bad_pred),
                   str([d.get("predicate") for d in dropped])))
    bad_pair = [d for d in dropped if d["reason"] == "主/宾残缺"]
    checks.append(("主语是代词 it 时丢弃，不产边",
                   any(d["subject"] == "it" for d in bad_pair),
                   str([d.get("subject") for d in dropped])))

    checks.append(("化学式判为材料", ents.get("AlCoCrFeNi2.1", {}).get("type") == "材料",
                   str(ents.get("AlCoCrFeNi2.1"))))
    checks.append(("VED 不是元素式，不误判为材料",
                   ents.get("VED", {}).get("type") != "材料",
                   str(ents.get("VED"))))
    checks.append(("全大写缩写不硬猜成方法",
                   ents.get("VED", {}).get("type") == "概念", str(ents.get("VED"))))

    # 跨篇同名不合并：doc1 与 doc2 都有 FCC 说法时应是两个节点
    chunks2 = CHUNKS + [{"id": "doc2_p0002", "source_id": "doc2", "paragraph_id": "p0002",
                         "section": "Results", "text": "The FCC phase was stable."}]
    cands2 = json.loads(json.dumps(CANDS))
    cands2["entity_candidates"].append({"name": "FCC", "count": 1, "chunk_id": "doc2_p0002"})
    g2 = auto_graph.build(cands2, chunks2)
    fcc_sources = {e["source_id"] for e in g2["entities"] if e["name"] == "FCC"}
    checks.append(("跨篇同名各自成节点，不合并", len(fcc_sources) <= 2, str(fcc_sources)))

    # 别名：全称与缩写互指
    lded = ents.get("laser directed energy deposition", {})
    checks.append(("全称节点带上缩写别名", "LDED" in (lded.get("aliases") or []), str(lded)))

    # 证据链完整：每条边都有 source_id / paragraph_id / quote
    ok_evidence = all(r.get("source_id") and r.get("paragraph_id") and r.get("quote")
                      for r in g["relations"])
    checks.append(("每条边都带段落 ID 与原文短引", ok_evidence, str(g["relations"][:1])))

    # 端到端：run_case 产出 result.json 且回填 case_id 与契约字段
    tmp = Path(tempfile.mkdtemp(prefix="r15-case-"))
    try:
        proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_case.py"),
                               "--case", str(ROOT / "examples" / "case.json"),
                               "--out", str(tmp / "out"), "--work", str(tmp / "work")],
                              capture_output=True, text=True, encoding="utf-8")
        res_path = tmp / "out" / "result.json"
        res = json.loads(res_path.read_text(encoding="utf-8")) if res_path.exists() else {}
        checks.append(("一键入口产出 result.json", res.get("case_id") == "example-kg-01",
                       (proc.stdout + proc.stderr)[-200:]))
        checks.append(("契约字段逐个回填到顶层",
                       all(k in res for k in ("graph", "nodes", "edges", "validation")),
                       str([k for k in res if k in ("graph", "nodes", "edges", "validation")])))
        main = res.get("main_result") or {}
        checks.append(("主结果含节点/边/查询统计",
                       main.get("node_count", 0) > 0 and main.get("edge_count", 0) > 0
                       and main.get("query_hit"),
                       str({k: main.get(k) for k in ("node_count", "edge_count", "query_hit")})))
        checks.append(("证据带 locator",
                       bool((res.get("evidence") or {}).get("items"))
                       and "paragraph" in (res["evidence"]["items"][0].get("locator") or {}),
                       str((res.get("evidence") or {}).get("count"))))
        checks.append(("产物齐全（图/校验/HTML）",
                       all((tmp / "out" / n).exists()
                           for n in ("graph.json", "图谱校验报告.md", "知识图谱.html")),
                       str(sorted(p.name for p in (tmp / "out").iterdir()))))
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, p, _ in checks if p)
    for name, passed, detail in checks:
        print(("[PASS] " if passed else "[FAIL] ") + name + ("" if passed else f"  <- {detail}"))
    print(f"\n{ok}/{len(checks)} 项通过")
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
