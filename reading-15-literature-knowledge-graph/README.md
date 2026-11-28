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

```bash
SK=literature-knowledge-graph
python $SK/scripts/ingest_corpus.py --manifest corpus-manifest.json \
  --primary primary-material.json --secondary secondary-material.json -o work/chunks.json
python $SK/scripts/extract_candidates.py work/chunks.json -o work/candidates.json
# 模型按 references/schema.md 写 work/graph_input.json（带 source_id/paragraph_id/quote）
python $SK/scripts/build_graph.py work/graph_input.json -o work/graph.json
python $SK/scripts/validate_graph.py work/graph.json -o output/图谱校验报告.md --strict
python $SK/scripts/query_graph.py work/graph.json --spec work/queries_spec.json -o work/queries.json
python $SK/scripts/render_graph.py work/graph.json -o output/知识图谱.html --svg output/知识图谱.svg
python $SK/scripts/make_result.py --skill literature-knowledge-graph --input corpus-manifest.json \
  --main work/main_result.json --evidence work/evidence.json --uncertainty work/uncertainty.json \
  --queries work/queries.json --status success \
  --artifact output/知识图谱.html --output output/result.json
```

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
