---
name: "experiment-plan-generation-refinement-v1"
description: "实验方案生成与优化 Skill：读取 /input/case.json、task.md 与全部科研材料，把研究目标转成可检验假设和操作变量，设计匹配对照，绑定设备型号/量程/耗材规格/试剂，核算步骤时长、并行依赖、样本量与预算，核查有限参数域及超界处置，给出失败模式/判据/止损点/替代路径；对每例 3 个候选方案做约束校验、版本比较与选择，生成并优化方案、依据、风险、确认项和结构化 result.json。严格依据组织方合同做真实算术，不编造报价、实测、排期、审批或文献；缺失/冲突/不可读分别进入 pending_review 与 partial/failed。"
---

# 实验方案生成与优化

## 用途与边界

本 Skill 把一个研究目标转成一份可排期、可执行、可复核的实验方案，并对组织方提供的候选版本做比较、选择和优化。重点覆盖六类要素：

1. **假设与变量**：目标→可检验假设；自变量 IV、因变量 DV、混杂/协变量；操作定义、测量方式、单位与取值范围。
2. **对照设计**：空白/未处理、阳性、阴性、载体/安慰剂或剂量梯度；说明每个对照排除的混杂，并检查对照与研究目标/检测体系匹配。
3. **设备与材料**：步骤绑定设备型号、量程/能力、耗材规格、试剂目录信息；标出可替代与不可替代项，缺少型号/规格进入确认项。
4. **时间与成本**：步骤时长、并行依赖、样本量与分组、设备/试剂货期、审批时长；按组织方价格合同做预算和排期算术。
5. **参数范围**：关键参数、单位、有限允许区间；区分设备手册、预实验、文献依据；超界给出停止/纠偏处置与候选修订值。
6. **风险与异常**：污染、无信号、重复性差、样本不足、设备故障、参数越界等失败模式；给出判据、止损点、缓解/替代路径和转人工节点。

同时输出多版本比较与选择理由、依据与风险、安全/伦理/设备/专家确认项。审查范围限定为方案生成、比较、优化和约束校验；不做文献综述、原始数据再分析、统计量复算或替代伦理/安全审查。计划文本是前瞻性计划，不是供应商报价、实测结果、设备预约或审批。

### 必须遵守的防编造原则

- 组织方 `resource_contract` / `price_contract` / `booking_contract` / `parameter_domains` / `budget_contract` / `sample_contract` / `approval_contract` 是资源状态、价格、货期、样本限制、参数域和审批时长的唯一来源；缺失即列为未知/待确认，不能假定“已具备/已批准/免费”。
- 不编造供应商报价、仪器实测、样本检测、排期承诺、伦理批件、文献结论或引用；没有提供的型号、目录号、批号、校准状态和参数依据必须进入 `confirmation_items`。
- 候选方案文本只作为方案事实来源；成本、时长、货期、预算余量、参数上下界和样本量按输入合同重新计算，并保留算术轨迹。
- 假设句、条件句、风险预案、替代路径和“拟采购/待确认”不是已执行事实；不把它们写成已经完成。
- 缺失字段、约束冲突、依赖不可用（试剂缺货、设备排期已满、资源不可用）必须分别说明：约束冲突进入 finding/blocking；缺字段与不可用进入 `pending_review`/`confirmation_items`；整体状态不得高于 `partial`，除非问题已可由输入解决。
- 没有候选方案时只生成透明的 `draft_pending_inputs`，保留未决字段，不伪造假设/步骤；无法读取必要输入时返回 `failed`。

## 运行方式（DeepSeek Harness 必读）

运行时 Skill 在 `/skills/weekly-skill`，输入在 `/input`，结果写入 `/app/output`：

