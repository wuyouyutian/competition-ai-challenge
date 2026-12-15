# panel_map.json 字段（v3）

| 字段 | 含义 |
|---|---|
| `case_id` | 案例标识 |
| `title` | 材料首行（图题） |
| `elements[]` | `role`、`role_cn`、`sentence`（面板首句）、`evidence{line,quote,source_hash}`、`values[]`、`entities[]`、`relations[]` |
| `panels[]` | `id`（P1–P4）、`role`、`role_cn`、`missing`、`point`（逐字首句）、`entities`（标签）、`entity_ids`、`values`、`relations`、`evidence{line,quote,source_hash}`、`clauses[]` |
| `entities[]` | `id`、`label`、`panel`、`role`、`source{line,quote,source_hash}` |
| `relations[]` | `id`、`type`、`verb`、`from_label`、`to_label`、`from_id`、`to_id`、`to_kind`、`render`、`label`、`panel`、`role`、`source{line,quote,source_hash}` |
| `values[]` | `id`、`raw`、`value`、`unit`、`status`、`reason`、`panel`、`role`、`source{line,quote,source_hash}` |
| `reading_order` | 固定 `["P1","P2","P3","P4"]` |
| `missing[]` | `field`、`role`、`reason`：缺要素或 `candidate:<kind>:<value>` 漏抽候选 |
| `candidates` | `entities[]`、`relations[]`、`values[]`、`unbound[]`：候选账本，检查 parse 是否漏抽 |
| `source_hash_algo` | `sha256(quote)` |

## 角色判定

- 显式标签：`研究问题`/`问题`→problem，`方法路线`/`方法`→approach，`核心结果`/`结果`→finding，`结论`/`意义`→implication；英文 `Problem`/`Approach`/`Results`/`Conclusion` 同样支持。
- 无标签：按中英文四要素触发词打分，取分数最高且按 `problem/approach/finding/implication` 破同分；行内按 `。；;！？!?` 分句，逗号分句分别归属。
- 标题行（`图 N`、`Table N`、`Figure N`、`Fig. N`）跳过。
- 每个 role 可聚合多个分句/多个值，不丢弃同 role 的第二句。

## 通用候选抽取

- 中文：按通用功能词/动词切分，候选短语长度 2–18；动词作为名词构词成分（如“抑制率”“递送效率”）时受保护，不强行拆开。
- 英文：连续实词组成的最大短语（1–4 词）；过滤功能词、通用动词、单位/浓度形态。
- 拉丁术语/缩写：`pH`、`IC50` 等保留；浓度/单位 token 不作为实体。
- 关系：中文/英文结果效应（主语+提高/降低/增加/抑制/达到等+数值）与通用传递/调控动词；两端必须在同一句 quote 中。
- 数值：通用单位与数值形态；结果数值带单位 `ok`，无单位 `undetermined`，approach 参数 `text_only`。

## 数值状态

| 类别 | 判定 | 处理 |
|---|---|---|
| 结果数值 | finding 面板、带单位 | `status=ok`，画长度编码条/图例，`data-value`、`data-value-encoding="bar"` 与来源行绑定 |
| 无单位结果值 | finding 面板、无单位 | `status=undetermined`，记录原因，**不画**；对应关系 `render=false` |
| 方法参数 | approach 面板的规模/浓度/时长 | `status=text_only`，只随文字展示，不参与视觉编码 |

## 关系与渲染

- 结果效应和通用关系都带 `source{line,quote,source_hash}`。
- 实体：`<rect data-entity-node>` + `<text data-entity>`，均带 `data-source="L<n>"`。
- 关系：关系文字保留 `data-relation`；同时画 `<path data-relation-arrow>`，带 `data-relation-type`、`data-direction="from→to"`、`data-from-id`、`data-to-id`、`data-source="L<n>"` 与 `marker-end`。
- 图例：逐值一条，注明「长度=数值；颜色=数值」。

## 渲染约定

| 项 | 规则 |
|---|---|
| 画布 | 1200×700；面板超界按 `1160 / (40 + n×248 + (n−1)×18)` 收缩 |
| 字号 | 面板正文 10.5、数值 10、关系 8.5、实体节点 8.5；缩放后均不低于 8 pt |
| 层 | `layer-panels`、`layer-entities`、`layer-arrows`、`layer-labels`、`layer-legend`、`layer-annotations` |
| id | 递增/稳定：`panel-N`、`value-N`、`relation-N`、`legend-N`、`entity-N` |
| 来源属性 | 面板/实体节点/实体文字/关系箭头/关系文字/数值条/图例节点带 `data-source="L<n>"` |
| 确定性 | 同一输入两个独立进程、两个干净目录比较完整 SHA-256；固定 JSON 排序与 PDF metadata |
