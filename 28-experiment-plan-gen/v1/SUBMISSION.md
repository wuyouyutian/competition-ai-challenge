# 提交说明｜实验方案生成与优化

提交目录对应 GitHub：`28-experiment-plan-gen/v1`。
入口：`scripts/plan_audit.py`；说明：`SKILL.md`；GitHub 声明：`GITHUB_URL.txt`。

## 好任务

科研人员拿到研究目标后，需要把它变成能排期、能执行、能被同行评审的实验方案：目标要落成可检验假设，假设中的概念要落成有操作定义和单位的变量，变量要配对照与判读标准，步骤要绑定设备型号/量程/耗材规格/试剂，时间、样本量与预算要能按合同排期报价，参数要有限定范围与依据，失败与异常要有判据、止损点和替代路径。

现有 Agent 常见问题是给一份“准备样品—设置对照—检测分析—统计分析”的教科书目录：变量只有名字没有测量方式，对照只有空白没有阳性/载体/剂量梯度，参数不写量程与单位，设备不落到型号与能力，成本和时间没有算术，风险和确认项只写“注意安全”。本题要求在固定科研材料、组织方资源/价格/预约合同、每例 3 个候选方案和有限参数域上完成真正可复核的方案生成、比较与优化。

## 好作品

### 目录结构

```text
SKILL.md
SUBMISSION.md
GITHUB_URL.txt
requirements.txt
scripts/plan_audit.py
rules/plan_rules.json
schemas/result.schema.json
references/method.md
references/output_contract.md
examples/minimal/{README.md,case.json,task.md,manuscript.md,result.example.json}
tests/self_check.py
```

全部为 UTF-8 文本，无二进制、无符号链接、无凭据；≤50 文件、每文件 ≤500KB、总量 ≤2MB。

### 关键流程

1. **输入与来源**：读取 `case.json`、`task.md` 与全部材料；PDF 依次尝试 PyMuPDF、pdfplumber、pypdf、`pdftotext`；DOCX 解析 XML；无文本层扫描件标记 `unreadable`，不做 OCR、不补造正文；`sources` 记录 hash/解析状态。
2. **合同与候选解析**：抽取 `resource_contract`/`price_contract`/`booking_contract`/`budget_contract`/`sample_contract`/`parameter_domains`/`approval_contract`，以及每例 `candidate_plans` 的 hypothesis、variables、control、sample/groups、steps、resources、parameters、readouts、risk_plan、ethics、basis。
3. **真实算术**：按合同重算资源可用/采购/货期、成本项与小计、预算/截止期余量、步骤时长、并行货期、样本上下限与参数域；输出 `calculations`、`budget_audit`、`timeline_audit`、`sample_audit`、`resource_audit`、`parameter_audit`、`approval_audit`，不编造报价/实测/审批。
4. **七类约束校验**：假设与变量、对照组、设备材料、时间成本、参数范围、风险与异常、伦理安全；阻塞进入 `findings`（`blocking=true`）、条件进入 `conditions`、缺信息进入 `pending_review`。
5. **多版本比较与选择**：按可行 > 有条件可行 > 不可行，再按阻塞数、问题数、证据不足数、预算/时间余量、成本、原顺序排序；输出 `version_comparison` 的 `rank`、`selected`、`why_not_selected` 与 `selection_rationale`；全部不可行时选 `best_effort` 草案并保留阻塞，不声称可执行。
6. **方案生成**：以选中/最佳努力候选为基底生成 `generated_plan`：假设与定位、变量/角色、对照与“排除哪类混杂”的设计推断（placebo/sham、vehicle、untreated/blank、positive、negative、dose-gradient）、步骤与资源使用、资源绑定（型号/量程/规格/目录号/可替代性）、参数表（值/域/依据/超界处置）、样本/排期/预算、判读标准、风险/判据/止损/替代路径、伦理安全、依据/来源映射、未决字段与确认项。
7. **优化层**：输出 `optimized_plan`，只提出显式 `proposed_changes`/`refinement_actions`；参数越界提出最近允许边界并标 `proposed_revision`/`confirm=true`，不静默修改源值；缺失依据/型号/规格/风险/伦理/设备/专家复核进入 `confirmation_items`。
8. **契约适配**：支持 JSON Schema、`fields`、`required_fields`、顶层映射、字符串 JSON；全部 `output_contract` 字段原名镜像顶层；新增 `plan`/`generated_plan`/`experimental_plan`/`optimized_plan`/`version_comparison`/`selection_rationale`/`confirmation_items`/`basis`/`risks`/`parameter_basis` 等别名；无法映射字段写中性值并进入 `pending_review`，状态 `partial`。
9. **状态与边界**：完整且选中可行版本为 `completed`；缺契约/字段、无候选、截断、部分不可读或仅草案为 `partial`；核心输入不可读为 `failed`。`scope_note` 明确计划不是供应商报价、实测、预约或审批。

