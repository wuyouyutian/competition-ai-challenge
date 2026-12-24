# 最小示例（合成样例，非真实实验室/报价/审批）

本目录的 `case.json`、`task.md` 与 `result.example.json` 是为接口说明和回归测试编写的合成材料，不代表真实实验室库存、供应商报价、审批或研究数据。

运行方式（在 Skill 根目录）：

```bash
python3 scripts/feasibility_audit.py examples/minimal/case.json examples/minimal/task.md /tmp/example-out
```

示例包含 3 个版本化候选方案、组织方资源/价格/预约合同、预算/截止/样本/审批合同和有限参数域。预期 `status=completed`、`selected_version` 为可行版本、七类约束均有覆盖与计算过程。
