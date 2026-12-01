---
name: latex-writing-compilation
description: LaTeX 写作与编译 Skill。把带 [@key] 引用、公式、表格、图片的 Markdown 草稿转成可编译的 LaTeX 工程，生成 BibTeX 文献库，做静态检查（括号、环境、引用、label、图片），在检测到 TeX 引擎时执行编译；没有引擎时明确给出安装与编译命令并生成 HTML 结构预览。当用户要求生成 LaTeX、写 .tex、排版论文、转成 PDF、处理参考文献或排查编译错误时使用本 Skill。
---

# LaTeX 写作与编译

## 概述

很多 AI 写作流程止步于 Markdown，无法给出可直接投稿的 LaTeX 工程；或即使给出 `.tex`，也不检查引用键、括号和图片路径。本 Skill 把「草稿 → `.tex` + `.bib` → 静态检查 → 编译或明确说明」固化为闭环，并且**绝不伪造编译结果**。

## 资源

- `scripts/case_runner.py`：**案例入口**，读 `/input/case.json` → 找材料 → 跑全链路 → 写 `/app/output/result.json`（含 `case_id` 与 `output_contract` 回填）
- `scripts/md_to_latex.py`：Markdown → LaTeX（`[@key]` → `\cite{}`；跨行 `$$…$$` 与原生 `equation/align` 环境整体保留不转义；围栏代码块走 `verbatim`、带语言标记走 `lstlisting` 并补宏包；脚注定义与引用自动配对；`[文本](url)` → `\href`；表格列对齐按分隔行生成；支持 `--template` 把正文填进期刊模板）
- `scripts/make_bib.py`：JSON 参考文献 → `.bib`，接受四种写法（列表 / `refs` 列表 / `{key:{…}}` 字典 / CSL-JSON），作者写法自动规范成 `A and B`；一条都解析不出来时直接报错，不写空 `.bib`
- `scripts/lint_tex.py`：LaTeX 静态检查（括号、环境、引用键、label、图片、参考文献声明、**表格列数与 `&` 数**、**公式编号缺 label**、**宏包加载顺序/冲突**）
- `scripts/compile.py`：检测引擎并编译，**含 bibtex/biber 轮次**；编译参数为 `-interaction=nonstopmode -file-line-error`（**不用 `-halt-on-error`**，见下），失败时产出逐条诊断
- `scripts/diagnose.py`：**日志分诊**——把 `.log` 里**所有**错误连同 `文件:行号` 提出来，按根因归并（缺一个宏包可能解释 30 条错误），派生噪声单独标注，并给出可照抄的修复（`\usepackage{...}`）；同时产出复现记录（引擎/发行版/宏包版本/命令/轮次/输入校验）
- `scripts/doc_extract.py`：PDF/TXT → 文本块与 Markdown（`--md`）
- `scripts/render_preview.py`：无 TeX 环境下的 HTML 结构预览
- `scripts/make_change_report.py`：修改记录（输入标识、结构统计或与原 `.tex` 的 unified diff、检查/编译结果、人工确认项）
- `references/conversion_rules.md`、`template_notes.md`、`troubleshooting.md`、`result_schema.md`
- `environment/resources.yaml`：资源入口（依赖、系统工具、输入输出路径、产物体积自查）

## 已知边界

- 脚注定义会在引用处配对成 `\footnote{}`；缺定义时插入明确的待补说明并记 `missing_footnote`。嵌套列表会被拍平；跨页长表与自定义宏建议生成后手工调整。
- 静态检查是启发式（括号、环境配对、引用键、label、图片路径），不替代 TeX 引擎的真实编译。
- 模板适配依赖模板里有 `%%BODY%%` 或 `\begin{document}…\end{document}`；缺这两者会明确报错而不是硬塞正文。

## 工作流程

### 第 0 步：读案例（正式评测必做）

```bash
python scripts/case_runner.py --case /input/case.json --out /app/output --work /app/work
```

`case_runner.py` 会：读 `case_id` 与 `output_contract`；按 `case.json` 里的字段找草稿（`.md/.txt/.pdf/.docx/.tex`）、参考文献（`.bib`/`refs.json`）、模板（`.tex/.cls`）与图片，清单没写清楚时扫描 `/input`；跑完整链路；把 `main.tex`、`refs.bib`、`main.pdf`、`lint_report.md`、`compile_report.md`、`preview.html` 放到 `/app/output`；最后写 `result.json`。

重复运行是安全的：材料发现不搜索 `work/out/output`，复制前判断源与目标是否同一文件，所以连续跑同一案例不会把上一轮的 `main.tex`/`refs.bib` 当成输入。图片缺失不阻断编译——会用带标注的占位框代替，并在 `uncertainty` 里写明 `missing_figure`，不伪造图像。

