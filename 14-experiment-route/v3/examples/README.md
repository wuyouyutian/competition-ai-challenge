# 示例说明

这些示例是自造校准材料，不是平台正式评测答案或分数。

- `case_linear.json` / `linear.txt`：5 步线性流程；
- `case_loop.json` / `loop.txt`：循环步骤，缺少循环次数时走 `partial`；
- `case_parallel.json` / `parallel.txt`：并行与汇合；
- `stages_three_phase.json` / `stages_three_phase.txt`：3 阶段技术路线；
- `spike_apparatus.json`：3 个实体、2 条连接的简化装置关系图；
- `fault_apparatus.json`：装置 + 故障诊断五类条目，含实体/端口定位。

`spike_apparatus.json` 只验证实体/端口/连接语义和简化渲染，**不代表空间装配图已经完成**。
`fault_apparatus.json` 的故障诊断是文本解析校准样例；真实项目的诊断结论以原文与不确定性为准。
