---
name: intro-related-work-writing
description: 引言与相关工作写作 Skill。从论文/草稿中抽取 CARS 修辞移动，生成结构化大纲、声明—证据对照表和带引用键的引言/相关工作草稿，并校验章节结构、引用完整性与证据支撑。当用户要求写论文引言、相关工作、研究背景、文献综述段落，或需要把多篇文献组织成「已有进展—研究空白—本文做法」时使用本 Skill。
---

# 引言与相关工作写作

## 概述

引言写不好通常不是语言问题，而是**修辞移动缺失**：没有明确建立领域、指出空白、占据空白。相关工作写成作者流水账，也会削弱论证。本 Skill 把过程固化为：

1. 从真实文献中抽取 CARS 修辞移动候选；
2. 由模型/作者确认后写成结构化 `plan.json`（声明 + 证据 + 分组 + 贡献）；
3. **成稿前先审计划**：相关工作是否分组比较、空白是否由已引工作推出、每条贡献是否有本文证据；
4. 脚本生成大纲、分组/贡献对照表和段落式草稿（带 `[@key]`）；
5. 自动校验结构、引用键、证据支撑与长句，并做计划审计。

## 资源

- `scripts/case_runner.py`：**案例入口**，读 `/input/case.json` → 抽取/分块/候选移动 →（有 `plan.json` 时）成稿 → 核对 → 审计 → 写 `/app/output/result.json`
- `scripts/extract_moves.py`：从 `chunks.json` 抽取修辞移动候选。
- `scripts/build_outline.py`：由 `plan.json` 生成大纲与**段落式**草稿（按技术路线分组）。
- `scripts/ground_check.py`：事实性核对——声明里的数字是否出现在原文、字面重合度是否够。
- `scripts/validate_draft.py`：校验草稿（结构、引用键、证据、可读性，并调用事实性核对）。
- `scripts/plan_audit.py`：**计划审计**——相关工作是否分组比较、空白是否由已引工作推出、每条贡献是否有本文证据、引用 DOI 是否真实。
- `scripts/make_change_report.py`：修改记录（产出统计、来源映射、人工确认项）。
- `environment/resources.yaml`：资源入口（依赖、系统工具、输入输出路径）。
- `references/cars_model.md`：修辞移动定义与段落建议。
- `references/citation_format.md`：引用键与格式约定。
- `references/writing_guidelines.md`：中英文写作规范与常见错误。

## 工作流程

### 第 0 步：读案例（正式评测必做）

```bash
python scripts/case_runner.py --case /input/case.json --out /app/output --work /app/work
```

`case_runner.py` 会：读 `case_id` 与 `output_contract`；按 `case.json` 的 `papers`/`materials` 找到论文材料（清单没写清楚时扫描 `/input`）；逐篇抽取、分块（带引用键）、抽修辞移动；**若 `work/plan.json` 存在**则生成大纲与段落式草稿、做事实性核对、结构校验与计划审计，写 `result.json`。

`plan.json` 需要模型按第 2 步写出——这一步是语义工作，脚本不代劳。没有它时 `case_runner` 只交预处理结果，状态 `partial` 并说明缺什么。

### 第 1 步：准备文本

```bash
python scripts/doc_extract.py PAPER.pdf --max-chars 12000 -o work/blocks.json
python scripts/chunk_text.py work/blocks.json -o work/chunks.json
python scripts/extract_moves.py work/chunks.json -o work/moves.json
```

多篇文献时分别抽取，**分块时用 `--key` 标注文献**：

```bash
python scripts/chunk_text.py work/wang.blocks.json -o work/wang.chunks.json --key wang2026mic
```

`--key` 写进每个 chunk，事实性核对才能按文献对回原文；不标也能跑，但只能整体比对并在结果里提示。

### 第 2 步：写 plan.json

按 `references/cars_model.md` 组织 `blocks`，每条声明必须带 `evidence` 引用键。示例：

```json
{
  "title": "Nb 微合金化提升双相不锈钢耐微生物腐蚀性能",
  "research_question": "Nb 微合金化能否通过析出物—夹杂物协同作用抑制 MIC？",
  "contribution": "建立析出物—夹杂物—生物膜—钝化膜的关联路径",
  "contributions": [
    {"text": "给出 Nb 改性后钝化膜稳定性的定量增益", "evidence": ["wang2026mic"], "anchor": "Fig.3b"},
    {"text": "建立析出物—生物膜—钝化膜的作用路径", "anchor": "Fig.6"}
  ],
  "references": [
    {"key": "wang2026mic", "text": "Wang et al., Corrosion Science (2026)"},
    {"key": "wei2022micro", "text": "Wei & Qin, Corrosion Science 206 (2022) 110525"}
  ],
  "blocks": [
    {"section": "Introduction", "move": "M1_territory",
     "claim": "双相不锈钢在海洋工程中应用广泛，但微生物腐蚀仍造成严重失效",
     "evidence": ["wang2026mic"]},
    {"section": "Introduction", "move": "M2_gap",
     "claim": "多相高熵合金中微电偶腐蚀与钝化膜破坏的耦合机制尚不明确",
     "gap_from": ["wei2022micro"], "evidence": ["wei2022micro"]},
    {"section": "Introduction", "move": "M3_purpose",
     "claim": "本研究旨在阐明 Nb 微合金化对 MIC 抗力的影响机制",
     "evidence": []},
    {"section": "Related Work", "move": "M0_related_work",
     "group": "微电偶腐蚀机制", "compare": "相组成与电位差",
     "claim": "已有报道指出 Al 添加会形成多孔 Al 氧化物钝化膜并诱发 BCC 相优先溶解",
     "evidence": ["wei2022micro"]},
    {"section": "Related Work", "move": "M0_related_work",
     "group": "微合金化改性", "compare": "添加量与腐蚀速率",
     "claim": "0.25 wt% Nb 使腐蚀电流密度下降 53%",
     "evidence": ["wang2026mic"]}
  ]
}
```

