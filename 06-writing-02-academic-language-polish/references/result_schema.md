# 结构化结果规范（所有 Skill 统一）

平台用固定案例实际运行 Skill，每个案例返回一份 `result.json`。五个 Skill 共用同一外层结构，只有 `main_result` 的内容随题目变化。

## 顶层字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | string | 固定 `1.0` |
| `generated_at` | string | ISO 8601 带时区时间戳 |
| `skill` | string | Skill 名称 |
| `case_id` | string | 来自 `/input/case.json` 的案例标识；缺失时留空并记入 `uncertainty.unreported` |
| `output_contract` | object | `/input/case.json` 声明的输出字段（原样保留）；其中已产出的字段同时提升到顶层 |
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

合法键：`page` / `paragraph` / `paragraph_id` / `source_id` / `chunk` / `table` / `figure` / `field` / `formula` / `section` / `offset` / `line`。可组合使用：本 Skill 的修改定位用 `{"paragraph": 2, "offset": 137}`（段落序号 + 原文字符偏移）。每条结论都要能回到材料定位；无证据的推断须移入 `uncertainty`。

## 各题 main_result 约定

| Skill | main_result 关键键 |
|---|---|
| literature-translation | `units[]`（每单元 `chunk_id`、`section`、`source`、`translation`）、`glossary`、`checks`（数值/引文计数与 FAIL/WARN） |
| literature-knowledge-graph | `nodes[]`、`edges[]`（每条带 `evidence`+`source_chunk`）、`stats`、`validation` |
| academic-language-polish | `polished_text`、`edits[]`（每条含 `type`/`offset`/`paragraph`）、`before`/`after` 指标、`recheck`、`guard`（受保护变更的 FAIL/WARN 汇总）、`glossary`（术语表，可选） |
| intro-related-work-writing | `outline`、`draft`、`claims[]`（声明—证据）、`validation` |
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

补充约定：

- `--case /input/case.json` 时，`case_id` 与 `output_contract` 会被写入结果；`output_contract` 中未产出的字段记入 `uncertainty.unreported`，不填占位值。
- `--guard guard.json` 时，守卫汇总写入 `main_result.guard`；**若守卫生成 FAIL，`--status success` 会被自动降为 `partial`** 并写明原因，避免把"改坏了"的稿子标成成功。

## 最小调用示例

每个 Skill 的 `examples/` 目录含一组最小输入、调用命令与**示意输出**（标注为示例，非平台正式案例结果）。
