---
name: talk-organization
description: 把已有科研材料按固定听众、时长、页数和模板组织成可讲的汇报，并保留每页 claim 到源材料与 cut ledger 的可复核映射。v3 把 slide_limit 作为硬上限，恢复 v1 页结构，并让同一 unit 的 claim、证据取舍和讲法按受众真实变化。
---

# 学术汇报内容组织（v3）

## 用途
同一份研究材料，按听众角色、时长、页数和模板，决定哪些内容上页、按什么顺序讲、每页留哪一句话；输出可编辑 deck、页级证据映射、讲稿备注和取舍 ledger。v3 针对 v2 的页数回归与受众内容过浅做了两项修复：`slide_limit` 重新是硬约束，受众不再只换页面顺序/标签，而是换同一 unit 的 claim、支撑证据、提问和 notes 讲法。

## 输入
- `case.json`：`case_id`、`source`、`audience`（role、prior_knowledge、decision、questions、terminology_tolerance）、`constraints`（minutes、slide_limit、qna_minutes、language）。
- **页数**：`slide_limit` 是硬上限，同时是默认目标页数；`minutes` 只决定每页秒数预算，不能用 `minutes*1.25` 覆盖它。仅在完全没有 `slide_limit` 时才回退到分钟估算，并记录 `strict_slide_limit=false`。
- 源材料：Markdown / 纯文本 / PDF 文本层。
- 模板：实际 master/layout 的 `.pptx`；没有模板时用 `make_template.py` 生成 runtime 夹具，不冒充官方模板。

## 输出
- `source_index.json`：section / paragraph / figure 与稳定 locator。
- `audience.json`：每个字段带 `source_ref`；缺项 `undetermined`；含 `audience_profile`（role_kind、prior_level、terminology_mode、background_target、terminology_target、conclusion_first）。
- `units.json`、`claims.json`、`cut_ledger.json`：原子 unit、强度、依赖、去向。
- `storyboard.json`、`page_contracts.json`：主线页序、每页受众化 `one_sentence_claim`、`source_claim`、`claim_type`、`evidence_refs`、`audience_question`、seconds、`qna`、`page_trace`；`page_count` 与 `main_page_count` 均不超过 `slide_limit`，v3 不在 deck 中追加附录页。
- `deck.pptx`、`deck.pdf`、`render/png/page-*.png`：placeholder-only 可编辑 deck、规范 PDF 和逐页 PNG 预览。
- `result.json`：case_id、constraints、audience、units、ledger、storyboard、deck、verify、uncertainty；`verify` 13 项含 `page_count`、`slide_limit`、`render_png_pages`、`notes_overlap`、`qna_page_refs`。

## 调用
```bash
python scripts/run_l6.py examples/lab_10min --out /tmp/out-lab --dpi 150
```
或分步：
```bash
python scripts/l1_intake.py examples/lab_10min/case.json --out /tmp/o
python scripts/l2_audience.py examples/lab_10min/case.json --source-index /tmp/o/source_index.json --out /tmp/o
python scripts/l3_units.py examples/lab_10min/case.json --source-index /tmp/o/source_index.json --audience /tmp/o/audience.json --constraints /tmp/o/constraints.json --out /tmp/o
python scripts/l4_planner.py lab_10min --units /tmp/o/units.json --audience /tmp/o/audience.json --constraints /tmp/o/constraints.json --ledger /tmp/o/cut_ledger.json --out /tmp/o
python scripts/make_template.py /tmp/tpl.pptx
python scripts/build_deck.py --storyboard /tmp/o/storyboard.json --template /tmp/tpl.pptx --out /tmp/o/deck.pptx
```

## 六层与 v3 关键变化
1. `l1_intake.py`：格式探测、section/paragraph/figure 树、稳定 locator、死约束。
2. `l2_audience.py`：听众字段逐项 source_ref；确定性推导 `audience_profile`（导师/评审/同行、prior high/low、术语 shared/selective/explain）。
3. `l3_units.py`：六类 unit、四档强度、依赖、背景/术语角色与 ledger。
4. `l4_planner.py`：
   - `page_budget()` 先读 `slide_limit`，main/total 都受其约束；
   - 采用 v1 的 `PHASE/QUOTA`：`lab_10min` 8 页、`defense_15min` 12 页（2 方法 + 3 限制）、`review_8min` 6 页；恢复 v1 内容结构和两方法/限制页；
   - `audience_content.py` 为同一 unit 生成不同受众的 claim 判断任务、支撑 unit、提问与 notes 讲法；`source_claim` 和 locator 始终保留；
   - `qna` 仍将每题落到真实主线页号，但不额外追加附录页，避免总页数越过 `slide_limit`。
5. `build_deck.py`：只填 master/layout placeholder；notes 与文本 fit；标题/正文/备注分开。
6. `l6_verify.py` + `run_l6.py`：13 项 verify + `soffice` PDF + `pdftoppm` PNG；去掉 LibreOffice `CreationDate` 使跨进程 PDF 字节可复现；生成 result.json。

## 硬验证
- `tests/audience_claim_compare.py`：三案例 × 三受众同源同约束，claim 两两重合、共同 claim、同一 unit 的 claim/支撑证据/notes 差异。
- `tests/same_source_audiences.py`：同一源材料、同一 `slide_limit`、三受众的对照报告。
- `tests/audience_render_compare.py`：三案例 × 三受众实际渲染，逐页 PNG diff + PDF 文本 diff。
- `tests/cross_process_v3.py`：两个干净目录、两个独立进程完整跑三案例，比较 deck/PDF/逐页 PNG 字节。
- `tests/negative_controls_v3.py`：三条负控——受众 claim 重合超阈值、页数超 `slide_limit`、第二次构建字节不一致，均必须 FAIL。
- 其余回归：`l45_check.py`、`notes_consistency.py`、`qna_consistency.py`、`ledger_consistency.py`、`audience_time_matrix.py`、`wording_control.py`、`calibrate.py`。

## 边界
- 三份 `examples/` 与 `tests/calibration/` 是自造校准材料，不是官方案例或分数；不写未经验证的基线百分比。
- 页数修复优先于附录：v3 不在 deck 中追加 2 个附录页；Q&A 仍在 `storyboard.qna` 中保留真实页号。
- 讲法 notes 与 Q&A 是规则化生成的“讲法骨架”，不是现场逐字稿润色。
- 方法段切分是启发式；PDF 复杂多栏/合并表头可能切错；图像/扫描件不 OCR。
- 模板 placeholder 缺失时显式 `template_conflict`，不自建文本框。
- 受众 claim 是面向听众的判断改写，仍保留 `source_claim`/locator；不增造源文没有的科学事实。
