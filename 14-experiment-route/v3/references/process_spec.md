# diagram_spec.json 字段

`diagram_spec.json` 是步骤、阶段和装置层的共同中间表示。任何一层都可以为空，但不能用推断值填满空缺。

## 顶层

| 字段 | 含义 |
|---|---|
| `case_id` | 案例标识 |
| `title` | 图题 |
| `source` | 原文字符数、行数 |
| `mode` | `flow` / `route` / `apparatus` |
| `steps[]` | 编号步骤 |
| `edges[]` | 步骤关系 |
| `stages[]` | 技术路线阶段 |
| `entities[]` | 装置部件/设备 |
| `connections[]` | 端口连接 |
| `missing[]` | 材料缺口；非空时结果为 `partial` |
| `numbering[]` | 图上编号与正文编号对照 |

## steps[]

`id`、`order`、`number`（保留原文样式）、`number_style`、`text`、`kind`（normal/parallel/loop/terminal）、`evidence{line,quote}`、`lines[]`、`loop_count`、`loop_back_to`。

## edges[]

`from`、`to`、`kind`（next/parallel/loop_back/terminate）、`explicit`（true/false）、`relation_quote`、`source_span{line,quote}`、`evidence{line,quote}`。

- `explicit=true`：原文写了连接/顺序词；
- `explicit=false`：只由相邻步骤推断，渲染为虚线；不得声称原文已写出该连接；
- `loop_back` 的目标必须存在且在当前步骤之前。

## stages[]

`id`（T1…）、`order`、`label`、`goal`、`methods`、`inputs`、`outputs`、`depends_on`、`milestone`、`evidence{line,end_line,quote}`。

阶段字段只来自显式标签；未写出的字段进入 `missing`。

## entities[]

`id`（E1…）、`label`、`kind`（pump/reactor/collector/valve/sensor/separator/component）、`ports[]`、`source_span{line,quote}`。

## connections[]

`id`（C1…）、`from` / `to`（实体 id）、`from_label` / `to_label`、`from_port` / `to_port`、`medium`、`direction`（forward/reverse）、`explicit`、`source_span{line,quote}`。

连接只能来自结构化字段或显式箭头/管路句；相邻部件不自动生成连接。`medium` 缺失保留空字符串，不补默认物料。

## 状态

- `success`：无 FAIL 且 `missing` 为空；
- `partial`：有 FAIL 或 `missing`；
- `error`：输入无法读取或 PDF 文本抽取失败。
