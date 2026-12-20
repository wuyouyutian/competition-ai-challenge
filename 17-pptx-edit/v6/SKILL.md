---
name: pptx-academic-evidence-v6
description: 把论文 PDF/DOCX/Markdown 按固定受众、时长和页数生成可编辑学术 deck：区分 template 与 starting_deck，保留页序/notes/图片/原生表格/缓存图表，每页 claim/body/numbers/refs/notes 通过严格 line+quote 来源契约；使用真实 PDF 文本提取、图表的源数据门禁、逐案例结构化结果与变更记录，并导出 PDF/PNG 检查。
---

# 学术 PPT 编辑：真实输入双分支、页级证据与受众编辑（v6）

## 用途

给定论文/研究材料、固定受众、时长、页数和实际 PPTX 模板或起始 deck，产出一版能打开、能编辑、能复核的学术 deck。v6 保留 v5 的双分支：有起始 deck 时在既有页面上做目标受众编辑并保留真实内容；没有起始 deck 时才从 source 生成。v6 的主增强是**真实 PDF/DOCX 输入**、**不编造图表**、**单案例结构化结果契约**和**逐版变更记录**。

## 输入与角色探测

- `case.json`：`audience`（对象或字符串；对象含 `profile/role/decision`）、`constraints`（或顶层别名）中的 `minutes`、`slide_limit`、`qna_minutes`、`language`（`zh`/`en`），以及 `source`/`material_path`/`material` 或内联 `material_text`。
- 模板与起始 deck 的别名：`template`/`template_path`/`template_file`/`template_pptx`/`pptx_template`；`starting_deck`/`old_deck`/`start_deck`/`old_pptx`/`starting_pptx`/`starting_deck_path` 等。`run_case.py` 会写出 `case_normalized.json`。
- 源材料支持 Markdown/TXT、PDF（`pdftotext -layout`，失败回退 `pypdf`）和 DOCX；**行号一律指向实际提取文本**。英文用例可放同名 `source_en.md`，否则记录 `fallback_source_en_missing`。
- 模板与起始 deck 的区分（`input_select.py`）：
  - 显式字段优先；已知文件名 `template.pptx`/`official.pptx` vs `starting_deck.pptx`/`old_deck.pptx`/`start_deck.pptx` 次之。
  - 结构探测：masters/layouts、slides、notes、media；多个候选无法唯一判断时抛 `template_not_explicit_or_ambiguous` 或 `starting_deck_ambiguous`，**不按排序取第一个 `.pptx`**。
- 模板缺 title/body 时明确失败；缺 picture 时记录 `picture_not_available`。没有模板但存在起始 deck 时，起始 deck 作为视觉基底并记录 `starting_deck_as_template`；没有模板也没有起始 deck 时，合成模板仅作为本地 smoke 回退并写入 `uncertainty`。

## 主入口

依赖见 `requirements.txt`（`pypdf`、`Pillow`、`matplotlib`、`numpy`）；系统需 `soffice`、`pdftotext`/`pdftoppm`/`pdfinfo`/`pdffonts` 与 Noto/DejaVu 字体。

```bash
python scripts/run_case.py --input /input --output /app/output
```

默认行为：

- 每个案例按 `case.json` 的固定 `audience.profile/role/decision` 输出**单受众** deck，目录名为案例受众 key（如 `lab/`、`review/`）。
- 显式三受众对照：`--audiences mentor,reviewer,peer`；语言：`--language zh|en`；DPI：默认 300。
- 每个 deck 目录：`deck.pptx`、`render/deck.pdf`、`render/png/page-*.png`、`export_manifest.json`、`storyboard.json`、`build_meta.json`、`verify_export.json`、`evidence_audit.json`、`change_log.json`。
- 案例目录：`result.json`（`case_id`、`status`、`sources`、`uncertainty`、`missing`、`output_contract`、`artifacts`、`checks`）、`case_inputs.json`、`change_log.json`、`visible_audit.json`、`page_order_audit.json`。
- 根输出：`result.json`（单案例时提升 `case_id`、`output_contract` 字段与 contract 字段到顶层）、`run_summary.json`；单 deck 时另有 `deck.pptx`、`preview.pdf`、`preview.png`、`storyboard.json` 别名。`output_contract` 的键值会原样提升到结果 JSON 的顶层（若未冲突）。

本地三案例 3×3 对照（v4 回归用）：

```bash
python scripts/run_case.py --input examples --output /tmp/pptx-v5-3x3 --audiences mentor,reviewer,peer --language zh
```

从零生成起始 deck fixture 并跑 starting_deck 分支：

```bash
python - <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "tests")
import fixtures_v5
fixtures_v5.make_input("review_5min", Path("/tmp/pptx-v5-starting-input"), starting_deck=True)
PY
python scripts/run_case.py --input /tmp/pptx-v5-starting-input --output /tmp/pptx-v5-starting-output --dpi 100
```

## 分支一：starting_deck 适配

`adapt_deck.py`：

