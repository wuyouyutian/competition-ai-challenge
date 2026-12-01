# 结构化结果规范（所有 Skill 统一）

平台用固定案例实际运行 Skill，每个案例返回一份 `result.json`。五个 Skill 共用同一外层结构，只有 `main_result` 的内容随题目变化。

## 顶层字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | string | 固定 `1.0` |
| `generated_at` | string | ISO 8601 带时区时间戳 |
| `skill` | string | Skill 名称 |
| `case_id` | string | 平台案例标识，取自 `/input/case.json` 的 `case_id` 或 `id` |
| `output_contract` | object | 平台声明的输出契约，原样回显 |
| `<契约字段名>` | any | 契约字段的同名回填（笔记路径、章节表路径、结论条数、案例标识等） |
| `input` | object | 输入标识：`case_json`、`material`、`material_bytes`、`material_sha256`；只记文件名与哈希，不记录私有绝对路径 |
| `run_status` | object | `state` ∈ `success`/`partial`/`undetermined`/`refused`；`label` 中文；`reason`；`human_takeover` 人工接管位置 |
| `main_result` | object | 本题的主结果：`title/year/doi/section_count/sections[]/coverage[]/missing_elements/chunk_count/finding_count/metric_count/draft` 与产物名 |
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

合法键：`page` / `paragraph` / `chunk` / `table` / `figure` / `field` / `formula` / `section` / `offset`。可组合使用，例如 `{"page": 3, "section": "3 Results and discussion", "chunk": "c004"}`。每条结论都要能回到材料定位；无证据的推断须移入 `uncertainty`。

`page` 是**物理页**（从 1 开始）：`doc_extract.py` 按 `\f` 分页给每个 block 记页码，`chunk_text.py` 把页码带成 `page` 与 `pages` 区间，因此笔记的定位不必人工数页。优先用 `page` + `section`，需要更细粒度时再叠加 `chunk` / `paragraph`。

## 章节覆盖表（`main_result.coverage`）

论文骨架的要素逐项核对，缺哪块要明说，不用通用模板硬凑：

| 字段 | 含义 |
|---|---|
| `element` | 要素名：摘要/问题、引言、方法、结果、讨论、结论、限制 |
| `present` | 论文里是否有对应章节标题或正文提及 |
| `found_in` | `heading`（章节标题命中）/ `body`（正文关键词命中）/ `null` |
| `section` | 命中的章节名 |
| `snippet` | 正文命中时的上下文片段，供人工复核 |
| `covered_by_notes` | 回填后的笔记字段是否已覆盖（如 `limitations` 非空） |
| `covered` | `present or covered_by_notes` |

`missing_elements` 是 `covered=false` 的要素清单，会同时写进 `uncertainty`。

## 各题 main_result 约定

| Skill | main_result 关键键 |
|---|---|
| literature-translation | `units[]`（每单元 `chunk_id`、`section`、`source`、`translation`）、`glossary`、`checks`（数值/引文计数与 FAIL/WARN） |
| literature-knowledge-graph | `nodes[]`、`edges[]`（每条带 `evidence`+`source_chunk`）、`stats`、`validation` |
| academic-language-polish | `polished_text`、`edits[]`、`before`/`after` 指标、`recheck` |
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

## 最小调用示例

每个 Skill 的 `examples/` 目录含一组最小输入、调用命令与**示意输出**（标注为示例，非平台正式案例结果）。
