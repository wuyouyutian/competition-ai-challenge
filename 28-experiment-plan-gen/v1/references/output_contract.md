# 输出契约适配

## 支持的 output_contract 形态

1. JSON Schema：`{"type":"object","properties":{...},"required":[...]}`；
2. 字段映射：`{"fields":{"case_id":{"type":"string"},"generated_plan":{"type":"object"}}}`；
3. 必填列表：`{"required_fields":["case_id","status","generated_plan","confirmation_items"]}`；
4. 顶层字段规格：`{"case_id":"string","generated_plan":"object"}`；
5. 字符串包裹的 JSON（自动 `json.loads`）；
6. `task.md` 围栏 JSON 块（当 `case.json` 无 contract 时兜底）。

字段收集忽略大小写、下划线、连字符与空格；覆盖 `properties`、`fields`、`required`、`required_fields`、`expected_fields`、`output_fields` 与顶层非元字段。收集到的每个字段名都原样写入 `result.json` 顶层，`checks.contract_fields_present`/`missing`/`unresolved` 记录状态。

## 常见字段别名（本任务新增）

| 契约字段 | 值来源 |
|---|---|
| `generated_plan`/`plan`/`experimental_plan`/`recommended_plan`/`selected_plan`/`final_plan` | 选中的结构化方案（含假设、变量、对照、步骤、资源、参数、排期、预算、判读、风险、伦理） |
| `optimized_plan`/`refined_plan`/`revised_plan` | 优化层：显式 `proposed_changes`/`refinement_actions`，不静默改值 |
| `version_comparison`/`comparison`/`plan_comparison`/`multi_version_comparison` | 多版本排序、选中/最佳努力、未选理由 |
| `version_selection`/`selection`/`selection_rationale`/`selection_reason`/`selection_reasons` | 选择结果与理由 |
| `selected_version`/`best_version`/`selected_plan_version` | 选中版本字符串（优先于 base 的 selected_candidate 对象） |
| `confirmation_items`/`pending_confirmation`/`confirmations`/`needs_confirmation`/`confirmation` | 安全/伦理/设备/试剂/参数依据/专家确认项 |
| `basis`/`evidence`/`evidence_basis`/`evidence_and_risks`/`basis_and_risks` | 参数域、资源合同、步骤、材料、校验依据 |
| `risks`/`risk_plan`/`failure_modes`/`risks_and_mitigations`/`risk_assessment` | 失败模式、判据、缓解、替代路径、止损点 |
| `parameter_basis`/`parameter_ranges`/`plan_parameters`/`parameters` | 有限参数域表、依据及超界处置 |
| `hypothesis`/`variables`/`controls`/`control_groups`/`control_design`/`control_exclusions` | 方案核心字段 |
| `steps`/`resources`/`resource_basis`/`sample`/`schedule`/`budget`/`readouts`/`ethics`/`safety` | 方案执行字段 |
| `refinement_actions`/`revision_actions`/`proposed_changes`/`parameter_adjustments` | 优化动作 |
| `unresolved_fields`/`scope_note` | 未决字段与边界声明 |
| `findings`/`issues`/`candidate_assessments`/`candidate_reviews`/`version_reviews` | 约束校验与候选审查 |
| `calculations`/`budget_audit`/`timeline_audit`/`sample_audit`/`resource_audit`/`parameter_audit`/`approval_audit` | 真实算术与审计 |
| `coverage`/`pending_review`/`needs_review`/`uncertainty`/`sources`/`change_records`/`checks`/`review_report` | 覆盖、待复核、来源、记录与自检 |
| `case_id`/`status`/`summary`/`review_summary` | 标识与状态 |

## 保证

- 所有收集到的字段写入顶层；无法映射字段按声明类型填中性值（数组→`[]`、对象→`{}`、数值→`null`、布尔→`false`、字符串→`null`），写入 `pending_review`/`uncertainty`，状态降为 `partial`。
- 已知可空字段（如全部不可行时 `selected_version=null`）不误降状态。
- 若 base 审计仅因新增契约字段暂未解析而把状态降为 `partial`，生成层成功补齐且无其他 pending/unresolved 时恢复 `completed`（有未决字段/缺失合同/无候选则保持 `partial`）。
