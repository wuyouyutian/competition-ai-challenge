# 方法、生成与优化流程、失败处理

## 1. 输入解析与来源

`scripts/plan_audit.py` 读取 `case.json`、`task.md` 与 `/input` 下全部可读材料：

- 文本/Markdown/TeX/CSV/TSV 直接解析；
- PDF 依次尝试 PyMuPDF、pdfplumber、pypdf、`pdftotext`；无文本层标记 `unreadable`，不做 OCR、不补造正文；
- DOCX 解析 `word/document.xml`；
- `sources` 记录文件、解析方式、状态、字符数与 sha256；材料用于来源依据，不用于臆测缺失价格/审批。
- `case.json` 中 `resource_contract` / `price_contract` / `booking_contract` / `budget_contract` / `sample_contract` / `parameter_domains` / `approval_contract` 是组织方合同；缺失字段保持未知并进入 `pending_review`，不假定满足。

## 2. 候选方案与七类约束

`extract_candidates` 识别 `candidate_plans` / `candidates` / `versions` / `plans` 等候选容器；每个候选输出 `version`、`path`、`sample`、`steps`、`requests`、`groups`、`checks`、`findings`、`conditions`、`calculations`、`selection_score`。七类约束：

| 类别 | 检查内容 |
|---|---|
| `hypotheses_variables` | 目标/假设、变量与结局、操作定义；缺失或矛盾进入 finding/确认项 |
| `control_group` | 是否有匹配对照/比较组；仅有“无对照”或对照与目标不匹配时记录 |
| `equipment_materials` | 设备/材料合同状态、数量、货期、价格、预约容量；资源不可用/不足为阻塞 |
| `time_cost` | 步骤时长、审批时长、并行货期、截止期、预算与余量 |
| `parameter_range` | 有限参数域上下界/允许集合；缺失、越界、域外参数 |
| `risks_exceptions` | 风险/失败模式、触发判据、止损点、缓解与替代路径 |
| `ethics_safety` | 人类/动物/生物安全/个人数据/知情同意/审批需求；计划文本不能替代实际审批 |

审计输出 `findings`（含 `blocking`、`severity`、`location`、`quote`、`recommendation`）、`conditions`、`pending_review`、六类/七类覆盖与逐项算术轨迹。

## 3. 真实算术

所有数值只从输入/合同推导并记录公式与来源路径：

- 成本：资源请求数量 × 合同单价；可用/外协/采购/不可用状态分别计入；显式总成本与逐项和交叉校验；
- 时间：步骤时长之和/显式总时长 + 并行货期/审批时长；与 `deadline` 比较并给出 `margin_parallel_days`；
- 样本：计划样本量/分组和 vs `available_samples`、`min_sample`；
- 资源：需求数量 vs 合同数量/容量/预约档期；
- 参数：计划值 vs 合同有限域（min/max/allowed），记录越界类型；
- 审批：审批天数计入排期；计划声明“已获得批准”不等于当前批件已验证，仍进入确认项。

## 4. 版本比较与选择

1. 先按每个候选的结论排序：`feasible` (2) > `conditionally_feasible` (1) > `infeasible` (0) > `pending_review` (-1)。
2. 同结论下按：阻塞检查数、issue 数、insufficient 数、预算/时间 margin、总成本、原版本顺序。
3. 输出 `version_comparison`：`version`、`conclusion`、`blocking_count`、`issue_count`、`insufficient_count`、`total_cost`、`total_days`、`selected`、`rank`、`why_not_selected`、`conditions`。
4. 选中 `feasible`/`conditionally_feasible` 时 `selected_version` 为该版本；全部不可行时 `selected_version=null`，保留最佳努力版本 `best_effort` 并明确阻塞；没有候选方案时仅生成 `draft_pending_inputs`。

## 5. 生成方案

`generated_plan` 以选中/最佳努力候选为基底，保留每个字段的 JSON 路径/引文：

- `objective`、`hypothesis`、`variables`/`variable_items`（角色：IV/DV/协变量/测量）；
- `controls`/`control_groups` 与 `control_exclusion_notes`：对 placebo/sham、vehicle、untreated/blank、positive、negative、dose-gradient 等对照给出“排除哪类混杂”的设计推断，并标记 `design_inference`、需确认匹配性；
- `steps`：名称、时长、资源使用；`resources`：名称、数量、合同状态、型号（若提供）、量程/能力、耗材规格、目录号、可替代/不可替代、合同路径；缺少型号/规格标 `confirmation_required`；
- `parameter_basis`：每个参数的单位、min/max/allowed、计划值、`within_range/below_min/above_max/outside_allowed_set/domain_not_in_contract`、依据来源（设备手册/预实验/文献/仅合同域）、`basis_status`、超界处置；仅合同域时标 `needs_confirmation`；
- `sample`、`schedule`、`budget`：来自真实算术；
- `readouts`/判读标准、`risks`（risk/mitigation/fallback/trigger/owner）、`ethics_safety`、`assumptions`、`source_map`、`basis`、`scope_note`、`unresolved_fields`；
- `confirmation_items` 与 `refinement_actions`。

## 6. 优化方案

`optimized_plan` 不静默修改源候选值，只包含显式建议：

- 参数越界：提出最近允许边界（`below_min→min`、`above_max→max`、`outside_allowed_set→最近 allowed`），标 `proposed_revision`/`confirm=true`；不直接执行；
- 补充依据/缺失字段/确认项：进入 `refinement_actions` 与 `confirmation_items`；
- 候选审计 finding 的建议逐条进入 `refinement_actions`；
- `optimized_plan.status` 为 `selected_with_confirmations` 或 `proposed_revision`；`ready_for_execution` 仅在选中可行且无未决字段时为 true，且仍受确认项约束。

## 7. 依据、风险与确认项

- `basis`/`evidence_basis`：参数域、资源合同、步骤时长、目标、计划自述依据、输入材料、校验 finding；每条有 `type/source/location/used_for`；
- `risks`/`risk_plan`/`risk_assessment`：风险、缓解、替代路径、触发/止损、负责人；缺失时确认项标缺失；
- `confirmation_items`：始终包括当前伦理/IRB/知情同意/生物安全、设备型号/量程/校准/预约、试剂目录/批号/有效期/货期、参数依据与超界处置、领域专家/统计复核；按输入缺失/冲突追加；
- `scope_note` 明确计划不是供应商报价、实测结果、预约或审批。

## 8. 输出契约与状态

- 支持 JSON Schema、`fields`、`required_fields`、顶层字段映射、字符串 JSON；所有契约字段名原样镜像顶层；新别名包括 `plan`、`generated_plan`、`experimental_plan`、`optimized_plan`、`version_comparison`、`selection_rationale`、`confirmation_items`、`basis`、`risks`、`parameter_basis` 等；
- 无法映射字段写中性值、进入 `pending_review`/`uncertainty`，状态降为 `partial`；
- 状态：`completed`（完整可读、选中可行/有条件可行、无未解决契约/关键缺失）；`partial`（缺契约、缺字段、无候选、截断、部分不可读、仅草案）；`failed`（无可读正文或核心输入不可用）；
- 扫描/截断/无候选方案时不臆测缺失正文；已可读部分仍生成方案并明确边界。
