---
name: talk-organization
description: 把已有科研材料按指定听众、时长、页数和模板组织成可讲的汇报，并保留每页 claim 到源材料与 cut ledger 的可复核映射。当用户要求"组会/答辩/评审汇报""固定页数内做取舍""每页一句话主张并给证据"时调用。
---

# 学术汇报内容组织

## 用途
同一份研究材料，按听众角色、时长、页数和模板，决定哪些内容上页、按什么顺序讲、每页留哪一句话；输出可编辑 deck、页级证据映射、讲稿备注和取舍 ledger。

## 输入
- `case.json`：`case_id`、`source`、`audience`（role、prior_knowledge、decision、questions、terminology_tolerance）、`constraints`（minutes、slide_limit、qna_minutes、language）。
  - `minutes` 是页面预算的主输入：`target_pages=round(minutes*1.25)`，上限 15；5 min→6 页，15 min→15 页。
  - `slide_limit` 仅作为输入声明/兼容字段记录；不再按 case 目录名套页型模板。需要严格页数上限时可另在约束中加 `strict_slide_limit`。
- 源材料：Markdown / 纯文本 / PDF 文本层。
- 模板：实际 master/layout 的 `.pptx`；没有模板时用 `make_template.py` 生成 runtime 夹具，不冒充官方模板。

## 输出
- `source_index.json`：section / paragraph / figure 与稳定 locator。
- `audience.json`：每个字段带 `source_ref`；缺项 `undetermined`；另含 `audience_profile`（role_kind、prior_level、terminology_mode、background_target、terminology_target、conclusion_first），由 role/prior_knowledge/terminology_tolerance 确定性推导。
- `units.json`、`claims.json`、`cut_ledger.json`：原子 unit、强度、依赖、去向。
- `storyboard.json`、`page_contracts.json`：主线页序、每页 claim、audience_question、evidence_refs、seconds；另含 `main_page_count`、`appendix_page_count`、`qna`（每题 answer_points/page_refs）和 `page_trace`。
- `deck.pptx`、`deck.pdf`：placeholder-only 可编辑 deck 与预览。
- `result.json`：case_id、constraints、audience、units、ledger、storyboard、deck、verify、uncertainty；`storyboard.page_trace` 可反查每页。

## 调用
```bash
python scripts/run_l6.py examples/lab_10min --out /tmp/out-lab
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

## 六层
1. `l1_intake.py`：格式探测、section/paragraph/figure 树、稳定 locator、死约束。
2. `l2_audience.py`：听众角色/先验/决策/三问/术语容忍度，每项 source_ref；缺失不推断；推导 `audience_profile`（导师/评审/同行、prior high/low、术语 shared/selective/explain）。
3. `l3_units.py`：六类 unit（claim/method/result/limitation/definition/figure）+ 四档强度 + 依赖 + ledger。
4. `l4_planner.py`：不再有按 case_id 的 PHASE/QUOTA；`minutes` 生成目标页数（1.25 页/min，上限 15），按 `audience_profile` 决定背景页数（导师 high≤1、评审 low=2）、术语解释页和评审结论前置；按 score 选页并写成 `include/backup/cut` ledger；追加 ≥2 个真实附录页和 `qna` 映射；notes 写过渡/强调/备用证据，不复述页面正文。
5. `build_deck.py`：只填 master/layout placeholder；标题/正文/备注分开；notes 与文本 fit；主线页和附录页都进入同一 deck。
6. `l6_verify.py` + `run_l6.py`：主线页数、附录≥2、页字段、预算、ledger coverage、`ledger_page_consistency`（页面 primary_unit 与 ledger include 集合一致）、wording、deck/PDF 页数、`notes_overlap`（逐页 Jaccard≤0.35 且标题/正文不得被复制）、`qna_page_refs`（答案要点在引用页内）；生成 result.json。

## status 说明
`status=partial` 的原因是页数预算或源材料限制下被挤出的 core 有完整 ledger 记录，不是内容缺失或校验失败；`verify` 全 PASS。

## 已知限制
- **合成材料校准不等于真实案例**：三份 `examples/` 与 `tests/calibration/` 是自造材料，用于规则校准和负控，不是官方案例结果；真实案例的切分、听众措辞和模板 placeholder 需要重新验证。
- **方法段切分仍是启发式**：按“收集/纳入后接随机/分组”合并设计步骤，按“但/然而”切 claim/limitation；校准样本只覆盖 3 段，复杂 protocol 仍可能过切或欠切。
- **语速是假设不是实测**：页数按分钟预算（1.25 页/min，演示上限 15 页），秒数再扣 Q&A 与固定 30 s 转场按页型分配；没有讲者语速基线，算术可行不等于现场一定讲得完。Q&A 很高时每页秒数可能被压到下限 `min_page_seconds=5`。
- PDF 复杂多栏/合并表头可能切错；图像/扫描件不做 OCR。
- 模板 placeholder 名称/备注结构因模板而异；缺 placeholder 时显式 `template_conflict`，不自建文本框。
- notes 与 Q&A 仍按规则生成，不是现场讲稿润色；`min_page_seconds=5` 只保证页数预算在极端 Q&A 下不崩，不代表真实可讲时长。
- 未做基线 Agent 对照；`SUBMISSION.md` 不声称使用增益百分比。
