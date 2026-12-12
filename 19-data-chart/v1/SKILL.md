---
name: source-value-figure
description: 从源表生成可追溯的数据图表：逐格绑定图元到 (pane, axis, series, row, field)，输出确定性 SVG 与可编辑 PDF/PNG，并带三层对账与失败注入校验。当用户要求"按源数据作图/图表要能回溯到数据行/出可投稿矢量图"时调用。
---

# 源数据绑定图表

## 用途
把 CSV 源表按图型配置生成图表，保留每个图元到源数据行与字段的绑定；导出 SVG/PDF/PNG，并验证图元、几何、标注与源数据一致。

## 输入
- `case.json`：case_id、tables（CSV 路径、列角色、单位换算）、caption、figure（画布、面板、轴、系列、marks）。
- 源 CSV：每行一个观测，空值写 `NA`/空字符串。

## 输出
- `dataset.json`：逐格值、原始值、来源行号、缺失清单、n 解析。
- `figure_spec.json` / `bindings.json`：图元绑定表，含 coverage、unbound、missing。
- `figure.svg`、`figure.pdf`、`figure.png`：运行时生成。
- `result.json`：七段（case_id/status/source_index/dataset/bindings/exports/verify/uncertainty/change_records）。

## 调用
```bash
python scripts/extract_table.py examples/A/case.json --base examples/A --out /tmp/dataset.json
python scripts/map_spec.py examples/A/case.json --dataset /tmp/dataset.json --outdir /tmp
python scripts/render_svg.py --bindings /tmp/bindings.json --spec /tmp/figure_spec.json --out /tmp/figure.svg
python scripts/export_figure.py --svg /tmp/figure.svg --outdir /tmp
python scripts/run_case.py examples/A --out /tmp/out-A
```

## 六层
1. L1 `extract_table`：CSV → dataset，逐格记来源、单位换算、缺失、n。
2. L2 `map_spec`：dataset + figure → 绑定表；图元 id 为 `{pane}:{mark}:{row_id}:{segment}`。
3. L3 `render_svg`：确定性 SVG，图元带 `data-pane/axis/row/field/value/raw-value/transform`，堆叠另带 `data-y-bottom/y-top`。
4. L4 `verify_svg`：data-* 回读、三层对账（源表重算 / log 坐标 / y_bottom 反算）、标注、图例、文字包围盒。
5. L5 `edit_spec` + `export_figure`：改 spec 重渲染；SVG→PDF（矢量、字体嵌入）/PNG（300 DPI、RGB）。
6. L6 `run_case`：端到端生成 `result.json`，状态分 `ok/partial/failed`。

## 校验
- 图元必须能反查 `(pane_id, axis_id, series_id, row_id, field)`；数据图元不得进 `unbound`。
- 堆叠柱必须有 `segment_index` 与 `cumulative_before`，并有独立源表重算与 y_bottom 反算。
- 对数轴必须有 `log10` 与坐标反算；误差线必须有统计量、n、方向。
- 手改 SVG 后几何漂移标 `stale_binding`，数值与源表不符标 `source_value_conflict`。
- PDF 单页、页尺寸=画布、字体 `/FontFile3` 嵌入；PNG 300 DPI、RGB、尺寸=画布×300/96。

## 已知限制
- 输入支持 CSV、XLSX、PDF 文本层表格；PDF 优先 pdfplumber 按边框/对齐抽表，失败自动降级 pypdf 文本 + 规则切列，复杂多栏/合并表头可能切错。
- 图像/扫描件不做 OCR，直接标 `table_unavailable` 与 `needs_manual_review`，figure03 若只有图像需人工读数。
- n 只从图注正则或显式 `role=n` 列解析；不按行数推断，避免把热图 6 行误当 n=6。
- 热图色阶用近似 viridis 调色，未接期刊 colormap、CMYK 或色盲安全校验。
- 多面板 `share.x/y/clim` 只记录不强制；C 例中 c/d 共用图例但 vmin/vmax 不同，当前按独立范围记录，不判 FAIL。
- PDF 按 1 px = 1 pt（`dpi=72`）出图，未做期刊页边距/双栏模板。
- 不做 PPTX，不做交互式二次编辑；手改检测只覆盖 `data-*` 与几何。
- 字体依赖系统 CJK 字体；PDF 嵌入 cairo 子集，缺字体时回退链会记录但不保证字形一致。
- 未运行基线 Agent 对照，使用增益不作自评结论。
