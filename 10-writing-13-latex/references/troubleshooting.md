# 常见问题

| 问题 | 原因 | 处理 |
|---|---|---|
| `! Undefined control sequence \cite` | 未加载 `natbib` 或 `cite` | 确认生成的 preamble 含 `\usepackage{natbib}` |
| `Citation ... undefined` | bib 键不存在，或只编译没跑 bibtex | `compile.py` 已把 bibtex 纳入轮次；仍报错说明 `.bib` 里没有该键，按报告列出的键名补齐 |
| PDF 里引用显示 `[?]` 但编译"成功" | 只跑了引擎、没跑 bibtex（旧版本的行为） | 用当前 `compile.py`：它会在首遍引擎后调用 bibtex，并把未解析引用列为 `PARTIAL` |
| bibtex 报 `Too many commas in name` | `author` 写成了 `Wang Y, Wang D, Li Y` | `make_bib.py` 会自动转成 `Wang, Y and Wang, D and Li, Y`；手工写的 `.bib` 请照此规范 |
| 中文乱码 / 缺字 | 用了 pdflatex 而非 xelatex | 改用 xelatex + `ctex` |
| `File ... not found` | 图片路径相对 `.tex` 写错 | 把图片放到 `work/figures/`，路径用 `figures/name.png` |
| 表格越界 | 列数太多 | 用 `\resizebox` 或改表格结构，参考 `booktabs` |
| 括号不平衡 | Markdown 中含未转义 `{` `}` | 用 `lint_tex.py` 定位，手工改为 `\{` `\}` |
| `! Missing $ inserted` 且日志指向公式行 | 跨行 `$$` 公式被逐行转义（旧版本） | 当前版本先抽公式块再转义；若仍出现，检查公式是否在列表项内 |
| `Unable to load picture` | 图片文件不存在 | 当前版本改输出占位框并记 `missing_figure`；补齐图片后重跑即可 |
| 第二次运行报 `SameFileError` | 旧版本把 `work/` 里上一轮的 `main.tex`/`refs.bib` 当成输入材料 | 已修：材料发现不再搜索 work/out/output，且复制前判断是否同一文件；连续运行可复现一致结果 |
| `bibtex: didn't find a database entry` | `refs.json` 写法没被识别，生成了空 `.bib` | 检查 JSON 形状（列表 / refs 列表 / 字典 / CSL）；当前版本解析不到条目会直接报错而非静默出空文件 |