- 以 `presentation.xml` 的 `p:sldIdLst` 为准读取/保留页序，不按 slide 文件名排序。
- 保留每页标题、正文、notes、图片、原生表格（`a:tbl`）和缓存图表（读 `c:numCache` 后按数据渲染）；notes 缺失才补最小备注并记 `notes_filled`。
- 目标受众规划按页面 role 映射到原页序；只替换允许的文本、证据和版式属性，素材/页序/notes 仍保留。
- 一页只保留一个主资产：表格 > 图片 > 缓存图表；冲突或无法保留的项写入 `dropped_content`（含 page/type/count/reason），不静默重生成。
- 现有模板有 `tbl`/`chart`/`pic` 占位符时使用对应槽位；缺槽位时记录资产失败而不是丢失。

## 分支二：source_generate

没有起始 deck 时沿用 v4 的 `plan_deck.py → build_v2.py` 路径：按受众规划 claim/证据，模板填充，导出 PDF/300-dpi PNG。v6 的 `source_generate` 分支不再调用 `make_chart.py`，不按案例 ID 生成任何曲线/柱状图；没有源图或源表时记录 `picture_status` 和 `missing`，而不是填占位图。`make_chart.py` 只接受显式 `--data` JSON（或 `case.chart_data`），否则直接拒绝。源文 `plan_deck` 仍提供：

- `claim`：源文精确 quote；
- `audience_framing` / `decision_tail`：v4 的受众判断前缀与结论尾巴，从严格 claim 中分离；
- `body`：逐条源文 quote；`one_sentence_claim` 保留作可见展示/旧回归字段。

## 门禁 1：页级证据契约

`evidence_audit.py` 为每页生成并审计：

- `claim`、`body[]`、`numbers[]`、`refs[]`、`notes` 均带 `line` + `quote`；
- `quote` 必须是编号 source 对应行的精确子串；claim/body 归一化后等于 quote；
- claim/body 中出现的数字必须能在对应 quote 中核对；表格/图表数值也进入 numbers；
- `refs` 检查 F/T 类型、编号、行号和 caption，图号表号不能互换；
- notes 必须非空并有锚定；source 身份用 SHA-256 固定。

check ID：`source_identity`、`claim_line_quote`、`body_line_quote`、`number_line_quote`、`ref_type_id`、`ref_line_quote`、`notes_present`、`notes_line_quote`。

## 导出与可见检查

- `export_deck.py`：LibreOffice PDF + 300-dpi PNG；PDF 元数据固定化。
- `verify_export.py`：页数、字体嵌入、页尺寸、文字溢出、图片裁切、PNG DPI 六项。
- `audit_visible.py`：三受众逐页 PNG/PDF diff、claim/证据/slide text/style distinct、页序审计；v4 回归冻结使用。
- 每个 deck 的 `build_meta.json` 记录 `template_chain`、`style`、`fit`、`source_binding`、`term_lock`、资产状态和 `asset_geometry`。

## 测试

```bash
python tests/negative_v5.py         # 8 条必需负控 + 数字负控
python tests/starting_deck_v5.py    # 起始 deck 单受众、页序、notes、表格、图表、图片
python tests/input_order_v5.py      # 角色探测、显式字段、歧义抛错、页序保留
python tests/dual_branch_v5.py      # 3 材料 x source/starting 双分支
python tests/repro_v5.py            # 两个独立进程的 deck/PDF/PNG/audit 归一化哈希
python tests/e2e_v4.py              # v4 3x3 回归
python tests/cross_process_v4.py    # v4 27 件跨进程回归
python tests/negative_v4.py         # v4 三条负控
python tests/language_terms_v4.py   # v4 语言/术语回归
python tests/v6_contract.py         # v6 别名契约、PDF 提取、无数据拒绝造图
```

## 已知边界

- 本地三案例是合成示例，不是组织方隐藏案例；不声称官方分数。官方运行输入细节以 `/input/case.json` 和实际文件为准。
- PDF 文本提取优先 `pdftotext -layout`，失败回退 `pypdf`；扫描件/图片型 PDF 需要 OCR 时不会假装成功，会报错或记录不确定性。DOCX 读取 `word/document.xml` 段落。
- 当前不自动抽取 PDF 内的原始图片；需要原图时走 `starting_deck` 的图片保留分支，或在 `missing` 中记录 `picture_not_available`/`asset_not_supplied`。这避免把论文中的示意图误当数据图重绘。
- 起始 deck 的缓存图表保留其缓存数值并按数据渲染为图像；输出 deck 不再携带原 chart part 的 XML 关系。
- 英文译文仅本地三案例提供；其他材料需提供 `source_en.md` 或接受 `fallback_source_en_missing`。
- `one_sentence_claim` 为 v4 可见展示兼容字段；严格证据门禁只认 `claim`、`body`、`numbers`、`refs`、`notes` 契约。
- 版本记录以 `change_log.json` 的模板/源/输出 SHA-256、页数和逐页 diff 为准；不从提交包内生成假的 benchmark 分数。
