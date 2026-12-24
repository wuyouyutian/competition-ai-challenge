# 方法、判定与边界

## 1. 输入与来源索引

`scripts/argument_audit.py` 读取 `case.json`、`task.md` 与 `/input` 下全部可读材料：

- 文本/Markdown/TeX/CSV/TSV 直接解析；
- PDF 依次尝试 PyMuPDF、pdfplumber、pypdf、`pdftotext`；无文本层返回 `unreadable`，不做 OCR、不臆测正文；
- DOCX 解析 `word/document.xml`；
- 材料切分为 block/sentence，句子保留 `file/page/section/paragraph/sentence/line/key`，finding 的 `quote` 只能来自原始句子或表格文本。

`case.json` 若含 `truncated: true`、截断/节选提示，或任务文本说明只提供部分正文，记录 `truncated_material` pending；若标题中出现了多个章节但缺少 Abstract/Methods/Results 中任一项，记录 `missing_section` pending 并使状态为 `partial`。

## 2. 主张抽取与分类

对摘要、引言、结果、讨论、结论的句子逐句分类：

- `hypothesis`：含 hypothesis/hypothesized/aim/suppose/assumed/simulated、中文“假设/预期/设想/如果”，或 `if … would/were` 条件句；条件句不是对实际结果的断言。
- `cited_claim`：有 `[n]`、`(Author, year)`、`et al.`、`previous studies`、`according to` 等引用/转述标记，且没有第一人称作者结果断言。
- `author_claim`：第一人称作者结果/结论句（`we found/show/conclude/our results/…`），或摘要/结论/讨论中无引用标记的强效果/因果表述。
- `background`：其余背景/方法性陈述。

每条 claim 输出 `claim_id`、`claim_type`、`strength`（strong/moderate/cautious/neutral）、`qualifiers`、`section`、`quote`、`location`、`has_citation`、`core`。`core_claims` 是摘要/引言/讨论/结论中的作者主张。

## 3. 主张—证据对照

对每条 claim：

- 在 Results/Discussion/Conclusion/Abstract 中按主题词重合（英文词干近似 + 中文双字）与结果线索句匹配 `same_paper_result` 证据；
- 有引用标记时按编号/作者姓氏匹配 `References` 条目，得到 `cited_reference` 证据；
- 写入 `claim_evidence_matrix`：`evidence`、`support_status`、`support_verdict`。

`support_status` 取值：`same_paper_result`、`cited_reference`、`contradicted_by_results`、`weak_or_association_evidence`、`no_evidence_located`、`citation_missing_reference`、`hypothesis_only`、`background_claim`、`not_checkable`。

### 报告规则

- **结论超出数据** `claim_overreach_null_result`：作者主张 strength strong/moderate，匹配到主题相关的无显著差异/无效应结果句；要求主题词重合，避免把不同结局的阴性结果误当矛盾。严重度 major。
- **核心主张无证据** `claim_no_evidence`：核心作者主张无本文结果句、无引用文献支持；若句中有 limitation/future 提示则跳过。严重度 major，`defect_type=insufficient_evidence`。
- **引用设计不匹配** `citation_design_mismatch`：正文把引用文献用于试验性/强因果表述，而匹配条目含 protocol/commentary/editorial/pilot/feasibility/animal/in-vitro 等标记。严重度 major。
- **引用主题不匹配** `citation_claim_mismatch`：引用条目与句子及其同段主题上下文无实质主题词重合（要求条目有足够内容词、上下文有实质主题词，避免把泛化句误报）；按引用条目给 moderate，并附证据。
- **引用条目缺失**：正文有引用但无 References 表 -> `citation_reference_missing`；数字编号在条目中找不到 -> `citation_number_missing`。

## 4. 推理链检查

- **观察性设计 + 因果动词** `reasoning_causal_observational`：研究设计上下文（Methods/Abstract，排除引用句）出现 cross-sectional/cohort/case-control/observational 等，且作者主张使用 cause/leads to/proves/导致/证明 等因果词；先排除 hypothesis、cited_claim、明确否定因果（cannot infer causation/不构成因果）的句子。严重度 major。
- **关联当因果** `reasoning_correlation_causal`：非试验设计，结果/摘要只报告 associated/correlation/相关，作者结论使用明确因果动词。
- **替代解释未处理** `reasoning_alternative_missing`：存在上述因果强结论，但全文没有 limitation/confounding/residual/reverse causation/alternative explanation 等限制（明确写“no limitations”不算限制）；每个运行最多报一次，避免重复。
- 对转述他人观点、假设句、条件句、明确标注的对照不作作者缺陷判定。

## 5. 章节衔接与前后一致性

- `cross_abstract_conclusion_mismatch`：摘要作者强结论与正文结论/讨论的 null/no significant 句主题重合且方向冲突。
- `cross_intro_not_delivered`：引言出现明确承诺（we examined/assessed/evaluated/tested/本研究考察等）；提取承诺内容词，在 Methods/Results/Discussion/Conclusion 中查找；若存在实质内容词完全缺失则报 moderate，并在 pending/修正建议中说明。泛化词（hypothesis/randomized/trial/study 等）不参与缺失判断。
- `cross_methods_results_timepoint`：Methods 与 Results 的数值时间点/单位集合无交集（如 12 weeks vs 6 weeks）。
- `cross_methods_results_sample`：Methods 与 Results 的显式 actual total N 不一致。
- `cross_table_total_mismatch`：表格分组行数值之和与 Total 行不一致。
- `cross_table_text_total_mismatch`：表格 Total 与 Results 显式总数不一致。
- 所有跨章节 finding 都同时给出两侧句子/表格的定位与 quote。

## 6. 严重度与修改建议

每个 finding 包含：

- `severity`：critical/major/moderate/minor/suggestion；
- `severity_basis`：`affects_main_conclusion`、`fixable_by_text_revision`、`affects_reproducibility`、`rationale`；`severity_rationale` 为同义文本；
- `target_sentence` 与 `suggested_revision`：落到具体句子的修改动作（改哪个词、加什么证据/限制、如何对齐章节），同时写入 `revision_suggestions` 汇总；
- `recommendation`：面向作者的完整可执行建议。

## 7. 覆盖与状态

- `coverage.check_facets`：claim_extraction、evidence_support、reasoning_chain、cross_section_consistency、severity_revision；
- `coverage.review_facets`：fact_check、citation_support、method_design、statistical_reporting、argument_chain、academic_norms；
- `checked_pass` 表示无该 facet 的实质 defect；`issue_found` 表示有 error/norm finding；`insufficient_evidence` 表示仅有证据不足类；`not_checked` 表示无文本或未提取。
- `severity_revision` 检查所有 findings 都有 `severity_basis` 与 `suggested_revision`；干净稿也是 `checked_pass`。
- 状态：可读且无未解决 pending -> `completed`；无可读正文 -> `failed`；扫描不可读但部分可读、截断、缺主要章节、无契约、契约字段无法映射、存在 `needs_review` -> `partial`。状态与 `pending_review`/`uncertainty` 一致，不把缺失内容补成结论。
