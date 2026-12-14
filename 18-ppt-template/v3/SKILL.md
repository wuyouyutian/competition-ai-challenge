---
name: pptx-template-fit-export
description: 按真实 PPTX 模板的 master/layout/placeholder 继承关系生成或改造学术演示稿；每页保留全部模板占位符（p:sp/p:pic/p:graphicFrame），真实图片、原生表格、chart PNG、标题正文适配、notes 和 PDF/300-dpi PNG 检查。
---

# PPTX 模板适配、表格/图表与导出（v3）

## 用途

把论文材料写进组织方给定的真实模板：保留 master/layout/theme 与 placeholder 继承，按版心做字号阶梯，生成真实图片和原生表格，chart 用 PNG 兜底并明确标注，生成 notes，导出 PDF/PNG 并检查渲染。v3 的重点是恢复 v1 的模板保真强项，再叠加 v2 的真实图片/表格/导出能力。

## 输入

- 真实 `.pptx` 模板：至少含 Content layout 的 `title`、`body`；`pic`、`tbl`、`chart` 可以是空占位符
- `case.json`：`source`、`audience`、`constraints.minutes/slide_limit/qna_minutes`
- `/input` 与 case 目录下的素材文件：CSV/TSV/XLSX 视为 table，PNG/JPEG 视为 image，PDF 尝试 table；`probe_assets.py` 自动生成 `assets.json`
- table 页：`page.table = {"headers": [...], "rows": [[...]]}`
- chart 页：`page.chart = {"labels": [...], "values": [...]}`，由 `build_v2` 用 matplotlib 渲染 PNG；无需另给 PNG

## 输出

- `template_map.json`：每个 master 的 layouts 与 placeholder，slide → layout → master → theme
- `storyboard.json`：每页 role、claim、evidence_refs、source_locator、notes
- `deck.pptx`：每页保留 selected layout 的全部 placeholder；图片用真实 `<p:pic>`，空图片位也保留 `<p:pic>` 占位符；表格用原生 `<a:tbl>`；chart PNG 标 `rendered_asset`；notesSlides
- `render/deck.pdf`、`render/png/page-*.png`、`render/export_manifest.json`（相对路径）
- `verify_export.json`：页数、字体嵌入、页尺寸、文字越界、图片比例、PNG DPI
- `tests/e2e_v3_report.json`：七组回归、每页占位符审计、输入侧 expected_assets
- `tests/negative_v3_report.json`：五条负控
- `tests/repro_v3_report.json`：两个干净目录、独立进程构建的 canonical PDF/PNG 比较

## 调用

```bash
# 包内不含真实模板/论文素材；先由代码生成合成演示输入
rm -rf /tmp/v3-demo && mkdir -p /tmp/v3-demo
python examples/make_template.py /tmp/v3-demo/template.pptx
python scripts/parse_template.py /tmp/v3-demo/template.pptx --out /tmp/v3-demo/template_map.json
python scripts/make_chart.py --case examples/lab_7min/case.json --out /tmp/v3-demo/fig1.png
python scripts/make_chart.py --case examples/lab_7min/case.json --out /tmp/v3-demo/fig2.png
python -c "import json, pathlib; b=pathlib.Path('/tmp/v3-demo'); m={'assets':[{'asset_id':'fig1','kind':'image','source_locator':'line:10','path':'fig1.png'},{'asset_id':'fig2','kind':'image','source_locator':'line:11','path':'fig2.png'}]}; (b/'assets.json').write_text(json.dumps(m,ensure_ascii=False,indent=1),encoding='utf-8')"
python scripts/plan_deck.py --case examples/lab_7min/case.json --assets /tmp/v3-demo/assets.json --out /tmp/v3-demo/storyboard.json
python scripts/bind_assets.py --assets /tmp/v3-demo/assets.json --storyboard /tmp/v3-demo/storyboard.json --out /tmp/v3-demo/bindings.json
python scripts/build_v2.py --storyboard /tmp/v3-demo/storyboard.json --template /tmp/v3-demo/template.pptx \
  --assets /tmp/v3-demo/assets.json --out /tmp/v3-demo/deck.pptx --meta /tmp/v3-demo/build_meta.json
python scripts/export_deck.py --pptx /tmp/v3-demo/deck.pptx --outdir /tmp/v3-demo/render
python scripts/verify_template.py --deck /tmp/v3-demo/deck.pptx --template /tmp/v3-demo/template.pptx \
  --pdf /tmp/v3-demo/render/deck.pdf --expected-assets 2 --out /tmp/v3-demo/verify_template.json
python scripts/verify_export.py --pptx /tmp/v3-demo/deck.pptx --pdf /tmp/v3-demo/render/deck.pdf \
  --png-dir /tmp/v3-demo/render/png --pages 6 --out /tmp/v3-demo/verify_export.json

# 自检（按顺序；negative 依赖 e2e 的 baseline 和 repro 的报告）
python tests/e2e_v3.py
python tests/repro_v3.py
python tests/negative_v3.py
```

## 规则

- `slide_limit` 是硬约束；页数不等于给定值即失败。
- **每页占位符保真**：selected layout 上有的 `title/body/pic/tbl/chart` 类型，slide 上必须有对应对象；`pic` 用真实 `<p:pic>`，空位也保留可识别的 `<p:pic>` + `<p:ph>`；`tbl/chart` 空位保留 `<p:graphicFrame>` + `<p:ph>`；`placeholder_types` 任何类型缺失都 FAIL。
- **封面版式**：第一页使用 `layout_select.title()` 选出的 Title layout，不再回退到 Content。
- **解析器**：`ph_key()` 读取 `p:nvSpPr`、`p:nvPicPr`、`p:nvGraphicFramePr`；`ph_shapes()` 包含 `p:sp`、`p:pic`、`p:graphicFrame`；`p:pic` 的继承链、类型和几何进入校验。
- **Title/Body 重叠**：对渲染 PDF 的每一页取 title/body 实际文字 bbox，所有页不得相交；不能只看 title y 集合。缺 PDF 时相关检查 FAIL，不静默 PASS。
- **图片等比**：`p:pic` 用 fit box，同时在 `p:cNvPr descr` 和 `build_meta.asset_geometry` 记录 `container_geom` 与 `fit_geom`；校验 fit box 在容器内且几何未偏移。
- **可复跑**：`export_manifest.json` 路径相对 `render/`；独立干净目录、独立进程构建两次，`verify_repro.compare` 比较 canonical PDF/PNG 哈希；不一致 FAIL。
- **期望资产数**：来自输入 story 的 asset_id/kind + 模板 pic 能力，不取 builder 的 `picture_pages`/`rendered_asset_pages`。
- 标题/正文按版心做字号阶梯；仍溢出标 `overflow`。
- 每页写 notesSlides；旧 deck 改造保留 notes/图片，无法保留写 `dropped_content`。
- 母版/版式/主题 sha 生成前后不变；每页 layout 引用必须属于模板。
- 导出 PDF 用 LibreOffice，PNG 用 pdftoppm 300 dpi；六项检查全 PASS 才算交付。

## 已知限制

- 七组为合成材料/模板变体，不是官方案例；不能据此声称官方得分。
- 原生 chart XML 未做；chart 仅 PNG 兜底，不能在 PowerPoint 里改数据。
- table 只支持 `headers/rows` 二维文本，复杂合并单元格/公式/图片单元格不支持。
- 多 master 同名 layout 按 master 1 优先；未做同名同结构的语义自动匹配。
- 字体只检查 PDF 嵌入，不保证目标机器字体可用。
