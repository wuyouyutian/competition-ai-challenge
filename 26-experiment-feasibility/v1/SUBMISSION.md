# S08 提交说明｜实验方案可行性评估

提交目录：`26-experiment-feasibility/v1`（本地 `challenge-2e2c5820/submission-v1/`）。
入口：`scripts/feasibility_audit.py`；Skill 说明：`SKILL.md`；GitHub 路径声明：`GITHUB_URL.txt`。

## 好任务

实验方案“纸面上合理”不等于能开工：设备是否到位、采购/预约要等多久、材料货期是否赶得上、样本量是否够、每一步占多少人和设备、参数是否落在有限域、设备故障/批次差异/样本不足时怎么降级、伦理与安全审批需要哪些材料和多长时间，这些约束分散在方案、资源合同、价格合同、预约合同、样本合同和审批合同里。题目要求对这些约束逐项审查，给出可执行结论，并且不能把“方案没写”当成“已经满足”。

本提交针对的正是这个真实审查任务：

- 对组织方给定的 3 个带版本号候选方案逐版本、逐七类约束审查；
- 每个判断落到 `case.json` 的 JSON path 或材料句子，并带可复核的算术过程；
- 区分 `已具备 / 可外协 / 需采购 / 不具备 / 状态不明`；
- 只使用实际输入合同和方案字段，不编造价、审批、供应商报价或未来响应；
- 方案未写或合同缺项进入 `pending_review`，不默认满足；
- 按约束最优选择版本并给出理由、条件和阈值，结论为可行/有条件可行/不可行。

## 好作品

### 目录结构

```text
SKILL.md
SUBMISSION.md
GITHUB_URL.txt
requirements.txt
scripts/feasibility_audit.py
rules/feasibility_rules.json
schemas/result.schema.json
references/method.md
references/output_contract.md
examples/minimal/{README.md,case.json,task.md,result.example.json}
tests/self_check.py
```

全部为 UTF-8 文本；无二进制、无符号链接、无凭据，满足 ≤50 文件、每文件 ≤500KB、总量 ≤2MB。

### 关键流程

1. **输入解析**：读取 `/input/case.json`、`task.md` 与材料；PDF 依次尝试 PyMuPDF、`pdfplumber`、`pypdf`、`pdftotext`；DOCX 用标准库；扫描/无文本层材料标记不可读，不生成正文。
2. **合同抽取**：归一化识别 `resource_contract`、`price_contract`、`booking_contract`、`budget_contract`、`deadline`、`sample_contract`、`parameter_domains`、`approval_contract` 等键及其等价变体；抽取资源状态/数量/单价/货期、预约提前期/容量、预算上限、截止天数、样本上下限、参数上下限/允许集合/单位、审批时长。
3. **版本化方案解析**：识别 3 个带版本号的候选方案（`candidate_plans`/`plans`/`versions`/`candidate_versions` 等），抽取假设/变量、对照、步骤及耗时、资源请求、参数、样本及分组、自报成本/周期、风险、伦理/安全文本。
4. **七类逐项审查**：对每个版本生成 `hypotheses_variables`、`control_group`、`equipment_materials`、`time_cost`、`parameter_range`、`risks_exceptions`、`ethics_safety` 七类 checks；每类记录 `pass`/`issue`/`insufficient`/`not_applicable`、定位、证据、计算与建议。
5. **真实算术**：
   - 预算：`Σ(数量 × 合同单价)`，与预算上限比较，报告余量/超支；币种不同无汇率时不直接比较；
   - 周期：步骤耗时 + 资源货期/预约提前期 + 审批时长，同时报告并行（取最长）与串行（求和）上界；
   - 样本：总数与分组加总核对，再与合同可用上限/最低样本量比较；
   - 参数：逐参数匹配有限参数域，常见质量/体积/时间/温度单位换算并记录；越界阻塞；
   - 设备材料：逐项匹配状态，在库产能不足/不具备阻塞，状态不明/合同无该资源待复核；
   - 伦理安全：识别人类/动物/危化品/个人数据，核验伦理审批、知情同意、安全防护和审批时长。
