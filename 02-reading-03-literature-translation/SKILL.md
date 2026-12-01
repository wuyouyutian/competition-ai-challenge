---
name: literature-translation
description: 学术文献翻译 Skill，把英文论文 PDF/Markdown/TXT 翻译为准确、术语统一的中英对照文档（英译中为主，兼顾中译英），自动保留数值、单位、引文标注与公式编号，并生成术语表和译文质检报告。当用户要求翻译论文、文献、摘要、技术报告，或需要中英对照译文与术语表时使用本 Skill。
---

# 文献翻译（Literature Translation）

## Overview

将论文全文拆成可管理的翻译单元，先建术语表再逐段翻译，最终产出**中英对照 Markdown + 独立 HTML + 术语表 + 质检报告**。脚本处理确定性的提取、分块、排版和校验；语义翻译由执行本 Skill 的模型完成。

## 何时使用

- 用户给出 PDF / Markdown / TXT 文献，要求翻译成中文或中英对照。
- 用户要求「翻译这篇论文 / 摘要 / 方法论」「整理术语表」「检查译文数值是否一致」。
- 反向中译英任务沿用同一流程，翻译时在 `translations.json` 中写入英文译文。

## 工作流

所有脚本位于本 Skill 的 `scripts/` 目录；`python` 指 Python 3。详细翻译规范见 `references/translation_guidelines.md`，种子术语库见 `references/term_base.json`（仅在需要调整术语时读取）。

### 第 1 步：提取文本块

```bash
python scripts/doc_extract.py INPUT.pdf -o work/blocks.json
```

输出 `blocks.json` 含 `id / type / section / text`，类型包括 heading、paragraph、table、caption、formula。PDF 提取优先使用 `pdftotext`，其次 `workbuddy-pdf` CLI、`pypdf`；若平台暴露 `pdf-text-tool` / `ocr-tool`，优先用之。检查 `stats.blocks` 与正文比例；若提取内容过少，改用 `-f md-plain` 或页面渲染核对扫描件。

### 第 2 步：按章节切分

```bash
python scripts/chunk_text.py work/blocks.json -o work/chunks.json --max-chars 1400 --overlap 80
```

每个 chunk 携带 `id`（如 `c001`）、`section`、`text`、`context`（上一单元尾句，用于衔接）。**逐单元翻译，不要跳过**，尤其不要跳过表格、图题与公式说明。

### 第 3 步：建立术语表

```bash
python scripts/make_glossary.py work/chunks.json -o work/glossary.json
```

术语候选已由种子库预填中文。补全空白 `zh` 字段，修正误判（例如把普通大写词误判为缩写），把关键术语的译法写入 `note`。术语表是后续一致性的基准。

### 第 4 步：执行翻译（模型完成）

按 `references/translation_guidelines.md` 逐单元翻译，写出 `work/translations.json`：

```json
[
  {"chunk_id": "c001", "zh": "本研究通过激光定向能量沉积……", "notes": ["VED 按术语表译为体积能量密度"]}
]
```

要求：
- 忠实保留数值、单位、公式编号、图表编号、引文标注 `[1–6]`、缩写与化学式。
- 修复提取造成的断词（`compo nents` → `components`）后再翻译。
- 跨页/跨栏被页眉或分栏切断的段落先合并为一段再译，不得漏译或重译。
- 公式或表格以图片呈现时不猜测内容：标注 `image_formula` / `image_table` 并列入 `uncertainty`。
- 中译英时保持学术时态：背景用现在时，本文实验与结果用过去时。
- 每个 `chunk_id` 必须有非空译文；单元较多时分批写入并合并，避免遗漏。

### 第 5 步：生成双语成品

```bash
python scripts/build_bilingual.py --source work/chunks.json \
  --translations work/translations.json --glossary work/glossary.json \
  -o output/文献翻译.md --html output/文献翻译.html
```

