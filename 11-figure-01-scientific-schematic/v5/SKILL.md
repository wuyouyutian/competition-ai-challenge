---
name: editable-figure-forge
description: 从科研材料（关系描述工作单、文献图注/正文、数据表 CSV）抽取实体、关系、数值与图例，生成分层可编辑 SVG 与 300 dpi PNG/PDF，并通过独立 verifier 逐项核对语义渲染闭包、来源 span、几何比例与图例；v5 支持源文本保持式标签/数据编辑重导出。当用户要求"把这段机制/通路画成示意图"、"按这张表出图"、"生成可编辑的科研图并导出投稿格式"或修改图内标签/数据并重导出时调用。
---

# editable-figure-forge

## 1. 用途与适用条件

把一个案例的材料转成**可编辑图稿 + 合规导出件 + 逐项溯源记录**。适用三类输入：

| 材料形态 | 识别特征 | 产出图型 |
|---|---|---|
| 关系描述工作单 | 出现 `A→B`、`->`、促进/抑制/激活/包含/并列 等关系词 | 机制图 / 关系示意图 |
| 文献图注或正文 | 出现 `Figure N`、`Fig.`、`图 N`，且含生物实体 | 机制示意图 |
| 数据表 / CSV | 至少一个数值列 | 柱状图 / 折线图 / 热图（按数据形态自动选） |

不适用：统计检验与统计方法选择、海报版式与艺术插画、论文正文写作。

## 2. 调用方式

在技能根目录下执行（相对路径以技能根目录为准；若当前目录不确定，用脚本绝对路径）。

运行时容器入口（`/input` 通常由评测环境挂载）：

```bash
python3 scripts/case_runner.py --case /input/case.json --out /app/output --work /app/work
```

包内自包含示例（直接使用 `examples/`，不依赖 `/input`）：

```bash
python3 scripts/case_runner.py --case examples/case.json \
  --out /tmp/forge-out --work /tmp/forge-work

# 标签编辑重导出（案例：workorder）
python3 scripts/edit_runner.py --case examples/case.json \
  --base-out /tmp/forge-out --base-work /tmp/forge-work \
  --out /tmp/forge-edited --work /tmp/forge-edited-work \
  --edits examples/edits_label.json

# 数据编辑重导出（案例：chart）
python3 scripts/case_runner.py --case examples/case_chart.json \
  --out /tmp/forge-chart-out --work /tmp/forge-chart-work
python3 scripts/edit_runner.py --case examples/case_chart.json \
  --base-out /tmp/forge-chart-out --base-work /tmp/forge-chart-work \
  --out /tmp/forge-chart-edited --work /tmp/forge-chart-edited-work \
  --edits examples/edits_data.json
```

三份示例与全部硬门禁自测：

```bash
bash tests/run_test.sh
# 内部调用 tests/check.py：固定 check ID 清单 + 3 材料生成/编辑/负例矩阵
```

示例输入在 `examples/`，一次真实运行的示意输出在 `examples/example_output/`（只保留 SVG 与说明；PNG/PDF 在运行时生成，不随包提交）。

`case_runner.py` 是生成入口，`edit_runner.py` 是编辑入口；内部依次调用 `parse_material.py` → `build_svg.py`（`layout_plan.py` + `scene.py`） → `export_assets.py` → `verify_figure.py`（转调 `independent_verify.py`）；各层也可以单独运行，中间产物是 `spec.json`。编辑入口在修改材料源文本、重建 spec span 后重导出，标签编辑保持既有布局并同步目标/来源属性，数据编辑重算图表。

## 3. 输入

运行时读取 `/input/case.json`。字段定义见 `references/figure_spec.md`；读取逻辑对字段名做了容错，接受以下等价写法：

- 案例号：`case_id` / `id`
- 材料内联文本：`material_text` / `material` / `inputs[].text`
- 材料文件：`material_path` / `files[]` / `inputs[].path`（相对 `case.json` 所在目录解析）
- 图型提示：`chart_hint`（`bar` / `line` / `heatmap`，可选）
- 输出契约：`output_contract`（原样回显到 `result.json`）

材料文件按扩展名与内容嗅探判定类型，**不依据文件名或标签假设内容**；判定结果写入 `spec.json.material_type`。

