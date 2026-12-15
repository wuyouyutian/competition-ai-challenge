# spec.json 字段定义

`spec.json` 是材料解析与绘图之间的唯一中间表示。所有字段要么来自材料字面，要么是明确的计算量（坐标、比例、色阶），不存在第三类。

## 顶层

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `case_id` | string | 是 | 来自 `case.json`；缺失时用材料的 sha256 前 12 位 |
| `material_type` | string | 是 | `workorder_relation` / `manuscript_caption` / `data_table` |
| `material` | object | 是 | `{path, kind, sha256, lines}` |
| `source_document` | object | 是 | `{doc_id, path, encoding, sha256, lines}`；材料原文的不可变索引 |
| `semantic_schema` | string | 是 | 当前为 `2.0`；A/B 层语义对象版本 |
| `version` | string | 是 | v5 规范版本 `"5.0"` |
| `change_records` | array | 是 | 生成/编辑记录；生成记录含 `action="generate"`、工具、版本、材料 sha256 |
| `manual_confirmation` | object | 是 | `{required, confirmed, by, note}`；生成默认 `required=false, confirmed=false`，编辑后 `required=true`、`confirmed=false`，等待作者确认 |
| `figure` | object | 是 | 见下 |
| `entities` | array | 条件 | 机制/关系图必填；图表可为空 |
| `relations` | array | 条件 | 机制/关系图必填；图表可为空 |
| `groups` | array | 否 | containment / parallel 组；见下 |
| `legend` | array | 是 | 至少 1 项；实际渲染的唯一图例集合 |
| `legend_by_category` / `legend_by_series` | array | 否 | 仅兼容旧字段：若出现，必须逐项等于已渲染 `legend` 且 verifier 的 `legend_dual_claim` 通过；分组柱图不写这两个字段，不保留未渲染双图例声明 |
| `data` | object | 条件 | 数据表图必填；`data.cells` 为逐单元格来源 |
| `layout` | object | 否 | 分组与层级提示 |
| `missing` | array | 是 | 抽不到的字段，格式 `{field, reason}`；无缺失时为空数组 |
| `parser_warnings` | array | 是 | 候选抽取器产生的伪影（如 `by PTEN`），不记为材料缺失 |
| `semantic_warnings` | array | 是 | span 无法定位、关系方向未确认等语义问题；出现即不得 `success` |

## figure

| 字段 | 类型 | 说明 |
|---|---|---|
| `kind` | string | `mechanism` / `relationship` / `chart` |
| `title` | string | 图题，取自材料首行或 case.json；无来源时留空，不虚构 |
| `canvas.width` / `canvas.height` | number | 用户单位；默认 1200×800 |
| `viewBox` | string | `0 0 W H`，与 canvas 一致 |
| `physical_width_mm` | number | 导出物理宽，默认 180 mm；PNG 像素由它换算 |
| `dpi` | number | 导出分辨率，默认 300 |

## entities[]

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | `E1`、`E2`… 按出现顺序 |
| `label` | string | 材料中的原始写法，不改写、不翻译 |
| `type` | string | `gene` / `protein` / `compound` / `cell` / `process` / `unknown`；只能由来源行中的类型词确认，不能按大小写猜 |
| `type_evidence` | object/null | `{value, word, source, reason}`；`type=unknown` 时为 `null` |
| `group` | string | 布局分组，默认按层级 `L0`、`L1`… |
| `level` | number | 拓扑层级，由关系的最长路径计算 |
| `source` | object | `{line, quote, span_id, char_start, char_end, span_valid}`；`quote` 必须是该行原文子串 |
| `canonical` | string | 可选；存在粒度歧义时给出图中采用的写法 |
| `alternatives` | array | 可选；`{label, reason}` 列表，列出另一种合理粒度及理由 |

## relations[]

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | `R1`、`R2`… |
| `from` / `to` | string | 实体 id |
| `type` / `family` | string | `activation` / `inhibition` / `containment` / `sequence` / `membership` / `unknown`（原文只有箭头、没有关系动词时记为 `unknown`，不猜语义） |
| `verb` | string | 材料中的原动词，如 `促进`、`inhibits` |
| `arrow` | string | `normal`（箭头）/ `inhibition`（T 形）/ `none`（无箭头） |
| `direction` | string | `forward` / `reverse` / `unverified`；由原句主动/被动/箭头语序核对，不由抽取器自报 |
| `direction_basis` | string | 判定依据，如“英文被动句：to 在 by 前、from 在 by 后” |
| `source` | object | `{line, quote, span_id, char_start, char_end, span_valid}` |

