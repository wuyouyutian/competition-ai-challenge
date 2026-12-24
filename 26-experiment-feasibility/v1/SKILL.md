---
name: "feasibility-plan-audit-v1"
description: "对实验方案做版本化可行性审查的 Skill：读取 /input/case.json、task.md 与材料，逐项核验假设与变量、对照组、设备材料、时间成本、参数范围、风险与异常、伦理与安全七类约束；按组织方 resource/price/booking 合同重算预算、周期、到货/预约、样本量、审批与参数是否越界，区分已具备/可外协/需采购/不具备，比较 3 个带版本号候选方案并给出可行/有条件可行/不可行结论、条件与阈值。只使用合同和方案中的真实字段计算，不编造价、审批、供应商报价或缺失数据。"
---

# 实验方案可行性评估

## 用途与边界

本 Skill 对组织方提供的 `versioned_feasibility_review` 案例执行确定性审查：读取研究目标、实际科研材料、组织方给定的 resource/price/booking 合同、有限参数域以及 3 个带版本号候选方案，逐项核对七类约束并比较版本，输出可复核的 `result.json`。

七类约束（每个候选版本都要覆盖）：

1. **假设与变量**：研究假设/目标、主要结局、自变量/因变量、协变量、测量单位。
2. **对照组**：对照/比较组、安慰剂/假手术/阴性对照、分组与样本分配。
3. **设备材料**：所需设备/材料与资源合同逐项匹配，区分 `已具备 / 可外协 / 需采购 / 不具备 / 状态不明`，检查数量/产能和依赖关系。
4. **时间成本**：按步骤拆出人工/设备时间、等待、检测周转、采购/预约到货、审批周期；按合同单价计算成本并与预算、工期/截止时间比较。
5. **参数范围**：有限参数域（上下限、允许集合、单位、容差）与方案取值比较，单位可换算时给出换算过程，越界即阻塞。
6. **风险与异常**：设备故障、材料批次差异、样本不足、参数越界、审批延误等风险及降级/备选/转人工路径。
7. **伦理与安全**：人体、动物、危化品/生物安全、个人数据对应的伦理审批、知情同意、安全防护与处置；检查审批时长是否超过项目窗口。

核心边界：

- **实际输入文件和原始组织方合同是唯一事实依据**。不得编造价、供应商报价、审批时长、库存状态、样本可用量或未来响应；合同没有的数字标记为 `pending_review`，不得默认满足。
- **方案没写 ≠ 满足**。缺少设备清单、参数、对照、风险、伦理材料等，必须作为证据不足/待复核，而不是通过。
- 每个 finding/check 必须带原文或字段定位（`case.json` 的 JSON path 或材料句子）和计算过程（输入、公式、结果、阈值、余量/缺口）。
- 结论必须是具体的 `可行` / `有条件可行（列出条件）` / `不可行`；有条件可行必须列出条件与阈值，不可行必须指出阻塞项。
- 版本选择按约束最优：先可行、再有条件可行、再不可行；同类比较阻塞数、问题/缺证数、预算/工期余量、总成本和原始版本顺序；没有可直接执行版本时明确 `selected_version=null`。

## 运行方式（DeepSeek Harness 必读）

运行时 Skill 位于 `/skills/weekly-skill`，输入位于 `/input`，输出写入 `/app/output`。按以下顺序执行：

1. **完整读取输入**：读取 `/input/case.json`、`/input/task.md` 全文，并查看 `/input` 下全部材料（PDF/TXT/MD/DOCX/TeX/JSON/CSV 等）。不要只看文件名或摘要。
2. **识别契约与方案**：从 `case.json` 读取 `output_contract`、`resource_contract`、`price_contract`、`booking_contract`、预算/截止/样本/审批/参数域，以及 3 个带版本号的 `candidate_plans`（不同案件可能使用 `versions`、`plans`、`candidate_versions` 等等价键；脚本会归一化查找）。记录每个版本号和源字段路径。
3. **执行确定性脚本**（在 Skill 根目录 `/skills/weekly-skill`）：

   ```bash
   cd /skills/weekly-skill
   python3 scripts/feasibility_audit.py /input/case.json /input/task.md /app/output
   ```

   也支持目录形式：

   ```bash
   python3 scripts/feasibility_audit.py /input /app/output
   ```

   脚本不联网、不调用模型 API、不读取凭据；在当前环境通常数秒完成。PDF 依次尝试 PyMuPDF、`pdfplumber`、`pypdf`、`pdftotext`；DOCX 用标准库解析；无文本层或扫描件记录为不可读，不臆测正文。
