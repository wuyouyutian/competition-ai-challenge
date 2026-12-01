# 编译诊断

共 **6** 条错误，其中真错误 **5** 条、派生噪声 1 条；归并为 **4** 个根因。

## 根因（先修这里）

| # | 根因 | 条数 | 位置 | 修复 |
|---:|---|---:|---|---|
| 1 | 缺少宏包 `booktabs`：`\toprule`、`\midrule`、`\bottomrule` | 3 | main.tex:42、main.tex:47、main.tex:52 | 导言区加 `\usepackage{booktabs}`；若已经加载过，检查是否被选项冲突挡掉 |
| 2 | 缺少宏包 `multirow`：`\multirow` | 1 | main.tex:60 | 导言区加 `\usepackage{multirow}`；若已经加载过，检查是否被选项冲突挡掉 |
| 3 | 缺少宏包 `tabularx`：环境 `tabularx` | 1 | main.tex:71 | 导言区加 `\usepackage{tabularx}` |
| 4 | 派生错误：由前面的真错误连带产生，修好前一条通常一起消失 | 1 | — | 先修根因，不要逐条改这些。 |

其中 5 条错误可由「补上对应宏包」一次性消除，不需要逐条改代码。

## 逐条错误

| # | 文件:行 | 类型 | 原始消息 |
|---:|---|---|---|
| 1 | main.tex:42 | undefined-control-sequence | Undefined control sequence. |
| 2 | main.tex:47 | undefined-control-sequence | Undefined control sequence. |
| 3 | main.tex:52 | undefined-control-sequence | Undefined control sequence. |
| 4 | main.tex:60 | undefined-control-sequence | LaTeX Error: \multirow undefined. |
| 5 | main.tex:71 | environment-undefined | LaTeX Error: Environment tabularx undefined. |
| 6 | main.tex:96 | derived | ==> Fatal error occurred, no output PDF file produced! |

## 版式溢出（不影响编译，影响观感）

共 1 处 overfull box，最严重 5 处：

- 12.0pt — []

## 本次加载的宏包（复现用）

`natbib` 2010/09/13 8.31b

## 判读口径

- 只有 `!` 开头或带 `file:line:` 前缀的行算错误；其余是说明文字。
- `Emergency stop`、`TeX capacity exceeded`、`Too many errors` 标为派生：它们几乎总是前一条错误的结果，先修根因。
- 同一条错误在 `!` 与 `file:line:` 两种格式下各出现一次时合并计数。
- 宏包建议只覆盖常用命令；不在表内的命令名会提示核对拼写，不做猜测。