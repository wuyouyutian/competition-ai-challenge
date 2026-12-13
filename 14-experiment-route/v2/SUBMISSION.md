# A+ 诊断性版本说明

## 范围

在 v1 的步骤流程图基础上完成五项确定收益，并加入一个**最小装置实体层 spike**：

1. `/input/case.json` 输入适配：`material_path`、`content/text`、`files[]`、同目录唯一文本/PDF；PDF 优先 `pdftotext -layout`，回退 `pypdf`。
2. `stages[]` schema：目标、方法、输入、输出、依赖、里程碑，均带 `source_span`；生成 `route.svg/pdf/png`。
3. `edges[]` 关系证据：`explicit`、`relation_quote`、`source_span`；推断边渲染为虚线。
4. 导出校验：PDF 可打开/页数、文本可提取、字体 `emb yes`、PNG 像素/DPI、SVG 图层；不可用工具标 `skipped`，不伪造 PASS。
5. `missing` 影响状态：有缺口时 `status=partial`，不再用 `success` 掩盖。

装置层只做“左列部件 + 右侧端口连接”的**线性关系表达**：

- `entities[]`：`id/label/kind/ports/source_span`
- `connections[]`：`from/to/from_port/to_port/medium/direction/explicit/source_span`
- 只有结构化字段或显式箭头/管路句才生成连接；相邻部件不自动连边；
- 不做空间装配、端口几何对齐、局部放大。

## 实测证据

`tests/aplus_e2e.py` 全部通过：

| 案例 | 结果 | 证据 |
|---|---|---|
| linear | success | 5 步、18 项检查、PDF/PNG 导出 |
| loop | partial | `loop_count:S5` 缺口可见 |
| parallel | success | 并行/汇合检查 |
| stages | success | 3 阶段、route PDF/PNG |
| spike_apparatus | success | 3 实体、2 连接、apparatus PDF/PNG |
| long_text | success | PDF 全文提取，无截断 |
| pdf_input | success | `pdftotext` 适配，3 步 |

导出检查实测：

```text
pdf_opens: pass
pdf_pages: 1
pdf_text_complete: pass
pdf_fonts_embedded: pass (NotoSansCJK, emb yes)
png_dpi: 299.999 (expected 300)
```

## 诚实边界

- 装置图是**关系图**，不是空间装配图；端口对齐/局部放大未实现；
- 纯扫描 PDF 没有文本层时返回 `partial`/`error`，不编造内容；
- 阶段依赖只解析显式 `T1`/`阶段 1`，不推断隐含依赖；
- 流程图仍是单列 + 一层并行，复杂嵌套/条件分支未覆盖；
- `GITHUB_URL.txt` 目前仍指 v1，发布 A+ 到 v2 后需要改成实际远端路径。

## 结论

spike 能稳定出图：3 个部件、2 条带 medium 和方向的连接，PDF/PNG 均可打开，来源覆盖 3/3。  
因此按用户规则，A+ 保留装置最小实体层；但空间布局仍未覆盖，提交说明必须明确写出这一限制。
