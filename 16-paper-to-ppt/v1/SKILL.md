---
name: paper-to-ppt
description: 把论文材料转成学术汇报 PPT：按贡献组织 8–12 页主线，每页带图/表/章节证据引用与讲稿备注，运行时生成可编辑 pptx（纯 OOXML，不依赖 python-pptx）。当用户要求"把论文做成汇报 PPT/组会 slides"时调用。
---

# 论文转学术 PPT

## 用途与边界
输入论文文本（含章节、图/表标题、结果数值），输出 `paper.json`、`storyline.json` 与运行时生成的 `.pptx`；每页有主张、证据引用、备注，可回溯、可复跑。

不负责：实验设计、统计分析、期刊排版；不把示意图当实验数据。

## 输入
Markdown 或纯文本，含 `# 标题`、`## 章节`、`图 N 标题`、`表 N 标题`，结果句带单位数值。

## 输出
- `paper.json`：章节、贡献句、图/表、数值。
- `storyline.json`：页序、每页 `claim`、`evidence_refs`、`values`、`notes`。
- `deck.pptx`：16:9，标题/正文/备注三档字号，主题配色与字体来自模板或默认 spec。
- 预览 PDF 仅作自检，不作为交付件。

## 规则
- **主线**：标题→问题→路线→制备→结果→生存→讨论→结论；无 `evidence_refs` 的页不上，缺页记 `missing`。
- **备注**：写过渡、强调与提问预案，不复述页面；与正文的字符级 Jaccard 必须 ≤0.6。
- **引用**：每页 `evidence_refs` 的 Figure/Table/Section 编号必须真实存在。
- **排版**：正文 ≥14 pt、备注 12 pt；模板 `.pptx` 存在时读 theme 与占位符坐标；两次生成字节一致。

## 调用
```bash
python scripts/parse_paper.py examples/paper.md --out /tmp/paper.json
python scripts/build_storyline.py --paper /tmp/paper.json --material examples/paper.md --out /tmp/storyline.json
python scripts/build_pptx.py --storyline /tmp/storyline.json --out /tmp/deck.pptx --case-dir examples
python tests/e2e.py
```

## 已知限制
- 页数固定 8 页模板，未做 12 页自适应；
- 图表只做引用与占位，不嵌入论文原图；
- 模板解析只覆盖 theme 与 title/body 占位符，未处理多版式与母版继承；
- 无 soffice 时不生成预览 PDF。
