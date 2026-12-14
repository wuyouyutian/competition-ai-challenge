---
name: pptx-plan-template-export
description: 把论文材料按固定听众、时长和页数规划为可讲页面，按导师/评审/同行画像做页面级证据取舍（保留两条、第三条移入备注并保留行号），只在真实 PPTX 模板的 title/body placeholder 内填内容（picture placeholder 有则用），保留逐页 role 与证据定位，并导出 PDF/300-dpi PNG、做六项渲染检查。适用于“给定模板和页数，从论文生成可复核学术 deck”的任务。
---

# PPTX 规划、模板填充与导出

## 用途

从论文/研究材料生成一版可打开、可编辑、可复核的学术 deck，并给出每页的叙事角色、原文定位和导出检查。所有页面内容只写入模板已有的 placeholder，不新建文本框。

## 输入

- `case.json`：`audience.profile`（`lab`/`defense`/`review`，或直接给 `mentor`/`reviewer`/`peer`）、`constraints.minutes`、`constraints.slide_limit`、`constraints.qna_minutes`、`source`
- 实际 `.pptx` 模板：必须包含 Content layout 的 `title`、`body` placeholder；`pic` placeholder 可选
- 源材料 Markdown：论文正文、图注、表注；每句可回到行号

## 输出

- `storyboard.json`：页序、每页 `role`、claim、`points`、`selected_points`、`dropped_points`、`selection`、`evidence_refs`、`source_locator`、`seconds`；被删项带 `line:N` 和原因，原文同步进 notes
- `deck.pptx`：由模板 placeholder 实例化，带 notes、逐页 claim；有 `pic` placeholder 时插入运行时图表，没有时记 `picture_not_available`
- `deck.pdf`、`png/page-*.png`、`export_manifest.json`
- `verify_export.json`：页数、字体嵌入、页尺寸、文字溢出、图片裁切、PNG DPI 六项

## 调用

```bash
python scripts/plan_deck.py --case examples/lab_7min/case.json --out storyboard.json
python scripts/plan_deck.py --case examples/lab_7min/case.json --audience mentor --out storyboard-mentor.json
python scripts/make_template.py template.pptx          # 自造测试模板；正式输入用案例 .pptx
python scripts/make_chart.py --case examples/lab_7min/case.json --out chart.png
python scripts/build_v2.py --storyboard storyboard.json --template template.pptx \
  --image chart.png --out deck.pptx --meta build_meta.json
python scripts/export_deck.py --pptx deck.pptx --outdir render
python scripts/verify_export.py --pptx deck.pptx --pdf render/deck.pdf \
  --png-dir render/png --pages 6 --out verify_export.json
python tests/e2e_v2.py
python tests/audience_matrix.py    # 3 cases x 3 audiences, 440 checks
python tests/audience_build.py     # 9 decks: body has both selected points, notes have dropped point
python tests/audience_diff.py      # page 3 v2->v3 diff: full retained/removed sentences, not truncation
```

## 规则

- `slide_count` 是硬约束；`plan_deck` 输出页数不等于给定值即失败。
- `planned_seconds <= (minutes - qna_minutes) * 60 - 30`；每页有 role 和 evidence。
- 每页先取三条源文候选；按 `mentor`/`reviewer`/`peer` 保留两条、第三条移入 notes，删除项必须有 `line:N` 和原因；claim 必须与本页 role 一致（result 页不能拿 boundary 句当 claim）。
- `lab`/`defense`/`review` 只决定页序；受众覆盖用 `--audience`，不改变页序。
- 模板缺 `title`/`body` placeholder 时抛 `template_conflict`，不静默新建文本框；缺 `pic` 时记录 `picture_not_available`，继续出 deck。
- 模板的 slide→layout→master 链由 `template_chain.py` 反查；每页必须能回到 layout。
- 导出 PDF 用 LibreOffice，PNG 用 `pdftoppm` 300 dpi；重复构建/渲染的 deck、PDF、PNG 字节一致。
- 所有 SUBMISSION 自述必须对应到可运行脚本或报告；没有代码证据的写成“未验证”。

## 已知限制

- 受众层只做**页面级证据取舍**；语言切换（中/英）与术语一致性检查尚未实现，不能声称已支持。
- 有些页面源文只有两条可用的 boundary/conclusion 句；三个受众的 claim 按 `claim_focus` 不同，但保留源句可能重叠，不编造第三句。
- 三份案例是自造合成材料，不是平台官方案例；不能据此声称官方得分。
- 没有 baseline 对照，不声称使用增益。
- 模板只支持 title/body/pic 三类 placeholder；表格/图表 placeholder 没有内容时省略并记录 `unused`。
- 缺 `pic` placeholder 时导出检查的 image_crop 标 `not_applicable`，其余五项照常执行。
- 文本适配按字号与字符宽度估算，最终以 PDF 文字边界检查为准；不做逐像素视觉审美判断。
