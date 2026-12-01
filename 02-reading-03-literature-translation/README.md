# 文献翻译 Skill（Literature Translation）

## 解决了什么问题

读英文论文时，机器直译常出现三类问题：术语前后不一致、数值/单位/引文标注被改写、PDF 断词与版面噪声混入译文。本 Skill 把「提取 → 分块 → 建术语表 → 翻译 → 排版 → 质检」固化为可复用流程，输出可直接用于阅读和归档的中英对照文档，并用自动检查守住数值与引文底线。

## 输入输出

| 项目 | 说明 |
|---|---|
| 输入 | PDF / Markdown / TXT 文献；可选自定义术语库 JSON |
| 中间产物 | `blocks.json`（文本块）、`chunks.json`（翻译单元）、`glossary.json`（术语表）、`translations.json`（模型产出的译文） |
| 输出 | `文献翻译.md`、`文献翻译.html`（中英对照 + 术语表）、`质检报告.md` |

## 使用方法

```bash
SK=~/.workbuddy/skills/literature-translation   # 或本项目 .workbuddy/skills 下的路径
python $SK/scripts/doc_extract.py paper.pdf -o work/blocks.json
python $SK/scripts/chunk_text.py work/blocks.json -o work/chunks.json
python $SK/scripts/make_glossary.py work/chunks.json -o work/glossary.json
# 由模型按 SKILL.md 第 4 步逐单元翻译，写入 work/translations.json
python $SK/scripts/build_bilingual.py --source work/chunks.json --translations work/translations.json \
  --glossary work/glossary.json -o output/文献翻译.md --html output/文献翻译.html
python $SK/scripts/qa_translation.py --source work/chunks.json --translations work/translations.json \
  --glossary work/glossary.json -o output/质检报告.md --strict
```

在 WorkBuddy 中直接说「把这篇 PDF 翻译成中文并给出术语表」即可触发该 Skill。

## 实际测试

- **材料**：本机真实论文 `Di et al., Corrosion Science 266 (2026) 113836`（AlCoCrFeNi2.1 高熵合金激光定向能量沉积腐蚀行为），截取前 6500 字符。
- **规模**：提取 14 个文本块 → 5 个翻译单元（摘要 + 引言 + 实验方法开头），术语候选 45 条（41 条由种子库预填）。
- **结果**：双语 Markdown/HTML 生成成功；质检 **0 FAIL / 0 WARN**，原文 43 处数值与 14 处引文标注全部一致。
- **修复记录**：测试中修复了 PDF 中 `\[1–6\]` 转义括号导致引文丢失的问题，以及 `ABSTRACT/ARTICLE/INFO` 被误判为缩写的问题。
- **回归测试**：`bash tests/run_test.sh`（使用随包附带的真实论文节选数据，无需原始 PDF）。

## 边界与限制

- PDF 扫描件需先 OCR；本 Skill 不内置 OCR。
- 译文语义质量依赖执行模型；脚本只保证结构、数值、引文与术语的一致性检查。
- 中译英为兼容方向，默认流程针对英译中优化。

## 跨文献复测（新增）

- `tests/extra_p2/`：Wei & Qin, *Corrosion Science* 206 (2022) 110525（微电偶腐蚀），9 个翻译单元 / 42 条术语候选，质检 **0 FAIL / 0 WARN**。
- `tests/extra_p3/`：Guo et al., *J. Mater. Sci. Technol.* 262 (2026)（LPBF 快速凝固），9 个翻译单元 / 25 条术语候选，质检 **0 FAIL / 0 WARN**。
- 术语库已扩充至 144 条，新增微生物腐蚀、LPBF、快速凝固、低温强韧化等领域词条，降低「待补」比例。
- 整篇规模测试：p2 / p4 完整 PDF 分别提取 104 / 135 块、32 / 45 个翻译单元、77 条术语候选，全流程无异常。
- 两组数据均来自本机真实 PDF 的前 9000 字符，可用与 `tests/run_test.sh` 相同命令复跑。


## 平台交付契约（交付必读）

### 依赖、版本与来源

- 运行环境：Python **3.9+**；所有脚本**仅使用标准库**，无 `pip install` 步骤。
- PDF 文字提取（可选）：`workbuddy-pdf` CLI、`pdftotext`、或 `pypdf`（三选一即可）；MD/TXT 输入不需任何外部工具。
- LaTeX 编译（可选）：`xelatex` / `pdflatex` / `tectonic`，无引擎时 Skill 给出安装与编译命令。
- 脚本、模板、词表、规范与测试均随 zip 提供，路径相对 Skill 根目录，不依赖作者个人文件；无网络请求。

### 完整调用与自查方法

1. 按「使用方法」运行脚本；每步产物写入 `work/` 便于复核。
2. 运行 `bash tests/run_test.sh`：用包内自带数据复跑，不依赖原始 PDF，全部 PASS 即环境正常。
3. 逐项核对 `references/result_schema.md` 的字段；证据 locator 必须能定位回源文本。
4. 查看 `examples/README.md` 的最小调用示例（示意输出，非平台正式案例结果）。

### 结构化结果

每个案例写入 `output/result.json`（用 `scripts/make_result.py` 生成），含输入标识（basename+sha256）、主结果、证据与来源定位、运行状态、不确定性与未报告项。主结果关键键：`units[]（chunk_id/section/source/translation）、glossary、checks（数值/引文计数与 FAIL/WARN）`。

- 状态口径：正常 success；缺译/术语待确认 partial；PDF 不可读 undetermined。
- 失败处理：PDF 无文本层先 OCR，仍失败写 undetermined；缺译回到 chunk_id 补译；术语待补保留原文并列入 uncertainty。

材料缺失、无法判断、运行失败分别说明，不混为一谈；关键结论必须可回到材料定位，无法判断的不写成事实。
