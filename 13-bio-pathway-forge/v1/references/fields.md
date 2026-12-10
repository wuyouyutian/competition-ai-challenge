# 字段定义

## spec.json

| 字段 | 含义 |
|---|---|
| `title` / `caption` | 图题与图注（图号取自材料首行） |
| `entities[]` | `id`、`label`、`core`、`species`（h/m/r）、`type`（gene/protein/complex/family/process）、`italic`、`compartment`、`source{line,quote}` |
| `edges[]` | `id`、`from`、`to`、`type`、`verb`、`evidence`（strong/direct/inferred）、`label`、`source` |
| `compartments` | 区室顺序，最多 extracellular/membrane/intracellular/nucleus |
| `layout.levels` | 每个实体的层号（去回边后的最长路径） |
| `layout.components` | Tarjan 强连通分量（报告用） |
| `layout.feedback_edges` | DFS 识别出的回边，渲染为右侧绕行 |
| `encodings.color` | `by`、`min`、`max`、`map{实体→0..1}` |
| `encodings.width` | `by=证据强度`、`values`、`scale` |
| `missing[]` | 未识别的实体、别名或编码数据 |

## result.json

| 字段 | 含义 |
|---|---|
| `case_id` / `status` | `success` / `partial` |
| `figure` | svg、png、pdf 路径 |
| `counts` | 实体、关系、区室、层级、反馈边 |
| `encodings` | 实际生效的编码 |
| `checks` | pass/fail 与逐项明细 |
| `sources` | 实体到材料行号 |
| `uncertainty` | 同 spec.missing |
| `exports` | dpi、渲染器、输出路径 |

## 边类型与端点

| 类型 | 端点 | 颜色 |
|---|---|---|
| activation | 箭头 | 蓝 |
| inhibition | T 形 | 灰 |
| phosphorylation | 箭头 + P | 棕 |
| ubiquitination | 箭头 + Ub | 紫 |
| binding | 双圆点无箭头 | 灰 |
| recruitment | 虚线箭头 | 青 |
| transport | 双箭头 | 深蓝 |
| containment | 虚线 | 浅灰 |
