# 实体关系抽取指南（模型执行）

## 1. 抽取顺序

1. 读 `chunks.json`：每个 chunk 带 `source_id`（哪篇论文）与 `paragraph_id`（JATS 段落 ID）。
2. 读 `candidates.json` 的实体/关系/数值候选——它们是**提示而非结论**。
3. 回看原文逐条确认候选是否真实、端点是否明确、方向是否正确。
4. 补充候选遗漏但原文明确存在的实体与关系，尤其跨句因果链。
5. 按 `schema.md` 归一化为 `graph_input.json`，每个实体/关系带上 `source_id` + `paragraph_id` + `quote`。

## 2. 判定规则

- **实体**：论文中反复出现且承载信息的名词性成分。忽略泛词（sample、result、study、paper、effect）、章节标题、图表编号。
- **关系**：必须能在原文中找到动词或明确因果词。相关不等于因果；`suggesting` 类证据置信度 0.6–0.75。
- **端点**：必须是已归一化实体名；候选端点若是一整句，截取核心名词短语。
- **方向**：主动句 `A promotes B` → A→B；被动句 `B was improved by A` → A→B。
- **别名**：同一对象的不同写法用 `aliases` 合并，并在 `merge_basis` 说明依据。
- **数值**：带数值的指标写进节点 `description`，如「腐蚀电流密度：1.35 × 10⁻⁷ A·cm⁻²」，并按 `source_id` 区分，不得跨篇合并数值。

## 3. 跨篇合并（两篇独立论文，重点）

- 先确定 `corpus-manifest.json` 中每篇的 `source_id`；根 DOI/title/authors 属于**第一篇**，不得套到第二篇。
- **同一通用术语不自动合并**：两篇都出现 "FCC phase"，不代表同一材料/样品，除非原文显式指同一实例。无依据 → 保持两个节点，各带各自 `source_id`。
- **合并依据**：只有「缩写↔全称」「同一 DOI/样品」「原文显式指代同一对象」时才能合并；依据写入 `merge_basis`，被合并表述写入 `merged_from`。
- **不得合并的冲突/不同对象**：用 `conflicts` 记录，保留双方节点。
- **同篇多格式不是跨篇证据**：同一篇的 JSON 与 Markdown 只算一个来源，不能据此宣称「两篇印证」。

## 4. 位置与证据

- locator 用 `source_id` + `paragraph_id`（JATS ID），**不是 PDF 页码**；本包无 PDF 页码。
- 每条节点/边保留 `quote`（原文短引），便于评审回查。
- 未报告与源内冲突明确保留，写进 `uncertainty`，不要推断底层数值（无图像像素/补充附件/实验数据）。

## 5. 少样本示例

原文（doc1, p0003）：
> Increasing the volumetric energy density (VED) promoted a higher FCC phase fraction.

抽取：

```json
{"entities": [
  {"name":"体积能量密度","type":"指标","aliases":["VED","volumetric energy density"],
   "source_id":"doc1","paragraph_id":"p0003","quote":"volumetric energy density (VED)"},
  {"name":"FCC 相分数","type":"指标","aliases":["FCC phase fraction"],
   "source_id":"doc1","paragraph_id":"p0003","quote":"FCC phase fraction"}
], "relations":[
  {"source":"体积能量密度","target":"FCC 相分数","type":"提升","confidence":0.95,
   "evidence":"Increasing the volumetric energy density (VED) promoted a higher FCC phase fraction",
   "source_id":"doc1","paragraph_id":"p0003","quote":"Increasing the VED promoted a higher FCC phase fraction"}
]}
```

## 6. 常见错误

- 把「本文研究了 A 和 B」抽成 A→B 关系（并列，不是关系）。
- 把 `Fig. 3` / `Table 2` 当成实体。
- 关系端点用代词（it/they/this）未回指具体实体。
- 置信度全部填 1.0，不反映证据强弱。
- 把两篇论文的同名术语硬合并成同一节点，却不写 `merge_basis`。
- 用「第 1 页」当证据位置（本包无 PDF 页码）。
