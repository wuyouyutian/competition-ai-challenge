# 结构化结果规范（所有 Skill 统一）

平台用固定案例实际运行 Skill，每个案例返回一份 `result.json`。五个 Skill 共用同一外层结构，只有 `main_result` 的内容随题目变化。

## 顶层字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | string | 固定 `1.0` |
| `generated_at` | string | ISO 8601 带时区时间戳 |
| `skill` | string | Skill 名称 |
| `case_id` | string | 取自 `case.json`（`case_id`/`id`/`name` 依次尝试）；没有 `case.json` 时为 `null`，不编造 |
| `output_contract` | object | `case.json` 里声明的 `output_contract` 原样回显 |
| `<contract 字段>` | 任意 | 每个声明的字段按同名键回填到顶层；产不出的在 `uncertainty.unreported` 里列名，且状态降为 `partial` |
| `input` | object | 输入标识：`identifier`、`basename`、`bytes`、`sha256`；不记录私有绝对路径 |
| `run_status` | object | `state` ∈ `success`/`partial`/`undetermined`/`refused`；`label` 中文；`reason`；`human_takeover` 人工接管位置 |
| `main_result` | object | 本题的主结果：`tex_path` / `bib_path` / `pdf_path` / `change_report` / `diagnose` / `reproduce` / `lint` / `compile` / `undefined_citations` / `undefined_refs` / `template` / `steps` |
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
| intro-related-work-writing | `outline`、`draft`、`claims[]`（声明—证据）、`validation` |
| latex-writing-compilation | `tex_path`、`bib_path`、`lint`（FAIL/WARN）、`compile`（状态/引擎/遍数/`error_count`/`engine_version`/`distribution`，不得伪造 PDF）、`diagnose`（逐条错误与根因）、`reproduce`（复现记录） |

## 编译诊断与复现记录（LaTeX 题专用）

`compile` 的判据与普通人理解的"编译通过"不同，这里写清楚，便于核对：

| 字段 | 含义 |
|---|---|
| `state` | `SUCCESS`（每遍退出码 0 + 本轮新 PDF + 日志无 `!` 错误无未解析引用）/ `PARTIAL`（有 PDF 但引用未解析）/ `FAILED`（日志有错误或无 PDF）/ `ENGINE_NOT_FOUND`（没装引擎，未编译） |
| `error_count` | 日志里**真错误**条数（不含 `Emergency stop` 一类派生噪声） |
| `causes` | 按根因归并后的分组：`kind`、`package`、`count`、`lines`（`文件:行号`） |
| `engine_version` / `distribution` | 取自日志头，如 `XeTeX 3.141592653-2.6-0.999995` / `TeX Live 2023`；日志没给就为 `null`，不补推测值 |

`diagnose.md` 与 `reproduce.md` 总是产出：

- `diagnose.md`：全部错误（不截断）+ 文件:行号 + 根因表 + 可照抄的 `\usepackage` 修复 + 派生噪声清单 + 未解析引用 + overfull 统计。**没有引擎时明确写"没有日志可诊断"**，不编造错误。
- `reproduce.md`：引擎、引擎版本、发行版、编译命令、引擎遍数、参考文献工具、加载的宏包与版本、输入文件的 SHA-256。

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

## 修改记录（`change_report.md`）

每次运行都产出，对应交付要求里的「修改差异、人工确认项」：

- 输入材料标识（文件名、字节数、sha256）与交付源码 sha256；
- 输入是 `.tex` 时给 unified diff（新增/删除行数）；输入是草稿时给结构对应表（章节、`\cite`、表格、图、公式、字符数）；
- 静态检查与编译结果，逐条列出 FAIL 与未解析引用；
- 人工确认项：静态检查 FAIL、未解析引用、编译未达 SUCCESS 时逐条列出。
