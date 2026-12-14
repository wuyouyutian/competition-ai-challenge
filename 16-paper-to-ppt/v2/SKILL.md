---
name: paper-to-ppt
description: 把论文材料转成学术汇报 PPT：按贡献组织 6–12 页主线，每页带图/表/章节证据引用与讲稿备注；从真实模板占位符填充，支持长文本降级与 PDF 导出检查。当用户要求"把论文做成汇报 PPT/组会 slides"时调用。
---

# 论文转学术 PPT

## 用途与边界
输入论文文本（含章节、图/表标题、结果数值），输出 `paper.json`、`storyline.json` 与运行时生成的 `.pptx`；每页有主张、可核验的证据引用、备注，可回溯、可复跑。

不负责：实验设计、统计分析、期刊排版；不把示意图当实验数据；不嵌入论文原图（当前只保留图/表编号与标题引用）。

## 输入
Markdown 或纯文本，含 `# 标题`、`## 章节`、`图 N 标题`、`表 N 标题`，结果句带单位数值。

## 输出
- `paper.json`：章节、全部句子、贡献句、图/表、带单位数值与行号。
- `storyline.json`：按贡献抽取的问题/方法/证据/讨论/限制/结论组件；页数 6–12 自适应；每页 `claim`、`evidence_refs`、`values`、`notes`。
- `deck.pptx`：从给定模板加载，通过真实 title/body/subtitle/footer 占位符填充；遵循模板字号、配色与页脚。
- `meta.json`：模板 SHA、`python-pptx` 版本、占位符、降级动作、输出 SHA。
- PDF 导出检查：页数、页面尺寸、字体嵌入、文字提取、bbox 在页内。

## 规则
- **主线**：先抽取 problem / approach / method / result evidence / discussion / limitation / conclusion；按内容决定页面是否存在与顺序；证据页按贡献分数排序；页数 6–12。
- **证据**：每页 `evidence_refs` 必须指向真实图号、表号或章节；引用必须通过章节、caption token 重叠或同章节邻接检查，错位引用 FAIL。
- **限制**：强限制（限制句 ≥2 或限制章节）单独一页；弱限制并入结论页，并保留 `folded_limitation` 标记。
- **模板**：加载真实 `.pptx`；只通过占位符填充；不生成默认 master/layout；缺模板直接报错，不静默回退。平台或用户模板经 `--template` 或 `--case-dir` 传入；`examples/make_template.py` 仅演示用，生成 demo 模板。
- **降级**：正文超长先缩小字号（32→28→...→14 pt），最小字号仍放不下则拆续页，并记录每次 `shrink`/`split` 动作。
- **备注**：写过渡与证据落点，不复述页面；与正文的字符级 Jaccard 必须 ≤0.6。

## 调用
```bash
python -m pip install -r requirements.txt
python scripts/parse_paper.py examples/paper.md --out /tmp/paper.json
python scripts/build_storyline.py --paper /tmp/paper.json --material examples/paper.md --out /tmp/storyline.json
python examples/make_template.py --out /tmp/template.pptx
python scripts/build_pptx.py --storyline /tmp/storyline.json --template /tmp/template.pptx --out /tmp/deck.pptx --meta /tmp/meta.json
python tests/template_e2e.py
python tests/bc_e2e.py
```

## 已知限制
- 图表目前只保留编号/标题引用，不嵌入论文原图；
- 页数自适应基于句子/图表的贡献启发式，不是人工编辑级的主线判断；
- 模板分支目前针对 title/body/object 与 footer 占位符，复杂母版继承仍需按真实模板扩展；
- PDF 检查依赖本机 `soffice`/`pdfinfo`/`pdffonts`/`pdftotext`；跨进程字节一致已验证，尚未在多台物理机上重复验证。
