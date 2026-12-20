---
name: paper-to-ppt
description: 把论文材料（Markdown/纯文本/PDF）转成学术汇报 PPT：读 /input/case.json（material、template 或 starting_deck、audience、time_minutes、页数上限、output_contract），按贡献组织 6–12 页主线，每页带可逐字回查的图/表/章节证据引用与讲稿备注；优先从真实模板或现有起始 deck 的 master/layout 占位符填充，支持长文本降级、起始 deck 适配与 PDF 导出实测（含文本覆盖率与模板字体检查）。当用户要求"把论文做成汇报 PPT/组会 slides"或"修改已有学术 deck"时调用。
---

# 论文转学术 PPT

## 用途与边界
输入论文材料（含章节、图/表标题、表体行列、结果数值；`.md`/`.txt` 直接读，`.pdf` 先用 `pdftotext -layout` 抽取，失败再尝试 `pypdf`，`.docx` 用标准库解包 `word/document.xml`），输出 `paper.json`、`storyline.json` 与运行时生成的 `.pptx`；每页有主张、可核验的证据引用、备注，可回溯、可复跑。

不负责：实验设计、统计分析、期刊排版；不把示意图当实验数据；不嵌入论文原图（当前只保留图/表编号与标题引用）。

## 输入
- **case.json 分支（默认）**：`/input/case.json`，字段 `case_id`、`material_path`（或 `material_text` 内联）、`template` 或 `starting_deck`/`starting_pptx`（起始 deck）、`audience`、`time_minutes`、`slide_limit`（可选）、`output_contract`。相对路径按 case.json 所在目录解析。
- **markdown 分支（保留）**：`--material paper.md --template tpl.pptx`，或 case.json 只带 material/template。
- 材料为 Markdown/纯文本或 PDF；含章节、`图 N 标题`、`表 N 标题`，表体可用 `|` 表格行；结果句带单位数值。PDF 章节标题会按常见中英文标题识别，无需预提取答案层。
- 如果 case 同时给出 `template` 与 `starting_deck`，保留两者来源并把起始 deck 作为实际编辑基底；若只给起始 deck，则复用它自带的 master/layout，不另行伪造模板。

## 输出（`/app/output/`，由 `scripts/run_case.py` 写入）
- `paper.json`：章节、全部句子、贡献句、图/表（含表体 `rows` 行号/单元格）、带单位数值与行号。
- `storyline.json`：页序、每页 `claim`、`evidence_refs`、`values`、`notes`、`coverage`、`missing`。
- `deck.pptx`：从给定模板加载，通过真实 title/body/subtitle/footer 占位符填充；遵循模板字号、配色与页脚。
- `result.json`：`case_id`、`status`、`sources`、`uncertainty`、`missing`、`output_contract`（同时把 caller 的 contract 字段平铺到顶层）、`context`（audience/time/deck_mode/slide_limit/material_extraction），以及 `artifacts`、`checks`（strict_source / verify_pptx / verify_export）、`stats`。
- `change_log.json`：模板/起始 deck SHA、`deck_mode`、`python-pptx` 版本、降级动作、输出 SHA。
- `preview.pdf` / `preview.png`：soffice 渲染预览；工具缺失时记 `skipped`，不假 PASS。

## 规则
- **主线**：先抽取 problem / approach / method / result evidence / discussion / limitation / conclusion；按内容决定页面是否存在与顺序；证据页按贡献分数排序；页数 6–12；`slide_limit` 为硬上限（小于 6 时按上限执行），超出时先丢最弱证据页并记入 `missing`。
- **证据（严格 line+quote）**：`claim` 必须逐字在其 `claim_line` 行内；每个 `evidence_ref` 的 `line` 必须是原文该图/表/章节所在行，`quote` 必须逐字在该行内；页面 `values` 的 `raw` 必须逐字在其源行；表体数值必须带行号进 `values`。错行、quote 只在全文别处、存在但无关 → FAIL。
- **覆盖审计**：每个图/表/章节要么被某页 `evidence_refs` 引用，要么记入 `missing`；`material_coverage` 检查 `uncovered` 为空。
- **限制**：强限制（限制句 ≥2 或限制章节）单独一页；弱限制并入结论页，并保留 `folded_limitation` 标记。
- **模板**：加载真实 `.pptx` 或 `starting_deck`；按 title/body/subtitle/footer 占位符填充；按占位符角色选择 layout，不依赖 layout 固定名称；不生成默认 master/layout；缺模板和起始 deck 时记 `missing:template`、`status=partial`，不静默回退。
- **降级**：正文超长先缩小字号（32→28→…→14 pt），最小字号仍放不下则拆续页，并记录每次 `shrink`/`split` 动作。
- **备注**：写过渡与证据落点，不复述页面；与正文的字符级 Jaccard 必须 ≤0.6。
- **导出可证伪**：`verify_export.py` 检查 PDF 页数、页面尺寸、字体嵌入、文字可提取、bbox 在页内，并新增：
  - `export_text_coverage`：把 deck 文本的字符 bigram 多重集与 PDF 抽出文本比对，覆盖率 ≥0.90；LibreOffice 对溢出占位符的文本会静默裁切，裁切 deck 该检查必须 FAIL（实测覆盖 0.08）；
  - `template_fonts`：渲染字体名（去掉子集前缀后归一化）必须匹配模板 theme/master/layout 声明的字体族（含 bullet 字体），否则 FAIL；
  - 工具缺失或未传 `--pptx` / 字体表时记 `skipped`，不算 PASS。

## 调用
```bash
python -m pip install -r requirements.txt
python scripts/run_case.py --case /input/case.json --out /app/output   # 契约闭环
# markdown 分支:
python scripts/run_case.py --material examples/paper.md --template /tmp/template.pptx --out /tmp/out
# 最小示例（模板先由 examples/make_template.py 生成；示例输出见 examples/minimal_output.md）
python examples/make_template.py --out /tmp/template.pptx
python scripts/run_case.py --case examples/minimal_case.json --out /tmp/minimal-out
python tests/contract_e2e.py     # case.json 契约 5/5 + 7 文件 + markdown 分支
python tests/strict_e2e.py       # 严格 line+quote 与错行/错位负控
python tests/negative_v3.py      # 裁切 deck / 错行引用 / 占位符缺失 三条必 FAIL
python tests/template_e2e.py     # A-gate 回归（含导出实测 + 跨进程）
python tests/bc_e2e.py           # B+C 回归（export 纳入 ok 判定）
```

## 已知限制
- 图表目前只保留编号/标题引用，不嵌入论文原图；
- PDF 分支抽文本但不做 OCR；扫描件或复杂跨栏 PDF 的表格/图注抽取可能不完整，会在 `uncertainty`/`missing` 中保留；
- 页数自适应基于句子/图表的贡献启发式，不是人工编辑级的主线判断；
- `starting_deck` 模式保留其 master/layout/主题，但重写页序与页面内容，不保留旧 slide 的任意手绘对象；复杂母版继承仍需按真实模板扩展；
- PDF 检查依赖本机 `soffice`/`pdfinfo`/`pdffonts`/`pdftotext`/`pdftoppm`；缺工具时记 `skipped`；
- 字符宽度估算决定 shrink/split，实际是否放得下由 `export_text_coverage` 复核；
- 跨进程字节一致仅在当前机器与 `python-pptx` 版本下验证。
