#!/usr/bin/env python3
"""v3 真图绑定 + 旧 26 项校验回归。"""
from __future__ import annotations
import hashlib, json, os, re, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from run_ga import run  # noqa: E402
from verify_ga import check  # noqa: E402

CASES = ["full", "missing_conclusion", "ambiguous_unit", "mixed_unlabeled"]
NEW_IDS = {"source_hash_valid", "source_recall_complete"}
ATTR_RE = re.compile(r'([\w:-]+)="([^"]*)"')


def attrs(tag):
    return dict(ATTR_RE.findall(tag))


def main() -> int:
    rows, report, ok_all = [], {}, True
    totals = {"nodes": [0, 0], "arrows": [0, 0], "values": [0, 0], "old": [0, 0]}
    for name in CASES:
        out = tempfile.mkdtemp(prefix=f"ga-bind-{name}-")
        run(os.path.join(ROOT, "examples", f"case_{name}.json"), out)
        spec = json.load(open(os.path.join(out, "panel_map.json"), encoding="utf-8"))
        res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
        svg = open(os.path.join(out, "graphical_abstract.svg"), encoding="utf-8").read()
        text = open(os.path.join(ROOT, "examples", f"{name}.txt"), encoding="utf-8").read()
        meta = json.load(open(os.path.join(out, "render_meta.json"), encoding="utf-8"))

        ents = {e["id"]: e for e in spec["entities"]}
        node_tags = [attrs(m.group(1)) for m in re.finditer(r"<rect\b([^>]*)/?>", svg)
                     if "data-entity-node" in m.group(1)]
        node_ok = []
        for a in node_tags:
            eid = a.get("data-entity-node")
            e = ents.get(eid)
            ok = (e is not None and a.get("data-entity-id") == eid
                  and a.get("data-source") == f"L{e['source']['line']}")
            node_ok.append(ok)
        # 实体文本也必须有 data-entity/data-entity-id/data-source。
        text_ok = []
        for e in spec["entities"]:
            m = re.search(r"<text\b[^>]*data-entity=\"" + re.escape(e["label"]) + r"\"[^>]*>", svg)
            if not m:
                text_ok.append(False)
                continue
            a = attrs(m.group(0))
            text_ok.append(a.get("data-entity-id") == e["id"]
                           and a.get("data-source") == f"L{e['source']['line']}"
                           and a.get("data-entity") == e["label"])
        nodes_total = len(spec["entities"])
        nodes_bound = sum(1 for x in node_ok if x) if len(node_tags) == nodes_total else 0
        if len(node_tags) != nodes_total or not all(text_ok):
            nodes_bound = 0

        expect_rels = [r for r in spec["relations"] if r.get("render", True)]
        arrows = [attrs(m.group(1)) for m in re.finditer(r"<path\b([^>]*)/?>", svg)
                  if "data-relation-arrow" in m.group(1)]
        arrow_ok = []
        for r in expect_rels:
            matches = [a for a in arrows if a.get("data-relation-arrow") == r["id"]]
            if not matches:
                arrow_ok.append(False)
                continue
            a = matches[0]
            arrow_ok.append(a.get("data-source") == f"L{r['source']['line']}"
                            and a.get("data-relation-type") == str(r["type"])
                            and f"{r['from_label']}→{r['to_label']}" == a.get("data-direction", ""))
        arrows_total = len(expect_rels)
        arrows_bound = sum(1 for x in arrow_ok if x) if len(arrows) == arrows_total else 0

        ok_vals = [v for v in spec["values"] if v["status"] == "ok"]
        bars = [attrs(m.group(1)) for m in re.finditer(r"<rect\b([^>]*)/?>", svg)
                if "data-value" in m.group(1)]
        labels = [attrs(m.group(1)) for m in re.finditer(r"<text\b([^>]*)/?>", svg)
                  if "data-value-label" in m.group(1)]
        val_ok = []
        for v in ok_vals:
            bm = [a for a in bars if a.get("data-value") == v["id"]]
            lm = [a for a in labels if a.get("data-value-label") == v["id"]]
            val_ok.append(bool(bm and lm)
                          and bm[0].get("data-source") == f"L{v['source']['line']}"
                          and lm[0].get("data-source") == f"L{v['source']['line']}"
                          and bm[0].get("data-value-encoding") == "bar")
        values_total = len(ok_vals)
        values_bound = sum(1 for x in val_ok if x) if len(bars) == values_total and len(labels) == values_total else 0

        chk = res["checks"]["items"]
        old = [c for c in chk if c["id"] not in NEW_IDS]
        old_pass = sum(1 for c in old if c["status"] == "pass")
        old_total = len(old)
        # 新检查也必须全 pass
        new_ok = all(c["status"] == "pass" for c in chk if c["id"] in NEW_IDS)
        case_ok = (nodes_bound == nodes_total and arrows_bound == arrows_total
                   and values_bound == values_total and old_pass == old_total
                   and old_total == 26 and res["checks"]["fail"] == 0 and new_ok)
        ok_all &= case_ok
        for key, val, tot in (("nodes", nodes_bound, nodes_total), ("arrows", arrows_bound, arrows_total),
                              ("values", values_bound, values_total), ("old", old_pass, old_total)):
            totals[key][0] += val
            totals[key][1] += tot
        rows.append((name, f"{nodes_bound}/{nodes_total}", f"{arrows_bound}/{arrows_total}",
                     f"{values_bound}/{values_total}", f"{old_pass}/{old_total}",
                     "PASS" if case_ok else "FAIL"))
        report[name] = {"nodes": [nodes_bound, nodes_total], "arrows": [arrows_bound, arrows_total],
                        "values": [values_bound, values_total], "old": [old_pass, old_total],
                        "fail": res["checks"]["fail"], "status": "PASS" if case_ok else "FAIL"}

    lines = ["# v3 真图绑定与旧校验回归", "",
             "| 材料 | 节点绑定 | 关系箭头绑定 | 数值条绑定 | 旧 26 项 | 判定 |",
             "|---|---|---|---|---|---|"]
    for r in rows:
        lines.append("| " + " | ".join(str(x) for x in r) + " |")
    lines += ["", f"合计：节点 {totals['nodes'][0]}/{totals['nodes'][1]}，"
              f"箭头 {totals['arrows'][0]}/{totals['arrows'][1]}，"
              f"数值 {totals['values'][0]}/{totals['values'][1]}，"
              f"旧校验 {totals['old'][0]}/{totals['old'][1]}。", "",
              f"结论：**{'PASS' if ok_all else 'FAIL'}**", ""]
    open(os.path.join(HERE, "graph_bind.md"), "w", encoding="utf-8").write("\n".join(lines))
    json.dump({"totals": totals, "cases": report, "status": "PASS" if ok_all else "FAIL"},
              open(os.path.join(HERE, "graph_bind_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    print("\n".join(lines))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
