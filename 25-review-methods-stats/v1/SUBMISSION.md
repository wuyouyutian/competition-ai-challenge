# S07 提交说明｜研究方法与统计审查

提交目录：`25-review-methods-stats/v1`（本地 `challenge-9e7302fd/submission-v1/`）。
入口：`scripts/review_audit.py`；Skill 说明：`SKILL.md`；GitHub 路径声明：`GITHUB_URL.txt`。

## 好任务

题目要求对研究方法与统计稿件做可复核审查，而不是生成空泛评语：五个检查面（研究设计、变量定义、统计方法、样本量与检验效能、结果报告）与六个审查面（事实核验、引用支持、方法设计、统计报告、论证链、学术规范）需要落到原文位置、缺陷类型、严重度、证据与可执行修改建议，并区分 `error`、`insufficient_evidence`、`norm_issue`、`suggestion` 与 `pending_review`。同时，题目明确要求不得依据错误标签补造数据、不得强行给干净稿件安插缺陷，且每个案件可能带有不同的 `output_contract` 与材料形态。

本提交把任务拆成可复用组件：

- `SKILL.md` 明确 DeepSeek Harness 的读取、执行与交付流程（读取 `/input/case.json` 与 `/input/task.md`，执行 `python3 scripts/review_audit.py ...`，写出 `/app/output/result.json`）。
- `scripts/review_audit.py` 完成材料解析、原文定位、规则审查、数值一致性核验、引用结构检查与契约字段镜像。
- `rules/review_rules.json` 保存中英文词表、五/六面定义、严重度/缺陷类型与缺项规则，便于迁移到其他同类审查任务。
- `schemas/`、`references/` 与 `examples/` 说明结果字段、契约适配与边界；`tests/self_check.py` 提供可重复的合成样例回归。

## 好作品

### 结构

```text
SKILL.md
SUBMISSION.md
GITHUB_URL.txt
requirements.txt
scripts/review_audit.py
rules/review_rules.json
schemas/result.schema.json
references/method.md
references/output_contract.md
examples/minimal/{README.md,case.json,task.md,manuscript.md,result.example.json}
tests/self_check.py
```

全部为 UTF-8 文本文件；无二进制、无符号链接、无凭据，文件数与体积满足 ≤50 个/≤500KB 每文件/≤2MB 总量。

### 关键实现

- **原文证据锚定**：每条 finding 带 `location`（文件、页码、章节、段落、句子、行、表格 ID）与精确 `quote`；`checks.all_finding_quotes_in_sources` 会二次核对引文是否存在于源材料。
- **五/六面覆盖**：每个 finding 同时归入一个检查面和一个审查面；覆盖矩阵对未发现问题的面输出 `checked_pass`，材料不可读输出 `not_checked`，待复核事项单列。
- **确定性数值核验**：百分比与分数、总样本量跨段一致性、表格合计行、置信区间倒置、无效 p 值等只在数值可从原文抽出时判错，否则归为 `insufficient_evidence`。
- **设计/论证规则**：随机试验的对照、随机化方法、盲法、主要终点、注册、样本量/效能；观察性研究的混杂、随访、因果措辞；缺失值、截断值、分类结局与模型匹配；多重比较、检验前提、统计软件、效应量/CI、统计量/自由度。
- **学术规范**：伦理/知情同意、资助/利益冲突、数据可用性、报告规范、局限性、文献引用结构。
- **契约适配**：支持 JSON Schema、`fields`、`required_fields`、顶层字段映射及字符串 JSON；收集到的字段名全部在 `result.json` 顶层镜像，缺失字段按声明类型填中性值并记录。
- **诚实降级**：扫描件/无文本层 PDF 不进行 OCR 或臆测正文，写入 `unreadable_material` 与 `pending_review`；无正文时 `status=failed`，部分材料不可读时 `status=partial`；无 `output_contract` 时 `status=partial` 并记录 `contract_absent`。
- **可复现**：无网络、无时间戳、无随机数；输入扫描顺序固定，finding 排序固定；两次运行输出逐字节一致。

### 验证（全部为合成样例）

在本地 Python 3.12 环境运行 `python3 tests/self_check.py`，8 组检查全部通过：

1. **干净合规合成稿**：`findings=[]`，五个检查面与六个审查面全部 `checked_pass`，无硬凑缺陷。
2. **含已知缺陷合成稿**：检测到 16 类以上预期缺陷（含数值矛盾、p 值/CI 错误、表格合计错误、样本量不一致、伦理缺失、因果过度表述、二分类结局与 t 检验不匹配、多重比较未校正、截断值缺失等），所有 finding 均有原文位置且引文核对通过。
3. **扫描/无文本层 PDF**：`status=failed`（无其他可读正文时），`findings=[]`，`pending_review` 含 `unreadable_material`，覆盖矩阵为 `not_checked`。
4. **缺失 `output_contract`/契约字段不可映射**：`status=partial`，分别记录 `contract_absent` 与 `contract_field_unresolved`，仍对可读正文执行审查。
5. **不同契约形态**：JSON 字符串 Schema、顶层字段映射、`required_fields`、`fields` 四种形态均正确镜像字段；未知契约字段按声明类型填中性值，并列入 `pending_review`，状态降为 `partial`。
6. **确定性**：同一输入两次运行 `result.json` 逐字节相同。
7. **文本层 PDF**：通过 `pypdf` 成功提取，干净 PDF 覆盖通过。
8. **包约束**：≤50 文件、每文件 ≤500KB、总量 ≤2MB、无符号链接、全部文本扩展名。

未使用官方 S07 隐藏/公开数据集做线上验证；自检材料均为脚本生成的合成内容，不代表真实论文或真实统计结果。

## 好效果

### 评分项对应

- **实际效果（40）**：完成度——输入/字段/输出契约闭环，扫描与缺字段有诚实状态；正确性——数值、引用结构、设计缺项、论证链等规则均带原文证据；完整性——五个检查面与六个审查面全部有覆盖记录；可核验性——`location`、`quote`、`evidence`、`checks` 可逐条回查。
- **使用增益（25）**：质量——面向方法学/统计审查的规则词表与缺陷类型分层；效率——离线脚本秒级完成，不消耗模型调用；增益可验证——`tests/self_check.py` 可复跑并断言关键行为。
- **创新增益（15）**：新增能力——把方法学审查的“检查面 × 审查面 × 证据位置 × 可执行修改”做成确定性流水线；方法改进——数值一致性、表格合计、引用-条目对应等可计算检查与规则缺项检查结合；创新证据——合成正/负/异常样例回归。
- **可靠体验（10）**：调用易用——单一命令入口与明确 Skill 指令；稳定性——无网络/无随机/确定性输出；异常处理——不可读材料、缺失契约、未知字段与部分结果均有状态和 `pending_review`。
- **生态贡献（10）**：文档——`SKILL.md`、`references/`、`SUBMISSION.md`；可复用——中英文规则词表与契约适配器可直接迁移；分享价值——最小示例与自检脚本可独立运行。
- **GitHub（5）**：按题目要求提供 `GITHUB_URL.txt` 两行声明，入口为 `SKILL.md`。

### 适用边界

脚本能核对结构、报告完整性、内部数值一致性与引用-条目对应；不能替代领域专家对统计模型适当性、原始数据重分析或引文全文支持度的判断。扫描件若需实际审查，应先提供 OCR 文本或文本版 PDF；没有全文数据库时不会声称已核对引文内容。