只想单独跑某一步时，用下面第 1–4 步的命令。

### 第 1 步：准备 Markdown 草稿

草稿可来自 `intro-related-work-writing` Skill 或任意 Markdown。引用统一写成 `[@key]`。

### 第 2 步：生成 .tex 与 .bib

```bash
python scripts/md_to_latex.py draft.md -o work/main.tex [--settings settings.json] [--template 期刊模板.tex]
python scripts/make_bib.py refs.json -o work/refs.bib
```

`refs.json` 示例见 `tests/sample_refs.json`。中文草稿自动启用 `ctex` + `xelatex`。
`--template` 会把正文填进给定模板（`%%BODY%%` 占位符或 `\begin{document}…\end{document}` 之间），保留模板自己的文档类、宏包与版式；模板缺 `graphicx`/`booktabs`/`natbib` 等会被按需补上。
`settings.json` 支持 `title` / `author` / `affiliation` / `email` / `keywords` / `documentclass` / `class_options` / `bibliographystyle` / `cjk`。

### 第 3 步：静态检查

```bash
python scripts/lint_tex.py work/main.tex --bib work/refs.bib -o output/lint_report.md [--strict]
```

出现 FAIL 必须修复后再编译。

### 第 4 步：编译或给出明确指引

```bash
python scripts/compile.py work/main.tex -o output/compile_report.md --json work/compile.json \
    --diagnose output/diagnose.md --repro output/reproduce.md
python scripts/render_preview.py draft.md -o output/preview.html
```

`compile.py` 的执行顺序：**首遍引擎 → bibtex/biber → 再跑两遍引擎**（源码含 `\bibliography`/`\addbibresource` 且正文确有 `\cite` 时）。判据不是"PDF 存在"，而是：

- 每遍引擎退出码为 0；
- PDF 是**本轮新生成**的（编译前会删掉旧 PDF）；
- `.log` 里**没有 `!` 错误**，也没有 `Citation ... undefined` / `There were undefined references`。

只有三条同时满足才是 `SUCCESS`；PDF 生成了但还有未解析引用是 `PARTIAL`（PDF 里会印 `[?]`，不能当成品）；引擎报错或日志里有错误是 `FAILED`；没有引擎是 `ENGINE_NOT_FOUND`，只给命令、不生成 PDF。

### 第 5 步：看懂报错（`diagnose.md`）

编译不过时，`diagnose.md` 给的不是"第一条错误"，而是全部错误加根因：

- **不截断**：参数用 `-interaction=nonstopmode -file-line-error`，引擎会把每一处错误连同 `文件:行号:` 写进 `.log`。用 `-halt-on-error` 只能看到第一条，作者容易改错地方。
- **归并根因**：`\toprule`/`\midrule`/`\bottomrule` 三处报错其实是"缺 `booktabs`"一件事，报告里合并成一条，并说明"补上它可一次消掉 3 条错误"。
- **标注派生噪声**：`Emergency stop`、`TeX capacity exceeded`、`Too many errors` 几乎总是前一条错误的结果，单独归为"派生"，提醒先修根因而不是逐条改。
- **给能照抄的修复**：内置常用命令→宏包映射（booktabs / siunitx / multirow / mhchem / amssymb / xcolor / tabularx …），命中就写 `\usepackage{booktabs}`；不在表内的命令名会明确说"核对拼写"，不做猜测。
- **不假装**：没有引擎、没有 `.log` 时，报告直接写"没有日志可诊断"，不凭空生成错误清单。

### 第 6 步：复现得了（`reproduce.md`）

每次编译都写一份复现记录：引擎与版本（取自日志头）、发行版（TeX Live 2023 / MiKTeX / tectonic）、加载的宏包与版本、完整编译命令、引擎遍数、参考文献工具、`main.tex` 与 `.bib` 的 SHA-256。别人拿同一份记录在同一发行版上重跑，应得到同一产物；版本不同则排版会有细微差异——这一点也写在记录里，不打包票。

## 输入输出

| 项目 | 内容 |
|---|---|
| 输入 | Markdown 草稿；JSON 参考文献；可选图片与 settings.json |
| 输出 | `main.tex`、`refs.bib`、静态检查报告、编译报告或编译指引、**`diagnose.md`（逐条错误+根因）**、**`reproduce.md`（复现记录）**、HTML 预览 |

## 边界与限制

