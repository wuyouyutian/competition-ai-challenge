#!/usr/bin/env python3
"""三项能力自测：命名 / 语义 / 拓扑 / 编码 / 可编辑，逐项打印是否触发。"""
from __future__ import annotations

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from run_case import run  # noqa: E402

CASES = [("pathway", "命名·语义·拓扑"),
         ("naming", "物种前缀·别名·家族·修饰"),
         ("encoded", "表达量编码·证据线宽"),
         ("full", "四类编码：表达量/显著性/时间点/证据")]


def main() -> int:
    fails = 0
    rows = []
    for name, desc in CASES:
        out = tempfile.mkdtemp(prefix=f"chk-{name}-")
        res = run(os.path.join(ROOT, "examples", f"case_{name}.json"), out)
        spec = json.load(open(os.path.join(out, "spec.json"), encoding="utf-8"))
        svg = open(os.path.join(out, "figure.svg"), encoding="utf-8").read()
        types = {e["type"] for e in spec["edges"]}
        genes = [e for e in spec["entities"] if e["type"] == "gene"]
        cyc = [c for c in spec["layout"]["components"] if len(c) > 1]
        legend = spec.get("legend_items") or []
        caps = {
            "命名": bool({"gene", "family", "protein"} & {e["type"] for e in spec["entities"]})
                    and (not genes or svg.count('font-style="italic"') >= len(genes))
                    and (not any(e.get("species") for e in spec["entities"])
                         or 'font-size="11" font-style="normal"' in svg),
            "语义": len(types) >= 2 and all(e.get("evidence") for e in spec["edges"])
                    and all(e.get("verb") in e.get("source", {}).get("quote", "")
                            for e in spec["edges"]),
            "拓扑": (all(e.get("compartment") for e in spec["entities"])
                     and not spec.get("compartment_conflicts")
                     and spec["layout"]["n_levels"] <= 8
                     and (not cyc or bool(spec["layout"]["feedback_edges"]))),
            "编码": ((name != "full" or all(k in spec.get("encodings", {})
                                             for k in ("color", "significance", "time", "width")))
                     and (("color" not in spec.get("encodings", {}))
                      or (sum(1 for it in legend if it.get("kind") == "color") >= 3
                          and svg.count('data-role="legend-swatch"') >= 3))
                     and (("size" not in spec.get("encodings", {}))
                      or (sum(1 for it in legend if it.get("kind") == "size") >= 3
                          and svg.count('data-role="size-sample"') >= 3
                          and svg.count('data-node-scale=') >= len(spec["entities"])))
                     and (("width" not in spec.get("encodings", {}))
                          or any(it.get("kind") == "width" for it in legend))),
            "可编辑": svg.count("<text") > 0
                     and svg.count('data-role="entity-label"') >= len(spec["entities"])
                     and "<image" not in svg.lower()
                     and (not genes or 'font-style="italic"' in svg),
        }
        # pass > 0 is required: all-skipped or empty check sets cannot pass.
        ok = (res["checks"]["fail"] == 0 and res["checks"]["pass"] > 0
              and all(caps.values()))
        fails += 0 if ok else 1
        rows.append((name, desc, res["checks"]["pass"], res["checks"]["fail"],
                     res["checks"]["skipped"], caps))

    print(f"{'案例':<10}{'通过':<6}{'FAIL':<6}{'跳过':<6}能力触发")
    for name, desc, p, f, sk, caps in rows:
        flags = " ".join(f"{k}={'✓' if v else '✗'}" for k, v in caps.items())
        print(f"{name:<10}{p:<6}{f:<6}{sk:<6}{flags}")
    print(f"\n总 FAIL：{fails}")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
