---
name: literature-knowledge-graph
description: 从单篇或多篇学术论文中抽取实体与关系，构建可追溯、可查询的知识图谱，输出节点/边 JSON、统计、校验报告、至少 3 个查询结果、可离线打开的交互式 HTML 图谱与静态 SVG。当用户要求从文献构建知识图谱、抽取实体关系、跨篇对齐概念、梳理研究脉络、可视化或查询知识图谱时使用本 Skill。适用于 JSON/JATS 或 PDF/MD/TXT 输入；不适用于无文本、仅凭常识补造概念或把不同论文的同名术语硬性合并的任务。
---

# 文献知识图谱构建（Literature Knowledge Graph）

把论文变成「实体—关系—证据」三元组图，并支持查询。脚本负责输入摄取、候选发现、归一化去重、社区发现、校验、查询与可视化；语义抽取由执行本 Skill 的模型完成。每条节点与关系都带 `source_id`（哪篇论文）、`paragraph_id`（JATS 段落 ID）与原文短引，跨篇合并必须有依据，避免凭空捏造与错误合并。

## 何时使用

- 「根据这篇论文构建知识图谱 / 抽取实体关系 / 画出概念关系图」。
- 多篇文献合并成一张图、跨篇对齐同一概念、梳理研究脉络或因果链。
- 需要查询图谱并给出证据（哪篇、哪段、原文哪句）。

## 输入（本赛题固定为 JSON 语料）

本赛题输入是两篇独立论文的 JSON 语料，不是 PDF：

- `corpus-manifest.json`：各论文 DOI / 作者 / 源哈希 / 许可证，以及 `source_id` 映射。
- `material.json`：两篇正文段落的汇总索引。
- `primary-material.json`：第一篇原文（JATS 段落）。
- `secondary-material.json`：第二篇新增论文（JATS 段落）。
- `secondary-publisher.xml`：仅供核对被线性化的行内公式/上下标。

**根 DOI/title/authors 属于第一篇，不得套到第二篇。** 位置是 JATS 段落 ID，**不是 PDF 页码**；本包无 PDF 页码。

## 工作流

脚本位于 `scripts/`。先读 `references/schema.md`（类型与 JSON 格式）与 `references/extraction_guide.md`（判定规则与跨篇合并规则）。

### 第 0 步：一条命令跑完（推荐）

```bash
python scripts/run_case.py --case /input/case.json --out /app/output --work /app/work
```

它把第 1–6 步串起来：摄取 → 候选 → **自动构图** → 构图 → 校验 → 查询 → 渲染 → 写 `result.json`。

关键在「自动构图」这一步（`scripts/auto_graph.py`）。原来这条链条要求执行模型先手写 `graph_input.json` 才能往下走，没有模型介入时脚本只能停在候选阶段，平台上跑一次什么也拿不到。现在脚本先把**能机械判定的部分**做掉：

| 判定 | 做法 |
|---|---|
| 关系类型 | 谓词按正则映射到 schema 的 14 类（`fabricated via`→使用、`reduced`→降低、`attributed to`→导致…） |
| 实体类型 | 按形态与词表：真化学式（校验元素表）→材料；EBSD/XPS→方法；density/应力→指标；判不准 → 概念 |
| 主宾清洗 | 剥掉尾部 be 动词、冠词、`by 53%` 这类量；代词 it/them 直接丢弃 |
| 别名 | 从原文抽「全称 (缩写)」双向配对，写进 `aliases`，让 `LDED` 能查到全称节点 |
| 跨篇 | **不合并**：同名实体按 `source_id` 各自成节点（skill 的硬规矩） |

判不准的一律丢弃而不是补造：谓词不在映射表、主宾残缺、跨篇关系未确认，都记进
`graph_input.build.dropped`，每条带原因与原句，等人复核。所以图里每一条边都是「脚本敢背书的」，
每条都带 `source_id` / `paragraph_id` / `quote`。

### 第 0.5 步：识别输入与问题边界（手工路径）

读 `/input/case.json` 与 `/input/task.md`，定位上述语料文件（`environment/resources.yaml` 或 `/input/`）。从 `corpus-manifest.json` 确定每篇的 `source_id` 与元数据；确认哪篇是 primary、哪篇是 secondary。

### 第 1 步：摄取语料为分块

```bash
python scripts/ingest_corpus.py --manifest corpus-manifest.json \
  --primary primary-material.json --secondary secondary-material.json \
  -o work/chunks.json
```

产出 `chunks.json`：每个 chunk 带 `id`、`source_id`、`paragraph_id`、`section`、`text`。若输入 JSON 形状特殊导致脚本无法解析，直接读文件，按同样字段手工组装 `chunks.json`。