### 输出核心字段

`case_id`、`status`、`language`、`review_summary`、`counts`、`generated_plan`/`plan`、`optimized_plan`、`selected_version`/`selected_candidate`、`version_comparison`、`selection`/`selection_rationale`、`confirmation_items`、`basis`/`evidence_and_risks`、`risks`/`risk_assessment`、`parameter_basis`、`hypothesis`/`variables`/`controls`/`steps`/`resources`/`sample`/`schedule`/`budget`/`readouts`/`ethics_safety`、`refinement_actions`、`proposed_changes`、`unresolved_fields`、`findings`、`coverage`、`pending_review`、`uncertainty`、`sources`、`change_records`、`checks`、`review_report`、`output_contract`。

## 好效果

### 本地自检（全部为合成样例）

运行 `python3 tests/self_check.py`，6 组全部通过：

1. **合规生成**：3 个可行版本；生成方案含假设、变量角色、3 类对照及排除逻辑、步骤时长、设备型号/耗材规格、参数依据（手册/预实验）、样本/排期/预算、判读标准、风险触发/替代路径、依据与确认项；按成本/余量选中 v1，版本排名与未选理由完整；算术轨迹与输入材料依据存在。
2. **约束冲突**：预算超限、截止期不足、样本量超限、参数超出有限域、资源不可用/容量不足同时命中阻塞 finding；全部候选不可行时不选版本；最佳努力方案 `needs_revision`，对温度 45→30 给出显式最近边界修订建议，确认项保留，无伪造可执行结论。
3. **缺字段/无候选**：缺少大部分字段时 `partial` + `pending_review` + `unresolved_fields`，不编造假设；无候选方案时生成透明 `draft_pending_inputs`，没有伪造步骤或假设。
4. **不同 `output_contract` 形态**：`required_fields`、JSON 字符串 Schema、`properties`/`required`、`fields` 映射均镜像；新增 `generated_plan`/`experimental_plan`/`optimized_plan`/`comparison`/`confirmation_items`/`risk_plan`/`selected_version` 等字段正确解析。
5. **确定性**：同一输入两次运行 `result.json` 逐字节一致。
6. **包约束**：≤50 文件、每文件 ≤500KB、总量 ≤2MB、无符号链接、全部文本扩展名。

### 评分项对应

- **实际效果（40）**：方案落到假设、变量、对照、步骤、设备/材料绑定、时间成本、参数域、风险与判读标准；真实算术有轨迹；每条依据/确认项可定位；输出结构化 result.json。
- **使用增益（25）**：一条命令完成合同抽取、七类约束校验、三版本比较、方案生成、参数越界修订建议、确认项与契约镜像；减少人工排期/算价/找依据/改方案返工。
- **创新增益（15）**：假设/变量/对照/参数域/风险联合生成；版本比较带未选理由；优化层显式越界参数最近域内修订且不静默改值；确认项把“计划文本”与“实际审批/报价/预约”严格分开。
- **可靠体验（10）**：离线、无随机、两次一致；缺契约/缺字段/无候选、预算/时间/样本/参数/资源冲突分别处理；输出契约映射可检查。
- **生态贡献（10）**：`SKILL.md`、规则词表、Schema、方法说明、最小示例、自检脚本与输出契约文档可直接复用。
- **GitHub（5）**：`GITHUB_URL.txt` 两行声明。

### 边界

未使用官方隐藏案例或基础 Agent 对照数据做线上运行；以上均为脚本生成的合成样例，不代表真实论文、真实报价、真实审批或平台正式评估结果。脚本不联网检索文献/设备手册、不做 OCR、不做实测或审批；无法确认的内容进入 `confirmation_items`/`pending_review`，不伪造评分、引用、报价或审批。