- 转换器覆盖常见学术写作元素，不覆盖复杂宏包、自定义类与跨页浮动体精调。
- 静态检查不能替代真实编译；只有 `compile_report.md` 状态为 `SUCCESS` 才表示确实生成了 PDF。
- 错误归并靠"命令→宏包"内置表：表外的命令只报"核对拼写"，不会猜是哪个宏包的；`file-line-error` 模式下个别包（如 tikz 内部）报的行号可能指向 `\input` 的文件而非主文件，报告里按日志原样给出文件名。
- 派生判定是启发式：`Emergency stop` 一类几乎总是前因的后果，但若作者只贴了半段日志，也可能把真错误标成派生——报告里两份清单都列，可互相核对。
- 复现记录里的宏包版本取自日志的 `Package: xxx <日期> <版本>` 行；用了 `\listfiles` 才有完整清单，没有就只记日志里出现过的那些，不补推测值。
- 本 Skill 不查重、不校验科学结论。


## 平台交付契约

### 用途与适用条件

把带 [@key] 引用、表格、公式的 Markdown 草稿转为可编译 LaTeX 工程，生成 BibTeX，做静态检查，并在有引擎时编译。

适用于准备投稿的 LaTeX 工程。输入 MD 草稿 + JSON 参考文献；可选图片与 settings.json。

### 调用方式与输入输出

输入：Markdown + refs JSON。输出：`main.tex`、`refs.bib`、静态检查报告、编译报告/指引、`diagnose.md`（逐条报错与根因）、`reproduce.md`（复现记录）、HTML 预览、`result.json`。

在对话中直接说对应任务即可触发；命令行调用见 `examples/README.md` 与包内 `README.md`。

### 运行必需资源与版本

- Python 3.9+，**仅用标准库**；无第三方 Python 包依赖。
- PDF 文字提取按序尝试：`workbuddy-pdf` CLI → `pdftotext -layout` → 可选 `pypdf`；任一可用即可，MD/TXT 输入无需外部工具。
- LaTeX 编译为可选项：本机有 `xelatex`/`pdflatex`/`tectonic` 时才实际编译，无引擎时输出明确指引（此时 `diagnose.md` 明确写"没有日志可诊断"，不编造错误）。
- 编译参数固定为 `-interaction=nonstopmode -file-line-error`，不用 `-halt-on-error`：前者才能一次拿到全部错误与行号。
- 所有脚本、模板、词表与规范均随本包提供（`scripts/`、`references/`、`tests/`、`examples/`），路径相对 Skill 根目录，不依赖作者个人文件或手工操作。

### 异常处理

- **无 TeX 引擎**：`compile.py` 报 `ENGINE_NOT_FOUND`，给出 XeLaTeX/Tectonic 安装与编译命令，状态 `partial`，**绝不生成或声称 PDF**。
- **PDF 里引用显示 `[?]`**：`.tex` 声明了 `\bibliography` 但没跑 bibtex，或 `.bib` 缺条目。`compile.py` 已把 bibtex 纳入轮次并会在报告里列出未解析的键；补齐后重跑。
- **引用键未定义**：`lint_tex.py` 报 FAIL，补 `refs.bib` 后重跑。
- **括号/环境不匹配**：静态检查给 FAIL，按报告行号修正。
- **图片路径缺失**：检查项列出缺失文件，补齐或移除引用。

### 结构化结果（每个案例必须返回）

运行结束写入 `output/result.json`，字段与生成方式见 `references/result_schema.md`，由 `scripts/make_result.py` 组装：`case_id`、`output_contract` 及其逐个字段、输入标识（basename + sha256）、主结果、带 locator 的证据、运行状态、不确定性与未报告项。

- 主结果键：`tex_path`、`bib_path`、`pdf_path`、`change_report`、`diagnose`、`reproduce`、`lint`（fail/warn）、`compile`（state/engine/bib_tool/passes/pdf/**error_count**/**engine_version**/**distribution**）、`undefined_citations`、`undefined_refs`、`template`、`steps`。
- 证据里单列两条：错误条数与根因数（locator 指向 `diagnose.md`）、复现记录（locator 指向 `reproduce.md`）；编译失败时 `uncertainty` 记 `compile_failed` 并写明首个根因所在位置。
- 修改记录：`/app/output/change_report.md`（每次运行都产出）。输入是 `.tex` 时给 unified diff，输入是草稿时给结构对应表；同时列出检查/编译结果与需人工确认的项。
- `output_contract` 里声明的字段会**逐个回填到顶层同名键**；产不出的字段写进 `uncertainty.unreported`，并把 `success` 降级为 `partial`（不假装齐全）。
- 状态：编译 `SUCCESS` 且静态检查 0 FAIL 才 `success`；有未解析引用、静态检查 FAIL、无引擎、编译报错（已给出逐条诊断）时 `partial`——工具跑通并有可执行结论，但产物还不能直接用；没有草稿或草稿无法转换 `undetermined`；输入缺失/超出范围 `refused`。

### 最小调用示例

`examples/` 含一组输入、完整调用命令与**示意输出**（已标注为示例，非平台正式案例结果）。