### 第 2 步：生成候选（启发式，非结论）

```bash
python scripts/extract_candidates.py work/chunks.json -o work/candidates.json
```

候选含实体、关系、数值。**不要直接当图谱**：回原文确认端点、方向与语义。

### 第 3 步：语义抽取（模型完成，可选增强）

> 只跑脚本时这一步由 `auto_graph.py` 代做，产出 `extraction: "pattern"` 的初稿图；
> 模型可以在初稿上补漏、改类型、合并跨篇同义术语，但**不得删掉已有的 `source_id`/`paragraph_id`/`quote`**。

按 `references/schema.md` 与 `references/extraction_guide.md` 写出 `work/graph_input.json`。每个实体/关系必须带 `source_id`、`paragraph_id`、`quote`；跨篇合并写 `merged_from` + `merge_basis`；不得合并的对象写 `conflicts`。

要点：归一化同义表述；方向按语义（被动句反转）；置信度反映证据强弱；同名术语不自动跨篇合并。

### 第 4 步：构建与归一化

```bash
python scripts/build_graph.py work/graph_input.json -o work/graph.json
```

自动完成别名解析、节点合并、悬空/自环关系剔除、去重、置信度与权重、出入度、社区发现，并透传证据字段。检查 `stats` 与 `warnings`。

### 第 5 步：校验

```bash
python scripts/validate_graph.py work/graph.json -o output/图谱校验报告.md --strict
```

FAIL（悬空边、重复节点、空图、缺 `source_id`/`paragraph_id`）必须修复；WARN（无短引、孤立节点、无证据关系、跨篇合并无依据）逐条确认并说明。

### 第 6 步：查询（至少 3 个，必须真实执行）

写查询规格 `work/queries_spec.json`（至少 3 条），例如：

```json
{"queries": [
  {"id":"q1","question":"哪些方法用于制备该合金？","type":"neighborhood","name":"AlCoCrFeNi2.1"},
  {"id":"q2","question":"所有性能指标实体及相互关系？","type":"type_filter","node_type":"性能"},
  {"id":"q3","question":"LDED 与耐腐蚀性之间是否存在证据链？","type":"path","source":"LDED","target":"耐腐蚀性"}
]}
```

```bash
python scripts/query_graph.py work/graph.json --spec work/queries_spec.json -o work/queries.json
```

每条查询返回子图（节点+边）+ 支撑证据（`source_id`/`paragraph_id`/`quote`）+ 无法确定项。查询无结果的，在 `undetermined` 中说明，不得编造路径。

### 第 7 步：可视化交付

```bash
python scripts/render_graph.py work/graph.json -o output/知识图谱.html --svg output/知识图谱.svg
```

HTML 离线自包含：内嵌数据、Canvas 力导向、拖拽、缩放、搜索、类型过滤、点击查看详情与证据。

### 第 8 步：组装结构化结果

```bash
python scripts/make_result.py --skill literature-knowledge-graph --input corpus-manifest.json \
  --main work/main_result.json --evidence work/evidence.json \
  --uncertainty work/uncertainty.json --queries work/queries.json \
  --status success \
  --artifact output/知识图谱.html --artifact output/知识图谱.svg \
  --output output/result.json
```

`main_result.json` 关键键：`nodes[]`、`edges[]`（每条带 evidence + source_id + paragraph_id）、`stats`、`validation`、`queries[]`。证据 locator 用 `source_id` + `paragraph_id`（JATS ID）。

## 资源

- `scripts/ingest_corpus.py`：JSON 语料 → 分块（带 source_id/paragraph_id）。
- `scripts/doc_extract.py`：PDF/MD/TXT → 文本块（JSON 语料的备用通道）。
- `scripts/chunk_text.py`：文本块 → 分块。
- `scripts/extract_candidates.py`：分块 → 实体/关系/数值候选。
- `scripts/auto_graph.py`：**候选 → graph_input**（谓词映射 + 形态规则 + 别名配对 + 丢弃记录），没有模型也能出图。
- `scripts/run_case.py`：**平台入口**，读 `case.json` 一条命令跑完七步并写 `result.json`。
- `scripts/build_graph.py`：确认后的实体关系 → 归一化图谱 JSON。
- `scripts/validate_graph.py`：图谱 → 校验报告。
- `scripts/query_graph.py`：图谱 → 查询子图 + 证据。
- `scripts/render_graph.py`：图谱 → 交互式 HTML + 静态 SVG。
- `scripts/make_result.py`：组装 result.json。
- `references/schema.md`：节点/关系类型、输入格式、跨篇合并与证据字段。
- `references/extraction_guide.md`：抽取规则、跨篇合并、少样本示例、常见错误。

