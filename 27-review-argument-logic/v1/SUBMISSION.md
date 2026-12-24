# 提交说明｜论文逻辑与论证审查

提交目录：`27-review-argument-logic/v1`（本地 `challenge-16d4414d/submission-v1/`）。
入口：`scripts/argument_audit.py`；说明：`SKILL.md`；GitHub 声明：`GITHUB_URL.txt`。

## 好任务

论文通顺、数据齐全、引用格式规范，仍然可能在“主张—证据—推理—章节衔接”之间断裂：结论强度超过数据、引用文献并不支持所引句子、观察性关联被写成因果、引言承诺的结局在结果中没有交付、摘要与正文结论方向相反、方法口径与结果口径不一致。现有 Agent 常见的失败是把审查写成泛泛读后感、定位只到章节、把有意设置的对照/明确假设/转述他人观点误报为缺陷、严重度全填“中”、建议不可执行，或在扫描/截断文本上凭空补结论。

本题要求对固定科研材料完成可复核的逻辑审查。本提交围绕五个方向组织输出：

1. 论点与主张抽取：区分作者主张、引用他人观点、假设情形与背景陈述，记录限定条件；
2. 证据支撑核查：主张逐条对照本文结果与所引文献，识别结论超出数据、引用不支持观点；
3. 推理链完整性：观察性/关联性证据与因果措辞、替代解释未处理；
4. 章节衔接与前后一致性：引言承诺是否交付、方法—结果时间点/样本量口径、摘要—正文结论、表格合计与正文；
5. 严重度与修改建议：严重度依据和落到具体句子的可执行修改。

## 好作品

### 目录结构

```text
SKILL.md
SUBMISSION.md
GITHUB_URL.txt
requirements.txt
scripts/argument_audit.py
rules/argument_rules.json
schemas/result.schema.json
references/method.md
references/output_contract.md
examples/minimal/{README.md,case.json,task.md,manuscript.md,result.example.json}
tests/self_check.py
```

全部为 UTF-8 文本，无二进制、无符号链接、无凭据；≤50 文件、每文件 ≤500KB、总量 ≤2MB。

### 关键流程

1. **输入解析**：读取 `/input/case.json`、`task.md` 与材料；PDF 依次尝试 PyMuPDF、pdfplumber、pypdf、`pdftotext`；DOCX 用标准库解析 XML；无文本层扫描件标记 `unreadable`；截断/缺章记录 `pending_review`。
2. **逐句来源索引**：文本切分为 block/sentence，每句保留文件、页码、章节、段落、句号、行号与稳定 key；finding 的 `quote` 必须是对应句/表格原文。
3. **主张清单**：对摘要/引言/结果/讨论/结论逐句分类为 `author_claim`、`cited_claim`、`hypothesis`、`background`；记录 `strength`、`qualifiers`、`core`、`has_citation`、`citation_markers`，输出 `claims` 与 `core_claims`。
4. **主张—证据矩阵**：为每条主张匹配本文 Results 证据句与/或 References 条目；输出 `support_status`（same_paper_result/contradicted_by_results/weak_or_association_evidence/no_evidence_located/cited_reference/hypothesis_only/background_claim/not_checkable）及证据定位。
5. **五方向检查**：
   - 证据：`claim_overreach_null_result`、`claim_no_evidence`、`citation_design_mismatch`、`citation_claim_mismatch`、`citation_number_missing`、`citation_reference_missing`；
   - 推理：`reasoning_causal_observational`、`reasoning_correlation_causal`、`reasoning_alternative_missing`；
   - 跨章节：`cross_abstract_conclusion_mismatch`、`cross_intro_not_delivered`、`cross_methods_results_timepoint`、`cross_methods_results_sample`、`cross_table_total_mismatch`、`cross_table_text_total_mismatch`。
