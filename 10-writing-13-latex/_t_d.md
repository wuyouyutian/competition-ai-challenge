# 编译诊断

共 **6** 条错误，其中真错误 **5** 条、派生噪声 1 条；归并为 **6** 个根因。

## 根因（先修这里）

| # | 根因 | 条数 | 位置 | 修复 |
|---:|---|---:|---|---|
| 1 | 缺少宏包 `booktabs`：`\toprule` | 1 | main.tex:42 | 导言区加 `\usepackage{booktabs}`；若已经加载过，检查是否被选项冲突挡掉 |
| 2 | 缺少宏包 `amsmath`：环境 `align` | 1 | main.tex:58 | 导言区加 `\usepackage{amsmath}`；若已经加载过，检查是否被选项冲突挡掉 |
| 3 | 字体找不到（XeLaTeX/LuaLaTeX 下常见：系统没装该字体） | 1 | main.tex:61 | 换用发行版自带字体（如 FandolSong / Noto Serif CJK SC），或安装字体后刷新缓存；只用 pdfLaTeX 时改用 ctex 的 fontset=ubuntu/windows 选项。 |
| 4 | 数学模式错位：正文里出现只允许在数学模式的符号，或数学环境里漏了 $ / \( \) | 1 | main.tex:77 | 给符号补 `$...$`，或在数学环境内补全定界符；下标 `_`、上标 `^` 在正文必须转义。 |
| 5 | 引用的文件找不到（.sty / .cls / 图片 / .bib） | 1 | — | 确认文件与主文件同目录或位于 TEXINPUTS；图片路径区分大小写，扩展名要与实际一致。 |
| 6 | 派生错误：由前面的真错误连带产生，修好前一条通常一起消失 | 1 | — | 先修根因，不要逐条改这些。 |

其中 2 条错误可由「补上对应宏包」一次性消除，不需要逐条改代码。

## 逐条错误

| # | 文件:行 | 类型 | 原始消息 |
|---:|---|---|---|
| 1 | main.tex:42 | undefined-control-sequence | Undefined control sequence. |
| 2 | main.tex:58 | environment-undefined | LaTeX Error: Environment align undefined. |
| 3 | — | missing-file | LaTeX Error: File `figures/setup.png' not found. |
| 4 | main.tex:61 | missing-font | Package fontspec Error: The font "SimSun" cannot be found. |
| 5 | main.tex:77 | math-mode | Missing $ inserted. |
| 6 | — | derived | Emergency stop. |

## 未解析的引用

- 引用键未定义：['wang2026mic']
- 交叉引用未定义：['tab:params']

对应的 `.bib` 条目或 `\label` 补齐后重编；PDF 现在这些位置印的是 `[?]`/`??`。

## 版式溢出（不影响编译，影响观感）

共 1 处 overfull box，最严重 5 处：

- 18.4pt — []\TU/SimSun(0)/m/n/10.5 表格宽度超出栏宽，需要调整列宽或字号。

## 本次加载的宏包（复现用）

`article`、`ctex` 2023/05/01 v2.5.6、`ctexart`、`natbib` 2010/09/13 8.31b

## 判读口径

- 只有 `!` 开头或带 `file:line:` 前缀的行算错误；其余是说明文字。
- `Emergency stop`、`TeX capacity exceeded`、`Too many errors` 标为派生：它们几乎总是前一条错误的结果，先修根因。
- 同一条错误在 `!` 与 `file:line:` 两种格式下各出现一次时合并计数。
- 宏包建议只覆盖常用命令；不在表内的命令名会提示核对拼写，不做猜测。