## 交付格式建议

`output/` 下包含 `graph.json`、`知识图谱.html`、`知识图谱.svg`、`图谱校验报告.md`、`queries.json`、`result.json`。汇报时给出节点数、关系数、社区数、合并依据条数、查询命中数与关键枢纽。

## 实际测试

一条命令：

```bash
bash tests/run_test.sh
```

| 环节 | 实测结果 |
|---|---|
| 分步链路（摄取→候选→自动构图→构图→校验→查询→渲染） | 节点 6 / 边 2 / 校验 **0 FAIL** / 查询命中 2/3 |
| 一键入口 `run_case.py` | `case_id` 回填、契约 6 项全部回填、证据 8 条带 locator、状态 `partial` |
| `tests/check_graph.py`（红线测试） | **17/17** |
| 重复运行（同一 work 目录跑两次） | 节点/边/状态完全一致 |
| 产物 | `graph.json`、`图谱校验报告.md`、`知识图谱.html`、`知识图谱.svg`、`queries.json`、`result.json` |

红线测试断言的是「不能出错的地方」：

| 红线 | 断言 |
|---|---|
| 谓词映射 | `fabricated via`→使用、`reduced`→降低；映射表外的谓词不产边 |
| 主宾清洗 | 尾部 be 动词、冠词、`by 53%` 被剥掉；主语是 `it` 时整条丢弃 |
| 类型判定 | `AlCoCrFeNi2.1` 判材料（校验元素表）、`VED` 不误判为化学式、全大写缩写不硬猜成方法 |
| 跨篇 | 同名实体按 `source_id` 各自成节点，不自动合并 |
| 别名 | 全称节点带缩写别名（`LDED` ↔ `laser directed energy deposition`） |
| 证据 | 每条边都有 `source_id` + `paragraph_id` + `quote` |

示例案例的 3 条查询命中 2 条：`LDED` 与 `指标` 类都命中，`LDED → 腐蚀电流密度` 未命中——
因为示例图里的实体名是英文 `corrosion current density`，而查询词是中文。这条不命中是**如实报告**的
（写进 `query_miss`），不是悄悄给个空结果。

## 边界与限制

- 候选为规则启发式，召回有限；语义抽取依赖模型，必须保留证据可追溯。
- **自动构图是「能机械判定的先做掉」，不代替语义判断**：谓词映射只覆盖 schema 列出的 14 类关系与常见英文/中文说法，谓词不在表里就不产边（记进 `dropped`）；断言句里的隐含因果（"A is promising because B"）抽不出来。
- 实体类型按形态与词表判，判不准落到「概念」而不是硬猜；全大写缩写本身不说明类型（LDED 是方法、VED 是指标）。
- 查询是**名称精确匹配**（含 aliases），不做模糊或跨语言匹配：查「 corrosion current density 」，而图里存的是中文「腐蚀电流密度」时查不到，会在 `query_graph` 里报未命中，不会给假结果。
- 跨篇同名术语不自动合并（同一 `FCC` 在两篇里各自成节点）；要合并必须由模型给出 `merged_from` + `merge_basis`。
- 力导向布局为演示用途；大图（>500 节点）建议类型过滤或分层。
- 不提供图像像素、补充附件、底层临床/实验数据时，不推断其中数值；未报告与源内冲突写入 `uncertainty`。

## 异常处理

- **语料无法解析**：`ingest_corpus.py` 会给出明确错误；改为手工读 JSON 并按字段组装 `chunks.json`。
- **候选为空**：检查分块是否正确；材料确无实体则 `run_status=undetermined`，不编造节点。
- **悬空边/非法类型**：`build_graph.py` 剔除并记 warnings；校验报告列明。
- **查询无结果**：在 `undetermined` 说明，不编造路径。
- **同名术语跨篇出现**：不自动合并；缺依据则保持两个节点并记录 `conflicts`。

## 平台交付契约

- Python 3.9+，仅标准库；PDF 备用通道按 `pdftotext` → `workbuddy-pdf` → `pypdf` 尝试，平台 `pdf-text-tool`/`ocr-tool` 优先。
- 每个案例写入 `output/result.json`，采用平台统一外层结构（schema_version 1.0、run_status、main_result、evidence、uncertainty、artifacts）。
- 位置一律用 JATS `paragraph_id`，不称 PDF 页码。
- `examples/` 含最小调用示例（示意，非平台正式案例）。
