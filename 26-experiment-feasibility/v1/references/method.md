# 方法、算术与边界说明

## 1. 输入解析

`scripts/feasibility_audit.py` 读取 `case.json`、`task.md` 与 `/input` 下材料：

- 文本/Markdown/TeX/CSV 直接读取；PDF 依次尝试 PyMuPDF、pdfplumber、pypdf、`pdftotext`；DOCX 解析 `word/document.xml`。无文本层的 PDF 标记为 `unreadable`，不生成正文。
- 对 `case.json` 递归建立 JSON path 索引。组织方合同与候选方案按归一化键名识别（忽略大小写、下划线、连字符），不依赖单一固定 schema。
- 版本容器识别 `candidate_plans`、`plans`、`versions`、`candidate_versions`、`options`、`proposals`、`alternatives` 等；每个版本保留原始 JSON path，供证据定位。

## 2. 七类约束检查

每个候选版本都会生成七类 checks：

| 类别 | 主要检查 |
|---|---|
| 假设与变量 | 假设/目标；主要/次要结局、变量、测量单位 |
| 对照组 | 对照/比较组、安慰剂/假手术/阴性对照；明确“无对照”也判为问题 |
| 设备材料 | 方案资源逐项匹配资源合同；已具备/可外协/需采购/不具备/状态不明；产能与数量 |
| 时间成本 | 预算=数量×单价；周期=步骤+货期/预约+审批；币种/单位换算；矛盾核对 |
| 参数范围 | 上下限/允许集合/单位换算；未覆盖的合同参数列为缺证 |
| 风险与异常 | 风险清单、触发阈值、降级/备选路径、转人工节点 |
| 伦理与安全 | 人体/动物/危化品/个人数据识别；伦理审批、知情同意、安全防护、审批时长 |

## 3. 算术规则

### 预算

1. 对每个方案资源请求，匹配资源合同；已具备资源成本按 0。
2. 需采购/外协/未知状态资源匹配价格合同（或资源条目自带单价），计算 `quantity × unit_price`。
3. 若所有请求项都有价格，总成本取明细加总；否则若方案有自报总成本，使用自报值并说明明细不完整；两者都有时检查差额（> max(0.5, 1%) 报矛盾）。
4. 与合同预算上限比较：`total_cost <= limit + 1e-9` 通过；超过则 `blocking=true`；币种不同且无汇率标 `insufficient_evidence`，不做隐式换算。

### 周期/到货/预约/审批

- 步骤耗时：结构化字段或文本中的 `N days/weeks/months/hours`，统一换算为天。
- 资源货期：合同 `lead_time_days`/`delivery`/`waiting`；预约合同取匹配条目的提前期/可预约日，和资源货期取较大值。
- 审批：如果方案提到审批且未声明已获得，加入合同审批时长；若方案明确“审批已获得/approved/已获批”，不重复加入，并在计算中记录。
- 输出两个上界：
  - `total_days_parallel_leads = base + max(leads) + approval`
  - `total_days_sequential_leads = base + sum(leads) + approval`
- 并行上界已超过截止时间 → `blocking`；仅串行上界超期 → 有条件可行，条件为“确认采购/预约可并行”，并列入 `pending_review`。
- 未给步骤耗时或缺少货期/审批时长 → `insufficient`，不补默认值。

### 样本量

- 总样本量来自 `sample_size`/`participants`/`subjects`/`animals`/`replicates` 等字段或文本 `n =`；分组样本量加总与总数差异 > 1e-6 报矛盾。
- 与合同 `available_samples`/`max_samples`（上界）和 `min_sample`/`required_n`（下界）比较：超上界或低于下界均 `blocking=true`。
- 缺样本量或缺合同限制 → `insufficient`/pending。

### 参数

- 支持 `min`/`max`、`range: [a,b]`、`allowed`/`enum`、`*_min`/`*_max` 和对象/列表形式。
- 方案参数值支持数字或带单位字符串；可换算时（质量、体积、时间、摄氏/华氏/开尔文）输出换算值和换算说明；单位不可换算 → `insufficient`。
- 越界或不在允许集合 → `blocking=true`。
- 合同有参数域但方案未给出该参数值 → `insufficient`，不视为满足。

## 4. 资源状态

`status` 归一化为：

- `available_in_house`：已具备；数量/容量需覆盖请求；
- `outsource`：可外协；成本/货期进入预算与周期；
- `purchase`：需采购；成本/货期进入预算与周期；
- `unavailable`：不具备；直接阻塞；
- `unknown`：匹配到资源但状态不明，待复核。

合同中没有的方案资源请求记为 `unknown`，不假定已具备或可采购。

## 5. 版本选择与结论

- 候选结论：存在阻塞检查 → `infeasible`；否则存在问题/缺证但至少有一个核心数量锚点（成本、周期、样本）→ `conditionally_feasible`；核心锚点全缺 → `pending_review`；全部通过 → `feasible`。
- 选择排序：`feasible (2) > conditionally_feasible (1) > infeasible (0) > pending_review (-1)`；同级依次比较阻塞数、问题数、缺证数、预算/工期余量、总成本、原始版本顺序。
- 所有版本均不可行时 `selected_candidate=null`，总体 `feasibility_conclusion=infeasible`；不给出“建议执行”的版本。
- 有条件可行必须输出条件列表；条件来自非阻塞问题/缺证检查的建议，写入 `conditions` 与 `selected_candidate.conditions`。

## 6. 失败与缺失处理

- `output_contract` 缺失：通用结果结构，`status=partial`，pending 记录 `output_contract absent`。
- 契约字段无法映射：填中性值，记录 `pending_review`，`status=partial`。
- 扫描/无文本 PDF：记录 `unreadable` 来源，不生成正文；其他可读正文仍审查。
- 无候选方案：`status=failed`（无材料）或 `partial`（有材料但无候选），`selected_version=null`。
- 所有数字均来自输入字段/合同/方案文本的显式值；没有默认价格、默认货期、默认审批时长或默认样本量。
