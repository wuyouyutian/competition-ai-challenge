# SUBMISSION

## 好任务
同一张科研数据图，要能回答"每根柱子的数字来自源数据哪一列、哪一行"，还要能改样式、换标注、导出可投稿的矢量件而不丢这条对应关系。本题考的是数据到图元的映射、标注一致、可编辑导出和可复核性，不是统计方法本身。

## 好作品
- 六层：L1 逐格抽表 → L2 图元绑定 → L3 确定性 SVG → L4 三层对账 → L5 保源编辑与导出 → L6 result 交付。
- 绑定表 `schema_version=source-value-bindings/1`，每个图元带 `(pane_id, axis_id, series_id, row_id, field)`、原始值/绘图值、变换链、几何、来源单元格。
- 三层对账：源表独立重算累计、log10 坐标反算、y_bottom 反算；四类负控（改值、挪 10px、删图例、改单位）全部实测 FAIL。
- 手改 SVG 会区分 `stale_binding`（几何被挪）与 `source_value_conflict`（数值与源表不符，疑似手改），不把人工修改误报成数据错。
- 导出：PDF 单页、页尺寸=画布、字体 `/FontFile3` 嵌入；PNG 300 DPI、RGB；两次导出字节一致。
- 输入：CSV / XLSX（合并单元格、公式 cached value、多 sheet）/ PDF（pdfplumber 优先，失败降级 pypdf 规则切列）；图像与扫描件不做 OCR，标 `needs_manual_review`，PDF 复杂表格可能 `table_unavailable`。

## 好效果（实测）
- 三份材料 A/B/C 端到端 `result.json` 均为 **19/19 检查通过、0 fail**；A 因一行 `NA` 为 `partial`，B 为 `ok`，C 因 n 未给出为 `partial`。
- coverage：A `a=0.833`（12 个预期图元少 2 个）、B `a=1.0`、C `a/b/c/d=1.0`；无数据图元进 `unbound`（C 的 2 条是 decoration/fit_line）。
- n：A 图注 `n=6`、B `n=3` 解析成功，C 标 `undetermined`；拒绝按热图 6 行推 n=6。
- 负控 4/4 打中：`data_values`、`data_geometry + recon_geometry`、`legend_coverage`、`label_units`，均输出期望值与实际值。
- 导出两次 SHA-256 一致：A PDF `8a32fd88c464` / PNG `54d2e231a095`；B `3e2904cc96c1` / `226b05599ea3`；C `7ffdaad52ace` / `26ae5fc0c11b`。
- PDF 字体经 pypdf 查 DescendantFonts：`/KJFVCX+NotoSansCJKsc-Medium`、`/YWDVVE+NotoSansCJKsc-Medium`、`/SSNBVI+NotoSansCJKsc-Medium`，均为 `/FontFile3` 嵌入。

## 对照边界
手里没有基线 Agent 的输出，因此不声称"比不加载好"。可复核的是不变量：同输入两次渲染/导出字节一致、每个数据图元可反查、缺失与 undetermined 逐项列出、负控能把错误抓出来。使用增益留给平台固定的 baseline/Skill 对照；建议协议为同 case.json、同字体环境、每条件 3 次重复，比较绑定覆盖率、unbound 数据图元数、missing/undetermined 数、导出确定性与 19 项检查通过数，按案例配对取中位数。
