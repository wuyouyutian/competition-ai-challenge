# 输出契约适配说明

## 支持的 contract 形态

`case.json` 的 `output_contract` 可以是：

1. JSON Schema 风格：`{"type":"object","properties":{...},"required":[...]}`；
2. 字段映射风格：`{"fields":{"case_id":{"type":"string"},"findings":{"type":"array"}}}`；
3. 必填列表风格：`{"required_fields":["case_id","findings",...]}`；
4. 顶层字段规格风格：`{"case_id":{"type":"string"},"findings":{"type":"array"}}`；
5. 字符串包裹的 JSON（脚本会尝试 `json.loads`）；
6. `task.md` 中围栏代码块内的 JSON 契约（仅在 `case.json` 没有 contract 时作为后备）。

字段名收集会忽略大小写、下划线、连字符与空格；`properties`、`fields`、`required`、`required_fields`、`output_fields` 下的字段均被收集。顶层 contract 图中除元字段（`type`、`description`、`required`、`properties` 等）之外的键也视为字段。

## 字段别名

输出顶层默认包含 `case_id`、`status`、`review_summary`、`findings`、`coverage`、`pending_review`、`unchecked`、`uncertainty`、`sources`、`change_records`、`checks`、`review_report`。契约字段按归一化名称匹配：

| 契约常见字段名 | 映射来源 |
|---|---|
| `case_id` / `id` / `task_id` | 输入 `case_id` |
| `status` / `review_status` | 本次运行状态 |
| `review_summary` / `summary` / `overall_assessment` / `overall_conclusion` / `conclusion` | 摘要文本 |
| `findings` / `issues` / `review_findings` / `problems` / `comments` | 审查意见数组 |
| `coverage` / `coverage_matrix` / `completeness` | 五/六面覆盖对象 |
| `pending_review` / `needs_review` / `pending` | 待复核数组 |
| `sources` / `source_files` / `materials` | 输入来源记录 |
| `change_records` / `change_log` / `changes` | 处理步骤记录 |
| `checks` / `validation` | 自检结果 |
| `review_report` / `report` | 摘要+findings+coverage 组合对象 |
| `uncertainty` / `uncertainties` / `limitations` | 不确定性数组 |
| `unchecked` / `unchecked_items` | 未检查面列表 |

## 行为保证

- 收集到的每个字段都会在 `result.json` 顶层出现，字段名保持原样（不是仅保留在 `output_contract` 内）。
- 无法识别的字段按声明类型填 `[]`/`{}`/`None`/`False`，并写入 `uncertainty` 与 `checks.contract_fields_missing`。
- `checks.contract_fields_present` 为布尔值；若缺失字段，`status` 会从 `completed` 降为 `partial`，并追加 `contract_missing_fields` 到 `pending_review`。
- 原始 contract 保存在 `output_contract`，实际应用字段列表保存在 `contract_fields_applied`。
