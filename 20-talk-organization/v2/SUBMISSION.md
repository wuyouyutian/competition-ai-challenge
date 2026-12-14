# SUBMISSION

## 好任务
同一份科研材料，换听众、时长和页数，应该讲不同的内容。题目的核心不是“生成一份 PPT”，而是把“哪些内容上页、按什么顺序讲、每页留哪一句话”变成可复核的取舍：每个上页 claim 能回到源材料 locator，每个被拿掉的内容能说明是页数、听众还是证据原因。

## 好作品
- 六层：L1 材料树 → L2 听众画像 → L3 原子 unit/强度/ledger → L4 时间/听众驱动选页与预算 → L5 placeholder-only deck → L6 十一项 verify 与 result.json。
- 听众画像：L2 从 `role`、`prior_knowledge`、`terminology_tolerance` 确定性推导 `audience_profile`，给出 `role_kind`、`prior_level`、`terminology_mode`、`background_target`、`terminology_target`、`conclusion_first`。
- 时长预算：L4 不再按 case 目录名维护 PHASE/QUOTA。`minutes` 生成目标页数：`target_pages=round(minutes*1.25)`，上限 15；5 min→6 页，15 min→15 页。`slide_limit` 作为输入声明记录，不再单独决定页数。
- 听众规划：导师/高先验背景 ≤1 页；评审/低先验背景 2 页并把最强 claim/result 前置；同行/共享术语不选 definition 页。
- 取舍 ledger：最终 `cut_ledger_final.json` 的 `decision` 统一为 `include/backup/cut`；每个 `include` 行必须有 `page_id`，页面 `primary_unit` 与 `include` 集合一一对应。L4 同时写 `units_final.json`，L6 增加 `ledger_page_consistency` 检查。
- 页级反查：`result.storyboard.page_trace` 给出每页 `primary_unit`、score、ledger 决策、criticality、locator；`page_trace` 的 ledger 决策现在是 `include`，不再是旧版 `on_stage/backup` 混用。
- 讲稿去重：notes 写“过渡/强调/被追问时备用证据”，不复述页面标题、claim 或正文；L6 逐页检查字符集 Jaccard≤0.35，并显式检查标题/正文复制。
- 问答准备：每份 deck 追加 2 个真实附录页（`page_role=appendix`，进入 deck/PDF/ledger）；`storyboard.qna` 为每个预判问题给出 `answer_points` 和真实 `page_refs`，答案要点必须能在引用页找到。
- wording 闸门直接调用 `strength.check_wording`，对 deck 里的**实际句子**校验；已修正“未达到显著”被误判为“显著”断言的问题。

## 好效果

### 同一份源材料，三套听众的变化（`tests/same_source_report.json`）

源材料固定为 `examples/defense_15min/source.md`，运行 `tests/same_source_audiences.py`。现在页数由分钟预算决定，三套为：

| 案例目录 | 输入时长 | 预算可用 | 页数 | 页型序列 |
|---|---:|---:|---:|---|
| `lab_10min` | 10 min | 450 s | 12 | claim×2 → method → result×7 → limitation×2 |
| `defense_15min` | 15 min | 630 s | 15 | claim×4 → method → result×7 → limitation×3 |
| `review_8min` | 8 min | 330 s | 10 | result → claim×2 → method → result×4 → claim → limitation |

这不是换措辞，是换“先让听众看到什么”的决策。页数同时随时长变化；不再由目录名套 8/12/6 的固定模板。

### 判据 2 矩阵验收（`tests/audience_time_matrix_report.json`）

运行 `tests/audience_time_matrix.py`：3 个源案例 × 5/15 min × 导师/评审/同行，共 18 个组合、30 条断言，全部通过。每个组合还检查附录页≥2。

