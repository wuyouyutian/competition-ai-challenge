# SUBMISSION

## 好任务
同一份科研材料，换听众、时长和页数，应该讲不同的内容。题目的核心不是“生成一份 PPT”，而是把“哪些内容上页、按什么顺序讲、每页留哪一句话”变成可复核的取舍：每个上页 claim 能回到源材料 locator，每个被拿掉的内容能说明是页数、听众还是证据原因。

## 好作品
- 六层：L1 材料树 → L2 听众画像 → L3 原子 unit/强度/ledger → L4 规则化选页与预算 → L5 placeholder-only deck → L6 六项 verify 与 result.json。
- 取舍 ledger：每个候选 unit 都有 `on_stage/backup/cut` 去向，`ledger_coverage=1.0`；cut/backup 必须命中六种 reason_code。
- `critical_omission` 不隐藏：core 被硬页数挤掉时，ledger 行改 `cut/time_budget`，`critical_omission=true`，并写进 result.uncertainty。
- 页级反查：`result.storyboard.page_trace` 给出每页 `primary_unit`、score、ledger 决策、criticality、locator；第 3 页为什么是这条 claim 可以直接沿链查。
- wording 闸门直接调用 `strength.check_wording`，对 deck 里的**实际句子**校验，不是只对测试样本校验。

## 好效果

### 同一份源材料，三套听众的页序对比（实测）

源材料固定为 `examples/defense_15min/source.md`，只替换 audience、time、slide_limit；运行 `tests/same_source_audiences.py`。

| 听众 | 约束 | 页序 | 叙事理由 |
|---|---|---|---|
| 组会 `lab_10min` | 10 min / 8 页 | claim → method → result ×4 → limitation ×2 | 先交代本次判断，再讲模型/方法，数据为主，最后讲卡点；组会要能接着做实验 |
| 答辩 `defense_15min` | 15 min / 12 页 | claim ×3 → method ×2 → result ×4 → limitation ×3 | 创新点与缺口前置，方法和证据跟上，边界收尾；委员会先判断“新在哪” |
| 评审 `review_8min` | 8 min / 6 页 | result ×2 → claim → method → limitation ×2 | 结论与效应量先给，再给解释、设计与限制；评审先判断“值不值得资助” |

同一份材料，三种页序的首页分别是：

- 组会：`TAM 是肿瘤微环境中最丰富的免疫细胞之一，可通过精氨酸酶、乳酸和脂质代谢抑制 T 细胞。`
- 答辩：`体外拮抗剂与精氨酸酶抑制剂实验支持该通路。`
- 评审：`高表达组客观缓解率为 22.2%，低表达组为 45.8%，p=0.041。`

这不是换措辞，是换“先让听众看到什么”的决策。

### 三份完整案例的 L6 结果

| 案例 | 页数 / PDF 页数 | 预算（总/可用） | 六项 verify | critical_omission |
|---|---|---|---|---|
| lab_10min | 8 / 8 | 450 / 450 s | 全过 | 4 条 |
| defense_15min | 12 / 12 | 630 / 630 s | 全过 | 3 条 |
| review_8min | 6 / 6 | 328 / 330 s | 全过 | 1 条 |

六项：页数=给定页数；每页 audience_question/claim/evidence_refs 非空；总秒数≤可用；ledger_coverage=1.0；deck 实际句子不越 wording 权限；deck 页数=PDF 页数。另加 `deck_claim_consistency`，三份也全过。

`status=partial` 的原因是页数为硬上限，被挤出的 core 有完整 ledger 记录，不是内容缺失或校验失败；六项 verify 全 PASS。

### 第 3 页怎么反查

`lab_10min` 第 3 页：

```json
{"slide_id":"s03","primary_unit":"u:a5e759c0c2","ledger_decision":"on_stage",
 "ledger_reason":null,"criticality":"core","score":0.758333,
 "source_locator":"sec:2:p1:s0"}
```

链路是：page `s03` → `primary_unit` → `units.json`（原文/locator/强度）→ `cut_ledger_final.json`（决策/reason/criticality）→ `result.storyboard.page_trace`（why）。不是靠页面文字猜出处。

### 对照边界

三听众对比是**内部对照**：同一份源材料，只换 audience/time/slide_limit，证明“叙事顺序随听众变”，不是与 baseline 的对照。baseline 对照由平台白板提供，本作品不自报使用增益；我们提供的是内部对照加可复跑协议（同 case.json、同字体环境、每条件 3 次重复，比较页序、绑定/取舍记录、六项 verify）。

### 边界

- 三份是合成材料，不是官方案例；这是校准与负控，不是 benchmark 分数。
- `status=partial` 的原因是页数为硬上限，被挤出的 core 有完整 ledger 记录，不是内容缺失或校验失败；六项 verify 全 PASS。
- 语速、Q&A 扣除、30 s 转场是假设；预算“算术可行”不等于现场一定讲得完。
- 没有基线 Agent 输出，不写“比不加载好”的百分比；使用增益留给平台固定对照。
- 图像/扫描件不 OCR；PDF 复杂表格可能 `table_unavailable`。
