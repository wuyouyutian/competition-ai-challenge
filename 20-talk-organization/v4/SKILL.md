---
name: talk-organization
description: 把已有科研材料按固定听众、时长、页数和真实模板组织成可讲的汇报，并保留每页 claim 到源材料、数据行和 cut ledger 的可复核映射。v4 增加模板/起始 deck 双分支、真实 layout 结构适配、约束与数据表接入、角色化叙事顺序，以及完整 quote 和版本修改记录。
---

# 学术汇报内容组织（v4）

## 用途
同一份研究材料，按听众角色、时长、页数、模板和已有 deck，决定哪些内容上页、按什么顺序讲、每页留哪一句话；输出了可编辑 deck、页级证据映射、讲稿备注、取舍 ledger 和版本/修改记录。v4 在不破坏 v3 回归的前提下补齐真实输入分支：
- `template`（真实 master/layout 模板，新建页面）
- `starting_deck`（已有 PPT 原地改造，保留页序、未修改页、notes、图片、表格、图表和主题）
- `source_only`（没有实际模板时明确生成 runtime fixture，并记录 provenance）

## 输入
- `case.json`：`case_id`、`source`、`audience`、`constraints`；也可用 `constraints_file`、`data_files`、`tables`。
- 输入 PPTX：显式字段 `template` / `template_path` / `starting_deck` / `old_deck` / `base_deck` / `existing_pptx`，或目录中的 `template.pptx`、`starting_deck.pptx`、`old_deck.pptx`。候选不唯一会抛 `InputSelectionError`，拒绝按排序取第一个。
- 约束：`slide_limit` / `max_slides` / `page_limit` / `slide_count`，`minutes` / `duration_minutes` / `time_minutes` 等别名；支持 `constraints` 对象或 CSV/TSV/JSON 约束表。
- 数据：`data_files` / `tables` 支持 CSV/TSV/JSON（环境可用时 XLSX/DOCX），记录文件、sheet、行、列、单元格和 `file:sheet:row=…:col=…` locator。
- 源材料：Markdown / 纯文本 / PDF 文本层。

## 输出
- `source_index.json`：section / paragraph / sentence / figure / table 与稳定 locator；`tables[]` 含行值和表级/行级错误。
- `constraints.json`：normalized、raw、source_refs、uncertainty；缺字段、冲突、无法解析均显式记录，不抛裸 KeyError。
- `audience.json`：字段带 `source_ref`；缺项 `undetermined`；`audience_profile`（role_kind、prior_level、terminology_mode、background_target、terminology_target、conclusion_first）。
- `units.json`、`claims.json`、`cut_ledger.json`：原子 unit（含 `data` 行）、强度、依赖、去向；数据行与图表 caption 建 `depends_on`。
- `storyboard.json`、`page_contracts.json`：角色化主线页序、每页 `one_sentence_claim`、完整 `source_claim`、`evidence_refs`（完整 quote + locator + source hash）、`data_refs`、`page_trace`；页数不超过 `slide_limit`。
- `deck.pptx`、`deck.pdf`、`render/png/page-*.png`：真实模板 placeholder 生成；starting deck 时原地保留未修改部分。
- `result.json`：`version`、`input_mode`、`input_branch`、`constraints`、`audience`、`units`、`ledger`、`storyboard`、`source_tables`、`deck`、`verify`（13 项）、`preserved_pages`、`edited_pages`、`dropped_content`、`change_records`、`template_used`、`starting_deck_used`、`artifact_hashes`、`uncertainty`。

## 调用
```bash
python scripts/run_l6.py <case_dir> --out <out> --dpi 150
# 可选显式指定：
python scripts/run_l6.py <case_dir> --out <out> --template template.pptx
python scripts/run_l6.py <case_dir> --out <out> --starting-deck starting_deck.pptx
```
输入分支也可分步调用：
```bash
python scripts/input_select.py <case_dir>/case.json
python scripts/l1_intake.py <case_dir>/case.json --out <out>
python scripts/l2_audience.py <case_dir>/case.json --source-index <out>/source_index.json --out <out>
python scripts/l3_units.py <case_dir>/case.json --source-index <out>/source_index.json --audience <out>/audience.json --constraints <out>/constraints.json --out <out>
python scripts/l4_planner.py <case_id> --units <out>/units.json --audience <out>/audience.json --constraints <out>/constraints.json --ledger <out>/cut_ledger.json --out <out>
```

