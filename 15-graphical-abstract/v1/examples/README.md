# 示例材料

| 文件 | 结构 | 结果 |
|---|---|---|
| `full.txt` | 四要素齐全，结果含 68.4% 与 0.42 μmol/L | 4 面板，无 missing |
| `missing_conclusion.txt` | 只有问题/方法/结果 | P4 标 `missing`，`element:implication` 进 missing |
| `ambiguous_unit.txt` | 结果“提高 37”无单位、“降低 2.4 倍” | 37 标 `undetermined` 不画，2.4 倍正常 |

`truth/*.json` 给期望的面板顺序、missing、数值状态。`tests/autotest.py` 逐条比对，并检查两次解析的 JSON 字节级一致。

材料为自造，不是平台正式案例。
