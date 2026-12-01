# 总结与笔记撰写指南

把「读几十页文献 → 整理笔记」固化为可复核的步骤。原则：**先提取候选，再由模型确认成结构化笔记，最后校验**。脚本负责确定性步骤，语义判断由执行 Skill 的模型完成。

## 1. 提取候选（脚本）

`extract_summary.py` 从 `chunks.json` 中规则化抽取候选，供模型确认：

- **元数据候选**：标题、作者、期刊、年份、DOI。
- **指标候选**：数值 + 单位 + 上下文（如 `53%`、`0.5 M H2SO4`）。
- **图表候选**：`Fig.`/`Table` 题注。
- **关系候选**：因果关系、比较、组成等（与知识图谱 Skill 同源思路，但输出轻量）。

候选只是线索，不是结论。模型必须回到原文确认后再写入笔记。

## 2. 确认并组织（模型）

按 `references/schema.md` 填写：

1. **meta**：核对标题、作者、期刊、年份、DOI；缺失标 `unknown`。
2. **tldr**：写一句话核心贡献 + 3–6 条关键结论，每条给 `locator`。
3. **structured**：从候选里挑出 research_question、method、findings、metrics、figures_tables、contributions、limitations、open_questions。
4. **relations**：只保留有原文证据支撑的关系。
5. **glossary**：术语表（可选，与翻译 Skill 术语库思路一致）。

## 3. 写作要点

- **忠实**：不改变数值、单位、结论强度词；指标写原文数字。
- **可回溯**：每条结论带 `evidence`（原文短句）与 `locator`（chunk/段落/图/表）。
- **分级**：默认产出 L1 速览 + L2 结构化笔记；L3 精读笔记按需。
- **不臆造**：无法确认的写 `uncertainty`；材料缺失写 `unknown`/留空并在 `unreported` 说明。
- **语言**：跟随原文主导语言；中英混排时术语保持原文或按术语表统一。

## 4. 校验（脚本）

`validate_notes.py` 检查：

- **覆盖率**：structured 必填字段是否齐备。
- **证据完整性**：每条 findings/metrics/relations 是否带 evidence + locator。
- **一致性**：meta 年份与正文是否冲突、指标数值是否可回到原文。
- **红线**：有没有把 uncertainty 写成事实（检查 claim 是否含推断词）。

FAIL 必须回补，WARN 逐条说明取舍。

## 5. 装配（脚本）

`build_notes.py` 把 `notes.json` 装配为：

- `结构化笔记.md`（tldr + 结构化字段 + 证据脚注）
- `结构化笔记.html`（可折叠字段、证据高亮、指标表，离线可用）

## 6. 自检清单

- [ ] 每条关键结论都能定位回原文
- [ ] 数值/单位与原文一致
- [ ] 未确认项进了 uncertainty，而非正文
- [ ] 元数据缺失项标了 unknown
- [ ] 校验报告 0 FAIL
