# LaTeX 写作与编译 Skill

## 解决了什么问题

Markdown 草稿离可投稿的 LaTeX 工程还有一段距离：`[@key]` 引用没转成 `\cite{}`、特殊字符未转义、参考文献键和 `.bib` 对不上、图片路径写错。本 Skill 把转换、文献库生成、静态检查和编译串成闭环，并且**没有 TeX 引擎时如实说明未编译**，不伪造 PDF。

编译不通过时，难点从来不是「报错了」，而是**从第一条错误往下读到哪一条才是真病因**。本 Skill 用 `-interaction=nonstopmode -file-line-error` 一次取回全部错误与行号，由 `diagnose.py` 归并成根因（缺一个 `booktabs` 会连带三条 `Undefined control sequence`，报告里合成一条并给出 `\usepackage{booktabs}`），把 `Emergency stop` 一类标成派生噪声，并把这次的引擎/发行版/宏包版本/命令/轮次与输入校验写进 `reproduce.md`，让别人能复现同一份产物。

## 输入输出

| 项目 | 内容 |
|---|---|
| 输入 | Markdown/PDF/TXT/DOCX/TeX 草稿；JSON 或 `.bib` 参考文献；可选模板（`.tex`/`.cls`）、图片与 settings.json；正式评测时还读取 `/input/case.json` |
| 输出 | `main.tex`、`refs.bib`、`main.pdf`（有引擎时）、静态检查报告、编译报告/编译指引、**`diagnose.md`（逐条错误 + 根因）**、**`reproduce.md`（复现记录）**、修改记录 `change_report.md`、HTML 结构预览、`result.json` |

## 使用方法

正式评测只要一条命令（读 case.json、找材料、跑全链路、写结果）：

```bash
python scripts/case_runner.py --case /input/case.json --out /app/output --work /app/work
```

分步调用：

```bash
python scripts/md_to_latex.py draft.md -o work/main.tex --template 期刊模板.tex
python scripts/make_bib.py refs.json -o work/refs.bib
python scripts/lint_tex.py work/main.tex --bib work/refs.bib -o output/lint_report.md
python scripts/compile.py work/main.tex -o output/compile_report.md
python scripts/render_preview.py draft.md -o output/preview.html
```

中文草稿自动使用 `ctex` + `xelatex`；英文可用 `pdflatex`。转换规则见 `references/conversion_rules.md`，编译顺序与故障排查见 `references/template_notes.md` 与 `references/troubleshooting.md`。

## 实际测试

- **材料**：由 `intro-related-work-writing` Skill 基于两篇真实腐蚀论文生成的中文引言/相关工作草稿，含 2 个引用键、表格与列表。
- **转换**：生成 `main.tex`（中文启用 `ctex`，`[@key]` → `\cite{}`，表格 → `tabular`+`booktabs`，数值 `%` 正确转义）和 `refs.bib`（2 条文献）。
- **静态检查**：**0 FAIL / 0 WARN**；括号、环境、引用键、label、图片路径均通过。
- **编译（本机实测）**：在具备 TeX Live 的 Linux 沙箱中用 XeLaTeX 首遍 → BibTeX → XeLaTeX 两轮，`compile.py` 报 `SUCCESS` 并生成 `main.pdf`；`pdftotext` 复核正文与参考文献区没有 `[?]` 占位，日志无未解析引用。运行时 PDF 只写入输出目录，不作为二进制资源打进提交包。
- **编译（无 TeX 的环境）**：报告 `ENGINE_NOT_FOUND`，给出 `xelatex → bibtex → xelatex ×2` 与 `tectonic` 两种命令；不生成 PDF，也不声称成功。
- **案例入口**：`case_runner.py` 读 `case.json`，把 `case_id` 与 `output_contract` 的每个字段回填进 `result.json`；缺字段写进 `unreported` 并把状态降为 `partial`。
- **预览**：生成独立 HTML 预览，可在无 TeX 环境下复核结构。
- **报错定位**：用 `tests/logs/filelineerror.log`（6 条错误、同一根因出现三次）实测，报告归并为 4 个根因、给出 `\usepackage{booktabs}` 等可照抄修复，并提示「其中 5 条错误可由补上对应宏包一次性消除」。用假引擎驱动失败/部分成功/成功三条分支，14/14 断言通过。
- **回归测试**：`bash tests/run_test.sh` 覆盖转换、静态检查、编译三条分支（含假引擎）、案例入口、结果信封、重复运行、压力用例、模板分支与静态检查负例；本轮实测全部通过。

## 边界与限制

- 转换器覆盖常见学术元素，不处理复杂宏包、自定义文档类与跨页浮动体精调。
- 只有 `compile_report.md` 状态为 `SUCCESS` 才表示确实生成了 PDF；静态检查不能替代真实编译。
- 本 Skill 不查重、不校验科学结论。


## 平台交付契约（交付必读）

### 依赖、版本与来源

- 运行环境：Python **3.9+**；所有脚本**仅使用标准库**，无 `pip install` 步骤。
- PDF 文字提取（可选）：`workbuddy-pdf` CLI、`pdftotext`、或 `pypdf`（三选一即可）；MD/TXT 输入不需任何外部工具。
- DOCX 输入（可选）：`pandoc` 或 `python-docx`；都没有时结果写 `undetermined` 并说明缺什么。
- LaTeX 编译（可选）：`xelatex` / `pdflatex` / `lualatex` / `tectonic`，参考文献需要 `bibtex`（或 `biber`）；无引擎时 Skill 给出安装与编译命令，不生成 PDF。
- 脚本、模板、词表、规范与测试均随 zip 提供，路径相对 Skill 根目录，不依赖作者个人文件；无网络请求。
- 资源入口：`environment/resources.yaml`（登记 bundled 文件、系统工具与输入输出路径）。

### 完整调用与自查方法

1. 按「使用方法」运行脚本；每步产物写入 `work/` 便于复核。
2. 运行 `bash tests/run_test.sh`：用包内自带数据复跑，不依赖原始 PDF，全部 PASS 即环境正常。
3. 逐项核对 `references/result_schema.md` 的字段；证据 locator 必须能定位回源文本。
4. 查看 `examples/README.md` 的最小调用示例（示意输出，非平台正式案例结果）。

### 结构化结果

每个案例写入 `output/result.json`（用 `scripts/make_result.py` 生成），含输入标识（basename+sha256）、主结果、证据与来源定位、运行状态、不确定性与未报告项。主结果关键键：`tex_path、bib_path、lint（FAIL/WARN）、compile（state/pdf/commands）`。

- 状态口径：编译 `SUCCESS`（PDF 本轮新生成、无未解析引用）且静态检查 0 FAIL 才 `success`；有未解析引用、静态检查 FAIL、无引擎时 `partial`；草稿缺失或无法转换 `undetermined`。
- 契约口径：`result.json` 顶层含 `case_id` 与 `output_contract` 回显；契约里每个字段按同名键回填，产不出的列入 `uncertainty.unreported`。
- 失败处理：无 TeX 引擎输出 ENGINE_NOT_FOUND 与 XeLaTeX/Tectonic 命令，绝不伪造 PDF；引用键未定义补 refs.bib；括号/环境错误按行号修正。

材料缺失、无法判断、运行失败分别说明，不混为一谈；关键结论必须可回到材料定位，无法判断的不写成事实。
