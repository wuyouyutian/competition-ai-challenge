---
name: "review-methods-stats-audit-v1"
description: "审查研究方法与统计稿件的可复用 Skill：读取 /input/case.json、task.md 与输入材料，按研究设计、变量定义、统计方法、样本量与检验效能、结果报告五个检查面，以及事实核验、引用支持、方法设计、统计报告、论证链、学术规范六个审查面，输出带原文位置、证据、缺陷类型、严重度与修改建议的结构化 result.json。只报告可由材料定位的问题，不补造缺陷，不把扫描件/缺失材料当作已审查。"
---

# S07｜研究方法与统计审查

## 用途与边界

本 Skill 对一份完整或部分可读的科研稿件（文本、Markdown、PDF、DOCX、TeX 等）执行确定性的研究方法与统计审查，生成结构化的 `result.json`。它服务两类任务：

1. 按题目要求的**五个检查面**检查：研究设计、变量定义、统计方法、样本量与检验效能、结果报告。
2. 按**六个审查面**输出意见：事实核验、引用支持、方法设计、统计报告、论证链、学术规范。

核心约束：

- 实际输入材料和原论文是事实依据。每条 finding 必须包含原文位置（文件、页码/章节/段落/句子或表格）与可在源文中复核的引文；不得依据领域标签补造数据、缺陷或引用。
- 区分 `error`（可核验的错误/矛盾）、`insufficient_evidence`（报告不足或无法复核）、`norm_issue`（规范/报告问题）、`suggestion`（可选改进）与 `pending_review`（材料不可读、字段缺失或需人工复核）。
- 材料干净、合规时如实输出 `checked_pass` 覆盖矩阵，不为了“显得有产出”硬凑问题；发现项为空是允许且正确的结果。
- 扫描件或没有文本层的 PDF 不进行无依据的正文生成。无法提取正文时标记 `partial`/`failed`，把缺失材料写入 `pending_review` 与 `uncertainty`。
- 稿件自身的 `task.md` 与 `output_contract` 优先于通用规则。`task.md` 里对检查面、输出字段或特殊材料的额外要求应被保留；`output_contract` 中的每个字段名都要原样出现在 `result.json` 顶层。
- 本 Skill 不联网、不调用模型 API、不读取凭据；在 64 次模型请求/900 秒/16384 token 的运行时预算内，脚本本身通常数秒完成。

## 运行方式（DeepSeek Harness 必读）

运行时 Skill 位于 `/skills/weekly-skill`，输入位于 `/input`，输出写入 `/app/output`。按以下顺序执行：

1. **完整读取输入**：读取 `/input/case.json` 与 `/input/task.md` 的全部内容，并查看 `/input` 下的材料清单（PDF/TXT/MD/DOCX/TeX/JSON/CSV 等）。不要只读摘要或文件名。
2. **解析输出契约**：从 `case.json` 中取出 `output_contract`；若 `task.md` 里另有 JSON 契约或字段要求，一并保留。记录所有字段名，不能漏字段或改字段名。
3. **执行确定性脚本**（在 Skill 根目录 `/skills/weekly-skill` 下）：

   ```bash
   cd /skills/weekly-skill
   python3 scripts/review_audit.py /input/case.json /input/task.md /app/output
   ```

   若 harness 以参数方式传入目录，也支持：

   ```bash
   python3 scripts/review_audit.py /input /app/output
   ```

   脚本自动发现 `/input` 下材料，不依赖当前工作目录；无需安装依赖。PDF 依次尝试 PyMuPDF、`pdfplumber`、`pypdf`，再尝试 `pdftotext`；全部不可用或没有文本层时标记不可读；DOCX 使用标准库解析。
4. **检查结果**：读取 `/app/output/result.json`，确认：
   - `case_id` 与输入一致；
   - `status` 为 `completed`（正文可读且流程完成）、`partial`（有材料不可读/字段缺失/待复核）或 `failed`（无法取得可读正文）；
   - `output_contract` 中每个字段都出现在顶层（脚本会镜像字段名，并给出 `contract_fields_applied` 与 `checks.contract_fields_missing`）；
   - `findings` 每条有 `location`、`quote`、`evidence`、`defect_type`、`severity`、`recommendation`；
   - `coverage` 的五个检查面/六个审查面都有状态，`pending_review` 列出无法自动确认的事项。
5. **向用户交付**：保存 `/app/output/result.json` 后，在回复中概述 `status`、finding 数量与主要问题、覆盖情况、待复核事项；不要修改原始材料，不要编造未出现在 `result.json` 或源材料中的事实。

脚本退出码：`0` 表示 `completed`/`partial` 且已写出结果；`1` 表示无法完成（通常 `failed`，仍会尽力写出 `result.json`）。

## 输入与输出字段

### 输入

- `case.json`：必须包含 `case_id`（或 `id`/`task_id`），可有 `output_contract`、材料路径或内联正文。
- `task.md`：题目说明与案件特殊要求；其中的检查面、字段名和输出要求优先。
- 材料文件：`/input` 下的 PDF、TXT、MD、TeX、DOCX、JSON、CSV/TSV 等；脚本递归发现，且会把 `case.json` 内联的长正文作为材料。

### 输出 `/app/output/result.json`

核心字段（始终存在）：

