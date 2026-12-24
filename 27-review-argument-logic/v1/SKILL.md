---
name: "argument-cross-section-review-v1"
description: "论文逻辑与论证审查 Skill：读取 /input/case.json、task.md 与论文材料，抽取作者/引用/假设三类主张与限定条件，建立主张—证据对照矩阵，核查结论是否超出数据、引用是否支持观点、推理链是否跳跃或把相关当因果、章节衔接与前后表述是否一致；对每条问题给出原句定位、严重度依据和可执行的句子级修改建议。必须防止把有意设置的对照、明确标注的假设情形或转述他人观点误报为缺陷；干净稿 findings=[]，扫描件/截断/缺章节进入 partial/failed 与 pending_review。"
---

# 论文逻辑与论证审查

## 用途与边界

本 Skill 对组织方提供的论文/科研材料执行确定性的“逻辑与论证审查”，聚焦五个方向：

1. **论点与主张抽取**：从摘要、引言、结果、讨论、结论中抽取核心主张、限定条件，区分作者主张、引用他人观点、假设情形/条件句与背景陈述，形成 `claims` / `core_claims` 清单。
2. **证据支撑核查**：逐条主张对照本文结果句、文本/表格或所引文献条目，判断证据是否存在、来自本文结果还是引用文献、是否足以支撑主张强度；识别 `结论超出数据`（如结果无显著差异但摘要/结论仍用强效果/因果词）与 `引用不支持观点`（引用条目主题/设计与正文表述不匹配、引用编号无对应条目）。
3. **推理链完整性**：检查前提→结论跳跃、隐含假设未排除、观察性/关联性设计使用因果动词、相关当因果、替代解释未处理。
4. **章节衔接与前后一致性**：检查引言承诺的问题/结局是否在方法与结果中交付、方法与结果的样本量/时间点口径、摘要—正文结论方向、表格合计与正文总数、结果与讨论中的表述对应。
5. **严重度与修改建议**：每条 finding 给出 `severity`、可解释的 `severity_basis`（是否影响主结论/可否文本修正/是否影响可复现性），以及落到具体句子的 `suggested_revision`。

审查范围限定为逻辑、论证、证据与跨章节一致性；不做文字润色、查重、参考文献格式编排、原始数据再分析或统计量复算。无法确认的内容列为待复核，不凭空补结论。

### 防误判原则（必须执行）

- **作者有意设置的对照/比较组**（control/placebo/sham/comparator/vehicle）是设计组成，不是缺点；不得因为出现“对照”或“无对照”字样就机械报错。
- **明确标注的假设情形**（hypothesis/hypothesized/assumption/conditional “if … would …”/模拟/设想）不是作者对实际结果的断言；不按 `结论超出数据` 处理。
- **转述他人观点**（有引用标记、`previous studies`、`according to`、`et al.` 等）不是作者主张；不按作者因果结论或自相矛盾处理，除非是引用本身不支持该句（单独走 citation 规则）。
- **原文摘录必须与输入一致**：`quote` 只能来自句子或表格原文；`location` 至少包含文件、章节/段落/行号/句号与页码（可解析时）。
- **干净稿不硬凑问题**：没有可定位、可复核的逻辑缺陷时 `findings=[]`，五个方向 coverage 均为 `checked_pass`（`not_applicable` 仅用于明确不适用范围）；不能为增加条目而报错。
- **扫描/截断/缺章节**：PDF 无文本层、输入明确截断、缺少 Abstract/Methods/Results 等主要章节时，状态降为 `partial`/`failed`，相关项进入 `pending_review`；已可读部分照常审查，不臆测缺失正文。

## 运行方式（DeepSeek Harness 必读）

运行时 Skill 位于 `/skills/weekly-skill`，输入位于 `/input`，输出写入 `/app/output`：

1. **完整读取输入**：读取 `/input/case.json`、`/input/task.md` 全文，并读取 `/input` 下全部材料：PDF（优先 PyMuPDF、pdfplumber、pypdf、`pdftotext`）、TXT/MD/TeX/CSV、DOCX（标准库解析 `word/document.xml`）。不得只看文件名或摘要。
2. **执行确定性脚本**（在 Skill 根目录）：

   ```bash
   cd /skills/weekly-skill
   python3 scripts/argument_audit.py /input/case.json /input/task.md /app/output
   ```

   目录形式同样支持：

   ```bash
   python3 scripts/argument_audit.py /input /app/output
   ```

   脚本不联网、不调用模型 API、不读取凭据；同一输入重复运行结果逐字节一致。通常数秒内完成。
3. **检查 `/app/output/result.json`**：
   - 顶层存在 `case_id`、`status`、`review_summary`、`findings`、`claims`/`core_claims`、`claim_evidence_matrix`、`coverage`、`severity_guidelines`、`severity_rationales`、`revision_suggestions`、`sources`、`uncertainty`、`change_records` 与 `output_contract` 镜像字段；
   - 每个 finding 有 `rule_id`、`defect_type`、`severity`、`location`、`quote`、`evidence`、`severity_basis`、`suggested_revision`；
   - `claims` 中每个条目有 `claim_type`（`author_claim`/`cited_claim`/`hypothesis`/`background`）、`strength`、`qualifiers`、`section`、`location`、`quote`；
   - `claim_evidence_matrix` 的每行有 `claim_id`、`evidence`、`support_status`、`support_verdict`；
   - `coverage` 五个 `check_facets` 与六个 `review_facets` 均有状态（`checked_pass`/`issue_found`/`insufficient_evidence`/`not_checked`）；
   - `pending_review` 列出扫描不可读、截断、缺章节、缺契约字段、需人工复核项；
   - `output_contract` 中每个字段名都在顶层（`checks.contract_fields_present`、`contract_fields_missing`、`contract_fields_unresolved`）。
