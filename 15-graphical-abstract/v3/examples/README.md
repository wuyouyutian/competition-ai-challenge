# 示例材料（v3）

| 文件 | 结构 | 结果 |
|---|---|---|
| `full.txt` | 四要素齐全，结果含 68.4% 与 0.42 μmol/L | 4 面板，无 missing；2 数值、4 关系 |
| `missing_conclusion.txt` | 只有问题/方法/结果 | P4 标 `missing`，`element:implication` 进 missing |
| `ambiguous_unit.txt` | 结果“提高 37”无单位、“降低 2.4 倍” | 37 标 `undetermined` 不画，2.4 倍正常 |
| `mixed_unlabeled.txt` | 无标签；一句含 approach+finding | 多分句分别归属，P1 missing，保留 41.5% 值 |

`truth/*.json` 给前三份材料的面板顺序、missing、数值状态；`tests/autotest.py` 比对 truth。
`tests/coverage.py` 额外检查无标签多分句、中文实体、undetermined/missing 状态与逐项来源。
`tests/check.py` 检查每份 28 项（旧 26 项 + `source_hash_valid` + `source_recall_complete`）；
`tests/recall_negative.py` 检查 6 条漏抽召回负控；
`tests/v3_graph_bind.py` 检查真图节点/关系箭头/数值条绑定与旧 26 项回归；
`tests/e2e.py` 比较 4 份材料的 `panel_map.json`/SVG/PNG/PDF 完整哈希。
材料为自造，不是平台正式案例。
