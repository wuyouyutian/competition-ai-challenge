---
name: literature-structured-notes
description: 文献总结与结构化笔记 Skill，把论文 PDF/Markdown/TXT 整理成分级结构化笔记（一句话速览 + 研究问题/方法/关键发现/数值指标/图表/贡献/局限），每条结论带原文证据与定位，输出可归档的 Markdown、可离线交互的 HTML 与统一结构化结果。当用户要求总结论文、整理文献笔记、做结构化笔记、提取关键结论与指标、写文献速览或需要把几十页文献压缩成可复核笔记时使用本 Skill。
agent_created: true
---

# 文献总结与结构化笔记（Literature Structured Notes）

## Overview

把「读几十页文献 → 整理成笔记」固化为可复核流程：脚本做提取、装配与校验，模型做语义总结。产出分级笔记（L1 一句话速览 + L2 结构化字段，L3 精读笔记按需），每条结论带 `evidence`（原文证据）与 `locator`（定位），无法判断的内容写入 `uncertainty` 而非事实。

## 何时使用

- 用户要求「总结这篇论文 / 整理文献笔记 / 做结构化笔记 / 提炼关键结论与指标」。
- 需要把论文压缩成可归档、可检索、可复核的结构化笔记，而非流水账摘要。
- 需要批量阅读文献并产出统一格式的速览（tldr）。

## 工作流

所有脚本位于 `scripts/`；`python` 指 Python 3。笔记 schema 见 `references/schema.md`，写作指南见 `references/writing_guide.md`，结果信封见 `references/result_schema.md`。

### 第 0 步：一条命令起步（平台案例）

```bash
python scripts/run_case.py --case /input/case.json --out /app/output --work /app/work
```

它读 `case.json` 里的 `case_id`、`output_contract` 与材料路径（没有就给案例目录扫描兜底），然后：

1. 抽 blocks（每个块带 `page`）→ 分块（每个 chunk 带 `page` 与 `pages` 区间）；
2. 切章节、算**章节覆盖表**（摘要/问题、引言、方法、结果、讨论、结论、限制各自命中哪一节、是标题命中还是正文提及）；
3. 生成**骨架草稿** `notes_draft.json`，渲染 `结构化笔记.md` / `.html`，写 `notes.json`、`sections.json`；
4. 写 `result.json`：`case_id` + 契约字段回填 + 四态 `run_status` + 章节覆盖 + 证据 + 不确定项。

草稿状态的 `run_status` 是 `partial`，并在 `uncertainty` 里写明"语义字段待确认"——脚本不替模型编研究问题与结论。回填完成后加 `--final work/notes.json` 再跑一次，状态才会转成 `success`。

### 第 1 步：提取文本块与分块（手工路径）

```bash
python scripts/doc_extract.py INPUT.pdf -o work/blocks.json
python scripts/chunk_text.py work/blocks.json -o work/chunks.json --max-chars 1400 --overlap 80
```

PDF 提取优先 workbuddy-pdf CLI，其次 pdftotext / pypdf。若提取过少，核对扫描件。

章节标题识别覆盖：Markdown `#`、阿拉伯/中文编号（`2.1 试验材料`、`三、结果`）、纯英文节名（Abstract/Results and Discussion/…）、纯中文节名（摘要/引言/材料与方法/结果与讨论/结论/参考文献/致谢/附录）、全大写节名。`\f` 分页符被用来记录每个 block 的**物理页码**，笔记里的 `locator.page` 直接可用，不必人工数页。

### 第 2 步：抽取总结候选（启发式，非结论）

```bash
python scripts/extract_summary.py work/chunks.json -o work/candidates.json
```

产出元数据、指标（数值+单位）、图表题注、关系（因果/比较）与章节提示候选。候选只是线索，必须回到原文确认。

### 第 2.5 步：抽取式填字段（没有模型也能出内容）

```bash
python scripts/draft_fields.py work/chunks.json -o work/fields.json
```

笔记最容易出事的是「研究问题/方法/结论」这三格：留空则笔记没用，编一句则是假证据。这一步走第三条路——**只选原文句子**：

| 字段 | 从哪找 | 取法 |
|---|---|---|
| research_question | 摘要 / 引言 | 命中 aim / here we / 本文 / 旨在 等主题句 |
| method | 方法 / 实验章节 | 命中 we used / 采用 / 制备 / 测试 等操作句 |
| findings | 结果 / 讨论 / 结论 | 优先带数值单位的句子（最多 5 条） |
| contributions | 摘要 / 引言 / 结论 | 命中 contribution / novel / 首次 / 提出 |
| limitations | 讨论 / 结论 | 命中 limitation / future work / 局限 / 有待 |
| tldr.one_liner | 摘要首句 | 超长才截断，并标注「…（截断，原文见 p.N）」 |

四条硬规矩：