6. **版本选择**：按 `feasible > conditionally_feasible > infeasible > pending_review`，同级比较阻塞数、问题/缺证数、预算/工期余量、总成本和原始版本顺序；全不可行时 `selected_version=null` 并列出阻塞项。
7. **输出契约**：支持 JSON Schema、`fields`、`required_fields`、顶层字段映射和字符串 JSON；全部 `output_contract` 字段名镜像到 `result.json` 顶层；未映射字段按类型填中性值并列入 `pending_review`，状态降为 `partial`。

### 输出核心字段

`case_id`、`status`、`review_summary`、`conclusion`/`feasibility_conclusion`、`selected_candidate`/`selected_version`、`conditions`、`thresholds`、`candidate_assessments`、`comparison`、`constraint_review`、`coverage`、`calculations`、`budget_audit`、`timeline_audit`、`sample_audit`、`resource_audit`、`parameter_audit`、`approval_audit`、`findings`、`blocking_findings`、`selection_rationale`、`pending_review`、`sources`、`uncertainty`、`change_records`、`checks`、`review_report`、`output_contract`。

## 好效果

### 本地自检（全部为合成样例）

运行 `python3 tests/self_check.py`，8 组全部通过：

1. **合规可行方案**：3 个版本均可行，七类约束全部覆盖，`findings=[]`，选中版本与预算/周期/样本/参数计算通过。
2. **硬伤方案**：同时构造超预算、超期、样本超可用上限、参数越界、设备产能不足、资源不具备；全部识别为阻塞，`conclusion=infeasible`，`selected_version=null`。
3. **缺字段/矛盾方案**：缺预算/截止/参数域/资源等返回 `partial` 与 `pending_review`；自报成本与合同明细不一致、样本总数与分组加总不一致均检出。
4. **多版本比较**：v1 超预算、v3 超期、v2 可行，选中 v2，`comparison` 与 `selection_rationale` 记录理由。
5. **不同 `output_contract` 形态**：`required_fields`、JSON 字符串 Schema、`properties`/`required`、`fields` 映射均正确镜像；另在附件字段中覆盖未知字段处理。
6. **确定性**：同一输入两次运行 `result.json` 逐字节一致。
7. **材料来源**：文本材料记录哈希与可读状态；PDF 路径支持文本层提取。
8. **包约束**：≤50 文件、每文件 ≤500KB、总量 ≤2MB、无符号链接、全部文本扩展名。

### 评分项对应

- **实际效果（40）**：七类约束逐项检查、原文/字段定位、真实算术、缺失信息单列 pending、版本选择与具体阈值条件；不把“没写”当满足。
- **使用增益（25）**：离线确定性脚本秒级完成，减少人工逐项对合同、按计算器核预算/工期/样本的返工；自检脚本可复跑。
- **创新增益（15）**：把“资源状态分类 × 版本化方案 × 合同算术 × 七类审查 × 版本选择”做成可复核流水线；支持单位换算、并行/串行货期双上界、审批时长与预算/样本/参数阻塞判定。
- **可靠体验（10）**：单一命令入口、明确 Harness 步骤；无网络/无随机/重复一致；扫描件、缺契约、缺字段、无法计算均给出状态与 pending。
- **生态贡献（10）**：`SKILL.md`、`references/`、可复用规则词表、输出 Schema、最小示例与自检脚本。
- **GitHub（5）**：按题目要求提供 `GITHUB_URL.txt` 两行声明。

### 边界

未使用官方隐藏案例做线上运行；以上均为脚本生成的合成样例，不代表真实实验室库存、报价或审批。脚本不替代领域专家对科学假设、统计效能公式或机构审批实际时长的判断；合同未给的信息只能标待复核。
