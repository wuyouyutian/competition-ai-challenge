# SUBMISSION（v3）

## 本版修什么

v1 的最强项是模板继承链、母版/版式/主题 SHA 和空占位符几何；v2 为了加真实 `p:pic`、原生 `a:tbl`、chart PNG 和导出检查，误把这条保真链放宽了：非文本占位符被删除、`placeholder_types` 只要求 title/body、封面改用 Content、解析器又不认识 `p:pic`。v3 先恢复 v1 的强项，再保留 v2 的真实对象能力。

## 五项核心修复

1. **每页占位符保真**：`fill_template.slide_xml()` 对 selected layout 的全部类型输出对象。`pic` 用 `<p:pic>`（空位也保留 `<p:ph type="pic">`），`tbl/chart` 用 `<p:graphicFrame>`，`title/body` 用 `<p:sp>`；缺失任何类型都在 `verify_template.placeholder_types` 中 FAIL。
2. **封面 layout**：`build_v2.build()` 第 1 页实际使用 `layout_select.title()` 的 layout；`page_map[0]` 为 Title Slide，不再全部 Content。
3. **解析器**：`parse_template.ph_key()` 增加 `p:nvPicPr/p:nvPr/p:ph`；`ph_shapes()` 增加 `p:pic`；`shape_name()`/`shape_descr()` 支持 `p:nvPicPr`。
4. **Title/Body 重叠**：`verify_template.title_body_overlap` 对 PDF 的**全部页面**做 bbox 交集检查；缺 PDF 直接 FAIL。
5. **图片几何**：`p:pic` 记录 `container_geom` 与 `fit_geom`（`p:cNvPr descr` + `build_meta.asset_geometry`），校验 fit 在容器内、几何不偏移；`placeholder_geometry` 对空占位符 exact、对图片 fit exact。
6. **可复跑**：`export_manifest.json` 使用相对路径；`tests/repro_v3.py` 在两个干净目录用独立进程构建/导出，`verify_repro.compare` 比较 canonical PDF/PNG，异常不一致 FAIL。
7. **负控**：`tests/negative_v3.py` 覆盖缺 pic、第 2 页 Title/Body 重叠、p:pic 几何偏移、无 PDF、第二次构建不一致；五条均返回 `FAIL_CAUGHT`。

## 实测结果

- `tests/e2e_v3.py`：7 组全部 PASS；12/12 模板检查 PASS。
- 占位符审计（lab-7min）：第 1 页 2/2（Title Slide: title/subTitle）；第 2–6 页 5/5（Content: title/body/pic/tbl/chart）。总计 `p:pic` 5 个：actual 2、empty 3；`p:graphicFrame` 10 个（空 tbl/chart 容器）。
- 对照 v2：v2 的 lab-7min 第 1–6 页仅有 2/2 或 3/3 个占位符，缺 `chart/pic/tbl`；总计 p:pic 2 个，无空占位符。
- 负控：`tests/negative_v3_report.json` 五项 `FAIL_CAUGHT`；第 2 页 overlap detail 明确包含 page 2；缺 pic detail 为 `[(4, ['pic'])]`；几何偏移 detail 为 `fit_x: 1838200 -> 1848200`。
- 复跑：`tests/repro_v3_report.json` 两个干净目录独立进程的 canonical PDF 哈希均为 `2d95399284e36545acb675a86a5e94907c97fe040e3df6b89f584a05c6473a6c`；PNG 哈希相同；故意改变第二构建后 `verify_repro.compare` 返回 FAIL。
- 导出 manifest：`pptx="../deck.pptx"`、`pdf="deck.pdf"`、`png_dir="png"`，`paths_relative_to="render/"`。
- 期望资产数来自输入 story 的 asset_id/kind + 模板 pic 能力；报告字段 `expected_assets_source` 已记录。

## 已知限制

- 七组为合成材料/模板变体，不是官方评分。
- 原生 chart XML 未做；chart 为 PNG 兜底。
- 复杂合并单元格/公式表格不支持；多 master 同名同结构按 master 1。
- 字体只检查 PDF 嵌入，不保证目标机器字体可用。