1. **每个字都来自原文**：`provenance.<字段>.extraction = "sentence-select"`，附 `quote`、`chunk`、`page`。测试里逐句回原文比对，对不上就算失败。
2. **抽不到就空着**：字段为 `null`，并写进 `uncertainty` 的 `missing_field`，不拿模板句凑数。
3. **跨字段不重复**：已被「研究问题」占用的句子不再进「方法/贡献/局限」（findings 例外，摘要里的结论本来就是发现）。
4. **章节找不到要说明**：章节标题识别失败时退化为全文检索，`provenance.degraded = true` 并在 `note` 里写明。

`run_case.py` 已默认执行这一步，所以命令行跑一次就能得到有内容的笔记；`field_coverage` 会给出「哪几格有内容、来自哪几页」。

### 第 3 步：确认并组织笔记（模型完成，可选改写）

按 `references/schema.md` 写出 `work/notes.json`：

- `meta`：标题/作者/期刊/年份/DOI，缺失标 `unknown`。
- `tldr`：一句话核心贡献 + 3–6 条关键结论（每条带 locator）。
- `structured`：research_question、method、findings、metrics、figures_tables、contributions、limitations、open_questions。
- `relations`：只保留有原文证据的关系。
- `uncertainty`：推断、猜测、未报告项。

要求：每条 findings/metrics/relations 带 `evidence` + `locator`；数值与单位忠实原文；不确定项不得写成事实。

第 2.5 步已经填好的字段可以**改写**成更凝练的表达，但改写必须保留 `evidence`（原文句子）与 `locator`——删掉证据的改写不能进笔记。第 2.5 步没抽到的字段（如局限）由模型补写时，同样要给出原文依据，否则写进 `uncertainty` 而不是当成论文自述。

### 第 4 步：装配笔记

```bash
python scripts/build_notes.py work/notes.json -o output/结构化笔记.md --html output/结构化笔记.html
```

产出可归档 Markdown 与可离线交互 HTML（可折叠字段、证据高亮、指标表）。

### 第 5 步：校验

```bash
python scripts/validate_notes.py work/notes.json -o output/笔记校验报告.md [--strict]
```

检查覆盖率、证据完整性、一致性与红线（推断是否混入结论）。FAIL 回补，WARN 逐条说明。

### 第 6 步：封装结构化结果（手工路径）

```bash
python scripts/make_result.py --skill literature-structured-notes --input INPUT \
  --case /input/case.json \
  --main work/main_result.json --evidence work/evidence.json \
  --uncertainty work/uncertainty.json --status success \
  --artifact output/结构化笔记.md --artifact output/结构化笔记.html \
  --artifact output/notes.json --artifact output/sections.json \
  --output output/result.json
```

`--case` 让信封带上 `case_id` 与 `output_contract`，并按字段名里的关键词回填（`notes/markdown/md` → 笔记 Markdown，`html` → HTML，`json` → notes.json，`section/章节` → sections.json，`count/条数` → 证据条数，`case/标识` → case_id）。产物名要能对上，否则该字段回填为空。

## 资源

- `scripts/run_case.py`：**平台入口**，读 `case.json` 一条命令产出草稿笔记与 `result.json`。
- `scripts/doc_extract.py` / `chunk_text.py`：提取与分块（与其余 Skill 同源），block 与 chunk 均带页码。
- `scripts/extract_summary.py`：候选抽取（数值、图表题注、关系线索）。
- `scripts/draft_fields.py`：**抽取式填字段**——从原文选句填 research_question / method / findings / contributions / limitations 与一句话速览，每句带页码与块号；抽不到就留空，不生成。
- `scripts/build_notes.py`：装配 Markdown + 交互 HTML。
- `scripts/validate_notes.py`：校验。
- `scripts/make_result.py`：统一结构化结果封装。
- `references/schema.md`：笔记字段规范与分级。
- `references/writing_guide.md`：总结与笔记撰写指南、自检清单。
- `references/result_schema.md`：平台统一结果规范（含 `case_id`、`output_contract`、覆盖表）。
- `tests/check_fields.py`：抽取式字段的红线测试——逐句回原文比对、跨字段去重、抽不到留空。
- `environment/resources.yaml`：资源清单与依赖声明。

## 实际测试

本机实测（无模型参与，纯脚本跑）：

```bash
bash tests/run_test.sh
```

| 用例 | 结果 |
|---|---|
| `tests/check_fields.py`（新增红线测试） | **13/13**：全部 quote 逐句回原文比对、跨字段不复用、抽不到留空 |
| `examples/paper_full.txt` 完整案例 | 章节 6、分块 7、字段填充 3/5、发现 2 条、数值指标 6 项、状态 `partial`（草稿） |
| 字段抽取 | 一句话速览/研究问题/方法/关键发现 均抽到并带页码；贡献、局限如实标注"未抽取到" |
| 分块、装配、校验、结果信封 | 全部通过 |

实测暴露并修掉的三处问题（都不是设想出来的）：

