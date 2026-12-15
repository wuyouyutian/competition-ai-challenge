# v4 受众画像与可见版式

v4 的受众层不是 v3 的“同页换一条支撑证据”，而是四个维度一起变：

1. **主 claim**：`plan_deck.py` 的 `AUDIENCE_RULES[profile]` 给出不同的判断任务、claim 类型和结论尾句；主 claim 是“受众判断 + 源文证据 + 受众结论”，不再只是“focus 标签 + 同一主句”。
2. **保留证据**：`SUPPORT_KIND` 按画像选择不同 support kind；`selected_points` 与 `dropped_points` 有源行号，第三条进入 notes。
3. **语言与术语**：`language` 进入 `plan_deck`、`build_v2`、slide `lang`、notes 和 `i18n`；`terms.py` 在 build 后检查每个保留/删除源句里的术语，缺失即失败。
4. **可见版式**：`styles.py` 在填充前修改 layout 的标题/正文字号、正文框和 picture 占位几何，导出 PNG/PDF 实际可见。

## 三套画像

| 画像 | 判断任务 | 主 claim 类型 | 视觉密度 | 典型保留 |
|---|---|---|---|---|
| `mentor` 导师 | 方法是否扎实、是否支撑下一步实验 | `method_feasibility` | 28pt / 18pt，正文框最高，图表缩小 | 方法、样本、对照、数值 |
| `reviewer` 评审 | 结论强度、创新点、证据缺口与可行性 | `evidence_strength` | 32pt / 20pt，平衡正文与图表 | 结论、效应量、限制、可行性 |
| `peer` 同行 | 机制是否成立、实验是否可复现 | `mechanism_reproducibility` | 30pt / 19pt，左侧正文、右侧大图 | 机制、对照、参数、重复 |

## 页序

`lab`/`defense`/`review` 是页序基线，先于受众映射决定 `roles`；`mentor`/`reviewer`/`peer` 不改变页序。v4 的 `page_order_audit.py`（在 `audit_visible.py`）以 v2 页序为独立 oracle，`defense-12min` 必须是：

`question → method → method → result ×4 → boundary → conclusion`

## 硬验证

- `tests/e2e_v4.py`：主入口跑 3×3，检查 9 个 deck、导出六项、claim/证据三受众 distinct、style distinct、PNG/PDF 逐页 diff。
- `tests/negative_v4.py`：删支撑源句 FAIL、三受众 deck 相同 FAIL、v2 页序不一致 FAIL。
- `tests/cross_process_v4.py`：两个干净目录独立进程完整 3×3，比较 deck/PDF/PNG 字节。
- `tests/language_terms_v4.py`：英文全链路、术语锁、术语缺失负控。
