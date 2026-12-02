---
name: academic-language-polish
description: 学术语言润色 Skill，对英文/中文论文草稿做可审计的最小编辑：自动检测长句、冗词、口语化、逻辑连接冗余、术语写法不统一、标点与中英文混排问题，由模型逐条确认后按类型应用，并用语义守卫核验数值、单位、引文、图表指向、限定强度与否定范围未被改动，输出润色稿、逐条修改清单（含类型、位置、理由）与前后对比报告。当用户要求润色论文、摘要、引言、方法或结果章节，检查学术英语表达，统一术语与缩写，或核对润色前后是否改变原意时使用本 Skill。
---

# 学术语言润色（Academic Language Polish）

把「凭感觉改句子」变成可复核的流程：**脚本做确定性检测与应用，模型做语义判断，守卫做语义保全核验**。最终交付润色稿、带类型与位置的逐条修改清单、前后量化对比，以及"没有改坏"的机械证据。

## 何时使用

- 「帮我把这段英文摘要润色成期刊风格」「检查这篇论文的语言问题」。
- 「把中文草稿改得更学术」「指出中式英语与直译腔」。
- 「统一全文术语与缩写写法」。
- 「给出润色前后对比 / 逐条修改说明 / 证明结论强度没变」。

不适用：纯内容问答、事实核查、代写新内容。遇到这类请求应说明不在范围内，不擅自改写。

## 核心原则：最小编辑 + 语义保全

1. **能改词不改句，能改句不改段**；不整段重写。
2. **四类东西永不改动**：数值与单位、引文标记、图表/公式指向、限定强度与否定范围。
3. 任何确实需要改动上述四类的场景，必须在 `edits.json` 中用 `allow_change` + `allow_reason` 显式声明，否则守卫判 FAIL。

## 输入

- `/input/case.json`：案例元数据，含 `case_id` 与 `output_contract`（本题要求的输出字段）。
- 草稿材料：`.docx` / `.pdf` / `.md` / `.txt`，或对话中直接粘贴的文本。
- 先读 `case.json` 确认 `output_contract` 要求哪些字段（常见为润色文本、修改清单、前后指标、复检结果），再开始。

## 工作流

脚本位于 `scripts/`。润色前按语言读 `references/style_guide_en.md` 或 `references/style_guide_zh.md`。

### 第 0 步：一条命令跑完（推荐）

```bash
python scripts/case_runner.py --case /input/case.json --out /app/output --work /app/work
```

它串起第 1–7 步。关键在第 4 步：原来这里必须由模型逐条写 `edits.json`，
没有模型时链路就断在问题清单上。`auto_edits.py` 补上了**能确定性判定的最小编辑**：

| 规则 | 例子 |
|---|---|
| 拆名词化结构 | 「本文对 X 的 Y 进行了研究」→「本文研究了 X 的 Y」 |
| 删重复因果标记 | 「由于 A 的作用，因此」→「由于 A，」 |
| 删空引导语 | 「可以看出，」「it can be seen that」→ 直接给事实 |
| 口语词换学术表述 | 「非常有效地」→「显著」（**强度档位不变**） |
| 英文学术语域 | 「in order to」→「to」、「was carried out」→「was performed」 |

每条候选编辑落地前都会比对一次受保护项计数（数值/单位、引文、图表指向、限定词、否定、程度强度），
**任何一类变了就丢弃**并记进 `edits.json.meta.json` 的 `skipped`。所以产出的 edits.json 交给守卫一定是 PASS 的。
改不动的就不改——宁可交一份改动很少的稿，也不交一份读起来漂亮但动了事实的稿。

### 第 1 步：取得纯文本（手工路径）

```bash
python scripts/doc_extract.py draft.docx -o work/blocks.json
python -c "import json;d=json.load(open('work/blocks.json',encoding='utf-8'));open('work/draft.txt','w',encoding='utf-8').write('\n\n'.join(b['text'] for b in d['blocks']))"
```

支持 `.docx` / `.pdf` / `.md` / `.txt`；PDF 后端按 `pdftotext -layout` → `workbuddy-pdf` → `pypdf` 尝试。用户直接给文字或纯文本文件时跳过此步。

### 第 2 步：建立术语表

```bash
python scripts/build_glossary.py work/draft.txt -o work/glossary.json --check
```

抽取缩写-全称、连字符变体（`phase-field` / `phase field`）、大小写变体与中英对照。**规范写法取草稿中最高频的形式**，脚本不发明术语。`--check` 会列出需要统一的条目。

### 第 3 步：自动检测

```bash
python scripts/analyze_style.py work/draft.txt -o work/before.json --lang auto --glossary work/glossary.json
```