- `case_id`：输入案件 ID。
- `status`：`completed` / `partial` / `failed`。
- `review_summary`：一段可直接展示的中文/英文摘要（按材料语言）。
- `findings`：按严重度排序的审查意见数组。每条包含：
  - `id`、`rule_id`、`check_facet`、`review_facet`、`check_dimension`/`review_dimension`；
  - `defect_type`/`type`：`error`、`insufficient_evidence`、`norm_issue`、`suggestion`；
  - `severity`：`critical`/`major`/`moderate`/`minor`/`suggestion`；
  - `title`、`description`/`rationale`、`recommendation`；
  - `location`：`file`、`page`、`section`、`paragraph`、`sentence`、`line`、`quote`；
  - `evidence`：支持判断的多个原文位置与引文；`confidence`、`status`。
- `coverage`：`check_facets`、`review_facets` 与 `matrix`。每个面的 `status` 为 `checked_pass` / `issue_found` / `insufficient_evidence` / `not_applicable` / `not_checked`，并列出对应 finding id。
- `pending_review`：无法自动确认、材料不可读或字段缺失的事项。
- `unchecked`：未完成检查的检查面。
- `uncertainty`：不确定性、解析告警、契约缺字段说明。
- `sources`：输入文件列表、哈希、解析方法与状态（`readable`/`unreadable`）。
- `change_records`：处理步骤记录（未修改源材料）。
- `checks`：`all_finding_quotes_in_sources`、`findings_have_locations`、`contract_fields_present`、`contract_fields_missing` 等自检。
- `review_report`：摘要、计数、findings、coverage、pending_review 的组合对象。
- `output_contract` 与 `contract_fields_applied`：原始契约镜像字段。

`output_contract` 适配：脚本递归识别 `properties`、`fields`、`required`、`required_fields`、顶层字段映射以及 JSON Schema 写法；字段名按归一化键（忽略大小写/下划线/连字符）匹配常见别名（如 `issues`→`findings`、`coverage_matrix`→`coverage`、`overall_assessment`→`review_summary`、`sources_used`→`sources`），并以顶层同名键写出。无法匹配的字段按契约声明类型填中性值，同时写入 `uncertainty` 和 `checks.contract_fields_missing`，不会静默省略。

## 规则与检查逻辑

`rules/review_rules.json` 保存可复用词表（中英文）、五/六面定义、严重度与缺陷类型，以及缺项规则模板；`scripts/review_audit.py` 负责解析、定位、数值核验和规则执行。

### 五个检查面与六个审查面的对应

| 检查面 | 主要审查面 | 典型判断 |
|---|---|---|
| 研究设计 | 方法设计/学术规范/论证链 | 对照、随机化方法、盲法、主要终点、注册、混杂校正、随访、纳入排除、伦理 |
| 变量定义 | 统计报告 | 截断值、缺失值处理、分类结局与模型匹配 |
| 统计方法 | 统计报告 | 检验名称、多重比较、参数检验前提、重复测量模型、软件、p 值范围 |
| 样本量与检验效能 | 方法设计/事实核验 | 样本量/效能依据、效能参数、计划vs实际、总 N 一致性、失访 |
| 结果报告 | 事实核验/统计报告/论证链 | 效应量与 CI、统计量/自由度、表格合计、比例/百分比、摘要与结果矛盾、安全性 |

### 可核验的确定性与数值检查

- 百分比/分数换算（如 `90/200 (40%)` 计算不一致）；
- 总样本量在摘要、方法、结果中不一致，且无失访/排除解释；
- 表格合计行与分组行加总不一致；
- 置信区间上下界倒置、p 值超出 `[0,1]` 或写为 `0.000`；
- 正文引用编号在参考文献表中找不到对应条目、作者-年份引用无对应作者、正文有引用但无参考文献表；
- 观察性设计使用因果性结论措辞（`causes`/`导致`/`证明` 等）；
- 摘要阳性表述与结果“无显著差异”冲突。

上述规则只在原文存在可定位句子/单元格时生成 finding；没有证据时转入 `insufficient_evidence` 或 `pending_review`，不生成猜测性 `error`。

### 不产出假阳性的边界

- 交叉研究不要求随访时长；纯描述性研究不强制对照组。
- 未检测到 p 值时不触发“缺效应量/统计量”规则。
- 明确报告了控制项（对照、随机序列、分配隐藏、盲法、主要终点、注册、伦理、知情同意、资助/利益冲突、数据可用性、局限、软件、CONSORT/STROBE 等）时对应规则通过；干净合规稿可得到全 `checked_pass` 且 `findings` 为空。
- 参考文献结构可解析只代表格式一致；没有外文全文库时，脚本不会声称已核对引文内容。

## 文件结构

```text
SKILL.md                    本文件
SUBMISSION.md               提交说明
GITHUB_URL.txt              GitHub 路径与入口文件声明
scripts/review_audit.py     唯一运行入口（标准库即可运行）
rules/review_rules.json     规则词表、五/六面、缺项规则与模板
schemas/result.schema.json  输出结果 JSON Schema（说明性）
references/method.md        方法、定位与规则边界说明
references/output_contract.md  输出契约适配说明
examples/minimal/           最小文本示例（输入与输出示例，非真实论文）
tests/self_check.py         合成样例回归测试
requirements.txt            依赖说明（可选 PDF 库）
```

## 已知限制

- 无可读文本层的 PDF/扫描件不进行 OCR 或臆测正文；需安装 OCR 或提供文本版后复核。
- 只对结构、报告完整性、内部数值一致性和引文结构做确定性检查；不能替代领域专家对统计模型适当性、原始数据重分析或文献全文支持度的判断。
- 引文“内容是否支持该句”需要外部全文；无全文时仅检查编号/作者年份与参考文献表对应关系，并在 `uncertainty` 说明。
- 规则命中采用保守关键词与结构条件；对跨语言、特殊版式或非标准统计表达可能漏检，应结合 `pending_review` 人工复核。
