# 结构化笔记 Schema

本规范定义「文献总结与结构化笔记」的笔记字段。总结分两级（`tldr` 速览 / `structured` 结构化），每条结论必须带 `evidence`（原文证据）与 `locator`（定位），无法判断的内容写入 `uncertainty` 而非事实。

## 笔记顶层结构

```json
{
  "meta": { ... },           // 文献元数据
  "tldr": { ... },           // 一句话速览 + 关键结论列表
  "structured": { ... },     // 结构化笔记主体
  "relations": [ ... ],      // 关键概念/因果/比较关系
  "glossary": { ... }        // 术语表（可选）
}
```

## meta 元数据

| 键 | 说明 | 缺失处理 |
|---|---|---|
| `title` | 论文标题 | 提取失败 → `unknown` 并写入 uncertainty |
| `authors` | 作者列表 | 同上 |
| `venue` | 期刊/会议/预印本 + 卷期页 | 同上 |
| `year` | 年份 | 同上 |
| `doi` / `arxiv` | 标识（可空） | 空即可 |
| `domain` | 领域标签 | 由模型判断 |

## tldr 速览

- `one_liner`：一句核心贡献（≤ 60 字）。
- `key_findings[]`：3–6 条最关键结论，每条含 `claim` 与 `locator`。

## structured 结构化主体（核心）

| 键 | 内容 | 证据要求 |
|---|---|---|
| `research_question` | 研究问题 / 目标 | 引言定位 |
| `method` | 方法（材料、工艺、实验、模型、数据集） | 方法章节定位 |
| `findings` | 关键发现，逐条带数值与指标 | 每条带 evidence + locator |
| `metrics` | 数值指标表（量名、数值、单位、条件） | 定位到表格/图/段落 |
| `figures_tables` | 图/表清单（编号、标题、关键内容） | 定位到 figure/table |
| `contributions` | 论文自述贡献 | 定位到结论/摘要 |
| `limitations` | 局限、未解决、未来工作 | 定位到讨论/结论 |
| `open_questions` | 留给读者的开放问题 | 可标注为推断 |

### metrics 条目

```json
{"name": "腐蚀电流密度", "value": "-53%", "unit": "相对基准", "condition": "Nb 微合金化后", "locator": {"chunk": "c004", "field": "table"}}
```

数值必须保留原文数字与单位，不四舍五入、不换算除非注明。

## provenance 字段来源（抽取式填写的凭据）

`scripts/draft_fields.py` 填字段时，每个字段在 `provenance` 里留一条记录：

```json
"provenance": {
  "method": {
    "extraction": "sentence-select",
    "degraded": false,
    "note": "字段内容是原文句子的直接摘录，未经改写",
    "quotes": [
      {"quote": "Electrochemical tests were carried out in artificial seawater …",
       "chunk": "c003", "page": 3, "section": "2. Materials and methods"}
    ]
  }
}
```

| 键 | 含义 |
|---|---|
| `extraction` | `sentence-select`（原文选句）/ `regex`（数值正则）/ `caption-pattern`（题注模式）/ `none`（没抽到） |
| `degraded` | `true` 表示章节标题没识别出来，退化为全文检索，字段内容需人工复核 |
| `quotes[]` | 每句的原文、块号、页码、所在章节；`quote` 必须是原文子串 |

`field_coverage` 给一张总表：哪个字段抽到几句、来自哪几页、是否退化。这张表就是"笔记有多少是真从原文来的"的直接证据。

**红线**：`quotes[].quote` 必须能在对应 chunk 的 `text` 里逐字找到（允许去掉 `[12]` 这类引用标记）。找不到即视为失败——`tests/check_fields.py` 会逐句比对。

## relations 关系

复用知识图谱的「实体—关系—证据」三要素，但更轻量：

```json
{"subject": "Nb 微合金化", "predicate": "降低", "object": "腐蚀电流密度", "evidence": "…原文…", "source_chunk": "c004"}
```

## 总结分级

- **L1 速览（tldr）**：一句话 + 关键结论，适合快速判断是否细读。
- **L2 结构化笔记（structured）**：完整字段，适合归档与引用。
- **L3 精读笔记（可选）**：含公式推导、逐图解读、批判性评价；按需追加，不默认生成。

## 证据与不确定性红线

1. 每条 `findings`、`metrics`、`relations` 必须有 `evidence` + `locator`，能回到原文。
   抽取式填写的字段另有 `provenance.<字段>.quotes[]` 作为逐句凭据。
2. 无法确认的推断、猜测、跨文献外推，一律写入 `uncertainty`，**不得写成事实**。
3. 材料缺失（如没有 DOI、缺图）→ 对应字段标 `unknown` 或留空，并在 `uncertainty.unreported` 说明，不得臆造。
4. 总结不改变数值、单位、结论强度词（`slightly`/`significantly` 等）。

## 输出物

- `结构化笔记.md`：Markdown 笔记（含 tldr + 结构化字段 + 证据脚注）。
- `结构化笔记.html`：可离线打开的交互笔记（可折叠字段、证据高亮、指标表）。
- `notes.json`：程序可读的结构化数据（上述 schema）。
- `笔记校验报告.md`：覆盖率、证据完整性、一致性检查结果。
- `result.json`：平台统一结构化结果（见 `references/result_schema.md`）。
