# 最小调用示例（示意，非平台正式案例）

本目录是**示意输入与调用方式**，用于说明接口和完整流程；内容与输出均为示例，不是平台正式案例结果。平台会用固定的 3 个案例另行运行 Skill。

## 输入

- `corpus-manifest.json`：两篇示意论文的 source_id / DOI / 作者 / 许可证。
- `primary-material.json`：第一篇（doc1）的 JATS 段落。
- `secondary-material.json`：第二篇（doc2）的 JATS 段落（同样出现 FCC phase，演示「同名术语不自动合并」）。
- `queries_spec.json`：3 条示意查询。

## 调用（在 Skill 根目录执行）

```bash
SK=.
mkdir -p work output
python $SK/scripts/ingest_corpus.py --manifest examples/corpus-manifest.json \
  --primary examples/primary-material.json --secondary examples/secondary-material.json \
  -o work/chunks.json
python $SK/scripts/extract_candidates.py work/chunks.json -o work/candidates.json
# 由执行 Skill 的模型按 references/schema.md 写 work/graph_input.json（带 source_id/paragraph_id/quote）
python $SK/scripts/build_graph.py work/graph_input.json -o work/graph.json
python $SK/scripts/validate_graph.py work/graph.json -o output/图谱校验报告.md --strict
python $SK/scripts/query_graph.py work/graph.json --spec examples/queries_spec.json -o work/queries.json
python $SK/scripts/render_graph.py work/graph.json -o output/知识图谱.html --svg output/知识图谱.svg
```

最后由模型填写 `work/main_result.json`、`work/evidence.json`、`work/uncertainty.json`，封装结构化结果：

```bash
python $SK/scripts/make_result.py --skill literature-knowledge-graph --input examples/corpus-manifest.json \
  --main work/main_result.json --evidence work/evidence.json \
  --uncertainty work/uncertainty.json --queries work/queries.json --status success \
  --artifact output/知识图谱.html --output output/result.json
```

## 示意输出（示例，非真实案例结果）

`graph_input.json` 中 doc1 的一个实体（注意带证据字段）：

```json
{"name": "体积能量密度", "type": "指标", "aliases": ["VED"],
 "source_id": "doc1", "paragraph_id": "p0002",
 "quote": "volumetric energy density (VED)"}
```

doc1 与 doc2 都出现「FCC 相」，但这是**不同论文的不同样品**：抽取时保持两个节点（各带自己的 source_id），并在 `conflicts` 中说明「同名术语，不同材料实例，不合并」——这正是本 Skill 要防的过度合并。