检测项：英文长句（>40 词）、缩写与口语化句首、冗词短语、被动比例、实词重复、缩写未定义、术语写法与术语表不一致、标点空格与数值单位间距；中文长句（>90 字）、口语词、冗余名词化、**因果连词重复（由于……因此）**、空引导句（可以看出、众所周知）、程度副词、连续「的」、中英标点混用。每条问题带 `id / original / category / severity / suggestion / explanation`。

### 第 4 步：制定修改清单（模型完成，可选增强）

> 只跑脚本时这一步由 `auto_edits.py` 代做，产出 `extraction: "rule"` 的编辑；
> 模型可以在其基础上补语义改写（重组长句、调整论证顺序），但**不得动受保护项**。

读 `before.json`、`glossary.json` 与对应风格指南，逐条判断；误报忽略。格式：

```json
[
  {"id":"i001","type":"冗余精简","old":"in order to","new":"to",
   "reason":"冗词精简","occurrence":1},
  {"id":"i002","type":"长句拆分","old":"……40 词长句……","new":"……拆成两句……",
   "reason":"主句过长，拆分并保留因果连词","occurrence":1}
]
```

要求：

- `type` **必填**，取值：`语法` / `术语统一` / `语气语域` / `冗余精简` / `长句拆分` / `标点格式` / `中译英改写` / `需作者确认`。
- `old` 必须与原文逐字一致（可从 `before.json` 的 `original` 复制）；重复出现时用 `occurrence` 指定第几处。
- 只改语言。数值、单位、样品编号、引文标注、公式编号、图表指向、限定词（may / suggest / indicate / 可能 / 往往）不得改动。
- 拿不准的专业表达保留原文，`type` 用 `需作者确认`，在 `reason` 里写明疑点。
- 确实要动受保护内容（例如作者要求把 `may` 改掉），用 `"allow_change":["hedge"],"allow_reason":"作者确认删除限定词"` 显式声明。

### 第 5 步：应用 + 语义守卫 + 复检

```bash
python scripts/apply_polish.py --original work/draft.txt --edits work/edits.json \
  -o output/润色稿.txt --changelog work/changelog.json \
  --recheck --guard work/guard.json
```

- 按原文偏移倒序应用，避免相互覆盖；`changelog.json` 记录每条的类型、段落、字符偏移、行号与前后上下文。
- `--guard` 对每条编辑比对受保护类（`num` / `unit` / `cite` / `xref` / `hedge` / `neg`），删掉限定词或引文即判 FAIL。
- `--recheck` 在**润色稿同目录**生成 `polished_report.json`（即 `output/polished_report.json`）。

出现 `failed` 条目时修正 `edits.json` 后重跑；出现守卫 FAIL 时逐条复核，确认确属作者意图才用 `allow_change` 放行。

### 第 6 步：生成报告

```bash
python scripts/build_report.py --before work/before.json \
  --after output/polished_report.json --changelog work/changelog.json \
  --glossary work/glossary.json --guard work/guard.json \
  --original work/draft.txt --polished output/润色稿.txt \
  -o output/润色报告.md --html output/润色报告.html
```

报告含：问题数量对比、文本指标、术语表、修改清单（类型｜位置｜前｜后｜理由）、上下文对照、语义守卫结果、逐段对照、未应用项说明。位置为「段号·字符偏移」，可据此回原文核对。

### 第 7 步：组装结构化结果

```bash
python scripts/make_result.py --skill academic-language-polish \
  --input work/draft.txt --case /input/case.json \
  --main work/main_result.json --evidence work/evidence.json \
  --uncertainty work/uncertainty.json --guard work/guard.json \
  --status success \
  --artifact output/润色稿.txt --artifact output/润色报告.md \
  --output output/result.json
```

- `--case` 把 `case_id` 与 `output_contract` 声明的字段带进 `result.json`；未产出的字段记入 `uncertainty.unreported`，不伪造。
- `--guard` 有 FAIL 时，`--status success` 会被自动降为 `partial` 并写明原因。

## 资源