1. **完整读取输入**：读取 `/input/case.json`、`/input/task.md`，以及 `/input` 下全部材料（PDF 优先 PyMuPDF/pdfplumber/pypdf/`pdftotext`；TXT/MD/TeX/CSV/JSON；DOCX 用标准库解析 XML）。不得只看文件名或 schema 摘要。
2. **运行确定性脚本**（在 Skill 根目录）：

   ```bash
   cd /skills/weekly-skill
   python3 scripts/plan_audit.py /input/case.json /input/task.md /app/output
   ```

   目录形式：

   ```bash
   python3 scripts/plan_audit.py /input /app/output
   ```

   脚本离线、无随机、不调用模型 API、不读取凭据；相同输入重复运行逐字节一致；数秒内完成。预算 64 次模型请求、900 秒、每次响应 16384 tokens（脚本本身不消耗模型请求）。
3. **检查 `/app/output/result.json`**：
   - `case_id`、`status`、`language`、`review_summary`、`counts`；
   - `generated_plan` / `optimized_plan`：假设、变量、对照、步骤、资源、参数、参数依据、样本、排期、预算、判读标准、风险、伦理、确认项、优化动作；
   - `selected_version` / `selected_candidate`、`version_comparison`、`selection_rationale`/`selection`、`candidate_assessments`；
   - `basis`/`evidence_basis`、`risks`/`risk_assessment`、`confirmation_items`/`pending_confirmation`、`scope_note`；
   - `findings`、`coverage`（七类）、`pending_review`、`uncertainty`、`sources`、`change_records`、`checks`；
   - 所有 `output_contract` 字段原样镜像到顶层；`checks.contract_fields_present` / `contract_fields_missing` / `contract_fields_unresolved` 记录契约状态。
4. **交付**：向用户概述研究目标→方案、选中的版本与理由、关键约束算术、主要风险/确认项/待复核、`result.json` 路径。不得报告 `result.json` 不支持的报价、审批、实测或评分。

退出码：`0` 为 `completed`/`partial` 且已写结果；`1` 为 `failed`（仍尽量写带 pending 的结果）。

## 输入与候选方案

- `case_id`/`id`/`task_id`；`output_contract`（JSON Schema、`fields`、`required_fields`、顶层字段映射或字符串 JSON）。
- 科研目标/`objective`/`research_goal`；组织方合同：`resource_contract`、`price_contract`、`booking_contract`、`budget_contract`、`deadline`、`sample_contract`、`parameter_domains`、`approval_contract`。
- 候选方案：`candidate_plans`/`candidates`/`versions`/`plans`，每例 3 个版本；每个版本可含 `hypothesis`、`variables`、`control_group`/`controls`、`sample_size`/`groups`、`steps`、`resources`、`parameters`、`readouts`、`risk_plan`/`failure_modes`、`ethics`、`basis` 等。
- 材料：`/input` 下 PDF/TXT/MD/TeX/CSV/DOCX，或 `case.json` 内联正文；材料用于依据/定位，不用于臆测缺失价格或审批。

## 生成、比较、优化流程