6. **防误判守卫**：引用他人观点不按作者主张/因果结论处理；假设、条件句、模拟不作实际结果断言；明确标注的对照/安慰剂/比较组不报缺陷；主题不重合不硬判“结果矛盾”；转述句不判“自相矛盾”；干净稿不硬凑 finding。
7. **严重度与建议**：每条 finding 带 `severity`、`severity_basis`（影响主结论/可文本修正/影响可复现性）、`target_sentence`、`suggested_revision`、`recommendation`，汇总为 `severity_rationales` 与 `revision_suggestions`。
8. **输出契约**：支持 JSON Schema、`fields`、`required_fields`、顶层字段映射、字符串 JSON；全部 `output_contract` 字段名镜像到顶层；常见别名（`issues`、`claim_inventory`、`evidence_matrix`、`consistency_checks`、`severity_rationales`、`revision_suggestions`、`claims_count` 等）按原字段名输出；无法映射字段填中性值并进入 `pending_review`，状态 `partial`。

### 输出核心字段

`case_id`、`status`、`language`、`review_summary`、`counts`、`claims`/`core_claims`、`claim_evidence_matrix`、`findings`/`logic_issues`、`evidence_checks`、`reasoning_checks`、`cross_section_checks`/`consistency_checks`、`coverage`、`severity_guidelines`、`severity_summary`、`severity_rationales`、`revision_suggestions`、`pending_review`、`unchecked`、`uncertainty`、`sources`、`change_records`、`checks`、`review_report`、`output_contract`。

## 好效果

### 本地自检（全部为合成样例）

运行 `python3 tests/self_check.py`，9 组全部通过：

1. **干净稿**：`findings=[]`，五方向 coverage 全部 `checked_pass`，`claims`/`core_claims`/`claim_evidence_matrix` 完整，作者主张有结果支撑，引用观点与假设被正确区分。
2. **防误判反例**：观察性论文中的引用他人因果观点、明确假设、条件句与对照设置不产生 finding；缺 `output_contract` 时返回 `partial` + `contract_absent` pending。
3. **缺陷稿**：同时检出结论超出阴性结果、引用设计不匹配、引用主题不匹配、观察性因果措辞、替代解释缺失、摘要—结论不一致、引言承诺未交付、方法—结果时间点/样本量不一致、表格 Total 与行和/正文不一致；每条带原句定位、严重度依据与句子级修改建议。
4. **截断/缺章节**：返回 `partial`，pending 含 `truncated_material`、`missing_section`。
5. **扫描件/无文本 PDF**：返回 `failed`/`partial`，pending 含 `unreadable_material`，不生成虚构 finding。
6. **不同 `output_contract` 形态**：`required_fields`、JSON 字符串 Schema、`properties`/`required`、`fields` 映射均正确镜像。
7. **确定性**：同一输入两次运行 `result.json` 逐字节一致。
8. **来源与定位**：材料记录 hash/解析状态；每条 finding 的 `quote` 能在解析后的句子/表格 span 中找到。
9. **包约束**：≤50 文件、每文件 ≤500KB、总量 ≤2MB、无符号链接、全部文本扩展名。

### 评分项对应

- **实际效果（40）**：逐条 finding 有原句/章节/行号定位，覆盖五个方向与六类 review facets；干净稿零 finding；防误判守卫显式覆盖。
- **使用增益（25）**：输入一次命令输出主张清单、证据矩阵、finding、severity 依据和修订建议；减少人工通读、逐句定位和重写建议的返工。
- **创新增益（15）**：主张分类（作者/引用/假设/背景）→ 证据对齐 → 推理链守卫 → 跨章节检查 → 严重度分级与句子级建议形成可复核流水线。
- **可靠体验（10）**：无网络/无随机/重复一致；扫描件、截断、缺章节、缺契约分别处理；输出契约字段映射可检查。
- **生态贡献（10）**：`SKILL.md`、规则词表、Schema、方法说明、最小示例、自检脚本与输出契约文档可直接复用。
- **GitHub（5）**：`GITHUB_URL.txt` 两行声明。

### 边界

未使用官方隐藏案例做线上运行；以上均为脚本生成的合成样例，不代表真实论文、真实引用或平台正式评估结果。脚本不做文献全文联网检索、不做 OCR、不做统计量复算；无法确认的内容进入 `pending_review`/`needs_review`，不伪造引用、证据或评分。