方向约定：`from` 是作用发出方，`to` 是接受方。被动句必须反转后存储，`verb` 保留原词；`direction` 是独立复核结果，不是图中的装饰字段。

## groups[]

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | `G1`、`G2`… |
| `kind` | string | `containment` / `parallel` |
| `container` | string | 组容器实体 id（containment 为父实体；parallel 为共同上游/空） |
| `members` | array | 组成员实体 id |
| `relation_ids` | array | 支撑该组的关系 id |
| `source` | object | 该组第一条关系的来源 span |

## legend[]

| 字段 | 类型 | 说明 |
|---|---|---|
| `key` | string | 与 `relations[].type` 或图表类别同名 |
| `label` | string | 图例显示文字 |
| `color` | string | `#RRGGBB`，取自 `style_guide.md` 的固定调色板 |
| `marker` | string | `arrow` / `bar` / `line` / `swatch` |
| `count` | number | 该类别在图中的条目数；图表为该类别的数据行数 |
| `line` | number | 该类别首次出现的材料行号，作为图例元素的 `data-source` |

## SVG 语义属性与渲染闭包（v5）

- 每个 spec 实体、关系、组、图例项必须在 SVG 中有对应语义渲染对象；`data-role` 决定角色，`data-entity` / `data-rel` / `data-group` / `data-key` / `data-category` / `data-series` 给出稳定 ID 或分类。
- 实体主框/容器组标签 `data-entity`、关系路径或组 `data-relation-ids`、组 `data-group`、图例标记/标签 `data-key`；语义元素禁止 `data-source="canvas"`。
- 每个语义对象带 `data-source="L<n>"` 与 `data-span`，且 source/span 必须精确匹配材料原文；图例、轴标题/单位、数值标签也逐项绑定。
- 图表 `data-value` 必须等于 `data.cells[].value` 与 `source.quote`；柱高/折线坐标/热图色块/色条端点由 verifier 从轴刻度和 domain 独立重算。
- 图例颜色/计数/标记形状/线型/箭头与真实图元逐项一致；缺键是 FAIL，不是 WARN。

## data

| 字段 | 类型 | 说明 |
|---|---|---|
| `table.columns` | array | 原表列名，保持原顺序 |
| `table.rows` | array | 原表数据，字符串原样保留，另存 `numeric` 解析结果 |
| `table.units` | object | 列名 → 单位，从表头括号或单位行提取 |
| `table.cells` / `data.cells` | array | 每个单元格 `{row, column, value, numeric, unit, source}`；`source` 是精确 span |
| `chart.type` | string | `bar` / `line` / `heatmap` |
| `chart.x` / `chart.y` | string | 列名 |
| `chart.series` | string | 分组列名，可空 |
| `chart.categories` | array | 类别顺序，按首次出现排序 |
| `chart.domain` | object | `{y_min, y_max}`，由数据计算，不写死 |

## 校验不变量

1. `entities[].source.quote` 与 `relations[].source.quote` 必须是 `material` 对应行原文的子串，且 `span_valid=true`；`span_id` 可回查。
2. `relations[].source.quote` 必须含 `verb`；`type=inhibition` 的引文必须含抑制类词，`type=activation` 必须含促进类词。方向另由 `direction` 字段独立核对。
3. `entities[].type != "unknown"` 时，`type_evidence.word` 必须出现在来源行中；没有类型词时只能是 `unknown`，图上不显示类型标签。
4. `relations[].direction` 必须由原句语序独立核对；`reverse` 或 `unverified` 必须进入 `semantic_warnings`，不得判 `success`。
5. `groups[].members` 的每个实体必须存在，`relation_ids` 必须能在 `relations` 中找到。
6. `legend` 的 `color` 两两不同，且 `count` 之和等于图中图元数（图表为数据行数）。
7. `data.cells` 的每个单元格必须有 `row`、`column`、`value`、`unit`（可空）和精确 `source`；数值列必须能被 `float()` 解析。
8. 所有 SVG 图元的 `data-source` 必须能解析成 `L<n>`，且 `n` 不超过材料行数；语义元素与标注不得使用 `canvas`；B 层 span 进一步给出字符区间。
9. 图表几何不变量：柱 `y/height`、折线点 `cx/cy`、热图格 `x/y/width/height/fill`、色条两端颜色与 domain 标签必须由独立轴刻度模型算出；轴刻度、轴标题、单位、图例计数逐项一致。
10. 编辑不变量：`edit_runner.py` 修改材料源文本并同步 spec span；标签编辑只改目标文本并同步语义 source 属性，数据编辑重算图表；SVG/PNG/PDF 重导出后仍通过同一套独立 verifier。
