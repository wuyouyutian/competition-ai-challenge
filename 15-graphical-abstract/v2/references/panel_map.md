# panel_map.json 字段（v2）

| 字段 | 含义 |
|---|---|
| `case_id` | 案例标识 |
| `title` | 材料首行（图题） |
| `elements[]` | `role`、`role_cn`、`sentence`（面板首句）、`evidence{line,quote}`、`values[]`、`entities[]`、`relations[]` |
| `panels[]` | `id`（P1–P4）、`role`、`role_cn`、`missing`、`point`（逐字首句）、`entities`（标签）、`entity_ids`、`values`、`relations`、`evidence{line,quote}`、`clauses[]` |
| `entities[]` | `id`、`label`、`panel`、`role`、`source{line,quote}` |
| `relations[]` | `id`、`type`、`verb`、`from_label`、`to_label`、`from_id`、`to_id`、`to_kind`、`render`、`label`、`panel`、`role`、`source{line,quote}` |
| `values[]` | `id`、`raw`、`value`、`unit`、`status`、`reason`、`panel`、`role`、`source{line,quote}` |
| `reading_order` | 固定 `["P1","P2","P3","P4"]` |
| `missing[]` | `field`、`role`、`reason`：缺要素 |

## 角色判定

- 显式标签：`研究问题`/`问题`→problem，`方法路线`/`方法`→approach，`核心结果`/`结果`→finding，`结论`/`意义`→implication；标签后的整句/多分句继承该 role。
- 无标签：按四要素触发词打分，取分数最高且按 `problem/approach/finding/implication` 破同分；行内按 `。；;` 分句，逗号分句分别归属，避免一句多要素只取第一个匹配。
- 标题行（`图 N`、`Table N`、`Figure N`、`Fig. N`）跳过。
- 每个 role 可聚合多个分句/多个值，不再丢弃同 role 的第二句。

## 数值状态

| 类别 | 判定 | 处理 |
|---|---|---|
| 结果数值 | finding 面板、带单位（%、℃、μmol/L、mmol/L、nmol/L、mg/kg、mg/L、μg/mL、倍、h、小时、天、min） | `status=ok`，画柱/图例，`data-value` 与来源行绑定 |
| 无单位结果值 | finding 面板、无单位 | `status=undetermined`，记录原因，**不画**；对应关系 `render=false` |
| 方法参数 | approach 面板的规模/浓度/时长（如 1200 个化合物、10 min） | `status=text_only`，只随文字展示，不参与视觉编码 |

## 关系

- 结果效应：`主语 + 提高/降低/升高/下降/增加/减少/抑制/增强/达到/降至/升至/提升 + 数值`；数值状态决定 `render`（仅 `ok` 画）。
- 通用关系：`递送/限制/抑制/激活/结合/促进/介导/靶向` 的显式主宾结构；两端文本必须在原句 quote 中。
- 所有关系都带 `source{line,quote}`；SVG 中 `data-relation` 和 `data-source` 逐条对应。

## 渲染约定

| 项 | 规则 |
|---|---|
| 画布 | 1200×700；面板超界按 `1160 / (40 + n×248 + (n−1)×18)` 收缩 |
| 字号 | 面板正文 10.5、数值 10、关系 9；缩放后均不低于 8 pt |
| 层 | `layer-panels`、`layer-entities`、`layer-arrows`、`layer-labels`、`layer-legend`、`layer-annotations` |
| id | 递增/稳定：`panel-N`、`value-N`、`relation-N`、`legend-N`、`entity-N` |
| 来源属性 | 面板/实体/关系/数值/图例节点带 `data-source="L<n>"` |
| 确定性 | 同一输入两个独立进程、两个干净目录比较完整 SHA-256；固定 JSON 排序与 PDF metadata |