产物按章节排列，逐单元给出原文、译文与译注，并附术语表。

### 第 6 步：质检并修订

```bash
python qa_translation.py --source work/chunks.json \
  --translations work/translations.json --glossary work/glossary.json \
  -o output/质检报告.md [--strict]
```

检查完整性、数值/单位保真、引文保真、缩写与术语一致性、未翻译残留、长度异常。出现 FAIL 必须回到第 4 步修订；WARN 逐条确认后在报告中说明取舍。

## 资源

- `scripts/doc_extract.py`：PDF/MD/TXT → 结构化文本块。
- `scripts/chunk_text.py`：文本块 → 翻译单元。
- `scripts/make_glossary.py`：翻译单元 → 术语候选表（种子库自动填充）。
- `scripts/build_bilingual.py`：译文 → 中英对照 Markdown / HTML。
- `scripts/qa_translation.py`：译文 → 质检报告。
- `references/translation_guidelines.md`：翻译规范、特殊内容处理、自检清单。
- `references/term_base.json`：材料 / 腐蚀 / 相场 / 通用学术种子术语库。

## 交付格式建议

`output/` 下至少包含：`文献翻译.md`、`文献翻译.html`、`术语表.json`、`质检报告.md`；`work/` 保留中间产物以便复核。向用户汇报时给出单元数、术语数、FAIL/WARN 数量及关键修订点。


## 平台交付契约

### 用途与适用条件

把英文论文 PDF/MD/TXT 翻译为术语统一、数值与引文保真的中英对照文档，并给出术语表与质检报告；兼容中译英。

适用于论文、摘要、技术报告的整篇或节选翻译。输入必须是可提取文字的 PDF/MD/TXT；扫描件需先 OCR。

### 调用方式与输入输出

输入：文献文件 + 可选自定义术语库 JSON。输出：`文献翻译.md/.html`、`术语表.json`、`质检报告.md`、`result.json`。

在对话中直接说对应任务即可触发；命令行调用见 `examples/README.md` 与包内 `README.md`。

### 运行必需资源与版本

- Python 3.9+，**仅用标准库**；无第三方 Python 包依赖。
- PDF 文字提取按序尝试：`pdftotext -layout` → `workbuddy-pdf` CLI → 可选 `pypdf`；平台暴露 `pdf-text-tool` / `ocr-tool` 时优先用之；任一可用即可，MD/TXT 输入无需外部工具。
- LaTeX 编译为可选项：本机有 `xelatex`/`pdflatex`/`tectonic` 时才实际编译，无引擎时输出明确指引。
- 所有脚本、模板、词表与规范均随本包提供（`scripts/`、`references/`、`examples/`），路径相对 Skill 根目录，不依赖作者个人文件或手工操作。

### 异常处理

- **PDF 无文本层 / 提取 0 字符**：先尝试 OCR，仍失败则 `run_status=undetermined`，说明材料不可读，不得据此翻译。
- **译文缺块或空译**：质检给 FAIL，回到对应 `chunk_id` 补译后重跑，不交付缺译版本。
- **术语待补**：保留原文术语并列入 `uncertainty`，不自造译法。
- **模型不可用**：仅脚本产物可交付，`run_status=partial`，说明语义翻译未完成。

### 结构化结果（每个案例必须返回）

运行结束写入 `output/result.json`，字段与生成方式见 `references/result_schema.md`，由 `scripts/make_result.py` 组装：输入标识（basename + sha256）、主结果、带 locator 的证据、运行状态、不确定性与未报告项。

- 主结果键：`units[]`（chunk_id/section/source/translation）、`glossary`、`checks`。证据 locator 用 `chunk` + `field`（数值/引文）。
- 状态：正常 `success`；缺译或术语未确认 `partial`；材料不可读 `undetermined`。

### 最小调用示例

`examples/` 含一组输入、完整调用命令与**示意输出**（已标注为示例，非平台正式案例结果）。
