# 最小示例（合成样例，非真实论文/正式答案）

本目录的 `case.json`、`task.md`、`manuscript.md` 与 `result.example.json` 是为接口说明和回归自检编写的合成材料，不代表真实论文、真实报价、真实预约或平台正式评估结果。

在 Skill 根目录运行：

```bash
python3 scripts/plan_audit.py examples/minimal/case.json examples/minimal/task.md /tmp/example-plan-out
```

示例为 3 个可行候选方案的合规案例：预期 `status=completed`、选中 `v1`、生成 `generated_plan`/`optimized_plan`、`version_comparison`、`confirmation_items`、`basis`、`risks`，七类约束与算术轨迹存在。`result.example.json` 中的路径字段已压缩为示例相对路径，仅作示意。
