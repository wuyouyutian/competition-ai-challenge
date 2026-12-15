# 字段定义

## spec.json

| 字段 | 含义 |
|---|---|
| `title` / `caption` | 图题与图注（图号取自材料首行） |
| `entities[]` | `id`、`label`、`core`、`species`（h/m/r）、`type`（gene/protein/complex/family/process）、`italic`、`compartment`、`compartment_history[]`、`compartment_candidates[]`、`compartment_source`、`source{line,quote}` |
| `edges[]` | `id`、`from`、`to`、`type`、`verb`、`evidence`（strong/direct/inferred）、`label`、`source` |
| `compartments` | 区室顺序，最多 extracellular/membrane/intracellular/nucleus |
| `layout.levels` | 每个实体的层号（去回边后的最长路径） |
| `layout.components` | Tarjan 强连通分量（报告用） |
| `layout.feedback_edges` | DFS 识别出的回边，渲染为右侧绕行 |
| `encodings.color` | `by`、`min`、`max`、`map{实体→0..1}` |
| `encodings.size` | `by=表达量`、`min`、`max`、`map{实体→0..1}`；按 map 缩放实体框，无测量值用中性 0.89 |
| `encodings.width` | `by=证据强度`、`values`、`scale` |
| `metric_sources` | `实体 → 指标 → {line,quote}`；每个 `metrics` 值必须有来源 |
| `encoding_source` | `编码键 → {line,quote,derived_from?}`；声明值与派生值都有来源 |
| `legend_items[]` | `key/kind/label/color/line_width/source_line`；含 `size` 三档尺寸样本，实际渲染的图例项 |
| `compartment_conflicts[]` | 同一跨膜受体出现膜外/胞内时的冲突记录，同时进入 `missing` |
| `missing[]` | 未识别的实体、区室冲突或编码数据 |

## result.json

| 字段 | 含义 |
|---|---|
| `case_id` / `status` | `success` / `partial` |
| `figure` | svg、png、pdf 路径 |
| `counts` | 实体、关系、区室、层级、反馈边 |
| `encodings` | 实际生效的编码 |
| `checks` | pass/fail/skipped 与逐项明细；skipped 不算 PASS；`check.py` 还要求 pass>0 且能力全触发 |
| `sources` | `entities`、`edges`、`metrics`、`encodings` 四类来源，不再只列实体 |
| `uncertainty` | 同 spec.missing |
| `exports` | dpi、渲染器、输出路径；PNG 用 Pillow 读实际像素/DPI，PDF 用 pdfinfo/pdffonts/pdftotext 检查 |
| `compartment_conflicts` | 区室冲突清单；非空时 `status=partial` |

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
