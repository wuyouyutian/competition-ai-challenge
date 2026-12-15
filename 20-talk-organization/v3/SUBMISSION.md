# SUBMISSION（v3）

## 好任务

学术汇报内容组织不是把同一份材料按分钟预算堆更多页，而是同时满足三件事：页面论断能回到源材料、页数与固定约束一致、叙事和证据取舍真正服务指定听众。v2 把 `slide_limit` 替换成 `minutes×1.25` 导致 8/12/6 页变成 12/15/10（加附录 14/17/12），v3 先恢复硬约束，再让同一 unit 的 claim、证据支撑和 notes 讲法随受众改变。

## 好作品

唯一主入口仍是 `run_l6.py`，例如：

```bash
python scripts/run_l6.py examples/lab_10min --out /tmp/out-lab --dpi 150
```

六层结构与文件：

- L1 `l1_intake.py`：材料树、稳定 locator、输入格式。
- L2 `l2_audience.py`：听众字段逐项 source_ref；`audience_profile` 推导角色、先验、术语容忍度。
- L3 `l3_units.py`：原子 unit、强度、依赖、ledger、背景/术语角色。
- L4 `l4_planner.py`：`slide_limit` 硬上限；恢复 v1 `PHASE/QUOTA`：`lab_10min` 8 页、`defense_15min` 12 页（2 方法页）、`review_8min` 6 页；`audience_content.py` 给同一 unit 生成受众化 claim、支撑证据 unit、提问和 notes；不追加附录页，Q&A 仍保留真实主线页号。
- L5 `build_deck.py`：只填 master/layout placeholder，notes 与页面分开。
- L6 `l6_verify.py`/`run_l6.py`：13 项 verify；实际 `soffice` PDF、`pdftoppm` PNG；PDF `CreationDate` 规范化后跨进程字节可复现；`result.json` 含 `page_trace`、`qna`、`verify`。

v3 的 fix 要点：

1. `page_budget()`：`slide_limit` 优先，`main_page_count <= slide_limit` 且 `page_count <= slide_limit`；仅在无 `slide_limit` 时回退到分钟估算。
2. `l6_verify.py` 同时有 `page_count` 与 `slide_limit` 检查；`appendix_pages` 不再要求 ≥2（v3 no appendix）。
3. `audience_content.py`：同一 unit 按 mentor/reviewer/peer 生成不同判断类型、不同支撑 locator、不同讲法；原句保留在 `source_claim` 和 locator。
4. 硬验证：`cross_process_v3.py`、`audience_render_compare.py`、`negative_controls_v3.py`。

## 好效果（本地校准，不是官方分数）

### 1. 受众 claim 重合率

控制同一源材料、同一 `slide_limit` 和同一约束，只换受众；口径与 v2 相同（交集/较大集合大小）：

| 案例对 | v2 基线 | v3 实测 |
|---|---:|---:|
| lab–defense | 8/15 = 0.533 | **0/8 = 0.000** |
| lab–review | 6/12 = 0.500 | **0/8 = 0.000** |
| defense–review | 9/15 = 0.600 | **0/12 = 0.000** |

共同 claim 从 6 条降到 **0 条**；阈值设为 **0.25**；三案例 × 三受众全部 `max_pair_rate=0.000`。同一源材料、同一约束的 `same_source_report.json` 也记录三对 `0/12`。同一 unit 的 claim 三受众均为 3 个不同值（8/8、12/12、6/6 个共同 unit 全通过）；支撑证据 unit 分别 8/8、12/12、5/6 个三方不同；notes 8/8、12/12、6/6 个三方不同。

同一 unit（`defense_15min`，`u:1f17ced828`，HR 结果）三受众 claim：

- **mentor**：组会推进判断：高表达组中位无进展生存期为 5.1 个月，低表达组为 9.8 个月，HR=2.1（95% CI 1.2–3.7），p=0.008；先核对对照、样本量与重复性，再决定是否推进下一步。
- **reviewer**：结论强度判断：高表达组中位无进展生存期为 5.1 个月，低表达组为 9.8 个月，HR=2.1（95% CI 1.2–3.7），p=0.008；当前为推断性证据，按当前证据强度判断结论边界，需补关键限制与统计把握度。
- **peer**：机制与复现判断：高表达组中位无进展生存期为 5.1 个月，低表达组为 9.8 个月，HR=2.1（95% CI 1.2–3.7），p=0.008；复现前需确认干预特异性、机制链与独立重复，不能只看单批结果。

### 2. 页数硬约束与 v1 结构

| 案例 | `slide_limit` | v3 主线 | v3 总页 | 页型 |
|---|---:|---:|---:|---|
| `lab_10min` | 8 | 8 | 8 | claim, method, result×4, limitation×2 |
| `defense_15min` | 12 | 12 | 12 | claim×3, method×2, result×4, limitation×3 |
| `review_8min` | 6 | 6 | 6 | result×3, claim, method, limitation |

`l6_report.json` 三案例 `verify` 13/13 PASS；`slide_limit` 与 `page_count` 均 PASS；无附录页；v1 的 defense 两个方法页、lab 两个限制页、review 六页结构已恢复。

### 3. 渲染、跨进程与负控

- `audience_render_compare.py`：3 案例 × 3 受众、26 页/套渲染；三对受众 **26/26 页全部 PNG 变化**（每案例每对 `changed_pages == pages`；最小变化像素 2,894；最大报告见 JSON）；PDF 每页文本全部变化，PDF 字节均不同。
- `cross_process_v3.py`：两个干净目录、两个独立进程完整跑 3 案例，**9 个 deck/PDF/PNG 检查全部字节一致**。
- `negative_controls_v3.py`：三条负控均 **FAIL（捕获）**：受众 claim 重合超 0.25、页数超 `slide_limit`、第二次构建字节不一致。
- `audience_claim_compare.py`：PASS；`audience_time_matrix` 42/42 checks PASS；`l45_check`、`notes_consistency`、`qna_consistency`、`ledger_consistency`、`same_source_audiences`、`wording_control`、`calibrate` 均 PASS。

## 边界

- 三份 `examples/` 和 `tests/calibration/` 是自造校准材料，不是官方案例；不写平台基线百分比。
- 页数优先于附录，v3 不把附录页放进 deck；Q&A 只在 `storyboard.qna` 中保留真实主线页号。
- 受众 claim 是规则化判断改写，保留 `source_claim` 与 locator；notes 是讲法骨架，不是现场逐字稿润色。
- PDF 复杂多栏/合并表头可能切错；图像/扫描件不 OCR；模板缺 placeholder 显式 `template_conflict`。
