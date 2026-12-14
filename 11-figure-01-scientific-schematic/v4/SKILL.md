---
name: editable-figure-forge
description: 从科研材料（关系描述工作单、文献图注/正文、数据表 CSV）抽取实体、关系、数值与图例，生成分层可编辑 SVG，并真实渲染出 300 dpi PNG 与 PDF，同时输出逐项可核验的 verify_report.md。当用户要求"把这段机制/通路画成示意图"、"按这张表出图"、"生成可编辑的科研图并导出投稿格式"时调用。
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

在技能根目录下执行（相对路径以技能根目录为准；若当前目录不确定，用脚本绝对路径）：

```bash
python3 scripts/case_runner.py --case /input/case.json --out /app/output --work /app/work
```

三份示例自测：

```bash
bash tests/run_test.sh
```

示例输入在 `examples/`，一次真实运行的示意输出在 `examples/example_output/`（只保留 SVG 与说明；PNG/PDF 在运行时生成，不随包提交）。

`case_runner.py` 是唯一入口，内部依次调用 `parse_material.py` → `build_svg.py`（`layout_plan.py` + `scene.py`） → `export_assets.py` → `verify_figure.py`（转调 `independent_verify.py`）；各层也可以单独运行，中间产物是 `spec.json`。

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
spec.json           中间表示：来源 span / 实体 / 关系 / 组 / 图例 / 数据 / 缺失项
verify_report.md    逐项核验：实体、关系、数值、图例映射、排版
result.json         case_id / artifacts / source_document / evidence / run_status / notes / missing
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

`tests/run_test.sh` 会跑三份示例、`tests/check_spec.py`、`tests/check_semantics.py`、`tests/check_exceptions.py`、`tests/check_layout.py`、`tests/check_c_negatives.py`、`tests/check_d_negatives.py` 与 `tests/check_d3_export.py`。A/B 层额外断言：每个实体/关系/单元格有精确 span；无类型词的符号不得标成 gene；反向关系必须标为 reverse；`by PTEN` 必须只记 parser_warning，不得记成 missing。C 层额外断言：三示例与 redraw fixture 的全部 SVG 图元 bbox 在画布内；`12.4 -> 3` 列错位与删除 SourceSpan 必须被拒绝。D 层额外断言：交换 `from/to`、交换图例颜色、9 字节假 PDF、修改折线/热图数据都必须被独立 verifier 拒绝或改变几何；独立 verifier 不得导入生成器模块。D3 还检查 PNG/PDF 物理尺寸、PDF 字体嵌入、文本层、色彩/线宽与 `run_status` 一致性。

## 8. 已知限制

| 情形 | 行为 |
|---|---|
| 材料只给图片文件名（如 `figure8.png`） | 不读像素、不做 OCR；`missing` 记 `image_material`，`run_status=partial` |
| 扫描版 PDF 无文字层 | `undetermined`，不产图，说明原因 |
| 实体很多 | rank 超过 7 时按 7 列网格折行并加高画布；走线优先外侧通道，密集图仍建议拆图 |
| 单个字母的节点名（A、B） | 仅在工作单兜底路径识别，正文叙述中不识别 |
| 层级成环（A→B→A） | 层级计算有上限，不死循环；两条反向关系都保留 |

## 9. 边界

本技能不判断生物学结论是否正确，只保证"图上出现的每一个实体、关系、数值都能回到材料原文"。材料本身写错时，图会忠实呈现该错误并在 `notes` 标注可疑处；最终科学性仍需作者确认。

success 只表示材料解析、图稿生成与机械核对完成，不表示图稿已达到投稿质量。
