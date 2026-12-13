# SUBMISSION

## 好任务

学术 PPT 模板题的核心不是换主题色，而是：给定论文材料、真实模板、固定听众/时长/页数，把内容写进正确的 master/layout/placeholder，保留继承和字体颜色，处理标题/正文溢出、图片等比、表格/图表内容、讲稿和 PDF/PNG 渲染，并让评审能按记录逐页复核。

v1 的 rels 继承链、母版 sha、placeholder fallback 是有效的；v2 补的是最容易丢分的四层：**layout 选择与多 master 消歧、真实图片、原生 table、长标题/notes、渲染检查**。此轮不做原生 chart XML；chart 以 `rendered_asset` 明确标注为 PNG 兜底。

## 好作品

全部规则化、无 LLM：

1. `parse_template.py`：按 `presentation.xml` 的 master 声明顺序建立 `master → layouts → placeholders`；解析 `p:sp` 和 `p:graphicFrame` 占位符；输出 slide → layout → master → theme 链。
2. `layout_select.py`：不按裸 layout 名做 key。按 `title+body` 占位符组合打分，`Title and Content`/`Content` 名称优先，master 声明顺序靠前者优先；table/chart 页再按所需 `tbl/pic/chart` 容器选 layout。
3. `build_v2.py`：标题/正文按版心做字号阶梯（正文 20→18→16→14）；有 `pic` 时生成真正 `<p:pic>`；有 `tbl` 时生成真正 `<a:tbl>`；chart 有数据时渲染 PNG 走 `<p:pic>`，标 `rendered_asset`，不冒充原生 chart；每页写 notesSlides。
4. `adapt_deck.py`：旧 deck 改新模板，读取并保留 notes/图片；不能保留的写 `dropped_content`。
5. `export_deck.py` + `verify_export.py`：soffice 转 PDF，pdftoppm 转 300-dpi PNG；页数、字体嵌入、页尺寸、文字越界、图片裁切、PNG DPI 六项检查。
6. `probe_assets.py`：扫 `/input` 与 case 目录，按扩展名 + magic 分 `image` / `table` / `chart_data`，不依赖字段名；CSV/XLSX 读表头和前三行并做分类列/数值列判定，PNG/JPEG 走 PIL，PDF 表格走 pypdf 文本启发式；输出 `assets.json` 的 `kind/path/source_locator/confidence/basis/columns/preview`。
7. `verify_template.py`：12 项模板/交付检查，包括继承链、主题色、母版 sha、版式引用、placeholder 类型、几何、Title/Body 基线、notes、PDF 文字边界、Title/Body bbox 不交叠、真实图像对象、PDF 页数；table/chart 容器数量写入 `placeholder_types` 证据。

## 好效果（实测，非官方评分）

完整结果在 `tests/e2e_v2_report.json`；七组全部 PASS（表中 baseline 三案例同属一组，layout 行包含官方风格与双 master 两个子测试）：

| 组 | 页数 | 真实图片/表格 | notes | 模板检查 | 导出 |
|---|---:|---|---:|---|---|
| baseline lab-7min | 6 | 2 张图片 | 6/6 | 12/12 | PASS |
| baseline defense-12min | 9 | 1 张图片 | 9/9 | 12/12 | PASS |
| baseline review-5min | 5 | 1 张图片 | 5/5 | 12/12 | PASS |
| no-pic | 5 | 0；1 个 `asset_not_supplied` | 5/5 | 12/12 | PASS（`image_crop=not_applicable`） |
| long-title | 9 | 1 张图片 | 9/9 | 12/12 | PASS（0 越界词） |
| adapted | 6 | 2 张旧图 | 6/6 | 12/12 | PASS |
| layout（官方风格 + 双 master） | 6 | 2 张图片 | 6/6 | 12/12 | PASS |
| native-table | 6 | 1 个 `<a:tbl>` | 6/6 | 12/12 | PASS |
| chart-png | 6 | 1 个 `rendered_asset` | 6/6 | 12/12 | PASS |

资产探测三组（`tests/probe_report.json`）：

| 输入 | assets.json | 自动落位 | 导出/模板 |
|---|---|---|---|
| 只给 CSV | 2 条：`table` + `chart_data` | 表第 3 页，chart 第 4 页 | PASS / 12/12 |
| 只给 PNG | 1 条：`image` | 图片第 3 页 | PASS / 12/12 |
| CSV + PNG | 3 条：`table` + `chart_data` + `image` | 图第 4 页、表第 5 页、chart 第 6 页 | PASS / 12/12 |

