# 文献总结与结构化笔记（literature-structured-notes）

## 解决了什么问题

读几十页论文后，笔记常常变成流水账摘要：没有固定字段、结论找不到出处、数值指标散落各处、无法复核也不能复用。本 Skill 把「提取 → 分块 → 候选 → 抽取式填字段 → 装配 → 校验」固化为可复用流程，产出分级结构化笔记，每条结论带原文证据与定位，不确定项单独标注而非混入结论。

关键的一步是**抽取式填字段**：研究问题、方法、关键发现、贡献、局限这五格，如果用模板句填空就是编造，留空则笔记没用。本 Skill 走第三条路——只从论文里**选句**，每句带页码与块号，`provenance` 里留逐句凭据；抽不到就写 `missing_field`，绝不拿套话顶替。所以即使没有模型参与、只跑脚本，笔记也不是空壳。

这条原则的完整论证见 [`why-quote-first.md`](why-quote-first.md)：顺序反过来（先凭理解写结论，再回头找句子支撑）是幻觉的温床，因为人找证据时会停在看起来相关的句子上，模型则会生成听起来像原文的引文。因此本 Skill 把顺序钉死为「先取原句 → 只描述这句能支撑的内容」。

## 输入输出

| 项目 | 说明 |
|---|---|
| 输入 | PDF / Markdown / TXT 文献；或已有 `chunks.json` |
| 中间产物 | `blocks.json`、`chunks.json`、`candidates.json`（元数据/指标/图表/关系候选）、**`fields`（抽取式字段与逐句凭据）**、`notes.json`（装配后的笔记） |
| 输出 | `结构化笔记.md`、`结构化笔记.html`（离线交互）、`notes.json`、`sections.json`（章节与覆盖表）、`笔记校验报告.md`、`result.json` |

## 使用方法

平台案例一条命令：

```bash
python scripts/run_case.py --case /input/case.json --out /app/output --work /app/work
```

手工逐步（调试或改流程时用）：

```bash
SK=~/.workbuddy/skills/literature-structured-notes   # 或本项目 .workbuddy/skills 下的路径
mkdir -p work output
python $SK/scripts/doc_extract.py paper.pdf -o work/blocks.json
python $SK/scripts/chunk_text.py work/blocks.json -o work/chunks.json
python $SK/scripts/extract_summary.py work/chunks.json -o work/candidates.json
python $SK/scripts/draft_fields.py work/chunks.json -o work/fields.json   # 抽取式填字段
# 由执行 Skill 的模型按 references/schema.md 确认候选，写出 work/notes.json
python $SK/scripts/build_notes.py work/notes.json -o output/结构化笔记.md --html output/结构化笔记.html
python $SK/scripts/validate_notes.py work/notes.json -o output/笔记校验报告.md --strict
python $SK/scripts/make_result.py --skill literature-structured-notes --input paper.pdf \
  --main work/main_result.json --evidence work/evidence.json \
  --uncertainty work/uncertainty.json --status success \
  --artifact output/结构化笔记.md --artifact output/结构化笔记.html \
  --output output/result.json
```

## 实际测试

- **材料**：包内合成全文 `examples/paper_full.txt`（中文，摘要/方法/结果/结论四段），以及真实论文 Wang et al., *Corrosion Science*（2026）节选。
- **抽取式字段（本轮新增）**：字段填充 **3/5**——一句话速览、研究问题、方法、关键发现都从原文选到并带页码；贡献与局限如实标 `missing_field`（该文本确实没有这两段），不拿套话顶替。
- **红线测试**：`tests/check_fields.py` **13/13**——全部 quote 逐句回原文比对、跨字段不复用同一句、抽不到必须留空。
- **指标链路**：此前 `candidates.json` 生成后无人读取、指标与图表永远为空；现已接通，同一案例得到 6 项数值指标（量名抽到「点蚀电位」「扫描速率」）。
- 提取 30 块 / 13 个分块；校验 **0 FAIL / 0 WARN**；`bash tests/run_test.sh` 一条命令跑通全链路。

## 边界与限制

- L1/L2 笔记用于归档与快速判断，不替代精读；L3 精读笔记按需生成。
- 候选抽取为启发式，召回有限；语义总结由执行模型完成，必须保留证据可追溯。
- 不查重、不校验科学结论真伪；数值、单位与结论强度词保持原文。

## 平台交付契约（交付必读）

### 依赖、版本与来源

- 运行环境：Python **3.9+**；所有脚本**仅使用标准库**，无 `pip install` 步骤。
- PDF 文字提取（可选）：`workbuddy-pdf` CLI、`pdftotext`、或 `pypdf`（三选一即可）；MD/TXT 输入不需任何外部工具。
- 脚本、规范与测试均随 zip 提供，路径相对 Skill 根目录，不依赖作者个人文件；无网络请求。

### 完整调用与自查方法

1. 按「使用方法」运行；中间产物写 `work/`，成品写 `output/`。
2. `bash tests/run_test.sh`：用包内自带数据复跑（含结构化结果断言），全部 PASS 即环境正常。
3. 对照 `references/schema.md` 逐字段核对；每条结论的 locator 必须能回到源文本。
4. 查看 `examples/README.md` 的最小调用示例（示意输出，非平台正式案例结果）。

### 结构化结果

每个案例写入 `output/result.json`（`scripts/make_result.py` 生成），含输入标识（basename+sha256）、主结果、证据与来源定位、运行状态、不确定性与未报告项。主结果关键键：`meta`、`tldr`、`structured`（research_question/method/findings/metrics/figures_tables/contributions/limitations）、`relations`、`validation`。

- 状态口径：正常 success；部分字段缺失或待确认 partial；材料不可读 undetermined。
- 失败处理：PDF 无文本层先 OCR，仍失败写 undetermined；字段缺失标 unknown 并进 unreported；证据缺失为 FAIL，回补后重跑；模型不可用仅交付候选产物、状态 partial。

材料缺失、无法判断、运行失败分别说明，不混为一谈；关键结论必须可回到材料定位，无法判断的不写成事实。
