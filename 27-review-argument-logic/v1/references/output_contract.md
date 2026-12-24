# 输出契约适配

## 支持的 output_contract 形态

1. JSON Schema：`{"type":"object","properties":{...},"required":[...]}`；
2. 字段映射：`{"fields":{"case_id":{"type":"string"},"claims":{"type":"array"}}}`；
3. 必填列表：`{"required_fields":["case_id","findings","claims",...]}`；
4. 顶层字段规格：`{"case_id":"string","coverage":"object",...}`；
5. 字符串包裹的 JSON（自动 `json.loads`）；
6. `task.md` 中围栏 JSON 块（当 `case.json` 无 contract 时兜底）。

字段收集忽略大小写、下划线、连字符与空格；覆盖 `properties`、`fields`、`required`、`required_fields`、`expected_fields`、`output_fields` 与顶层非元字段。收集到的每个字段名都原样写入 `result.json` 顶层。

## 常见字段别名

| 契约字段 | 值来源 |
|---|---|
| `case_id`/`id`/`task_id` | 输入标识 |
| `status`/`review_status`/`overall_status` | completed/partial/failed |
| `review_summary`/`summary`/`overall_assessment` | 审查摘要 |
| `findings`/`issues`/`logic_issues`/`argument_issues` | 问题清单 |
| `claims`/`claim_inventory`/`claim_list`/`claim_review` | 全部主张清单 |
| `core_claims` | 核心作者主张 |
| `claim_evidence_matrix`/`evidence_matrix`/`claim_evidence_map`/`claim_evidence_pairs`/`evidence_alignment` | 主张—证据矩阵 |
| `severity_guidelines`/`severity_levels` | 严重度定义 |
| `severity_summary`/`severity_counts` | 严重度计数 |
| `severity_rationales`/`severity_assessment`/`severity_analysis` | 每条 finding 的分级依据 |
| `revision_suggestions`/`recommendations`/`revision_plan` | 句子级修改建议 |
| `cross_section_checks`/`consistency_checks`/`consistency` | 跨章节 finding |
| `reasoning_checks`/`reasoning_issues` | 推理链 finding |
| `evidence_checks` | 证据支撑 finding |
| `coverage`/`coverage_matrix`/`completeness`/`directions` | 五方向+六类覆盖矩阵 |
| `claims_count`/`claim_count` | 主张数 |
| `findings_count`/`finding_count`/`logic_issue_count` | finding 数 |
| `pending_review`/`needs_review`/`pending` | 待复核 |
| `unchecked`/`unchecked_items` | 未检查项 |
| `uncertainty`/`uncertainties`/`limitations` | 不确定性 |
| `sources`/`source_files`/`materials` | 来源记录（含 sha256/解析状态） |
| `change_records`/`change_log` | 处理记录 |
| `checks`/`validation`/`mandatory_checks` | 自检与契约字段状态 |
| `review_report`/`report`/`argument_analysis` | 组合报告 |
| `output_contract` | 原始契约镜像 |

## 保证

- 所有收集到的字段写入顶层；`checks.contract_fields_present`、`contract_fields_missing`、`contract_fields_unresolved` 记录状态。
- 无法映射字段按声明类型填写中性值（数组→`[]`、对象→`{}`、数值→`null`、布尔→`false`、字符串→`null`），并写入 `pending_review`/`uncertainty`，`status` 降为 `partial`。
- 已知可空字段（如无 findings 时的列表、无 `selected` 时的 null）不会误降状态。
- 镜像字段使用原名，不改写契约要求的大小写/下划线。