键名全部认不出时，最后兜底：扫描 `case.json` 同目录（通常是 `/input`）下的 `.txt/.md/.csv/.tsv/.pdf/.json`，逐个按内容判定类型并择优；仍无可解析材料才判 `undetermined`。

## 4. 输出

固定写到 `--out`（默认 `/app/output`）：

```
figure.svg          分层 SVG：layer-background / layer-entities / layer-relations / layer-labels / layer-legend
figure.png          由 SVG 真实渲染；物理宽默认 180 mm，300 dpi 即 2126 px 宽，写入 pHYs
figure.pdf          由同一 SVG 渲染
spec.json           中间表示：version / change_records / manual_confirmation / 来源 span / 实体 / 关系 / 组 / 图例 / 数据 / 缺失项
verify_report.md    逐项核验：渲染闭包、来源绑定、数值/几何、图例、排版、导出
result.json         case_id / artifacts / artifact_hashes / version / change_records / manual_confirmation / evidence / run_status / notes / missing
edit_report.json    编辑产物（仅 edit_runner）：records / artifact_hashes / checks_summary / run_status
```

`result.json` 的 `run_status` 只有三种取值：

- `success`：所有红线检查通过，没有 `missing`，且没有 `semantic_warnings`。
- `partial`：产物已生成，但存在 `missing`、`semantic_warnings` 或排版告警；`notes`、`missing`、`parser_warnings`、`semantic_warnings` 写明具体限制。
- `undetermined`：材料无法解析（编码、空文件、无可用实体/数值），不产出图，只写原因。

## 5. 方法要点

1. **来源先于抽取**：`SourceDocument` 保存材料 sha256、行号与字符区间；实体、关系、数值单元格、标题都引用 `SourceSpan`，`evidence` 带 `locator.span_id` 与该行原文 `quote`。
2. **类型必须有证据**：`entity_type` 只按标签后缀或“标签后紧跟类型词”判定；材料没写类型就是 `unknown`，图上不贴“基因/蛋白”标签。
3. **方向独立核对**：`A 抑制 B` 记为 `A --| B`；被动句 `B 被 A 抑制` 反转为 `A --| B`；`direction` 由主动/被动/箭头语序独立判定，`reverse` 或 `unverified` 进入 `semantic_warnings`。
4. **包含/并列成组**：containment / membership 生成 `groups`，供布局画组边界和车道，不再当普通边。
5. **先布局后出图**：`layout_plan.py` 先算层级（Tarjan SCC + 最长路径）、组边界、真实字体 bbox、边标签候选和正交走线；`scene.py` 只把 bbox 转成 SVG，不再二次布局。rank 超过 7 时按 7 列网格折行，长边走外侧通道，避免穿过节点。
6. **文字 bbox 可审计**：`text_metrics.py` 用 Noto 实际字体度量；`bbox_audit.py` 对最终 SVG 的每个 text/rect/line/path 重算 bbox。门 1 不靠 `0.55*size` 估算。
7. **数值不写死**：`data.cells` 逐格记录 row/column/value/unit/source；坐标、柱高、色阶都由 `spec.json.data` 计算，改数据重跑即重绘。
8. **文字即可编辑文字**：所有文字是 `<text>`，不转 path；字号、字族写在 `references/style_guide.md`。
9. **真实渲染**：PNG/PDF 由 SVG 渲染，按 `cairosvg → matplotlib（矢量） → 内置渲染器（位图）` 三级降级，实际命中哪一级写入 `verify_report.md` 与 `result.json.notes`。前两级都产出真矢量 PDF。
10. **语义对象与渲染闭包（P1）**：每个 spec 实体/关系/组/图例项在 SVG 中有匹配 `data-role` 与稳定 ID（`data-entity`/`data-rel`/`data-group`/`data-key`/`data-category`）的对象，ID 集合精确；语义元素禁止 `data-source="canvas"`；缺项或多项均 FAIL。
11. **逐项来源绑定（P1）**：实体/关系/组/图例/数值标签/轴标题与单位都有 `data-source` 与 `data-span`，span 精确回查材料；`cell.value == source.quote` 独立核对；类型证据 span 精确；错误 source 直接失败而不是只查范围。
12. **独立几何与图例（P1）**：verifier 从 SVG 轴刻度/网格独立拟合 y 比例，重算柱 y/height、折线点 x/y、热图格位置/填充/色条端点；核对轴刻度、轴标题、单位、图例颜色/计数/标记/线型/箭头；图表同样执行 `overlap` 与 `text_overflow`，缺图例键是 FAIL；`legend_by_category/series` 只能作为已渲染单一图例的逐项别名（或分组图省略），伪造双图例 FAIL。
13. **源文本保持式编辑与重导出一致性（P2）**：标签/数据编辑修改材料源文本并同步 spec span；目标变化、未编辑元素保持、PDF 文本层更新、PNG 像素差异限制在目标区域；同一案例两个独立进程产生的 `spec.json`/SVG/PNG 与规范化元数据后的 PDF 哈希一致。
14. **可追溯结果字段（P3）**：`version="5.0"`、`change_records`、`manual_confirmation` 与 `artifact_hashes` 写入生成/编辑结果；人工确认字段在生成时为待确认，编辑后标记 `required=true`。