- 5 min 页数：三个案例、三种听众均为 6 页。
- 15 min 页数：lab/defense 为 15 页；review 因可用源 unit 数为 13–14 页，仍在 12–15 区间。
- 背景页数：导师高先验 1 页；评审低先验 2 页；两者在同 case、同分钟条件下不同。
- 术语解释页：原文追加两条明确定义句作为测试夹具后，评审/低容忍为 2 页，同行/共享术语为 0 页。
- 每个组合的 `include_consistency.ok` 为 true。

### L6 结果（`tests/l6_report.json`）

| 案例 | 主线页 / 附录 / 总页 | PDF | 预算（总/可用） | verify | 备注 |
|---|---:|---:|---:|---|---|
| `lab_10min` | 12 / 2 / 14 | 14 | 450 / 450 s | 11 项全过，`status=partial` | 1 critical omission |
| `defense_15min` | 15 / 2 / 17 | 17 | 630 / 630 s | 11 项全过，`status=ok` | 0 |
| `review_8min` | 10 / 2 / 12 | 12 | 329 / 330 s | 11 项全过，`status=ok` | 0 |

十一项：`page_count`（主线按 minutes 预算目标）、`appendix_pages`（≥2）、`page_fields`、`budget`、`ledger_coverage`、`ledger_page_consistency`、`wording_permissions`、`deck_claim_consistency`、`deck_pdf_pages`、`notes_overlap`（Jaccard≤0.35 且不复制标题/正文）、`qna_page_refs`。

### notes 去重结果（`tests/notes_report.json`）

| 案例 | 改前 min / max / mean | 改后 min / max / mean |
|---|---:|---:|
| `lab_10min` | 0.694 / 0.919 / 0.858 | 0.169 / 0.286 / 0.232 |
| `defense_15min` | 0.750 / 0.917 / 0.872 | 0.161 / 0.289 / 0.212 |
| `review_8min` | 0.511 / 0.915 / 0.849 | 0.128 / 0.256 / 0.211 |

负例：把第一张 notes 设成页面标题，`negative_title_copy` 捕获 `title_copy=true`，`notes_overlap` 返回 FAIL。

### 问答备用页与口径（`tests/qna_report.json`）

- `lab_10min` 实际附录 2 页：`s13`（第二批给药结果差异）和 `s14`（B16-OVA 模型测试）；3 个预判问题都有 `page_refs`，其中 q0/q1 还指到附录 `s13`/`s14`。
- 负例：把 q0 的 `page_refs` 改成 `["s999"]`，`qna_page_consistency` 返回 `missing_pages=['s999']` 且 `point_not_in_page`，FAIL。

### 判据 3 负例（`tests/ledger_consistency_report.json`）

正例：`lab_10min` 的 14 页（12 主线 + 2 附录）与 ledger 的 14 条 `include` 完全一致，`ok=true`。

负例：人为从 storyboard 删除 `s14`（unit `u:ca29c46e0d`），保留 ledger 的 `include`，检查得到：

```json
{"selected_pages": 13, "include_rows": 14,
 "include_not_page": ["u:ca29c46e0d"], "ok": false}
```

即删页但 ledger 仍记 `include` 时，`ledger_page_consistency` 必 FAIL。

### 对照边界

三听众对比是内部对照，不是与 baseline 的对照；baseline 由平台白板提供。判据 2（时长/听众）、判据 3（ledger/页面一致）、notes 去重和 Q&A 备用页均已实现；notes/Q&A 的规则生成仍是可复核的脚本输出，不是现场讲稿润色。

### 边界

- 三份是合成材料，不是官方案例；这是校准与负控，不是 benchmark 分数。
- `status=partial` 是 core unit 被页数预算/源材料限制挤出，有完整 ledger 记录，不是校验失败。
- 语速、Q&A 扣除、30 s 转场是假设；页数按分钟预算，秒数按页型分配，算术可行不等于现场一定讲得完。
- 没有基线 Agent 输出，不写“比不加载好”的百分比；使用增益留给平台固定对照。
- 图像/扫描件不 OCR；PDF 复杂表格可能 `table_unavailable`。
