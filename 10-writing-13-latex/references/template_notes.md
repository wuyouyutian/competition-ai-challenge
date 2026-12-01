# 模板与编译说明

## 生成的工程结构

```
work/
  main.tex        # 由 md_to_latex.py 生成
  refs.bib        # 由 make_bib.py 生成
  figures/        # 图片（若 Markdown 引用）
```

`main.tex` 使用 `article` 类，预置 `geometry`、`amsmath`、`graphicx`、`booktabs`、`natbib`、`hyperref`；中文时增加 `ctex`。

## 套用期刊/会议模板

```bash
python scripts/md_to_latex.py draft.md -o work/main.tex --template journal.tex
```

模板需满足其一：

1. 含 `%%BODY%%` 占位符 —— 正文替换到该位置；
2. 含 `\begin{document} … \end{document}` —— 正文填入两者之间（模板已有 `\maketitle` 就不重复加）。

填充时会：把 `\title{}` 与 `\author{}` 换成案例给定的标题/作者单位；模板若没有参考文献声明且正文有 `\cite`，补 `\bibliographystyle`/`\bibliography{refs}`；模板导言区缺 `ctex`/`graphicx`/`booktabs`/`amsmath`/`natbib` 时按需补上，已有的不重复加载。文档类与版式完全沿用模板。

## 编译顺序

```bash
xelatex main.tex
bibtex main
xelatex main.tex
xelatex main.tex
```

若使用 `tectonic`，可直接 `tectonic main.tex`，它会自动获取宏包。

## 无引擎时的交付

`compile.py` 会明确写入「未找到引擎」并给出安装与编译命令；不会伪造 PDF。静态检查（括号、环境、引用、图片）仍然可用，HTML 预览可用于结构复核。