三个字段决定成稿能不能被复核，写的时候不要省：

| 字段 | 作用 | 不写的后果 |
|---|---|---|
| `group` / `compare` | 相关工作按技术路线分组，组内给比较维度 | 相关工作退化成逐篇摘要，`plan_audit.py` 报「未分组」 |
| `gap_from` | 指出这条空白是从哪几篇**已引**工作的缺口推出的 | 空白变成无根据断言，`plan_audit.py` 报「空白无依据」 |
| `contributions[]` | 每条贡献的本文证据（`evidence`）或图表锚点（`anchor`） | 贡献无法逐条核对，`plan_audit.py` 报 FAIL |

`blocks` 与 `claims` 两种写法等价（`claims` 需用 `id` 而非 `section`，`move` 为 `M0_related_work` 时自动归入相关工作）。

### 第 3 步：生成大纲与草稿

```bash
python scripts/build_outline.py work/plan.json -o output/大纲.md --draft output/草稿.md
```

草稿是**段落式**的，不是一句一行：Introduction 按修辞移动分段，Related Work 按 `group`
分小标题、组内按 `compare` 成段，段内句子带 `[@key]` 直接相连，拿到就能继续改语言。
`大纲.md` 另含「相关工作分组对照表」与「贡献—证据对照表」，供评审核对分组依据与贡献对齐关系。

### 第 3.5 步：计划审计（成稿前先审计划）

```bash
python scripts/plan_audit.py work/plan.json --chunks work/chunks.json \
  -o output/计划审计.md --json work/plan_audit.json
```

草稿校验只能证明「草稿和计划一致」，审不出计划本身是否符合引言写作的要求。这一步专查四件事，对应本课题的四个评分点：

| 检查 | 对应要求 | 判定 |
|---|---|---|
| `group` / `compare` 是否齐备、分组数 ≥2 | 分得清：按路线分组比较而非逐篇罗列 | 缺失 → WARN |
| `gap_from` 指向的文献是否已在前文引用 | 说得实：空白由已引工作的缺口推出 | 缺依据 → WARN |
| 每条 `contributions[]` 是否有 `evidence` 或 `anchor`、数字能否回到材料 | 对得上：贡献与本文结果一一对应 | 缺失 → **FAIL** |
| `references` 的 DOI 是否出现在该文献原文 | 引用元数据真实 | 不一致 → WARN |

FAIL 必须先改计划再成稿（如补 `anchor`、删掉材料里没有的数字）；WARN 由作者确认。审计报告 `output/计划审计.md` 随交付一起给出，供评审复核分组依据与空白推导链。

### 第 4 步：校验（含事实性核对）

```bash
python scripts/ground_check.py --draft output/草稿.md --chunks work/chunks.json \
  -o output/事实性核对.md --json output/grounding.json
python scripts/validate_draft.py output/草稿.md --plan work/plan.json \
  --keys work/keys.json --chunks work/chunks.json \
  -o output/校验报告.md --json output/validation.json [--strict]
```

`validate_draft.py` 在给了 `--chunks` 时会一并做事实性核对，FAIL 直接进报告。核对口径：

- 声明里的每个数字都必须出现在所引文献的原文分块里，否则 `FAIL`（这是最常见的一类编造）；
- 声明与原文的字面重合 ≥0.45 判 `OK`，0.25–0.45 判 `WEAK`（需人工确认），<0.25 判 `FAIL`；
- 原文与草稿语言不同（英文原文 / 中文草稿）时只核数字，判 `WEAK` 并注明未做语义比对。

出现 FAIL 时必须修复后再交付；WARN 需人工确认。

## 输入输出

| 项目 | 内容 |
|---|---|
| 输入 | PDF / MD / TXT 论文或草稿；研究主题、核心贡献；参考文献元数据；正式评测时还有 `/input/case.json` |
| 输出 | 修辞移动候选 JSON、大纲 Markdown、带引用键草稿 Markdown、声明—证据表、分组对照表、贡献—证据表、事实性核对报告、校验报告、计划审计报告、修改记录、`result.json` |

## 边界与限制

