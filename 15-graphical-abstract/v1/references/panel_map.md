# panel_map.json 字段

| 字段 | 含义 |
|---|---|
| `case_id` | 案例标识 |
| `title` | 材料首行（图题） |
| `elements[]` | `role`（problem/approach/finding/implication）、`role_cn`、`sentence`（原文句）、`evidence{line,quote}`、`values[]` |
| `panels[]` | `id`（P1–P4，固定左到右）、`role`、`role_cn`、`missing`、`point`（逐字要点）、`entities`（按首次出现排序）、`values`、`evidence` |
| `reading_order` | 面板阅读顺序，固定 `["P1","P2","P3","P4"]` |
| `missing[]` | `field`、`reason`：缺要素、数值无单位等 |

## 四要素判定词

| role | 触发词 |
|---|---|
| problem | 研究问题、问题、旨在、目的、探究、提出、假设 |
| approach | 方法、采用、通过、构建、建立、设计、策略、实验 |
| finding | 结果、发现、表明、显示、提高、降低、增加、抑制、增强 |
| implication | 结论、意义、提示、有望、因此、综上、说明、推广 |

标题行（`图 N`、`Figure N`）不参与判定；每行按 `。；` 分句，每个 role 只取首个匹配句。

## 数值规则（两类）

| 类别 | 判定 | 处理 |
|---|---|---|
| 结果数值 | finding 面板、带单位（%、℃、μmol/L、mmol/L、mg/kg、倍、h、min 等） | `status=ok`，进 finding 面板做长度/颜色编码，图例同步 |
| 无单位结果值 | finding 面板、无单位 | `status=undetermined`，记原因，**不画** |
| 方法参数 | approach 面板的规模/浓度/时长（如 1200 个化合物、10 min） | `status=text_only`，只随要点文字展示，不参与视觉编码 |

方法参数不冒充结果，避免“实体张冠李戴”；信息仍在 approach 面板文字里。

## 渲染约定（v1）

| 项 | 规则 |
|---|---|
| 画布 | 1200×700，超出按 `1160 / (40 + n×248 + (n−1)×18)` 收缩 |
| 字号 | 正文 10.5 pt、数值 10 pt；缩放后不低于 8 pt |
| id | 递增计数器，`panel-N`、`arrow-N`、`value-N`、`legend-N` |
| 数值格式 | 统一 `"{:.3f}"`，不直接输出 float |
| 图例 | 每个可画数值一条；注明「长度=数值；颜色=数值」 |
| 确定性 | 同一输入两次渲染字节级一致 |