## 6. 异常处理

| 情形 | 行为 |
|---|---|
| 材料为空 / 编码失败 | `run_status=undetermined`，写明路径与错误，不产图 |
| 实体抽到但关系抽不到 | 出实体图，`missing` 记 `relations`，`run_status=partial` |
| 数值列含非数字 | 该行跳过并记入 `missing`，其余照画 |
| 关系方向与原文冲突 | 以原文为准，冲突项写入 `notes` |
| 无 cairosvg | 内置渲染器兜底（只覆盖本技能生成的图元），标注 `renderer=internal`、`pdf_mode=raster` |
| 字体缺失 | 回退到 `DejaVu Sans` / `Noto Sans CJK SC`，并在报告中记录实际字体 |

## 7. 自查

`tests/run_test.sh` 先跑三份示例，再调用统一硬门禁 `tests/check.py`。`check.py` 固定 P1/P2/P3 的 check ID 清单，要求正例 `pass > 0`、0 FAIL、图表 `overlap`/`text_overflow` 不得跳过，并扫描 `scripts/*.py` 禁止 `or True` / `assert True` 类恒真占位；随后运行旧有 152 项回归与 v5 新增套件：
- `tests/check_v5_negatives.py`：32 项 P1 负例（删实体/关系/柱、改 data-source、canvas 伪装、cell 值与 quote 不一致、柱高/折线坐标/热图颜色错误、伪造双图例、缺图例、文字溢出、类型证据 span 错误），每项都要求指定 check ID 实际 FAIL 且正例 pass > 0。
- `tests/check_v5_hard.py`：67 项 P2/P3 断言（3 材料跨进程全哈希与 PDF 元数据规范化；标签/数据编辑的目标变化、未编辑元素不变、PDF 文本更新、PNG 目标区域 diff；3 材料×生成/编辑/负例矩阵；版本/change_records/manual_confirmation/artifact_hashes）。
- 旧有 `check_spec.py`、`check_semantics.py`、`check_layout.py`、`check_c_negatives.py`、`check_d_negatives.py`、`check_d3_export.py`、`check_exceptions.py` 共 152 项继续全部通过。

## 8. 已知限制

| 情形 | 行为 |
|---|---|
| 材料只给图片文件名（如 `figure8.png`） | 不读像素、不做 OCR；`missing` 记 `image_material`，`run_status=partial` |
| 扫描版 PDF 无文字层 | `undetermined`，不产图，说明原因 |
| 实体很多 | rank 超过 7 时按 7 列网格折行并加高画布；走线优先外侧通道，密集图仍建议拆图 |
| 单个字母的节点名（A、B） | 仅在工作单兜底路径识别，正文叙述中不识别 |
| 层级成环（A→B→A） | 层级计算有上限，不死循环；两条反向关系都保留 |
| 标签编辑涉及衍生文字（标题/容器组标签/引用同词的其他标签） | edit_runner 从重建后的 spec 同步全部语义文本与 source span；未编辑元素的几何/样式保持不变 |
| 数据编辑改变 y 轴域 | 如果改的是当前最大值，轴与其余柱高会按新 domain 重算；需要保持其他柱几何时使用非最大值编辑，并在 edit_report 记录 domain 前后变化 |

## 9. 边界

本技能不判断生物学结论是否正确，只保证"图上出现的每一个实体、关系、数值都能回到材料原文"。材料本身写错时，图会忠实呈现该错误并在 `notes` 标注可疑处；最终科学性仍需作者确认。

success 只表示材料解析、图稿生成与机械核对完成，不表示图稿已达到投稿质量。