关键证据：

- **layout 选择**：官方风格模板的内容页名 `Title and Content`，实际选中 `slideLayout2.xml`，正文 ph 为 `body`，内容页没有 `subTitle`；负控（旧的首个 layout 回退）选中 `slideLayout1.xml`，与正确结果不同。
- **双 master 同名 Content**：2 masters、3 layouts；选中 `slideLayout2.xml`，`chosen_master=1`；裸名字 dict 会选 master 2 的 `slideLayout3.xml`，负控 `negative_control_differs=true`。
- **原生 table**：`native_table_count=1`，`table_pages=[3]`，PPTX 中 `<a:tbl>` 1 个；`pdftotext` 能查到 `CD11b+Gr-1+`、`28.4%`、`17.1%`、`0.008` 四个单元格文本。
- **chart PNG 兜底**：`rendered_asset_pages=[3]`，`rendered_asset_count=1`，`native_chart=0`，`<c:chart>` 计数 0，`<p:pic>` 计数 2；没有伪装成原生图表。
- **Title/Body 不重叠**：模板 Title y=`365125`、Body y=`1825625`；三份 baseline 的 `title_body_overlap` 均 PASS（PDF 文字 bbox 不交叠）。
- **长标题**：`long_title.fit` 第 2 页标题从 32 pt 降到 24 pt，3 行，`overflow=False`；PDF 越界词 0。
- **旧 deck 改造**：6 页、notes 6 页、图片 2 个、`dropped_content=[]`，旧模板残留 0。
- **导出**：所有组 300-dpi PNG、字体嵌入、PDF 页数等于 deck 页数。
- **资产自动探测**：`tests/probe_e2e.py` 三种输入均 PASS；CSV-only 得到 `table`+`chart_data`，PNG-only 得到 `image`，CSV+PNG 得到 `table`+`chart_data`+`image`；真实链路中 table/chart 由 `probe_assets` → `bind_assets` → `build_v2` 自动绑定，不是测试注入。

## 自述 → 代码/报告对照

| 自述 | 可运行证据 |
|---|---|
| `Title and Content` 正确选 layout，正文不进副标题 | `scripts/layout_select.py`；report `official_style.layout_name/body_placeholder/no_subtitle_on_content` |
| 双 master 同名 Content 选 master 1，负控抓错 | `tests/e2e_v2.py` 的 `two_content_masters`；report `multi_master.chosen_master/negative_control_differs` |
| table 是真 `<a:tbl>`，PDF 能查单元格 | `scripts/build_v2.py:add_table`；report `table.native_table_count/tbl_xml_count/pdf_cells` |
| chart 是 PNG 并标 rendered_asset | `scripts/build_v2.py` 的 `rendered_asset` 分支；report `chart.rendered_asset_pages/native_chart/chart_xml_count` |
| 七组全部 12 项检查 | report `groups`，每组 `template_checks` 长度 12 |
| notes/图片/旧 deck 不静默丢 | `scripts/adapt_deck.py`；report `adapted.summary` |
| 资产自动识别，不是测试注入 | `scripts/probe_assets.py`、`plan_deck.py --assets`；report `tests/probe_report.json` 的 `asset_kinds`/`bindings` |
| 每个数字可回查 | 本文件所有数字均来自 `tests/e2e_v2_report.json` 与 `tests/probe_report.json` 对应字段 |

## 没有代码支撑 / 已知限制

- 七组是自造合成案例与模板变体，不是平台官方案例；不能据此声称官方得分。
- 没有 baseline 对照，不声称使用增益。
- **原生 chart XML 未做**；chart 只做 PNG 兜底，因此图表不可在 PowerPoint 里改数据，且 `native_chart=0` 是明确记录，不是遗漏。
- `probe_assets` 只做文件类型与结构探测；PDF 表格是 pypdf 文本行启发式，不保证复杂排版；CSV/XLSX 的二维表要求至少 2 列、1 行数据。
- 多 master 已做声明顺序与同名 layout 消歧；若同名同结构仍按 master 1 优先，属于明确策略，不是自动语义匹配。
- 真实模板若布局命名/占位符组合超出当前评分规则，可能仍有语义偏差；缺 title/body 会明确报 `template_conflict`。
- 字体只检查 PDF 嵌入，不保证目标机器字体可用。
