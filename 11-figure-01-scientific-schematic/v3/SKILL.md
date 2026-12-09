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

`case_runner.py` 是唯一入口，内部依次调用 `parse_material.py` → `build_svg.py` → `export_assets.py` → `verify_figure.py`；四个脚本也可以单独运行，中间产物是 `spec.json`。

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
spec.json           中间表示：实体 / 关系 / 图例 / 数据 / 缺失项
verify_report.md    逐项核验：实体、关系、数值、图例映射、排版
result.json         case_id / artifacts / evidence / run_status / notes / missing
```

`result.json` 的 `run_status` 只有三种取值：

- `success`：所有红线检查通过，且没有 `missing` 项。
- `partial`：产物已生成，但存在 `missing` 字段或排版告警；`notes` 与 `missing` 写明具体限制。
- `undetermined`：材料无法解析（编码、空文件、无可用实体/数值），不产出图，只写原因。

## 5. 方法要点

1. **抽取而非生成**：实体、关系、数值全部来自材料字面；每个图元写 `data-source="L<行号>"`，`evidence` 里带 `locator.line` 与该行原文 `quote`。
2. **方向优先**：`A 抑制 B` 记为 `A --| B`；被动句 `B 被 A 抑制` 反转为 `A --| B`；同一对实体上出现相反关系时保留两条并在 `notes` 标注冲突。
3. **数值不写死**：坐标、柱高、色阶都由 `spec.json.data` 计算；改数据重跑即重绘。
4. **文字即可编辑文字**：所有文字是 `<text>`，不转 path；字号、字族写在 `references/style_guide.md`。
5. **真实渲染**：PNG/PDF 由 SVG 渲染，按 `cairosvg → matplotlib（矢量） → 内置渲染器（位图）` 三级降级，实际命中哪一级写入 `verify_report.md` 与 `result.json.notes`。前两级都产出真矢量 PDF。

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

`tests/run_test.sh` 会跑三份示例并执行 `tests/check_spec.py` 的负例断言：材料中不存在的实体、把抑制改成促进、图例颜色数与类别数不符、数值与源表不符，四类都必须被判错。

## 8. 已知限制

| 情形 | 行为 |
|---|---|
| 材料只给图片文件名（如 `figure8.png`） | 不读像素、不做 OCR；`missing` 记 `image_material`，`run_status=partial` |
| 扫描版 PDF 无文字层 | `undetermined`，不产图，说明原因 |
| 实体超过 6 列 / 单层超过约 10 个 | 自动折行并加高画布；框不重叠，但长边可能交叉，建议拆图 |
| 单个字母的节点名（A、B） | 仅在工作单兜底路径识别，正文叙述中不识别 |
| 层级成环（A→B→A） | 层级计算有上限，不死循环；两条反向关系都保留 |

## 9. 边界

本技能不判断生物学结论是否正确，只保证"图上出现的每一个实体、关系、数值都能回到材料原文"。材料本身写错时，图会忠实呈现该错误并在 `notes` 标注可疑处；最终科学性仍需作者确认。

success 只表示材料解析、图稿生成与机械核对完成，不表示图稿已达到投稿质量。