1. **解析与校验**：抽取资源/价格/预约/样本/参数/审批合同；解析每个候选版本的字段、步骤时长、资源请求、参数值和组样本量。
2. **真实算术**：按合同重算资源可用量、单价、货期、审批时长、步骤时长、并行货期、总预算、预算/时间余量、样本上下限与参数区间；输出 `calculations`、`budget_audit`、`timeline_audit`、`sample_audit`、`resource_audit`、`parameter_audit`、`approval_audit`。
3. **约束检查（七类）**：`hypotheses_variables`、`control_group`、`equipment_materials`、`time_cost`、`parameter_range`、`risks_exceptions`、`ethics_safety`；阻塞问题进入 `findings` 的 `blocking=true`，条件/不足进入 `conditions`/`pending_review`。
4. **版本比较与选择**：按 `feasible > conditionally_feasible > infeasible`，再按阻塞数、问题数、证据不足数、预算/时间余量、成本与原顺序排序；输出 `version_comparison` 的 `rank`、`selected`、`why_not_selected` 与 `selection_rationale`。全部不可行时记录 `best_effort` 草案和阻塞项，不声称可执行。
5. **生成方案**：以选中版本（或最佳努力版本）为基底，重建 `generated_plan`：假设及定位、变量/角色、对照与排除逻辑、步骤及资源使用、资源绑定（型号/量程/规格/可替代性）、参数表（值/域/依据/超界处置）、样本与分组、排期、预算、判读标准、风险/判据/止损/替代路径、伦理安全、依据与来源映射。缺失字段进入 `unresolved_fields` 与 `confirmation_items`。
6. **优化方案**：输出 `optimized_plan`，包含显式的 `proposed_changes`/`refinement_actions`；参数越界只给出“最近允许边界”的拟调整值并标记待确认，绝不静默改动候选值；缺字段/缺参数依据/风险/伦理/设备/专家确认进入确认项。
7. **确认项与状态**：`confirmation_items` 至少含安全/伦理、设备型号与排期、试剂批次/货期、参数依据、专家复核；缺少对照/变量/判读/风险/伦理时追加。输入完整且选中可行版本时 `completed`；缺契约/缺字段/部分可读/无候选方案时 `partial`；无可用文本或核心输入不可读时 `failed`。

## 输出核心字段

- `case_id`、`status`、`language`、`review_summary`/`summary`、`counts`；
- `generated_plan`/`plan`/`experimental_plan`/`recommended_plan`、`optimized_plan`/`refined_plan`/`revised_plan`；
- `selected_version`、`selected_candidate`、`version_comparison`、`selection_rationale`/`selection`、`candidate_assessments`；
- `basis`/`evidence_basis`/`evidence_and_risks`、`risks`/`risk_plan`/`risk_assessment`、`confirmation_items`/`pending_confirmation`/`confirmation`、`assumptions`、`scope_note`；
- `hypothesis`、`variables`、`controls`/`control_design`、`steps`、`resources`、`parameter_basis`/`parameter_ranges`、`sample`、`schedule`、`budget`、`readouts`、`ethics_safety`、`refinement_actions`、`proposed_changes`、`unresolved_fields`；
- `findings`/`issues`、`coverage`、`pending_review`、`uncertainty`、`sources`、`change_records`、`checks`、`review_report`、`output_contract`、`contract_fields_applied`。

## 文件结构

```text
SKILL.md                         本文件
SUBMISSION.md                    提交说明（好任务/好作品/好效果）
GITHUB_URL.txt                   GitHub 路径与入口声明（两行）
requirements.txt                 依赖说明（仅标准库必需，PDF 后端可选）
scripts/plan_audit.py            唯一运行入口：审计 + 生成/比较/优化层
rules/plan_rules.json            词表、七类约束、严重度、生成/比较/确认策略
schemas/result.schema.json       输出结构
references/method.md             方法、生成/比较/优化、失败处理
references/output_contract.md    输出契约适配
examples/minimal/                合成最小示例（非真实论文/正式答案）
tests/self_check.py              6 组合成回归自检
```

## 已知限制

- 不联网获取文献、设备手册、供应商报价或预约系统；依据只能来自输入材料/组织方合同。未提供全文或型号依据时标记待确认，不编造。
- 参数依据/超界处置若仅来自参数域而非明确手册/预实验/文献，`basis_status=needs_confirmation`，并列入确认项；这是有意保守。
- 候选方案字段命名差异可能导致变量/对照/判读文本抽取不全；此时进入 `unresolved_fields`/确认项，需要人工复核 `generated_plan` 与 `candidate_assessments[].plan_content`。
- 不做 OCR、不做真实排期预订、不做安全/伦理审批替代；扫描 PDF 无文本层进入失败/待复核。
- 该结果是一份结构化、可定位、可复核的方案生成与比较草案，不替代领域专家、设备管理员、统计学家和伦理委员会的最终确认。
