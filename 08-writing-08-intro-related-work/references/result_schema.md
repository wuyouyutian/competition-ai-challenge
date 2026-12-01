# 结构化结果规范（所有 Skill 统一）

平台用固定案例实际运行 Skill，每个案例返回一份 `result.json`。五个 Skill 共用同一外层结构，只有 `main_result` 的内容随题目变化。

## 顶层字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | string | 固定 `1.0` |
| `generated_at` | string | ISO 8601 带时区时间戳 |
| `skill` | string | Skill 名称 |
| `case_id` | string | 取自 `case.json`；没有则 `null`，不编造 |
| `output_contract` | object | `case.json` 声明的契约原样回显；各字段按同名键回填到顶层，缺的进 `unreported` |
| `input` | object | 输入标识：`identifier`、`basename`、`bytes`、`sha256`；不记录私有绝对路径 |
| `run_status` | object | `state` ∈ `success`/`partial`/`undetermined`/`refused`；`label` 中文；`reason`；`human_takeover` 人工接管位置 |
| `main_result` | object | 本题的主结果（见下表） |
| `evidence` | object | `count` + `items[]`，每条含 `claim` 与 `locator` |
| `uncertainty` | object | 不确定项与 `unreported[]` 未报告项 |
| `artifacts` | array | 本次运行产出的其他文件路径 |

## 运行状态（必须如实选择）

- `success`：全程完成，主结果可用。
- `partial`：部分完成；说明哪部分完成、哪部分未完成及原因。
- `undetermined`：材料缺失、无法解析或证据不足，**不得写成事实**。
- `refused`：任务超出适用范围；说明原因与可人工接管位置。

材料缺失、无法判断、运行失败三者必须分别说明，不能合并成一种状态。

## 证据定位（locator 至少含一个）

合法键：`page` / `paragraph` / `chunk` / `table` / `figure` / `field` / `formula` / `section` / `offset`。可组合使用，例如 `{"chunk": "c004", "paragraph": 2}`。每条结论都要能回到材料定位；无证据的推断须移入 `uncertainty`。

## 各题 main_result 约定

| Skill | main_result 关键键 |
|---|---|
| literature-translation | `units[]`（每单元 `chunk_id`、`section`、`source`、`translation`）、`glossary`、`checks`（数值/引文计数与 FAIL/WARN） |
| literature-knowledge-graph | `nodes[]`、`edges[]`（每条带 `evidence`+`source_chunk`）、`stats`、`validation` |
| academic-language-polish | `polished_text`、`edits[]`、`before`/`after` 指标、`recheck` |
| intro-related-work-writing | `outline`、`draft`、`claims[]`（声明—证据）、`validation`、`plan_audit`（分组数/空白链/贡献对齐/元数据） |
| latex-writing-compilation | `tex_path`、`bib_path`、`lint`（FAIL/WARN）、`compile`（状态与命令，不得伪造 PDF） |

## 生成方式

由各 Skill 的 `scripts/make_result.py` 组装，输入是模型产出的三个 JSON 片段：

```
python scripts/make_result.py --skill NAME --input CASE \
  --main work/main_result.json --evidence work/evidence.json \
  --uncertainty work/uncertainty.json --status success \
  --artifact output/xxx --output output/result.json
```

脚本会校验：证据 locator 合法、状态与载荷一致、`success` 必须有主结果、`undetermined`/`refused` 必须给出原因。校验失败返回非零退出码，不产出误导性结果。

## 最小调用示例

每个 Skill 的 `examples/` 目录含一组最小输入、调用命令与**示意输出**（标注为示例，非平台正式案例结果）。

## 事实性核对（本 Skill 特有）

`main_result.grounding` 给出 `{units, ok, weak, fail}`；`evidence` 里每条声明带 `locator.chunk`。

- `OK`：声明中的数字都在所引文献原文里，且字面重合 ≥0.45；
- `WEAK`：重合 0.25–0.45，或材料与草稿语言不同（只核数字），需人工确认；
- `FAIL`：原文没有该数字，或重合 <0.25 —— 该声明不得留在稿子里。

`run_status.state` 只在 `validation.fail == 0`、`grounding.fail == 0` 且 `plan_audit.fail == 0` 时为 `success`。

## 计划审计（本 Skill 特有）

`main_result.plan_audit` 给出 `{fail, warn, info, blocks, groups, gap_claims, contributions, references}`，
明细见 `plan_audit.md`：

- `分组`：相关工作是否按技术路线（`group`）分组、组内是否给出比较维度（`compare`）；
- `空白`：研究空白是否由已引工作推出（`gap_from`），推导链逐条列在报告里；
- `贡献`：每条 `contributions[]` 是否有本文证据或图表锚点；数字能否回到材料 —— 缺失判 **FAIL**；
- `元数据`：`references` 的 DOI 是否真的出现在该文献原文中，不一致判 WARN。
