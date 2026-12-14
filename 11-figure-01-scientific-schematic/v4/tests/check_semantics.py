#!/usr/bin/env python3
"""A/B 层回归：SourceSpan 是否精确、类型是否有来源、方向是否核对、组/单元格是否落地。"""
from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import case_runner          # noqa: E402
import semantic_spec        # noqa: E402
from source_document import SourceDocument  # noqa: E402

PASS, FAIL = 0, 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def run(name: str, tmp: str) -> tuple[dict, dict, str]:
    case_path = os.path.join(ROOT, "examples", f"case{name}.json")
    out = os.path.join(tmp, f"out{name or '_workorder'}")
    work = os.path.join(tmp, f"work{name or '_workorder'}")
    res = case_runner.run(case_path, out, work)
    spec = json.load(open(os.path.join(work, "spec.json"), encoding="utf-8"))
    material = open(os.path.join(work, "material.txt"), encoding="utf-8").read()
    return res, spec, material


def valid_source(source: dict | None, material: str) -> bool:
    if not source or not source.get("span_valid"):
        return False
    line = int(source.get("line") or 0)
    start = source.get("char_start")
    end = source.get("char_end")
    quote = source.get("quote") or ""
    lines = material.splitlines()
    if not (0 < line <= len(lines)) or start is None or end is None:
        return False
    return lines[line - 1][start:end] == quote


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="semantics-")
    results = {}
    for name in ("", "_caption", "_chart"):
        results[name or "_workorder"] = run(name, tmp)

    print("\n[1] SourceDocument / SourceSpan")
    for key, (res, spec, material) in results.items():
        doc = spec.get("source_document") or {}
        check(f"{key} source_document sha256", doc.get("sha256") == spec["material"]["sha256"],
              f"{doc.get('sha256')} vs {spec['material']['sha256']}")
        check(f"{key} source_document 行数", doc.get("lines") == len(material.splitlines()),
              f"{doc.get('lines')} vs {len(material.splitlines())}")
        check(f"{key} 实体 span 全部精确",
              all(valid_source(e.get("source"), material) for e in spec.get("entities", [])),
              str([(e["label"], e.get("source")) for e in spec.get("entities", [])
                   if not valid_source(e.get("source"), material)]))
        check(f"{key} 关系 span 全部精确",
              all(valid_source(r.get("source"), material) for r in spec.get("relations", [])),
              str([(r["id"], r.get("source")) for r in spec.get("relations", [])
                   if not valid_source(r.get("source"), material)]))
        ev = res.get("evidence") or []
        check(f"{key} result evidence 带 span_id",
              all(e.get("locator", {}).get("span_id") for e in ev
                  if e.get("kind") in ("entity", "relation")),
              str([e for e in ev if e.get("kind") in ("entity", "relation")
                   and not e.get("locator", {}).get("span_id")]))
        if key == "_chart":
            cells = (spec.get("data") or {}).get("cells") or []
            check("图表单元格全部带 span",
                  bool(cells) and all(c.get("source") and valid_source(c["source"], material) for c in cells),
                  str([c for c in cells if not c.get("source") or not valid_source(c["source"], material)]))

    print("\n[2] 类型必须有原文证据")
    _, spec_w, mat_w = results["_workorder"]
    by_label = {e["label"]: e for e in spec_w["entities"]}
    check("EGFR 不再被猜成基因", by_label["EGFR"]["type"] == "unknown",
          by_label["EGFR"]["type"])
    check("EGF 的类型有原文词", by_label["表皮生长因子"]["type"] == "protein"
          and by_label["表皮生长因子"].get("type_evidence", {}).get("word") == "因子",
          str(by_label["表皮生长因子"].get("type_evidence")))
    check("工作单没有无来源的 gene 标签",
          not any(e["type"] == "gene" for e in spec_w["entities"]),
          str([(e["label"], e["type"]) for e in spec_w["entities"]]))
    svg_w = open(results["_workorder"][0]["artifacts"]["svg"], encoding="utf-8").read()
    check("工作单图面不出现“基因”类型标签", ">基因<" not in svg_w)
    check("通路类型来自 pathway/通路",
          by_label["Wnt 信号通路"]["type"] == "process"
          and by_label["Wnt 信号通路"].get("type_evidence", {}).get("word") == "通路",
          str(by_label["Wnt 信号通路"].get("type_evidence")))

    print("\n[3] 关系方向与组")
    for key in ("_workorder", "_caption"):
        _, spec, _ = results[key]
        check(f"{key} 关系方向全部 forward",
              all(r.get("direction") == "forward" for r in spec.get("relations", [])),
              str([(r["id"], r.get("direction"), r.get("direction_basis")) for r in spec.get("relations", [])
                   if r.get("direction") != "forward"]))
    groups_w = spec_w.get("groups") or []
    check("工作单 containment 成组",
          any(g["kind"] == "containment" and g["container"] == "E8"
              and "E7" in g["members"] and "E6" in g["members"] for g in groups_w),
          str(groups_w))
    _, spec_c, _ = results["_caption"]
    check("图注 containment 成组",
          any(g["kind"] == "containment" and g["container"] == "E6"
              and "E3" in g["members"] and "E4" in g["members"] for g in spec_c.get("groups", [])),
          str(spec_c.get("groups")))

    print("\n[4] 数值单元格")
    _, spec_t, mat_t = results["_chart"]
    cells = spec_t["data"]["cells"]
    expr = [c for c in cells if c["value"] == "12.4"]
    rep = [c for c in cells if c["value"] == "3"]
    check("12.4 绑定到相对表达量列", bool(expr) and expr[0]["column"] == "相对表达量",
          str(expr))
    check("12.4 带 FPKM 单位", bool(expr) and expr[0]["unit"] == "FPKM", str(expr))
    check("3 绑定到重复数列", bool(rep) and all(c["column"] == "重复数" for c in rep),
          str(rep))
    lines = mat_t.splitlines()
    in_last_field = all(c["source"]["char_start"] > lines[c["source"]["line"] - 1].rfind(",")
                        for c in rep if c.get("source"))
    check("重复数 3 不匹配到 26.3 的末位", in_last_field,
          str([(c["row"], c["source"]) for c in rep]))
    check("12.4 的 span 精确", bool(expr) and valid_source(expr[0]["source"], mat_t),
          str(expr))
    check("FPKM 单位有来源 span", bool(expr) and valid_source(expr[0].get("unit_source"), mat_t),
          str(expr[0].get("unit_source") if expr else None))
    axis = spec_t["data"].get("axis_sources") or {}
    check("轴标题有表头来源", bool(axis.get("columns", {}).get("相对表达量")),
          str(axis))

    print("\n[5] by PTEN 伪实体与状态")
    check("by PTEN 不在实体列表", "by PTEN" not in by_label and "by PTEN" not in [
          e["label"] for e in spec_c["entities"]], str([e["label"] for e in spec_c["entities"]]))
    check("by PTEN 记入 parser_warnings",
          any(w.get("field") == "entity:by PTEN" for w in spec_c.get("parser_warnings", [])),
          str(spec_c.get("parser_warnings")))
    check("by PTEN 不再记入 missing",
          not any("by PTEN" in str(m) for m in spec_c.get("missing", [])),
          str(spec_c.get("missing")))
    check("图注案例不再因伪实体 partial", results["_caption"][0]["run_status"] == "success",
          results["_caption"][0]["run_status"])

    print("\n[6] 负例：无效 span 与无证据类型")
    doc = SourceDocument.from_text("A 激活 B\n", "inline.txt")
    check("不存在的引文不产生 span", doc.span(1, "不存在") is None)
    check("EOF 行不产生 span", doc.span(2, "A") is None)
    check("无类型词的 EGFR 为 unknown",
          semantic_spec.infer_entity_type("EGFR", "EGFR 激活 PI3K") == ("unknown", None, None))
    check("有类型词的 EGFR 为 protein",
          semantic_spec.infer_entity_type("EGFR", "EGFR 蛋白激活 PI3K")[0] == "protein")
    check("by PTEN 被判定为句法片段", semantic_spec.is_parser_artifact("by PTEN"))

    print("\n[7] 负例：反向关系必须被标记")
    doc2 = SourceDocument.from_text("A 激活 B\n", "inline.txt")
    ents = [{"id": "E1", "label": "A", "source": {"line": 1, "quote": "A 激活 B"}},
            {"id": "E2", "label": "B", "source": {"line": 1, "quote": "A 激活 B"}}]
    ents = semantic_spec.normalize_entities(ents, doc2, {})
    rels = [{"id": "R1", "from": "E2", "to": "E1", "type": "activation",
             "verb": "激活", "source": {"line": 1, "quote": "A 激活 B"}}]
    spec2 = {"semantic_warnings": []}
    rels = semantic_spec.normalize_relations(rels, ents, doc2, spec2)
    check("交换 from/to 被标为 reverse", rels[0]["direction"] == "reverse", str(rels[0]))
    check("反向关系产生 semantic_warning", bool(spec2.get("semantic_warnings")),
          str(spec2.get("semantic_warnings")))

    print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
