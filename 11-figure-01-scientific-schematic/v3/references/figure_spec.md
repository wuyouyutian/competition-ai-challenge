# spec.json 字段定义

`spec.json` 是材料解析与绘图之间的唯一中间表示。所有字段要么来自材料字面，要么是明确的计算量（坐标、比例、色阶），不存在第三类。

## 顶层

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `case_id` | string | 是 | 来自 `case.json`；缺失时用材料的 sha256 前 12 位 |
| `material_type` | string | 是 | `workorder_relation` / `manuscript_caption` / `data_table` |
| `material` | object | 是 | `{path, kind, sha256, lines}` |
| `figure` | object | 是 | 见下 |
| `entities` | array | 条件 | 机制/关系图必填；图表可为空 |
| `relations` | array | 条件 | 机制/关系图必填；图表可为空 |
| `legend` | array | 是 | 至少 1 项 |
| `data` | object | 条件 | 数据表图必填 |
| `layout` | object | 否 | 分组与层级提示 |
| `missing` | array | 是 | 抽不到的字段，格式 `{field, reason}`；无缺失时为空数组 |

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
| `type` | string | `gene` / `protein` / `compound` / `cell` / `process` / `other`，由后缀词判定 |
| `group` | string | 布局分组，默认按层级 `L0`、`L1`… |
| `level` | number | 拓扑层级，由关系的最长路径计算 |
| `source` | object | `{line, quote}`，`line` 为 1 基行号，`quote` 为该行原文子串 |
| `canonical` | string | 可选；存在粒度歧义时给出图中采用的写法 |
| `alternatives` | array | 可选；`{label, reason}` 列表，列出另一种合理粒度及理由 |

## relations[]

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | `R1`、`R2`… |
| `from` / `to` | string | 实体 id |
| `type` | string | `activation` / `inhibition` / `containment` / `sequence` / `membership` / `unknown`（原文只有箭头、没有关系动词时记为 `unknown`，不猜语义） |
| `verb` | string | 材料中的原动词，如 `促进`、`inhibits` |
| `arrow` | string | `normal`（箭头）/ `inhibition`（T 形）/ `none`（无箭头） |
| `source` | object | `{line, quote}` |

方向约定：`from` 是作用发出方，`to` 是接受方。被动句必须反转后存储，`verb` 保留原词。

## legend[]

| 字段 | 类型 | 说明 |
|---|---|---|
| `key` | string | 与 `relations[].type` 或图表类别同名 |
| `label` | string | 图例显示文字 |
| `color` | string | `#RRGGBB`，取自 `style_guide.md` 的固定调色板 |
| `marker` | string | `arrow` / `bar` / `line` / `swatch` |
| `count` | number | 该类别在图中的条目数；图表为该类别的数据行数 |
| `line` | number | 该类别首次出现的材料行号，作为图例元素的 `data-source` |

## data

| 字段 | 类型 | 说明 |
|---|---|---|
| `table.columns` | array | 原表列名，保持原顺序 |
| `table.rows` | array | 原表数据，字符串原样保留，另存 `numeric` 解析结果 |
| `table.units` | object | 列名 → 单位，从表头括号或单位行提取 |
| `chart.type` | string | `bar` / `line` / `heatmap` |
| `chart.x` / `chart.y` | string | 列名 |
| `chart.series` | string | 分组列名，可空 |
| `chart.categories` | array | 类别顺序，按首次出现排序 |
| `chart.domain` | object | `{y_min, y_max}`，由数据计算，不写死 |

## 校验不变量

1. `entities[].source.quote` 必须是 `material` 对应行原文的子串。
2. `relations[].source.quote` 必须含 `verb`；`type=inhibition` 的引文必须含抑制类词，`type=activation` 必须含促进类词。
3. `legend` 的 `color` 两两不同，且 `count` 之和等于图中图元数（图表为数据行数）。
4. `data.table.rows` 的数值列必须能被 `float()` 解析，否则该行进 `missing`。
5. 所有 SVG 图元的 `data-source` 必须能解析成 `L<n>`，且 `n` 不超过材料行数。
