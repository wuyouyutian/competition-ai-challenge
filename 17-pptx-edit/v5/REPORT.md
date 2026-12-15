# v5 验收报告（本地回归）

v5 目录：`17-pptx-edit/v5`。v4 归档未改动。所有测试基于本地合成材料，不代表官方得分。

## 1. 双分支实测

`python tests/dual_branch_v5.py`：3 材料 × 2 分支 = 6/6 PASS。

| 材料 | source_generate 页数 | starting_deck 页数 | 固定受众 key | evidence | export | 页序 |
|---|---:|---:|---|---|---|---|
| lab_7min | 6 | 6 | lab | PASS | PASS | PASS |
| defense_12min | 9 | 9 | defense | PASS | PASS | PASS |
| review_5min | 5 | 5 | review | PASS | PASS | PASS |

- 两分支合计 40 页，证据审计 408 项检查，0 failure。
- starting_deck 三材料：标题/正文/notes 均与旧 deck 逐页相等；页序来自反序后的 `p:sldIdLst` 并保持；每材料页 3 原生表格保留、同页额外图片记入 `dropped_content`；图片与缓存图表保留；`notes_filled=[]`。
- 输入探测：`brand_master.pptx` 识别为 template、`aaa_starting_deck.pptx` 识别为 starting deck；显式字段通过；两个无显式模板候选抛 `template_not_explicit_or_ambiguous`。

## 2. 门禁 1：页级证据契约

`evidence_audit.py` 的 check ID：`source_identity`、`claim_line_quote`、`body_line_quote`、`number_line_quote`、`ref_type_id`、`ref_line_quote`、`notes_present`、`notes_line_quote`。

双分支 40 页中的检查项计数（全部 PASS）：

- `source_identity` 6；`claim_line_quote` 40；`body_line_quote` 80；`number_line_quote` 170；
- `ref_type_id` 16；`ref_line_quote` 16；`notes_present` 40；`notes_line_quote` 40。

负控 `tests/negative_v5.py`：base PASS，9/9 caught：

| 负控 | 期望 check ID | 结果 |
|---|---|---|
| alter_claim | claim_line_quote | caught |
| wrong_line | claim_line_quote | caught |
| wrong_quote | claim_line_quote | caught |
| swap_figure_table | ref_type_id | caught |
| delete_notes | notes_present | caught |
| forge_source | source_identity | caught |
| body_wrong_quote | body_line_quote | caught |
| notes_wrong_line | notes_line_quote | caught |
| number_wrong_quote | number_line_quote | caught |

## 3. 起始 deck fixture

`python tests/starting_deck_v5.py` PASS：

- 单受众输出：`review-5min/review/` 只有一份 deck；页面 5 页。
- 旧 deck 的 `p:sldIdLst` 被反序；输出标题/正文/notes 5/5 与旧 deck 逐页相等，页序保留。
- 原生表格：输出含 1 个 `a:tbl`，`native_table_count=1`，位于页 3。
- 缓存图表：页 4 源 chart part 的 `c:numCache` 被读出，输出按数据渲染到页 4；`rendered_asset_pages=[4]`。
- 图片：页 2 原图保留，`picture_pages=[2]`；页 3 同页额外图片进入 `dropped_content`：
  `{"page":3,"type":"image","count":1,"reason":"page retained native table; picture not attached to same page"}`。
- notes：5 个 notesSlides；`notes_filled=[]`；旧 notes 逐页保留。
- evidence 审计：5 页 56 项检查，0 failure；导出、模板链、术语锁均 PASS。

跨进程 `python tests/repro_v5.py`：两独立进程、两干净目录，归一化哈希全相等：

```text
deck.pptx 968806e6820a511c0994750aca9f90e383afb1ffc79574dec7f04d2cf05677cc
PDF       dab1479cf9da287cecaecbc86aef019faee1483ed1290fda5d771ebb7bc37061
PNG       1db8de01df9844d4fd40408e7e0ec43fc74a88bcf62488cdffa34c0c7aa04c11
audit    403a6a0025f96988ac71afe00579aac34c8476e4c07044250853aea3d0bf17c5
```

## 4. v4 回归

- `e2e_v4.py`：3×3 9 deck / 60 页 PASS；20/20 页三受众 claim distinct；20/20 页三对有 PNG/PDF 页变化；风格 28/32/30、18/20/19、正文/图片几何不同；页序 audit PASS。
- `cross_process_v4.py`：27 个 deck/PDF/PNG 检查全部字节一致，0 mismatch。
- `negative_v4.py`：3/3 caught（删支撑源句、三受众相同、v2 页序不一致）。
- `language_terms_v4.py`：英文 3 受众 `translated_source`，术语锁 PASS，删术语负控 FAIL。
