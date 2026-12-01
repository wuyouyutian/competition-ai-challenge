# 引言与相关工作写作 Skill

## 解决了什么问题

论文引言常见问题不是措辞，而是修辞移动缺失：只堆背景、不点空白、不说明本文占据空白的方式；相关工作则容易写成作者流水账。本 Skill 用 CARS 模型把引言拆成可检查的结构，用「声明—证据」表约束每个论断，并自动校验章节、引用键和证据支撑。

## 输入输出

| 项目 | 内容 |
|---|---|
| 输入 | PDF / MD / TXT 论文或草稿；研究问题、核心贡献；参考文献键位；正式评测时还有 `/input/case.json` |
| 输出 | 修辞移动候选 JSON、大纲 Markdown、**段落式**引言/相关工作草稿、声明—证据对照表、**相关工作分组对照表**、**贡献—证据对照表**、**事实性核对报告**、校验报告、**计划审计报告**、**草稿对照报告**、修改记录、`result.json` |

## 使用方法

正式评测一条命令（读 case.json、抽取、分块、候选移动；有 `work/plan.json` 时成稿并核对）：

```bash
python scripts/case_runner.py --case /input/case.json --out /app/output --work /app/work
```

分步调用：

```bash
# 1. 提取文本与修辞移动候选（--key 标注这篇文献的引用键）
python scripts/doc_extract.py PAPER.pdf --max-chars 12000 -o work/blocks.json
python scripts/chunk_text.py work/blocks.json -o work/chunks.json --key wang2026mic
python scripts/extract_moves.py work/chunks.json -o work/moves.json

# 2. 模型/作者按 references/cars_model.md 写出 work/plan.json

# 3. 生成大纲与段落式草稿（Related Work 按技术路线分组）
python scripts/build_outline.py work/plan.json -o output/大纲.md --draft output/草稿.md

# 3.5 计划审计：分组 / 空白推导链 / 贡献对齐 / 引用元数据
python scripts/plan_audit.py work/plan.json --chunks work/chunks.json \
  -o output/计划审计.md --json work/plan_audit.json

# 4. 事实性核对 + 校验
python scripts/ground_check.py --draft output/草稿.md --chunks work/chunks.json \
  -o output/事实性核对.md --json output/grounding.json
python scripts/validate_draft.py output/草稿.md --plan work/plan.json \
  --keys work/keys.json --chunks work/chunks.json -o output/校验报告.md

# 可选：量化成稿效果（与基线草稿对照同一把尺子）
python scripts/compare_draft.py --baseline 基线草稿.md --skill output/草稿.md \
  --plan work/plan.json --chunks work/chunks.json -o output/对照.md
```

`plan.json` 的完整示例见 `tests/sample_plan.json`；引用键约定见 `references/citation_format.md`。

## 实际测试

- **材料**：Wei & Qin, *Corrosion Science* 206 (2022) 110525 的真实节选（9 个文本块，`key=wei2022micro`）；另有 3 个**合成样例块**（`key=wang2026mic`，标注非真实文献），仅用于覆盖「数字能在原文找到」这一分支。
- **移动抽取**：从节选中识别出 46 个句子，覆盖 M1 背景、M2 空白、M3 目的、M4 方法、M5 发现、M0 相关工作等 6 种移动。
- **草稿生成**：9 条声明生成「海洋微生物环境下 Nb 微合金化双相不锈钢腐蚀机制」的段落式草稿，引用 2 个文献键；Related Work 按 `group` 分成 2 条技术路线，组内成段（`tests/sample_plan_grouped.json` 为带分组的用例）。
- **事实性核对**：正例 **2 OK / 4 WEAK / 0 FAIL**（4 条 WEAK 是中文草稿对英文原文，只核了数字）；负例——草稿里加一句「0.9 wt% Nb 使腐蚀速率下降 90%」——被判 **FAIL**。
- **草稿校验**：**0 FAIL / 4 WARN**（4 条 WARN 均为跨语言材料只核数字，属设计口径）；缺四要素的负例被判 **FAIL**。
- **计划审计**：分组齐全的计划 **0 FAIL / 0 WARN / 1 INFO**（识别出 2 条技术路线与 2 条贡献）；未分组、无贡献的计划给出 2 条 WARN 提示；贡献既无引用也无锚点、且写「下降 87%」的负例被判 **2 FAIL**。
- **回归测试**：`bash tests/run_test.sh`（含 4 个负例，无需原始 PDF）。改造前示例 `examples/case.json` 会因校验器只认 `blocks` 不认 `claims` 而误判 1 FAIL，现已修复，示例全链路为 `success`。

