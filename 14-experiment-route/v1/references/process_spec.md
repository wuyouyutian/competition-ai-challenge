# process_spec.json 字段

| 字段 | 含义 |
|---|---|
| `case_id` | 案例标识 |
| `source` | 原文字符数与行数 |
| `steps[]` | `id`、`order`、`number`（保留原文编号样式）、`number_style`（circled/arabic/step_en/step_zh）、`text`、`kind`（normal/parallel/loop/terminal）、`evidence{line,quote}`、`lines[]`、`loop_count`、`loop_back_to` |
| `edges[]` | `from`、`to`、`kind`（next/parallel/loop_back/terminate）、`evidence{line,quote}` |
| `missing[]` | `field`、`reason`：未写循环次数、返回目标不存在、并行后无汇合等 |
| `numbering[]` | 图号与正文编号的对照底稿 |

## 编号识别

带圈数字 ①–⑳、阿拉伯数字 `1.` `1、` `1)`、`Step N`、`步骤 N`；原文用带圈就保留带圈，不重排成阿拉伯数字。

## 边的生成规则

- 相邻步骤默认 `next`；前一步为并行时记 `parallel`。
- 目标步骤为终止步骤时，边记为 `terminate`（替代 `next`）。
- `重复 N 次，返回第 k 步` 额外生成 `loop_back`，目标必须是已存在的更早步骤。
- 材料未写清的关系不补，写入 `missing`。

## 布局与导出（v1）

- 主序列单列自上而下；并行段每个步骤独立成节点、同排并列，各自连到块后的汇合点。
- 回边从右侧绕回，虚线并标 `loop_back`；终止步双线边框。
- SVG 五层：背景、节点、边、文本；文字全部 `<text>`，编号用原文样式。
- 导出 PNG 300 dpi 与矢量 PDF。