## 六层与 v4 关键变化
1. `input_select.py`：显式字段、已知文件名和结构探测（模板有 master/layout；内容 deck 有 slides/notes/media）三角色选择；多候选歧义报错。
2. `l1_intake.py` + `data_intake.py`：约束别名归一化、约束表读取、数据表/约束表错误记录；source_index 增加 `tables[]`。
3. `l2_audience.py`：听众字段逐项 source_ref；确定性推导 profile。
4. `l3_units.py`：六类原 unit + `data` 行 unit；caption 与数据行 `depends_on`；数据行 locator。
5. `l4_planner.py`：删除按 `lab_10min` / `defense_15min` / `review_8min` 固定页型；按 role、minutes、slide_limit、unit 分布选页和排序；`conclusion_first` 真实改变页序。
6. `build_deck.py` / `fill_template.py` / `deck_edit.py`：按 `title/ctrTitle + body/subTitle/obj` 结构选 layout，不写死 "Content"；无合适 layout 返回 `template_conflict`；starting deck 原地改造保留 sldIdLst 顺序、未修改页 XML、notes、图片、原生表格、图表和主题。
7. `audience_content.py`：`source_claim` 保留完整源句；evidence/support refs 保存完整 quote、locator、source hash；标题可短但 contract 保留完整句。
8. `run_l6.py`：双分支输出、`change_records`（旧值/新值/目标页/来源/操作者）、`preserved_pages`、`edited_pages`、`dropped_content`、`artifact_hashes`、`template_used`、`starting_deck_used`。

## 硬验证（v4 本地验收，非官方分数）
- A 双分支：真模板 layout 名非 `"Content"`，结构选到 `正文与证据`；模板 probe master/layout/slides/notes/media/table 均 true；模板分支 13/13 verify。starting deck 4 页反序 `p:sldIdLst`、notes/图片/表格：编辑 1 页后 `preserved_pages=[1,3,4]`、`edited_pages=[2]`、未修改 slide/notes/text 各 3/3 保持、图片字节与表格 XML 保持、PDF 第 2 页文本变化、PNG 第 2 页变化 9976 像素；`change_records=1`、`dropped_content=1`。
- A 边界：歧义 `rc=2/input_ambiguity`；缺模板明确 `source_only + runtime_make_template_fixture + template_missing`；只有模板 `mode=template`、13/13；只有起始 deck `mode=starting_deck`、13/13；无 body layout `rc=2/partial/template_conflict`。
- B 受众：任意 `case-unknown-01`，mentor/reviewer/peer 页型序列 3 种不同、共同 unit=6，claim/support/notes 均 6/6 不同；page_trace/include 各 8/8；5 vs 15 min 预算 150s/750s 且页型变化；slide_limit 4 vs 8 页数 4 vs 8。
- C 数据：`constraints.csv` 进入 constraints.json（行/列 source_ref），`data.csv` 2 行、2 个 data unit、2 个数据页，结果页引用 2 个数据行，Control=100 / Treatment=60 与源表一致；缺列/空表/类型错均进入 `table_uncertainty` 且不产出假数据。
- D quote：模板 4/4、数据 6/6 页 `source_claim` 找到完整源句和 locator；18/18 条 evidence refs 带 quote+source_hash；starting deck 1 条 change_record 含旧值/新值/目标页/来源/操作者。
- E 回归：3 案例 verify 39/39；cross-process 9 套哈希全一致；26/26 页 × 3 对 = 78/78 pair-page 变化；3/3 负控捕获；时间矩阵 42/42。

## 边界
- 三份 `examples/` 与 `tests/calibration/` 是自造校准材料，不是官方案例或分数；不写未经验证的基线百分比。
- `template_conflict` 是真实模板缺少 title/body placeholder 的显式结果；不静默退回第一个 layout。
- starting deck 的默认映射：无显式 edit_pages 时先按标题匹配，匹配不到再按 presentation 顺序映射前 N 页；超过 `slide_limit` 的尾部页会记录在 `dropped_content`/uncertainty，不静默删除。
- PDF 复杂多栏/合并表头可能切错；图像/扫描件不 OCR；XLSX/DOCX 依赖环境包，不可用时记录错误。
- 讲法 notes 与 Q&A 是规则化生成的“讲法骨架”，不是现场逐字稿润色。