4. **交付**：读取并把结果内容概述给用户：主张数量、主要 finding 的原文定位/严重度/修改建议、五个方向覆盖、待复核项。不得写入原始材料，不得报告 `result.json` 不支持的分数/引用/数据。

退出码：`0` 表示 `completed`/`partial` 且已写结果；`1` 表示 `failed`（通常仍写带 pending 的 `result.json`）。

## 输入识别（兼容等价键）

- `case_id`/`id`/`task_id`；`output_contract`（JSON Schema、`fields`、`required_fields`、顶层字段映射或字符串 JSON）。
- 论文材料：`/input` 下的 `.pdf/.txt/.md/.tex/.docx/.json/.csv`，或 `case.json` 中 `materials`/`manuscript`/`paper`/`text` 等字段内联正文/文件路径。
- 任务说明：`task.md`；若包含 `output_contract` 的围栏 JSON 块，脚本会兜底读取。

## 输出核心字段

始终包含：

- `case_id`、`status`、`language`、`review_summary`/`summary`、`counts`；
- `claims`、`core_claims`、`claim_evidence_matrix`/`evidence_matrix`；
- `findings`/`logic_issues`、`evidence_checks`、`reasoning_checks`、`cross_section_checks`/`consistency_checks`；
- `coverage`（`check_facets` 五方向 + `review_facets` 六类 + `matrix`/`directions`）；
- `severity_guidelines`、`severity_summary`、`severity_rationales`、`revision_suggestions`；
- `pending_review`、`unchecked`、`uncertainty`、`sources`、`change_records`、`checks`、`review_report`；
- `output_contract`、`contract_fields_applied`。

每条 finding 的 `location` 形如：`file`、`page`、`section`、`paragraph`、`sentence`、`line`、`quote`；每条主张和证据也带定位。契约字段常见别名（`issues`→`findings`、`claim_inventory`→`claims`、`evidence_matrix`→`claim_evidence_matrix`、`consistency_checks`→`cross_section_checks`、`revision_suggestions`→修订建议、`severity_rationales`、`claims_count` 等）会按原字段名镜像到顶层；无法映射字段按声明类型填中性值并进入 `pending_review`/`uncertainty`，状态降为 `partial`。

## 检查与判定摘要

- **主张分类**：`author_claim`（作者对本文结果的断言）、`cited_claim`（有引用标记/转述提示且无第一人称作者断言）、`hypothesis`（假设/条件句/模拟）、`background`（背景陈述）。带 `we found/our results` 的结果句优先作者主张；引用句不按作者因果结论处理。
- **证据支撑**：按主题词重合、结果句、p 值/方向词、参考文献条目匹配；`claim_overreach_null_result`（强主张 vs 无显著差异结果，要求有主题重合）、`claim_no_evidence`（核心作者主张无本文结果/引用证据）、`citation_design_mismatch`（引用条目含 protocol/commentary/pilot/animal/in-vitro 等，却用于试验性/强因果表述）、`citation_claim_mismatch`（上下文主题与引用条目无重合）、`citation_number_missing`/`citation_reference_missing`。
- **推理链**：`reasoning_causal_observational`（观察性设计 + 作者因果动词）、`reasoning_correlation_causal`（关联结果 + 因果结论）、`reasoning_alternative_missing`（强因果结论但全文无混杂/反向因果/替代解释限制）；对转述/假设句不作此判定。
- **跨章节**：`cross_abstract_conclusion_mismatch`（摘要强结论 vs 正文/结论阴性）、`cross_intro_not_delivered`（引言明确承诺的结局在方法/结果中缺失）、`cross_methods_results_timepoint`（时间点/随访时长无交集）、`cross_methods_results_sample`（方法与结果总数不一致）、`cross_table_total_mismatch`（表格分组和≠Total）、`cross_table_text_total_mismatch`（表格 Total 与正文总数不一致）。
- **严重度**：`critical`（直接推翻主结论）、`major`（影响主结论强度或关键可复现性）、`moderate`（局部解释/引用/口径问题，可文本修正）、`minor`、`suggestion`。每条 finding 的 `severity_basis` 记录 `affects_main_conclusion`、`fixable_by_text_revision`、`affects_reproducibility`。

## 文件结构

```text
SKILL.md                         本文件
SUBMISSION.md                    提交说明（好任务/好作品/好效果）
GITHUB_URL.txt                   GitHub 路径与入口声明（两行）
requirements.txt                 依赖说明（脚本仅用标准库，PDF 可选依赖）
scripts/argument_audit.py        唯一运行入口
rules/argument_rules.json        五方向/六类、词表、严重度与缺陷类型
schemas/result.schema.json       输出结构
references/method.md             方法、判定、防误判与失败处理
references/output_contract.md    输出契约适配
examples/minimal/                合成最小示例（非真实论文/正式答案）
tests/self_check.py              9 组合成回归自检
```

## 已知限制

- 不联网检索文献全文；引用支持核查基于输入中的参考文献条目/正文可见信息，不能判断未提供全文的引用是否在语义上完全支持某句；无法确认时标 `pending_review`/`needs_review`，不编造文献内容。
- 扫描 PDF 无文本层不做 OCR；截断文本只审查可见部分，并在 `pending_review` 说明缺失章节。
- 主张/证据抽取依赖句子切分、章节标题、引用标记和主题词；自然语言复杂转述或跨段落同义改写可能漏检，需要人工复核 `claim_evidence_matrix` 与 `pending_review`。
- 不替代同行评审对领域事实、实验设计细节和统计复算的最终判断；脚本给出的是可定位、可复核的逻辑审查初稿。
