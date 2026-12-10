# 示例材料

| 文件 | 结构 | 步骤 | 边 |
|---|---|---|---|
| `linear.txt` | 纯线性 5 步 | 5 | 4 条 next |
| `parallel.txt` | 并行（同时/分别）后汇合 | 4 | 2 条 parallel + 1 条 next |
| `loop.txt` | 重复 3 次并返回第 2 步，直至 95% 后结束 | 6 | 5 条顺序/终止 + 1 条 loop_back |

`truth/*.json` 为逐条真值：编号、顺序、类型、文本片段、边集合、missing 字段。`tests/autotest.py` 逐项比对。

材料为自造，用于验证解析规则，不是平台正式案例。
