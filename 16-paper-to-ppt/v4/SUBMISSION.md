# SUBMISSION

## 好任务
把一篇论文材料转成可直接讲的学术汇报 deck：主线按贡献组织，不按段落顺序搬运；每一页能回溯到论文的图、表或章节；成品在给定模板与软件版本里能打开、播放、编辑，并能按记录复跑出同一版式。交付物是 Skill 本体，pptx 在运行时生成，不进提交包。

## 好作品
- `scripts/run_case.py`（v4 契约入口）：读 `/input/case.json`（`case_id`、`material_path`/`material_text`（Markdown/文本/PDF/DOCX）、`template` 或 `starting_deck`/`starting_pptx`、`audience`、`time_minutes`、`slide_limit`、`output_contract`），写 `/app/output/{deck.pptx, storyline.json, paper.json, result.json, change_log.json, preview.pdf, preview.png}`；`result.json` 带 `case_id`/`status`/`sources`/`uncertainty`/`missing`/`output_contract`（contract 字段同时平铺顶层）/`context`/`artifacts`/`checks`/`stats`。保留 markdown 分支（`--material/--template`）。缺模板和起始 deck 记 `missing:template`、`status=partial`，不静默回退；soffice/pdftoppm 缺失记 `skipped` 并写 `uncertainty`，不假 PASS。
- `scripts/parse_paper.py`：抽章节、全部句子、贡献句、图/表编号与标题、带单位数值，全部带行号与逐字片段；v4 支持 PDF 抽取文本后的常见中英文无 Markdown 章节标题，并保留 v3 的 `|` 表体行解析（`rows`：行号、原文、单元格）。
- `starting_deck` 分支：若 case 只给起始 deck，则复用它自带的 master/layout/theme；若同时给 template 与起始 deck，记录两者来源并以起始 deck 作为编辑基底；`change_log.json` 写明 `deck_mode` 与 `starting_deck_sha256`。
- `scripts/build_storyline.py`：按 problem / approach / method / result evidence / discussion / limitation / conclusion 抽取组件；证据页随结果图表数量自适应，页数 6–12；强限制单页、弱限制并入结论；v3 新增 `slide_limit` 硬上限（超限先丢最弱证据页进 `missing`）与 `coverage`（每图/表/章节被引用或进 `missing`）。
- `scripts/strict_source.py`（v3）：严格 line+quote——`claim` 必须逐字在其 `claim_line` 行内；每个 `evidence_ref` 的 `line` 必须是该图/表/章节所在行、`quote` 必须逐字在该行内；页面 `values` 逐字回源行；表体数值带行号逐字核验；`material_coverage` 审计未覆盖项。错行/quote 只在全文别处/未覆盖 → FAIL。
- `scripts/template_profile.py`：读取真实模板的 layout、占位符、字号层级、theme 配色/字体、页脚；v3 新增 `allowed_fonts`（theme/master/layout 声明的字体族，含 bullet 字体）。
- `scripts/build_from_template.py`：加载真实模板或起始 deck，按 title/body/subtitle/footer 占位符填充，并按占位符角色选择 layout（不依赖 `Title Slide`/`Title and Content` 固定命名）；不生成默认版式；超长正文先缩字号（32→…→14 pt），最小字号仍放不下则拆续页；记录模板 SHA、`python-pptx` 版本、占位符和降级动作。
- `scripts/verify_export.py`：PDF 页数、页面尺寸、字体嵌入、文字提取、bbox 在页内；v3 新增 `export_text_coverage`（deck 字符 bigram 多重集对 PDF 抽出文本，覆盖率 ≥0.90，抓 LibreOffice 静默裁切）与 `template_fonts`（渲染字体名对模板字体族）；缺输入/工具记 `skipped`、状态 PARTIAL，不算 PASS。
- `scripts/verify_pptx.py`：包/XML、6–12 页、引用存在、引用是否真正支持 claim、备注与模板占位符检查。
- 最小调用示例：`examples/minimal_case.json`、`examples/minimal_output.md`（均明确标为示例，不是正式案例结果）；`examples/make_template.py` 可在本地生成演示模板。

## 好效果（本地实测；非平台正式三案例对照）
- 契约：`tests/contract_e2e.py` 通过——case.json 契约字段 **5/5**，`/app/output` 文件 **7/7**，status=`ok`，export=`PASS`，`export_text_coverage`=1.0；markdown 分支 status=`ok`；缺模板 → `partial` + `missing:template` + 无 deck。
- 严格 line+quote：5 个 fixture（paper/short/multi/limited/table_body）全部通过——refs **60/60**、claims **40/40**、page values **21/21**、表体数值 **9/9**（4 行）、coverage **57/57**（49 引用 + 8 进 `missing`）；错行负控 FAIL `ref_line_quote`，quote 在全文别处但不在本行 FAIL `ref_line_quote`，未覆盖项 FAIL `material_coverage`。
- 导出可证伪：`tests/negative_v3.py`——溢出占位符 deck（归一化 1986 字符）渲染后 PDF 只抽出 164 字符，`export_text_coverage`=**0.0821** < 0.90，export FAIL；同模板正常 deck 对照 PASS（coverage 1.0，`template_fonts` True）；错行引用 FAIL；占位符缺失 deck 触发 `template_placeholders` FAIL。
- A 模板/导出：`tests/template_e2e.py` rc=0——模板 SHA-256 `99bceb94…`，title/body/footer 占位符、44/32/12 pt 字号层级、theme 配色；8 页占位符填充，降级 0 条；长 claim 缩小 1 条（32→28 pt）、极端长 claim 拆 3 段续页（10 页）均 export PASS；PDF 字体 emb 全 yes、文字可提取、bbox 无越界；跨进程两次生成 SHA-256 一致。
- B/C 回归：`tests/bc_e2e.py` rc=0——short 6 页、multi 11 页、limited 9 页（distinct）；证据支持全过；把第 3 页改成不存在图号 `F999` 时 `refs_exist` + `refs_support_claim` FAIL；把证据页引用换成存在但无关的 T2 时 `refs_support_claim` FAIL；A export smoke PASS（含新 7 项检查）且 export 已纳入 ok 判定。
- v4 兼容性自检：真实 PDF 材料（`pdftotext -layout` 抽取）→ `status=ok`、`material_extraction=pdftotext`、export PASS、7 个输出文件齐全；仅 `starting_deck` 与“已有 8 页起始 deck + 新论文材料”两种分支 → `status=ok`、`deck_mode=edit_starting_deck`、保留起始 deck 的 master/layout；`output_contract` 字段在 `result.json` 嵌套与顶层同时存在。
- 已知限制：图表只保留编号/标题引用不嵌图；PDF 只抽文本不做 OCR，扫描件/复杂跨栏 PDF 的图表注可能不完整并进入 `uncertainty`/`missing`；页数自适应为启发式；复杂母版继承未覆盖；`starting_deck` 会重排与重写页面内容，不保留旧 slide 的任意手绘对象；导出检查依赖 `soffice`/`pdfinfo`/`pdffonts`/`pdftotext`/`pdftoppm`，缺工具时记 `skipped`。
