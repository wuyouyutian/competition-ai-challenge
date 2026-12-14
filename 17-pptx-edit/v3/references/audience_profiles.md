# 受众画像与页面取舍规则

`scripts/plan_deck.py` 的受众层不是换同义词，也不是把同一句压短。它先为每页收集至多三条**源文候选**，再按受众决定哪两条留在页面、哪一条移入备注。每条保留/删除项都带 `source_locator`（`line:N`）。

## 三套画像

| 画像 | `case.json`/`--audience` | 判断任务 | 页面保留 | 移入备注 |
|---|---|---|---|---|
| 导师/课题负责人 | `mentor`（显式指定） | 方法是否扎实、数据是否够支撑下一步实验 | 方法细节、样本/模型、数值、效应量、对照、限制 | 泛化动机、空泛结论、与下一步实验无关的推广 |
| 基金/答辩评审 | `reviewer`（`defense`/`review` 默认映射到 `reviewer`） | 结论强度、创新点、证据缺口、可行性 | 结论先行、效应量、创新点、边界、可行性 | 实验操作细节、方法实现、背景铺陈 |
| 同领域同行 | `peer`（`lab` 默认映射到 `peer`） | 机制是否成立、实验是否可复现 | 机制、模型、对照、参数、重复实验 | 临床推广、资助意义、空泛结论 |

`mentor`、`reviewer`、`peer` 是受众层；原始案例的 `lab`/`defense`/`review` 仍决定页数与页序，二者分开，避免把“换受众”误做成“换页序”。

## 每页的 keep/drop 规则

| 页面 role | 导师 keep → drop | 评审 keep → drop | 同行 keep → drop |
|---|---|---|---|
| question | 问题定义、决策点、已知缺口 → 领域背景 | 问题、创新点、资助/答辩决策 → 背景 | 机制缺口、可检验假设 → 领域背景 |
| method | 样本、模型、检测、统计、对照 → 结果解释/外推 | 设计、终点、样本量、可行性 → 操作细节 | 模型、对照、参数、复现步骤 → 临床推广 |
| result | 数值、效应量、对照、重复性 → 临床/机制外推 | 效应量、临床/统计意义 → 单细胞机制细节 | 机制读数、重复实验 → 临床意义 |
| boundary | 样本限制、偏倚、下一步补实验 → 泛化意义 | 限制、外推风险、证据缺口 → 方法细节 | 机制边界、对照缺口、失败模式 → 资助/推广 |
| conclusion | 下一步实验与决策 → 空泛价值 | 结论、创新点、资助决策 → 方法细节 | 机制结论、可复现实验 → 空泛价值 |

实现上，claim 必须是本页 role 对应的源句（result 页不会拿 boundary 句当 claim）；support 按画像优先取互补类型：导师取数据/方法，评审取边界/结论，同行取机制/方法。没有合适源句时从其他章节补，但不生成新材料。

## Storyboard 字段

```json
{
  "page": 3,
  "role": "result",
  "one_sentence_claim": "方法与数据：……；……",
  "claim_point_id": "P1",
  "claim_points": ["P1", "P2"],
  "claim_focus": "方法与数据",
  "points": [{"point_id": "P1", "text": "...", "kind": "result", "source_locator": "line:11", "refs": []}],
  "selected_points": [{"point_id": "P1"}, {"point_id": "P2"}],
  "dropped_points": [{"point_id": "P3", "text": "...", "source_locator": "line:11", "reason": "..."}],
  "selection": {"profile": "mentor", "keep": [], "drop": [], "keep_policy": "...", "drop_policy": "..."},
  "notes": "删去：... [line:11]\\n删去原因：..."
}
```

- `points` 是本页三条源文候选；`selected_points` 只放页面两条；`dropped_points` 放第三条。
- `notes` 同时保存被删原文、`line:N` 和原因；`selection.drop` 再给机器可读副本。
- `one_sentence_claim` 是页面主张的**受众聚焦标签 + 主 claim 源句 + 支撑源句**，不是对原文的改写；claim 始终以本页 role 对应的主句开头，`claim_focus` 单独记录标签。
- 同一源句可以在不同页面作为 support 复用；`used_claims` 只约束 claim，避免为了“不重复”而把三条候选硬拆成不相关的内容。

## 运行与验收

```bash
python scripts/plan_deck.py --case examples/lab_7min/case.json --audience mentor --out /tmp/lab-mentor.json
python tests/audience_matrix.py
```

`tests/audience_matrix.py` 对 3 个自造案例 × 3 个受众逐页检查：

- `points == 3`、`selected_points == 2`、`dropped_points == 1`；
- 被删项有 `line:N`、原因，且原文和定位出现在 `notes`；
- 同一页三个受众的 `one_sentence_claim` 不同；
- 保留项都有源定位。

最近一次运行：`440 PASS / 0 FAIL`，报告在 `tests/audience_matrix_report.json`。

## 边界

- 这三份案例是自造合成材料，不是平台官方案例；不据此声称官方分数。
- 有些页面源文只有两条可用的 boundary/conclusion 句；这时三个受众的 claim 仍按 `claim_focus` 不同，但保留的源句会重叠。没有为了凑“三条都不同”而编造句子。
- 语言切换（中/英）不在本层实现；术语一致性检查也留在下一步。