- `scripts/doc_extract.py`：PDF/DOCX/MD/TXT → 文本块。
- `scripts/build_glossary.py`：草稿 → 术语表（缩写/连字符/大小写/中英对照）。
- `scripts/analyze_style.py`：文本 → 风格问题 JSON（可注入术语表；每条带 `offset` 定位）。
- `scripts/auto_edits.py`：**问题清单 → 最小编辑**。只做确定性替换，每条候选在落地前比对受保护项计数，变了一律丢弃。
- `scripts/case_runner.py`：**平台入口**，读 `case.json` 一条命令跑完整链路并写 `result.json`。
- `scripts/apply_polish.py`：原文 + 修改清单 → 润色稿 + 变更日志（类型、位置、上下文）。
- `scripts/guard_edits.py`：修改清单 → 语义保全校验（数值/单位、引文、图表指向、限定词、否定、**程度强度**）。
- `scripts/build_report.py`：前后检测 + 变更日志 → Markdown/HTML 报告。
- `scripts/make_result.py`：组装 `result.json`（含 `case_id` 与 `output_contract`）。
- `references/style_guide_en.md` / `style_guide_zh.md`：语言规则、因果强度分层、限定词保留清单。
- `references/result_schema.md`：结构化结果字段与 locator 约定。
- `tests/check_guard.py`：守卫红线测试（该拦的 9 类必须拦住、不该拦的 4 类不能误报）。
- `tests/run_test.sh`：一条命令跑全链路（含数值保全与手工路径回归）。
- `environment/resources.yaml`：资源清单、入口、依赖与产物声明。

## 交付格式建议

`output/` 下含 `润色稿.txt`、`润色报告.md`、`润色报告.html`、`result.json`；`work/` 保留 `glossary.json`、`before.json`、`edits.json`、`changelog.json`、`guard.json`。汇报时给出：修改条数与类型分布、问题数变化、守卫 FAIL/WARN 数、术语统一条数。

## 实际测试

```bash
bash tests/run_test.sh
```

| 环节 | 实测 |
|---|---|
| `tests/check_guard.py` | **15/15**——9 类该拦的（数值/单位/删数值/引文/图表/强度升/强度降/限定词/否定）全部拦住；4 类不该拦的（名词化拆解、删空引导语、同档强度替换、同义动词）零误报 |
| 一键入口 | 编辑 4 条、守卫 0 FAIL、契约 4 项全填、证据 4 条、状态 `success` |
| 数值保全 | 原文数值集合与润色稿逐一相同 |
| 手工路径回归 | 示例 `edits_example.json` 仍能应用，守卫 0 FAIL |
| 重复运行 | 两次编辑数与状态一致 |

示例摘要的实际改动：

| 原文 | 润色后 |
|---|---|
| 本文对 AlCoCrFeNi2.1 高熵合金的腐蚀行为进行了研究 | 本文研究了 AlCoCrFeNi2.1 高熵合金的腐蚀行为 |
| 由于微电偶腐蚀的作用，因此导致局部溶解…… | 由于微电偶腐蚀，导致局部溶解…… |
| 可以看出，Nb 微合金化是非常有效地降低了腐蚀电流密度 | Nb 微合金化是显著降低了腐蚀电流密度 |

三处「跑出来才发现」的问题（已修）：`apply_polish` 要求 edits.json 是纯数组（auto_edits 原来输出了带元数据的对象）；
`build_report` 的 `--before/--after` 要的是 analyze_style 的 JSON 而非纯文本；守卫原先漏了程度副词这一类。

## 边界与限制

- 自动检测是启发式，存在误报与漏报；模型必须逐条确认后再写入修改清单。
- 守卫只保证**可机械识别的**语义要素不变（数字、单位、引文、图表指向、限定词、否定词），不判断论证是否成立。
- 不检查科学正确性、实验设计、查重与引用真伪；不替换数值和引文。
- 中文与英文规则分开；混合文本按主导语言检测，必要时分语言各跑一次并合并。

## 异常处理

- **编辑应用失败**（`failed > 0`）：原文被改动或片段不匹配；重新从 `before.json` 取原文再应用。
- **守卫 FAIL**：逐条复核；确属作者意图则加 `allow_change` + `allow_reason`，否则撤回该条编辑。
- **复检仍有问题**：写入 `uncertainty`，状态设 `partial`，不假装清零。
- **术语表内部冲突**（同一概念两个规范写法）：以原文高频形式为准，并把冲突写进 `uncertainty`。
- **文本为空 / 编码混乱**：`run_status=undetermined` 并说明原因，不输出空润色稿冒充成功。
- **超长文本**：按章节分批处理，每批独立跑守卫，最后合并 changelog。
- **目标文体不明**：默认按期刊研究论文语域处理，并在报告口径说明中声明这一假设。

## 平台交付契约

- Python 3.9+，仅标准库；无第三方依赖。
- PDF 后端：`pdftotext` → `workbuddy-pdf` → `pypdf`；平台提供 `pdf-text-tool` / `ocr-tool` 时优先。
- 每个案例写 `output/result.json`，含 `case_id`、`output_contract` 字段、`run_status`、`evidence`、`uncertainty`、`artifacts`、`main_result.guard`。
- 证据 locator 用 `paragraph` + `offset`（或 `line`），与 `references/result_schema.md` 一致。
- `examples/` 含最小调用示例与自检脚本（示意，非平台正式案例结果）。