4. **检查输出**：读取 `/app/output/result.json`，确认：
   - `case_id` 与输入一致；`status` 为 `completed`/`partial`/`failed`；
   - `output_contract` 中每个字段名都出现在顶层（脚本给出 `contract_fields_applied` 与 `checks.contract_fields_present`）；
   - 每个候选版本都有七类 `checks` 与 `calculations`；`selected_candidate`、`selected_version`、`conditions`、`findings`、`coverage`、`pending_review`、`sources`、`uncertainty`、`change_records` 齐全；
   - `findings` 每条有 `category`、`status`、`severity`、`location`、`quote`、`calculation`、`recommendation`、`blocking`；
   - `pending_review` 列出缺失字段、合同缺项、无法计算的审批/价格/货期等。
5. **向用户交付**：保存 `/app/output/result.json` 后，概述推荐版本、结论与条件、关键预算/周期/样本/参数数字、阻塞项和待复核项；不得写入或修改原始材料，不得报告 `result.json` 未支持的数字。

脚本退出码：`0` 表示 `completed`/`partial` 且已写出结果；`1` 表示 `failed`（通常仍会写出带 pending 的 `result.json`）。

## 输入与输出结构

### 输入（按内容归一化识别，不依赖固定大小写/下划线）

- `case_id` / `id` / `task_id`。
- `objective` / `goal` / `research_goal` / 研究目标。
- 资源合同：`resource_contract` / `resources` / `inventory` / `equipment` / `materials`，每项含名称、状态、数量/产能、单价、币种、货期等。
- 价格合同：`price_contract` / `pricing` / `prices` / `costs`，可为名称→单价映射或条目列表。
- 预约合同：`booking_contract` / `schedule` / `availability` / `bookings`，含提前期/可预约日/容量/机时。
- 预算/截止/样本/审批：`budget_contract` / `budget_max` / `deadline` / `max_duration` / `sample_contract` / `available_samples` / `min_sample` / `approval_contract` / `ethics_days` 等。
- 参数域：`parameter_domains` / `parameter_ranges` / `limits` / `domains` / `parameter_contract`，支持对象、列表或扁平 `*_min`/`*_max`。
- 方案：`candidate_plans` / `plans` / `versions` / `candidate_versions` / `options`；每项含版本号、假设/变量、对照、步骤、资源、参数、样本、成本、风险、伦理等字段。

### 输出 `/app/output/result.json`

核心字段（始终存在）：

- `case_id`、`status`、`language`；
- `review_summary` / `summary`、`conclusion`、`conclusion_detail`、`feasibility_conclusion`；
- `selected_candidate`、`selected_version`、`recommended_version`、`conditions`、`thresholds`；
- `candidate_assessments`：每个版本一份，含 `version`、`conclusion`（`feasible`/`conditionally_feasible`/`infeasible`/`pending_review`）、`checks`（七类）、`calculations`、`blocking_checks`、`conditions`、`findings`、`selection_score`；
- `comparison`：各版本结论、阻塞/问题/缺证数、总成本、总周期、是否选中；
- `constraint_review` / `coverage`：七类约束在每个版本上的 `checked_pass`/`issue_found`/`insufficient_evidence`/`not_applicable`；
- `calculations` / `budget_audit` / `timeline_audit` / `sample_audit` / `resource_audit` / `parameter_audit` / `approval_audit`：每项计算输入、公式/过程、结果、阈值、余量或缺口；
- `findings`：扁平问题/证据不足列表，每条含类别、状态、严重度、定位、引文/字段值、计算、修改建议、是否阻塞；
- `blocking_findings`、`selection_rationale`；
- `pending_review`、`unchecked`、`uncertainty`；
- `sources`（文件/哈希/解析状态）、`change_records`、`checks`（自检）、`review_report`；
- `output_contract`、`contract_fields_applied`。

