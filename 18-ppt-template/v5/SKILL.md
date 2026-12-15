---
name: pptx-template-fit-export
description: v5 按真实 PPTX 模板的 master/layout/placeholder 继承关系生成或改造学术演示稿；区分 template 与 starting deck，保留起始 deck 页序/标题正文/notes/图片/可保留表格图表，并逐项绑定 line+quote 来源与可见保真检查。
---

# PPTX 模板适配、真实起始 deck 双分支与证据闭环（v5）

## 用途

把论文材料写进组织方给定的真实模板，或把已有 `starting deck` 整册改造到目标模板：保留 master/layout/theme 与 placeholder 继承，按版心做字号阶梯，生成真实图片、原生表格和 chart PNG，保留 notes，导出 PDF/300-dpi PNG；同时为每页 claim、正文、数字、图号/表号、notes 建立 `line + quote` 精确来源绑定。

## 输入（平台固定路径与显式字段）

- `/input/case.json`：`case_id`、`source`、`audience`、`constraints.minutes/slide_limit/qna_minutes`
- `template` / `template_path` / `template_file`：可选显式模板路径；也接受目录内 `template.pptx`、`official.pptx`。**没有显式/已知模板时不会把任意第一个 `.pptx` 当模板**：按 master/layout 结构探测，多个候选仍不明确则报错。
- `starting_deck` / `old_deck` / `start_deck`：可选起始 deck 路径；也接受 `starting_deck.pptx`、`old_deck.pptx` 等已知名。结构探测会把带 notes/media 或起始 deck 命名的 `.pptx` 与模板区分开；不明确则报错而不是排序取第一个。
- `/input` 下论文/研究材料：Markdown、TXT 或 PDF；PDF 按实际文本读取。
- 同目录素材：PNG/JPEG（图片）、CSV/TSV/XLSX（表格或 chart 数据）。

## 输出（平台固定路径）

`/app/output/` 下生成：

- `deck.pptx`：可编辑演示文件
- `render/deck.pdf`、`render/png/page-*.png`：PDF 与 300-dpi 逐页渲染
- `storyboard.json`、`build_meta.json`：页级主线、证据映射、输入分支、模板/布局/占位符/fallback 记录
- `content_audit.json`：逐页 claim、source_locator、图/表/章节引用、数值、notes 对账，并嵌入 `evidence_contract` / `evidence_audit`
- `evidence_audit.json`：逐项 `line + quote` 检查与失败页/失败 check ID
- `font_audit.json`、`visual_audit.json`：逐页字号与可见蓝块检查
- `verify_template.json`、`verify_export.json`：模板继承与导出检查
- `result.json`：输入、分支（`starting_deck` / `source_generate`）、页数、`dropped_content`、审计结果

## 主入口（唯一；不要用示例目录代替平台输入）

```bash
python scripts/run_case.py --input /input --output /app/output
# 需要时可显式指定：
python scripts/run_case.py --input /input --output /app/output \
  --template /input/template.pptx --starting-deck /input/starting_deck.pptx
```

`run_case.py` 自动完成：读 case/source → 发现 template 与 starting deck → 双分支 → 逐页证据契约 → 构建 deck → PDF/PNG 导出 → 模板/导出一致性检查 → 内容/证据/字号/可见页面审计。

## 规则

- **真实输入双分支**：
  - 存在 `starting_deck` 时走 **starting deck 改造**：按 `presentation.xml` 的 `sldIdLst` 顺序保留页序；保留每页标题、正文、notes、图片、可保留的原生表格和缓存图表数据，映射到目标模板 layout/placeholder；不能保留的对象逐条写入 `dropped_content`（含页、类型、原因），不得静默丢失。
  - 不存在 `starting_deck` 时才走 v4 的 **source-to-deck** 分支。
- `constraints.slide_limit` 是硬约束；起始 deck 分支以保留原页数为硬约束。
- **可见保真门禁（v4 冻结）**：每页使用模板 layout；主题色、主题字体、页脚/页码和 title/body 基线保留；标题/正文优先使用模板 `font_pt`，仅容量不足时降级并记录；空 `pic/tbl/chart` 占位符导出不能出现 LibreOffice 蓝色空表格标记；`visual_audit.placeholder_blue_pixels` 必须为 0；`font_audit.violation_count` 必须为 0。
- **内容对账与证据门禁**：每页 claim、正文、数字、图号/表号、notes 必须逐项绑定 source 的 `line + quote`；quote 必须是对应行原文的精确子串；check ID 包括 `source_identity`、`claim_line_quote`、`body_line_quote`、`number_line_quote`、`ref_type_id`、`ref_line_quote`、`notes_present`、`notes_line_quote`。任一失败则 `result.status=FAIL`。
- **fallback**：模板没有标准 title+body layout 时不直接失败；选择最佳可用 layout，缺失的 title/body 用显式 free placeholder 补齐，写入 `build_meta.free_placeholders` 和 `result.json`。
- 图片等比 fit；真实表格用原生 `<a:tbl>`；chart 用 PNG 兜底并标注；notesSlides 每页非空；母版/版式/主题 sha 生成前后不变。
- 导出 PDF 用 LibreOffice，PNG 用 pdftoppm 300 dpi；`verify_template` 与 `verify_export` 通过才交付。

## 验证与负控

```bash
# 仅用于开发/回归；平台运行时仍用上面的 /input → /app/output 命令
python tests/negative_v5.py       # 8 项证据负控，指定 check ID 必须 FAIL
python tests/input_order_v5.py    # 输入角色区分、显式字段、页序保留
python tests/matrix_v5.py         # 3 类材料 x 3 输入模式（含 fallback）
python tests/repro_v5.py          # 两个独立进程、两个干净目录的归一化哈希
python tests/fallback_adapt_v5.py # starting deck + missing-layout fallback 组合
python tests/e2e_v4.py
python tests/fallback_v4.py
```

`examples/` 里的 `lab_7min`、`defense_12min`、`review_5min` 是本地回归材料，用于对比 v1/v3/v4/v5；不得把它们当作组织方固定案例或正式评分结果。

## 已知限制

- 每页当前只挂一个主资产（table/chart/image 冲突时保留优先级最高者并把其余写入 `dropped_content`）；原生 chart XML 不重建，读取缓存值后以 PNG 兜底。
- 起始 deck 的 notes 为空时会生成最小非空 note 并在 `notes_filled` 记录，不冒充原 notes。
- 字体只检查 PDF 嵌入，不保证目标机器安装字体。
