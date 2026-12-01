# Markdown → LaTeX 转换规则

| Markdown | LaTeX |
|---|---|
| `# / ## / ###` | `\section / \subsection / \subsubsection` |
| 普通段落 | 段落文本，特殊字符自动转义 |
| `**粗体**` / `*斜体*` / `` `代码` `` | `\textbf{}` / `\emph{}` / `\texttt{}` |
| `$x$` / `$$x$$` | `\(x\)` / `\[x\]`（数学内容不转义） |
| 跨行 `$$` … `$$` | `\[ … \]`，多行公式不会被逐行转义 |
| `\begin{equation}` … `\end{equation}` 等原生环境 | 原样保留（不转义） |
| ```` ``` ```` 围栏代码块 | `verbatim`（带语言标记时用 `lstlisting`） |
| `[文本](https://…)` | `\href{url}{文本}` |
| `[^1]` + `[^1]: 定义` | 在引用处生成自动编号的 `\footnote{定义}`，支持缩进续行；缺定义时插入待补说明并告警 |
| `[@key]` | `\cite{key}`；`[@a; @b]` → `\cite{a,b}` |
| `- 项` / `1. 项` | `itemize` / `enumerate` |
| `\| 表格 \|` | `table` + `tabular` + `booktabs`；列对齐按分隔行的 `:---`/`:--:`/`---:` 生成 `l/c/r` |
| `![图注](path)` | 文件存在：`figure` + `\includegraphics`；文件缺失：`\fbox` 占位框 + 告警（不伪造图像） |

## 注意事项

- 中文草稿自动使用 `ctex` + `xelatex`；英文可用 `pdflatex`。
- 引用键必须在 `.bib` 中存在；`lint_tex.py` 会检查。
- 图片路径相对于草稿所在目录解析，随工程按相同相对路径复制到 `work/`；找不到的图会变成占位框并进入 `uncertainty`。
- 参考文献 JSON 支持四种写法：顶层列表、`{"refs"|"references"|"items": [...]}`、`{key: {...}}` 字典、CSL-JSON（`id` + `author[]` + `issued`）。一条都解析不出来时 `make_bib.py` 直接失败，不写空 `.bib`。
- 复杂表格、跨页图表和自定义宏建议手工调整生成的 `.tex`。