`output_contract` 适配：支持 JSON Schema（`properties`/`required`）、`fields`、`required_fields`、`expected_fields`、顶层字段映射和字符串 JSON；每个收集到的字段都会按原名写到顶层。常见别名（如 `issues`→`findings`、`candidate_reviews`→`candidate_assessments`、`selected_plan`→`selected_candidate`、`budget_audit`/`timeline_audit` 等）会映射到对应结果；无法映射的字段按声明类型填中性值并写入 `pending_review`/`uncertainty`，`status` 降为 `partial`。

## 计算与判定规则

- **预算**：优先按 `请求数量 × 合同单价` 逐项求和；若方案自报总成本与明细重算不一致，报告差额；再与合同预算上限比较（币种不同且无汇率时标 `insufficient_evidence`，不得直接比较）。预算超限为 `blocking=true`。
- **周期**：步骤耗时求和（支持天/周/月/小时，统一换算为天）；加上资源采购/外协/预约提前期与审批时长。同时报告“货期并行（取最长）”和“货期串行（求和）”两个上界；并行满足但串行超期时列为有条件/待确认，并行即超期为阻塞。
- **样本**：总样本与分组加总核对；与合同可用样本上限、最低样本量比较；超上限或低于最低要求为阻塞；缺样本量/缺合同上限标待复核。
- **设备材料**：名称匹配资源合同；分类为 `已具备`/`可外协`/`需采购`/`不具备`/`状态不明`；在库资源需求超过产能为阻塞；不具备为阻塞；合同无该资源/状态不明为待复核，不假定满足。
- **参数**：逐参数匹配有限参数域；常见质量/体积/时间/温度单位自动换算并记录换算；超出上下限或允许集合为阻塞；方案未覆盖合同参数标待复核。
- **伦理安全**：识别人体、动物、危化品/生物安全、个人数据；要求对应伦理审批、知情同意、安全防护/废弃物/隐私材料；缺失列为开工前条件和 `pending_review`；审批时长超过截止时间为阻塞。
- **风险与异常**：要求存在风险/异常/降级/备选路径；只有风险名没有处置动作/备选路径也列为不足。
- **版本选择**：按 `feasible > conditionally_feasible > infeasible > pending_review`；同类比较阻塞数、问题/缺证数、预算/工期余量、总成本、原始版本顺序；理由写入 `selection_rationale` 与 `selected_candidate.reasons`。

## 文件结构

```text
SKILL.md                         本文件
SUBMISSION.md                    提交说明
GITHUB_URL.txt                   GitHub 路径与入口声明
scripts/feasibility_audit.py     唯一运行入口（标准库即可）
rules/feasibility_rules.json     七类、词表、状态/结论标签与策略模板
schemas/result.schema.json       输出结构说明
references/method.md             方法、算术、边界与失败处理
references/output_contract.md    输出契约适配说明
examples/minimal/                最小合成示例（非真实实验室/报价/审批）
tests/self_check.py              合成样例回归（8 组）
requirements.txt                 依赖说明（可选 PDF 库）
```

## 已知限制

- 不执行实验、不做文献综述或数据分析；不判断生物学假设本身是否成立，只核对方案与组织方合同/有限参数域/资源状态的一致性。
- 无文本层扫描 PDF 不进行 OCR 或臆测正文；需提供可读文本或 OCR 结果。
- 合同未给出的价格、货期、样本量、审批时长、参数域不会估算成事实，只标 `pending_review`。
- 方案用自然语言描述且没有结构化字段时，脚本会尽力用字段路径/正则提取；提取不到的关键数字必须人工复核。