| # | 现象 | 根因 |
|---|---|---|
| 1 | 笔记「数值指标」「图表清单」永远为空 | `extract_summary.py` 生成的 `candidates.json` 写出后没人读取，链路断了 |
| 2 | 笔记字段全是「（待确认）」，纯脚本产出空壳 | `draft_notes()` 只搭骨架，语义字段留给模型；没有模型时没有内容 |
| 3 | 字段为空时 `run_case.py` 抛 `AttributeError` | 覆盖判定对 `None.count()` 取子串计数，未判空 |

详细的运行输出与已知限制见 `tests/test-log.md`。

## 平台交付契约

### 用途与适用条件

把论文 PDF/MD/TXT 整理为分级结构化笔记（速览 + 研究问题/方法/发现/指标/图表/贡献/局限），每条结论带证据与定位，产出可归档 Markdown、离线交互 HTML 与统一结构化结果。

适用于论文、综述、技术报告的整篇或节选总结。输入必须是可提取文字的 PDF/MD/TXT；扫描件需先 OCR。

### 调用方式与输入输出

输入：文献文件（PDF/MD/TXT，由 `/input/case.json` 指定）。输出：`结构化笔记.md`、`结构化笔记.html`、`notes.json`、`sections.json`（章节与覆盖表）、`笔记校验报告.md`、`result.json`（含 `case_id` 与契约回填）。

在对话中直接说「总结这篇论文 / 做结构化笔记」即可触发；命令行见 `examples/README.md` 与包内 `README.md`。

### 运行必需资源与版本

- Python 3.9+，脚本**仅用标准库**；无必需第三方包。
- PDF 文字提取按序尝试：`workbuddy-pdf` CLI → `pdftotext -layout` → 可选 `pypdf`；三者皆无时 `run_status=undetermined` 并说明缺什么。
- PDF 元数据（标题/作者/DOI）按序尝试：`pdfinfo` → `pymupdf` → `pypdf`，都没有就留 `unknown`，不猜。
- 所有脚本与规范随本包提供（`scripts/`、`references/`、`tests/`、`examples/`），路径相对 Skill 根目录，不依赖作者个人文件或手工操作。

### 异常处理

- **PDF 无文本层 / 提取 0 字符**：先 OCR，仍失败则 `run_status=undetermined`，说明材料不可读，不得据此总结。
- **字段缺失 / 元数据 unknown**：校验给 WARN，逐项在 `uncertainty.unreported` 说明，不臆造。
- **证据缺失**：findings/metrics/relations 缺 evidence 或 locator 为 FAIL，回到第 3 步补证据，不交付无据结论。
- **模型不可用**：`run_case.py` 仍产出骨架草稿 + 章节覆盖表，`run_status=partial`，并在 `uncertainty` 写清哪些字段待确认。
- **`case.json` 里没有材料路径**：先按键值找，再扫案例目录（跳过 `out/output/work` 等产物目录与 `task.md/SKILL.md/README.md`），仍找不到则 `undetermined`。
- **章节缺失**：覆盖表把摘要/问题、引言、方法、结果、讨论、结论、限制逐项标出，缺失项写进 `uncertainty`，不用通用模板硬凑。

### 结构化结果（每个案例必须返回）

运行结束写入 `output/result.json`（`scripts/make_result.py` 生成，规范见 `references/result_schema.md`）：输入标识（basename + sha256）、主结果、带 locator 的证据、运行状态、不确定性与未报告项。

- 主结果键：`meta`、`tldr`、`structured`（research_question/method/findings/metrics/figures_tables/contributions/limitations/open_questions）、`relations`、`sections`、`coverage`（章节覆盖表）、`missing_elements`。
- 证据 locator 优先 `page`（物理页，block/chunk 已带页码），可再叠加 `section`、`chunk`、`paragraph`、`figure`、`table`、`field`。
- 状态：正常 `success`；部分字段缺失或待确认 `partial`；材料不可读 `undetermined`。

### 最小调用示例

`examples/` 含一组输入、完整调用命令与**示意输出**（已标注为示例，非平台正式案例结果）。

## 边界与限制

- 总结不替代精读；L1/L2 笔记用于归档与快速判断，L3 精读笔记按需生成。
- 候选抽取为启发式，召回有限；语义总结由执行模型完成，必须保留证据可追溯。
- 不查重、不校验科学结论真伪；数值、单位与结论强度词保持原文。
- **抽取式字段是"选句"不是"写摘要"**：读起来可能不如人写的凝练，但它保证每句都能在原文找到。要更凝练就改写，改写必须带证据。
- 章节识别靠标题正则，写法太偏时退化为全文检索（`provenance.degraded=true`）；此时「方法」字段可能抽到摘要里的句子，需人工确认。
- 数值指标的量名取"数值前最近的名词短语"，中文按标点与常见动词切分；切不出像样量名时宁可留空，由 `condition` 列给完整上下文。
- 贡献/局限这两格常常抽不到：很多论文不单列 limitation，只在讨论里带一句。抽不到就留空并写 `missing_field`，**不拿"未来工作"的套话顶替**。
