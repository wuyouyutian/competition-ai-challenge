# v5 验收报告（本地回归，不代表官方得分）

对象：`17-pptx-edit/v5`  
原则：v4 的 3×3、27 件跨进程、受众四维、页序、可见 diff、语言术语和三条负控冻结为回归；v5 只增加真实输入双分支与页级严格证据契约。

## 1. 双分支实测

`python tests/dual_branch_v5.py`：3 材料 × 2 分支 = **6/6 PASS**。

| 材料 | source_generate 页数 | starting_deck 页数 | 固定受众 key | evidence | export | 页序 |
|---|---:|---:|---|---|---|---|
| lab_7min | 6 | 6 | lab | PASS | PASS | PASS |
| defense_12min | 9 | 9 | defense | PASS | PASS | PASS |
| review_5min | 5 | 5 | review | PASS | PASS | PASS |

- 两分支合计 40 页；证据审计 408 项检查，0 failure。
- source 分支 20 页，全部单受众输出、证据 PASS、导出 PASS、模板链 PASS。
- starting_deck 分支 20 页：
  - 标题、正文、notes 与旧 deck 逐页保持；
  - 页序按 `p:sldIdLst`（fixture 反序）保留；
  - 每个材料页 3 的原生表格保留，同页额外图片进入 `dropped_content`；
  - 图片页 2、缓存图表页 4（按材料页数偏移）保留；`native_table_count=1`；
  - `notes_filled=[]`；单受众输出目录只有一个 audience key。
- 输入探测 `tests/input_order_v5.py`：`brand_master.pptx`/`aaa_starting_deck.pptx` 结构识别 PASS；显式 `template_path`/`old_deck` PASS；两个无显式模板候选抛 `template_not_explicit_or_ambiguous`；页序保留 PASS。

## 2. 门禁 1：页级证据契约与负控

check ID：`source_identity`、`claim_line_quote`、`body_line_quote`、`number_line_quote`、`ref_type_id`、`ref_line_quote`、`notes_present`、`notes_line_quote`。

双分支 40 页检查项计数（全部 PASS）：

- `source_identity`：6
- `claim_line_quote`：40
- `body_line_quote`：80
- `number_line_quote`：170
- `ref_type_id`：16
- `ref_line_quote`：16
- `notes_present`：40
- `notes_line_quote`：40
- 合计：408 项，0 failure

`tests/negative_v5.py`：base PASS，9/9 caught（8 条必需 + 数字负控）：

| 负控 | 期望 check ID | 结果 |
|---|---|---:|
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

`python tests/starting_deck_v5.py`：**PASS**（16 项检查全 PASS）。

- 单受众：`review-5min/review/`，只有一份 deck；5 页。
- 页序：fixture 的 `sldIdLst` 被反序；旧/新标题、正文、notes 5/5 逐页相等，`order_preserved=true`。
- notes：5 个 notesSlides；旧 notes 5/5 保留；`notes_filled=[]`。
- 图片：页 2 图片保留，`picture_pages=[2]`。
- 原生表格：页 3 输出含 `a:tbl` 1 个，`native_table_count=1`。
- 缓存图表：页 4 的 chart part `c:numCache` 被读出（review 材料值为 22.2/45.8），按数据渲染，`rendered_asset_pages=[4]`；`chart_sources` 记录 source。
- dropped_content：
  `{"page":3,"type":"image","count":1,"reason":"page retained native table; picture not attached to same page"}`
- 证据审计：5 页 56 项检查，0 failure；导出、模板链、术语锁、单受众目录检查均 PASS。

跨进程 `python tests/repro_v5.py`（两独立进程、两干净目录）：

```text
deck.pptx 968806e6820a511c0994750aca9f90e383afb1ffc79574dec7f04d2cf05677cc
PDF       dab1479cf9da287cecaecbc86aef019faee1483ed1290fda5d771ebb7bc37061
PNG       1db8de01df9844d4fd40408e7e0ec43fc74a88bcf62488cdffa34c0c7aa04c11
audit     403a6a0025f96988ac71afe00579aac34c8476e4c07044250853aea3d0bf17c5
```

两进程 deck/PDF/PNG/audit 全部相等；`tests/repro_v5_report.json` 记录逐项与完整审计文件哈希。

## 4. v4 回归数字

- `e2e_v4.py`：3×3 = 9 deck、60 页、20/20 页三受众 claim distinct、60/60 页三受众 style 不同、三对 20/20 页 PNG/PDF 文本变化、页序 audit PASS；标题字号 28/32/30、正文 18/20/19，正文框/图片占位几何不同。
- `cross_process_v4.py`：27 件 deck/PDF/PNG 检查全部一致，0 mismatch。
- `negative_v4.py`：3/3 caught（删支撑源句、三受众 deck 相同、v2 页序不一致）。
- `language_terms_v4.py`：英文 3 受众 `translated_source`，术语锁 PASS，删术语负控 FAIL。

以上均为本地合成材料回归，不是官方固定案例或官方得分；本次未提交。

## 5. 报告文件

下列机器可读报告由对应测试运行时生成（不随包附带，避免把测试产物当作输入）：

- `tests/dual_branch_v5_report.json`
- `tests/starting_deck_v5_report.json`
- `tests/negative_v5_report.json`
- `tests/repro_v5_report.json`
- `tests/v5_input_order_report.json`
- `tests/e2e_v4_report.json`
- `tests/cross_process_v4_report.json`
- `tests/negative_v4_report.json`
- `tests/language_terms_v4_report.json`
