# 输出契约适配

## 支持的形态

1. JSON Schema：`{"type":"object","properties":{...},"required":[...]}`；
2. `fields` 映射：`{"fields":{"case_id":"string","figures":{"type":"array"}}}`；
3. `required_fields` 列表；
4. 顶层字段规格：`{"case_id":"string","captions":"array"}`；
5. 字符串包裹的 JSON（自动解析）；
6. `task.md` 中围栏 JSON（`case.json` 无 contract 时兜底）。

字段收集忽略大小写/下划线/连字符/空格；覆盖 `properties`/`fields`/`required`/`required_fields`/`expected_fields`/`output_fields` 与顶层非元字段。每个字段原名写入 `result.json` 顶层。

## 常见字段别名

| 契约字段 | 值来源 |
|---|---|
| `case_id`/`id`/`task_id` | 输入标识 |
| `status`/`review_status` | completed/partial/failed |
| `summary`/`review_summary`/`overview`/`analysis_summary` | 结果摘要（对象类型时返回 `{"text","figures","warnings"}`） |
| `figures`/`charts`/`plots`/`figure_specs`/`chart_specs`/`figure_list` | 图件规格列表（含文件、编码、图注、统计） |
| `figure_files`/`figure_paths`/`chart_files`/`figure_files_list` | 图件相对路径列表 |
| `figure`/`chart`/`plot`（单数） | 类型 string 时返回首图路径；array 返回全部；object 返回首图规格 |
| `caption`/`figure_caption`（单数） | 类型 string 返回首图图注；array 返回全部 |
| `captions`/`figure_captions`/`captions_list` | 图注列表（figure_id/title/caption/file/files） |
| `chart_selection`/`chart_choice`/`chart_recommendations`/`recommended_chart`/`chart_types` | 图型推荐+不推荐理由 |
| `encoding_decisions`/`encoding`/`visual_encoding` | 编码映射、类别策略、双轴/对数/面积规则、色盲/灰度 |
| `readability_checks`/`readability` | 字号、线宽、栏宽、亮度、CVD/灰度、PDF 字体检查 |
| `export_specs`/`export`/`export_info`/`publication_export`/`publication` | 格式、DPI、宽度、字体嵌入、最小字号/线宽 |
| `statistics`/`statistical_results`/`analysis_results`/`results`/`analysis`/`stats` | 描述/分组/相关/回归/方法 |
| `cleaning_report`/`cleaning`/`data_quality`/`quality_report`/`cleaning_summary` | 清洗报告与策略 |
| `cleaning_log`/`cleaning_actions` | 清洗动作列表 |
| `data_profile`/`data_summary`/`dataset`/`input_summary` | 表结构/目标/分组/布局/单位/缺失 |
| `code`/`code_files`/`plot_code`/`plotting_code`/`plotting` | 输出代码文件列表 |
| `artifacts`/`output_files`/`generated_files`/`output_artifacts` | 所有输出文件（路径/字节/sha256/类型） |
| `reproducibility`/`reproduction` | 命令、输入 hash、环境、清洗/统计步骤 |
| `quality_checks`/`checks`/`validation`/`quality`/`qc` | 数据/图/图注/代码/导出/合同检查 |
| `warnings`/`pending_review`/`needs_review`/`pending`/`uncertainty`/`limitations` | 异常、待复核与不确定性 |
| `sources`/`source_files`/`materials`/`data_sources`/`input_files` | 输入文件/数据来源/hash/解析状态 |
| `change_records`/`change_log`/`changes` | 处理步骤记录 |
| `table`/`tables`/`table_inventory` | 主表/表清单 |
| `sql_queries`/`sql`/`queries`/`database` | SQLite 查询与库信息 |
| `raw_snapshot`/`cleaned_data`/`cleaned_file`/`cleaned_data_file` | 原始/清洗快照（string 类型时返回路径） |
| `task_requirements`/`data_dictionary`/`plot_specs`/`plot_manifest` | 任务约束/数据字典/图规格清单 |
| `figure_count`/`chart_count`/`n_figures` | 图数（整数） |
| `output_contract`/`contract_fields`/`contract_fields_applied` | 原始契约与已镜像字段 |
| `language`/`title` | 语言与标题 |

## 保证

- 所有收集到的字段写入顶层；无法映射字段按声明类型填中性值（数组 `[]`、对象 `{}`、数值 null、布尔 false、字符串 null），写入 `pending_review`/`uncertainty`，状态降为 `partial`。
- 已知可空字段（如无图时 `figure=null`）不误降状态。
- 契约字段缺失/未解析列表在 `checks.contract_fields_missing`/`contract_fields_unresolved`；`checks.contract_fields_present` 验证每个字段存在。
