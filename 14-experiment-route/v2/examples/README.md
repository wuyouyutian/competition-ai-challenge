# 示例材料

| 文件 | 结构 | 用途 |
|---|---|---|
| `linear.txt` | 纯线性 5 步 | 步骤图基本路径 |
| `parallel.txt` | 并行后汇合 | 并行边与汇合 |
| `loop.txt` | 循环 + 终止 | 回边、缺口、partial 状态 |
| `stages_three_phase.json` | 三阶段技术路线 | 阶段 schema 与 route 图 |
| `spike_apparatus.json` | 泵 → 反应器 → 收集瓶 | 装置实体/连接最小 spike |

`truth/*.json` 是步骤解析真值。所有材料为自造测试，不是平台正式案例。

`loop.txt` 中的 `loop_count:S5` 是故意保留的缺口：`⑤ 直至...` 只有终止条件，没有写出循环次数/返回目标；A+ 会把整个结果标为 `partial`，不再用 `success` 掩盖它。

`spike_apparatus.json` 只验证实体/端口/连接语义和简化渲染，**不代表空间装配图已经完成**。