## 为什么成稿是段落而不是一句一行

早期版本把每条声明单独成段，产出的东西读起来是骨架：句子之间没有承接，Related Work 变成逐篇摘要。现在 `build_outline.py` 按「Introduction 按修辞移动、Related Work 按技术路线」切段，段内句子带 `[@key]` 直接相连；`validate_draft.py` 的切句规则同时兼容中文无空格句号与小数字面量（`0.25 wt%` 不会被当成句号切开），因此段落化不会让长句告警失真。

## 边界与限制

- 移动抽取是启发式规则，只提供候选，不能替代作者对科学贡献的判断。
- 事实性核对按「数字是否出现 + 字面重合度」判断能否溯源，**不做语义判断**：同义改写的正确句子可能被判 WEAK，改写过度则会 FAIL，都需要人工确认。
- 跨语言材料（英文原文 / 中文草稿）只核数字，其余判 WEAK 并注明未做语义比对。
- 脚本不校验科学结论真伪、不查重，也不保证草稿可直接投稿。
- 生成的草稿是结构骨架，需按目标期刊风格重写语言。


## 平台交付契约（交付必读）

### 依赖、版本与来源

- 运行环境：Python **3.9+**；所有脚本**仅使用标准库**，无 `pip install` 步骤。
- PDF 文字提取（可选）：`workbuddy-pdf` CLI、`pdftotext`、或 `pypdf`（三选一即可）；MD/TXT 输入不需任何外部工具。
- 脚本、模板、词表、规范与测试均随 zip 提供，路径相对 Skill 根目录，不依赖作者个人文件；无网络请求。

### 完整调用与自查方法

1. 按「使用方法」运行脚本；每步产物写入 `work/` 便于复核。
2. 运行 `bash tests/run_test.sh`：用包内自带数据复跑，不依赖原始 PDF，全部 PASS 即环境正常（含 4 个负例：编造数字、缺四要素、贡献无依据、贡献数字无出处）。
3. 逐项核对 `references/result_schema.md` 的字段；证据 locator 必须能定位回源文本。
4. 查看 `examples/README.md` 的最小调用示例（示意输出，非平台正式案例结果）。
5. 需要向评审举证「加载 Skill 后质量变好」时，用 `scripts/compare_draft.py` 对两份现成草稿跑同一套指标，报告可复现、不合成基线。

### 结构化结果

每个案例写入 `output/result.json`（用 `scripts/make_result.py` 生成）：

- 顶层：`schema_version`、`generated_at`、`skill`、`case_id`、`output_contract`（及其各字段回填）、`input`（basename+sha256）、`run_status`、`main_result`、`evidence`、`uncertainty`、`artifacts`。
- 主结果：`draft_path`、`outline_path`、`chunks`、`moves`、`plan_blocks`、`grounding`（OK/WEAK/FAIL）、`validation`（fail/warn）、`plan_audit`（fail/warn/groups/contributions）、`citations`、`change_report`、`papers`、`steps`。
- 证据：每条带 `[@key]` 的声明一条，locator 为 `{"chunk": ..., "section": ...}`，可回到原文分块。

状态口径：草稿生成 + 校验 0 FAIL + 事实性 0 FAIL + 计划审计 0 FAIL 才 `success`；有 FAIL 或只有预处理结果 `partial`；无可用材料 `undetermined`。契约字段产不出时写进 `uncertainty.unreported` 并把 `success` 降为 `partial`。

失败处理：移动抽取为空则请提供引言原文；引用键未定义补齐 keys.json；声明在原文查不到依据（FAIL）必须改写或删除，不能留；贡献既无引用也无图表锚点（FAIL）要补 `anchor` 或删掉该条；相关工作未分组（WARN）要补 `group`/`compare`；跨语言材料判 WEAK 并注明未做语义比对。

材料缺失、无法判断、运行失败分别说明，不混为一谈；关键结论必须可回到材料定位，无法判断的不写成事实。
