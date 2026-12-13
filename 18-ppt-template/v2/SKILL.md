---
name: pptx-template-fit-export
description: 按真实 PPTX 模板的 master/layout/placeholder 继承关系生成或改造学术演示稿：按 placeholder 组合与 master 顺序选 layout、原生表格、图片/图表 PNG、标题正文适配、notes 和 PDF/300-dpi PNG 检查。
---

# PPTX 模板适配、表格/图表与导出

## 用途

把论文材料写进组织方给定的真实模板：保留 master/layout/theme 与 placeholder 继承，按版心做字号阶梯，生成真实图片和原生表格，chart 用 PNG 兜底并明确标注，生成 notes，导出 PDF/PNG 并检查渲染。适用于“给定论文 + 模板 + 固定页数，交付可编辑 deck”的任务。

## 输入

- 真实 `.pptx` 模板：至少含 Content layout 的 `title`、`body`；`pic`、`tbl`、`chart` 可选
- `case.json`：`source`、`audience`、`constraints.minutes/slide_limit/qna_minutes`
- `/input` 与 case 目录下的素材文件：CSV/TSV/XLSX 视为 table，PNG/JPEG 视为 image，PDF 尝试 table；`probe_assets.py` 自动生成 `assets.json`
- table 页：`page.table = {"headers": [...], "rows": [[...]]}`
- chart 页：`page.chart = {"labels": [...], "values": [...]}`，由 `build_v2` 用 matplotlib 渲染 PNG；无需另给 PNG

## 输出

- `template_map.json`：每个 master 的 layouts 与 placeholder，slide → layout → master → theme
- `storyboard.json`：每页 role、claim、evidence_refs、source_locator、notes
- `deck.pptx`：真实 `<p:pic>`、`<a:tbl>`；chart PNG 标 `rendered_asset`；notesSlides
- `deck.pdf`、`png/page-*.png`、`export_manifest.json`
- `verify_export.json`：页数、字体嵌入、页尺寸、文字越界、图片裁切、PNG DPI
- `e2e_v2_report.json`：七组回归与 12 项模板检查

## 调用

```bash
python scripts/probe_assets.py --input /input --case examples/lab_7min --out assets.json
python scripts/parse_template.py template.pptx --out template_map.json
python scripts/plan_deck.py --case examples/lab_7min/case.json --assets assets.json --out storyboard.json
python scripts/bind_assets.py --assets assets.json --storyboard storyboard.json --out bindings.json
python scripts/build_v2.py --storyboard storyboard.json --template template.pptx \
  --assets assets.json --out deck.pptx --meta build_meta.json
python scripts/adapt_deck.py --old old.pptx --template template.pptx --out adapted.pptx --meta adapted.json
python scripts/export_deck.py --pptx deck.pptx --outdir render
python scripts/verify_export.py --pptx deck.pptx --pdf render/deck.pdf \
  --png-dir render/png --pages 6 --out verify_export.json
python tests/e2e_v2.py
```

## 规则

- `slide_limit` 是硬约束；页数不等于给定值即失败。
- layout 不使用裸名字做索引：按 `title+body` 组合选；名字含 `Title and Content`/`Content` 优先；master 声明顺序靠前者优先。
- `probe_assets` 不按字段名判断：扩展名 + magic 先分 image/table/chart_data；表要求至少 2 列 + 1 行数据，chart_data 要求至少一个分类列 + 一个数值列 + 2 行。
- table 页有 `tbl` placeholder 时生成原生 `<a:tbl>`，保留表头/单元格/数字；没有内容时记 `asset_not_supplied`，不把表格缩成 PNG。
- chart 页有数据且只有 `pic` 时生成 PNG `<p:pic>`，标 `rendered_asset`；`native_chart=0` 明确记录，不冒充原生图表。
- 标题/正文按版心做字号阶梯；仍溢出标 `overflow`。
- 每页写 notesSlides；旧 deck 改造保留 notes/图片，无法保留写 `dropped_content`。
- 母版/版式/主题 sha 生成前后不变；每页 layout 引用必须属于模板。
- 导出 PDF 用 LibreOffice，PNG 用 pdftoppm 300 dpi；六项检查全 PASS 才算交付。
- Title 与 Body 用渲染 PDF 的文字 bbox 检查不交叠，不能只看坐标数字。

## 已知限制

- 七组为合成材料/模板变体，不是官方案例；没有 baseline 增益结论。
- 原生 chart XML 未做；chart 仅 PNG 兜底，不能在 PowerPoint 里改数据。
- table 只支持 `headers/rows` 二维文本，复杂合并单元格/公式/图片单元格不支持。
- PDF 表格用 pypdf 文本行启发式，复杂排版/合并单元格可能识别不出；CSV/XLSX 的表头假设为第一行。
- 多 master 同名 layout 按 master 1 优先；未做同名同结构的语义自动匹配。
- 字体只检查 PDF 嵌入，不保证目标机器字体可用。
