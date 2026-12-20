# SUBMISSION（v6）

## 好任务

学术 PPT 的真实输入常常是论文 PDF、真实模板和已有起始 deck，而不是一段可以直接复制的 Markdown。v6 在 v5 的双分支和严格证据门禁之上解决三个具体缺口：PDF/DOCX 文本可以进入来源契约；没有源数据时不补造图表；每个案例都产出可复核的结构化结果、来源、缺失、不确定性和变更记录。

## 好作品

唯一主入口：

```bash
python scripts/run_case.py --input /input --output /app/output
```

默认按 `case.json` 的固定受众输出一个 deck；`--audiences mentor,reviewer,peer` 运行三受众对照。

### 输入与真实来源

- `scripts/parse_paper.py` 的 `read_source_text()` 支持 Markdown/TXT、PDF（`pdftotext -layout`，失败回退 `pypdf`）和 DOCX；`plan_deck.py`、`adapt_deck.py`、`evidence_audit.py`、`run_case.py` 统一通过它读取，行号指向实际提取文本。
- `scripts/run_case.py` 接受 v5 字段及运行期别名：`material_path`/`material`/内联 `material_text`；字符串或对象 `audience`；顶层或 `constraints` 内的 `slide_limit`/`time_minutes`；`template_pptx`/`starting_deck_path` 等；写出 `case_normalized.json`。
- `scripts/input_select.py` 仍按显式字段、已知文件名、pptx 结构三层区分 template 与 starting deck；歧义时抛错，不按排序猜测。

### 双分支与图表诚实

- `adapt_deck.py`（starting_deck）：按 `p:sldIdLst` 保留页序，保留标题、正文、notes、图片、原生 `a:tbl` 表格和 `c:numCache` 缓存图表；按目标受众做页级编辑；冲突进入 `dropped_content`。
- `plan_deck.py` + `build_v2.py`（source_generate）：只在没有起始 deck 时从 source 生成。v6 **不再调用 `make_chart.py` 合成图表**；没有源图/源表时记录 `picture_status` 与 `missing`，不填占位图。`make_chart.py` 仅在显式 `--data` JSON 或 `case.chart_data` 存在时渲染。
- 严格 `line + quote` 证据契约审计 `claim`、`body[]`、`numbers[]`、`refs[]`、`notes`，覆盖源身份、数字、图号表号与 notes。

### 输出与复核

- 根输出 `/app/output/result.json` 包含 `case_id`、`status`、`sources`、`uncertainty`、`missing`、`output_contract`、`artifacts`、`checks`；原始 `output_contract` 字段提升到顶层。单案例/单 deck 时提供 `deck.pptx`、`preview.pdf`、`preview.png` 根别名。
- 每个案例写 `output/<case_id>/result.json`、`case_inputs.json`、`change_log.json`；每个 deck 写 `change_log.json`，记录 template/starting_deck/source SHA-256、页数、deck SHA-256、`dropped_content`、`notes_filled` 和 `diff_pptx` 的实际前后差异。
- 导出使用 LibreOffice PDF/PNG；`verify_export.py` 检查页数、字体嵌入、页尺寸、文字溢出、图片裁切和 PNG DPI。

## 好效果（本地合成材料，非官方评分）

- v5 双分支回归仍为 6/6 PASS：3 材料 × source/starting；起始 deck 的页序、notes、原生表格、缓存图表和图片保留检查通过。
- v6 实际 PDF 输入检查：由本地 `review_5min` 源文经 DOCX→PDF 生成真实 PDF，`material_path` 指向该 PDF，`sources` 中记录 `extraction: "pdf"`、`text_sha256` 与提取行数；5 页 deck 证据/导出 PASS。
- v6 别名输入检查：字符串受众、顶层 `slide_limit`/`time_minutes`、`material_path`、`template_pptx`、`output_contract` 的案例运行通过，`required_files` 提升到根 `result.json`。
- 仅起始 deck 输入检查：无独立模板时以起始 deck 作为视觉基底，记录 `starting_deck_as_template`，运行通过。
- 本地案例是合成示例，不是组织方固定案例；不声称官方分数。v5 的负控、跨进程、页序、语言/术语和 v4 回归仍保留。