- 修辞移动抽取是启发式规则，只提供候选；最终判断由作者完成。
- 事实性核对用「数字是否出现 + 字面重合度」判断能否溯源，**不能判断转述在语义上是否准确**；同义改写的正确句子也可能被判 `WEAK`，需人工确认。
- 脚本不校验科学结论真伪、不查重、不替代领域专家判断。
- 生成的草稿是结构骨架，发表前需按目标期刊风格重写语言。


## 平台交付契约

### 用途与适用条件

用 CARS 模型把引言拆为可检查的修辞移动，生成大纲、声明—证据表与带引用键的草稿，并校验结构与引用完整性。

适用于写引言、相关工作、研究背景或综述段落。需要研究问题、核心贡献与参考文献键位。

### 调用方式与输入输出

输入：文献或草稿 + `plan.json` + `keys.json`（正式评测时由 `/input/case.json` 指定）。输出：大纲 MD、草稿 MD、声明—证据表、事实性核对报告、校验报告 MD、修改记录、`result.json`。

在对话中直接说对应任务即可触发；命令行调用见 `examples/README.md` 与包内 `README.md`。

### 运行必需资源与版本

- Python 3.9+，**仅用标准库**；无第三方 Python 包依赖。
- PDF 文字提取按序尝试：`workbuddy-pdf` CLI → `pdftotext -layout` → 可选 `pypdf`；任一可用即可，MD/TXT 输入无需外部工具。
- 所有脚本、模板、词表与规范均随本包提供（`scripts/`、`references/`、`tests/`、`examples/`），路径相对 Skill 根目录，不依赖作者个人文件或手工操作。

### 异常处理

- **移动抽取为空**：说明文本不含引言段或格式异常；状态 `undetermined`，请提供引言原文。
- **引用键未定义**：`validate_draft.py` 报 FAIL，补齐 `keys.json` 后重跑，不交付悬空引用。
- **声明无证据**：不写进草稿，移入 `uncertainty`，由作者补充文献。
- **贡献无依据**：`plan_audit.py` 判 FAIL（既无 `evidence` 也无 `anchor`）——补图表锚点或删掉该条，不要用「预计」「有望」搪塞。
- **相关工作未分组**：`plan_audit.py` 报 WARN——补 `group`/`compare`，否则成稿会退回逐篇罗列。
- **草稿过长**：校验给出长句警告，按提示拆分后重跑。

### 事实性与边界

- **原文里查不到数字**：事实性核对判 FAIL，数字要么来自材料、要么删掉，不能保留。
- **引用键在素材中没有对应原文**：判 FAIL 并指明缺哪篇，不要用其他文献的文本充数。
- **跨语言材料**：只核数字，判 WEAK，并在结果里写明未做语义比对。
- **没有 plan.json**：只交预处理结果（分块、候选移动），状态 `partial`，说明缺的是声明—证据计划。

### 结构化结果（每个案例必须返回）

运行结束写入 `output/result.json`，字段见 `references/result_schema.md`，由 `scripts/make_result.py` 组装：

| 字段 | 内容 |
|---|---|
| `case_id` / `output_contract` | 取自 `case.json`；契约里每个字段按同名键回填到顶层，产不出的写进 `unreported` |
| `input` | 输入标识（basename + sha256） |
| `main_result` | `draft_path` / `outline_path` / `chunks` / `moves` / `plan_blocks` / `grounding`（OK/WEAK/FAIL 计数）/ `validation`（fail/warn）/ `plan_audit`（fail/warn/groups/contributions）/ `citations` / `change_report` / `papers` / `steps` |
| `evidence` | 每条带引用的声明一条，locator 为 `{"chunk": "w001", "section": "Abstract"}`，可回到原文分块 |
| `run_status` | 四态（`success`/`partial`/`undetermined`/`refused`）+ 中文 `label` + `reason` + `human_takeover[]` |
| `uncertainty` | `items[]`（流水线问题）+ `unreported[]`（缺 plan、材料未标 key 等） |
| `artifacts` | 本次产出文件（草稿、大纲、分块、移动、核对、校验、修改记录） |

- 状态：草稿生成 + 校验 0 FAIL + 事实性 0 FAIL + 计划审计 0 FAIL 才 `success`；有 FAIL 或只有预处理结果时 `partial`；无可用材料 `undetermined`。
- 修改记录：`change_report.md`，含产出统计、逐条声明的原文定位与人工确认项；计划审计另见 `plan_audit.md`。

### 自查方法

```bash
bash tests/run_test.sh        # 正例 + 负例，不需要外部文件；全部 PASS 即环境正常
```

单跑某一项：`ground_check.py`（事实性）、`validate_draft.py`（结构/引用/四要素）、`plan_audit.py`（分组/空白推导/贡献对齐）。
自查会一并验证：编造的数字必须被判 FAIL、缺失四要素之一必须被判 FAIL、无依据的贡献必须被判 FAIL。

### 最小调用示例

`examples/` 含一组输入、完整调用命令与**示意输出**（已标注为示例，非平台正式案例结果）。
