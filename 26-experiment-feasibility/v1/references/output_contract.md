# 输出契约适配说明

## 支持的形态

`case.json` 的 `output_contract` 可以是：

1. JSON Schema：`{"type":"object","properties":{...},"required":[...]}`；
2. 字段映射：`{"fields":{"case_id":{"type":"string"},"candidate_assessments":{"type":"array"}}}`；
3. 必填列表：`{"required_fields":["case_id","findings",...]}`；
4. 顶层字段规格：`{"case_id":"string","candidate_assessments":"array",...}`；
5. 字符串包裹的 JSON（脚本尝试 `json.loads`）；
6. `task.md` 围栏 JSON 块（仅当 `case.json` 无 contract 时兜底）。

字段收集兼容 `properties`、`fields`、`required`、`required_fields`、`expected_fields`、`output_fields` 与顶层非元字段；归一化忽略大小写、下划线、连字符和空格。

## 字段别名

| 契约常见字段 | 来源 |
|---|---|
| `case_id`/`id`/`task_id` | 输入 case_id |
| `status` | 本次运行状态 |
| `review_summary`/`summary`/`overall_assessment`/`overall_feasibility` | 摘要/总体可行性结论 |
| `conclusion`/`feasibility_conclusion`/`decision`/`recommendation` | 结论文本 |
| `findings`/`issues`/`problems` | 扁平 findings |
| `candidate_assessments`/`candidate_reviews`/`candidates`/`versions`/`version_reviews` | 每个版本的完整评估 |
| `selected_candidate`/`selected_plan`/`recommended_version`/`chosen_version` | 选中版本 |
| `comparison`/`candidate_comparison`/`version_comparison` | 版本比较表 |
| `constraint_review`/`constraints`/`seven_constraints` | 七类约束矩阵 |
| `coverage`/`coverage_matrix` | 覆盖矩阵 |
| `calculations`/`arithmetic` | 全部计算 |
| `budget_audit`/`budget_check`/`cost_analysis` | 预算审计 |
| `timeline_audit`/`schedule_audit`/`timeline_check` | 周期审计 |
| `sample_audit`/`sample_check` | 样本量审计 |
| `resource_audit`/`resource_check`/`equipment_audit` | 资源审计 |
| `parameter_audit`/`parameter_check`/`parameter_validation` | 参数审计 |
| `approval_audit`/`ethics_audit` | 伦理/审批审计 |
| `conditions`/`conditions_of_feasibility` | 选中版本的条件 |
| `thresholds`/`criteria` | 合同阈值/参数域/审批时长汇总 |
| `pending_review`/`needs_review` | 待复核事项 |
| `sources`/`source_files`/`materials`/`evidence_sources` | 输入来源记录 |
| `uncertainty`/`uncertainties`/`limitations` | 不确定性 |
| `change_records`/`change_log` | 处理步骤 |
| `checks`/`validation`/`mandatory_checks` | 自检结果 |
| `all_checks`/`detailed_checks`/`validation_checks` | 所有逐项检查 |
| `blocking_findings`/`blocking_issues` | 阻塞项 |
| `selection_rationale` | 选择理由 |
| `output_contract` | 原始契约镜像 |

## 保证

- 收集到的字段全部写入 `result.json` 顶层；原字段名不改。
- 无法映射的字段填中性值（数组→`[]`、对象→`{}`、数值→`null`、布尔→`false`）并加入 `pending_review`/`uncertainty`，`status` 降为 `partial`。
- 已知可空字段（例如全版本不可行时的 `selected_candidate`）允许为 `null`，由 `conclusion`/`pending_review` 解释，不误降状态。
- `checks.contract_fields_present`、`checks.contract_fields_missing` 与 `checks.contract_fields_unresolved` 记录字段状态。
