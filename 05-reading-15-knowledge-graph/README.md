# 文献知识图谱构建 Skill（Literature Knowledge Graph）

## 解决了什么问题

普通「实体关系抽取」常给出无证据、无归一化、不可查询的名词堆。本 Skill 把候选发现（规则）与语义确认（模型）分开；每个节点与关系都带 `source_id`（哪篇论文）、`paragraph_id`（JATS 段落 ID）与原文短引；跨篇只按明确依据合并、冲突显式保留；并提供查询能力与离线可视化。

## 输入输出

| 项目 | 说明 |
|---|---|
| 输入 | 两篇论文的 JSON 语料（`corpus-manifest.json`、`primary-material.json`、`secondary-material.json`）；备用支持 PDF/MD/TXT |
| 中间产物 | `chunks.json`、`candidates.json`、`graph_input.json`、`graph.json`、`queries.json` |
| 输出 | `graph.json`、`知识图谱.html`、`知识图谱.svg`、`图谱校验报告.md`、`result.json`（含至少 3 个查询结果） |

## 使用方法

平台案例一条命令（读 `case.json`、跑完整链路、写 `result.json`）：

```bash
python scripts/run_case.py --case /input/case.json --out /app/output --work /app/work
```

等价的分步路径（调试或想换模型抽取时用）：

```bash
python scripts/ingest_corpus.py --manifest examples/corpus-manifest.json \
  --primary examples/primary-material.json --secondary examples/secondary-material.json \
  -o work/chunks.json
python scripts/extract_candidates.py work/chunks.json -o work/candidates.json
python scripts/auto_graph.py work/candidates.json -o work/graph_input.json --chunks work/chunks.json
python scripts/build_graph.py work/graph_input.json -o work/graph.json
python scripts/validate_graph.py work/graph.json -o output/图谱校验报告.md --json work/validation.json
python scripts/query_graph.py work/graph.json --spec examples/queries_spec.json -o work/queries.json
python scripts/render_graph.py work/graph.json -o output/知识图谱.html --svg output/知识图谱.svg
```

第 3 步是这一版的关键：`auto_graph.py` 把「能机械判定的部分」先做掉，所以**没有模型介入也能出图**。

| 判定 | 做法 |
|---|---|
| 关系类型 | 谓词按正则映射到 schema 的 14 类：`fabricated via`→使用、`reduced`→降低、`attributed to`→导致 |
| 实体类型 | 形态 + 词表：真化学式（逐个校验元素表）→材料；EBSD/XPS→方法；density/应力→指标；判不准→概念 |
| 主宾清洗 | 剥掉尾部 be 动词、冠词、`by 53%`；主语是 `it/them` 时整条丢弃 |
| 别名 | 从原文抽「全称 (缩写)」双向配对（`LDED` ↔ `laser directed energy deposition`） |
| 跨篇 | 不合并，同名实体按 `source_id` 各自成节点 |

判不准的一律丢弃而不是补造：谓词不在映射表、主宾残缺、跨篇关系未确认，都记进
`graph_input.build.dropped`（带原因与原句）等人复核。

## 实际测试

```bash
bash tests/run_test.sh
```

| 环节 | 实测 |
|---|---|
| 分步链路 | 节点 6 / 边 2 / 校验 **0 FAIL** / 查询命中 2/3 |
| 一键入口 | `case_id` 回填、契约 6 项全填、证据 8 条带 locator、状态 `partial` |
| `tests/check_graph.py` | **17/17**（谓词映射 / 丢弃规则 / 跨篇不合并 / 别名 / 证据齐备） |
| 重复运行 | 两次节点、边、状态完全一致 |

示例第 3 条查询（`LDED → 腐蚀电流密度`）未命中，因为示例图里存的是英文实体名
`corrosion current density`；这条**如实记 `query_miss`**，不返回空结果冒充成功。

## 关键设计

- **来源可回查**：位置用 JATS `paragraph_id`（本包无 PDF 页码），每个节点/边带 `source_id` + 原文短引。
- **跨篇只凭证据合并**：同名术语不自动合并；合并写 `merge_basis`，不合并写 `conflicts`；不把不同论文的数值合成一个结论。
- **查询有证据**：`query_graph.py` 支持邻域、类型过滤、路径三类查询，返回子图 + 证据 + 无法确定项。

## 边界与限制

- 候选为启发式；最终语义抽取与去重依赖执行模型，评审应检查 `evidence`/`quote` 字段。
- 超过 500 节点建议类型过滤或分层展示。
- 无图像像素/补充附件/实验数据时不推断数值。

## 平台交付契约

- Python 3.9+，仅标准库；PDF 备用通道 `pdftotext` → `workbuddy-pdf` → `pypdf`。
- 每个案例写 `output/result.json`（schema_version 1.0、run_status、main_result、evidence、uncertainty、artifacts）。
- `examples/` 含最小调用示例（示意，非平台正式案例结果）。
