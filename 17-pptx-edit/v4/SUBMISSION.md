# SUBMISSION（v4）

## 好任务

学术 PPT 编辑的真实难点不是把同一句换一个受众标签，而是同一页面对导师、评审、同行时，主张、证据、语言/术语和可见版式都要变，同时保持模板约束、页数、页序、源文证据和可编辑性。

v4 解决的是 v3 的核心问题：v3 只在每页换了第二条支撑证据，主 claim、版式、页数、图片不变，3×3 只在测试脚本里，默认入口只产一个受众；语言切换和术语锁定没有进入 build 路径，`defense-12min` 还从 v2 的 2 个方法页退化为 1 个方法页。v4 把受众做成真正的四维差异，并把三受众接进默认主入口。

## 好作品

唯一主入口：

```bash
python scripts/run_case.py --input /input --output /app/output
```

- 单案例输入：默认产出 `mentor`、`reviewer`、`peer` 三套 deck。
- 输入目录含多个 `case.json`（如三案例 `examples`）：默认产出 3×3 = 9 套 deck。
- `--audiences mentor,reviewer,peer` 可参数化；`--language zh|en` 切换语言；默认 300-dpi PNG/PDF 导出。
- 每套 deck 目录有 `deck.pptx`、`render/deck.pdf`、`render/png/page-*.png`、`storyboard.json`、`build_meta.json`、`verify_export.json`。

v4 的四层实现：

1. **页序先固定**：`plan_deck.py` 先按原案例 `lab/defense/review` 选 v2 页序，再做受众映射；`defense-12min` 保持 `question → method → method → result ×4 → boundary → conclusion`。
2. **受众真不同**：主 claim 由受众判断类型（方法可行性/结论强度/机制与复现）+ 不同源文主句 + 受众结论构成；保留证据按 profile 选不同源句，第三条进 notes 并保留 `line:N` 和删除原因；正文、claim、notes 都不同。
3. **语言和术语进 build**：`language` 进入 `plan_deck`、`build_v2`、slide `lang`、notes 与 `i18n`；`terms.py` 在 build 后按实际 deck 文本检查保留/删除源句中的术语，缺失直接 `term_lock_failed`。本地三案例提供 `source_en.md`，英文路径记录 `translated_source`。
4. **可见版式真不同**：`styles.py` 在填充前修改 layout XML：title/body 字号、正文框、picture 占位几何全部变化，不是 JSON 里的标签。

| 受众 | 标题字号 | 正文字号 | 正文框 (EMU) | 图片占位 (EMU) | 密度 |
|---|---:|---:|---|---|---|
| 导师 | 28pt | 18pt | 838200,1825625,10515600,3100000 | 6800000,5000000,4400000,1300000 | dense-method |
| 评审 | 32pt | 20pt | 838200,1825625,10515600,2700000 | 838200,4600000,5200000,1600000 | balanced-evidence |
| 同行 | 30pt | 19pt | 838200,1825625,6800000,3300000 | 7700000,1900000,4200000,3600000 | mechanism-wide |

## 好效果（本地固定三案例，非官方评分）

主入口命令（本地三案例 3×3）：

```bash
python scripts/run_case.py --input examples --output ../v4-work/3x3 --dpi 300
```

实测结果：

- **9 套 deck**：`lab-7min` 6 页、`defense-12min` 9 页、`review-5min` 5 页，每个受众一套；共 60 页。
- **主 claim 三受众不同**：20/20 页三受众 claim distinct；保留证据 20/20 页三受众 distinct。
- **可见版式不同**：标题 28/32/30pt、正文 18/20/19pt；正文框与图片占位几何均不同；60/60 页无字号降级。
- **渲染 diff**：三对受众在 20/20 页逐页 PNG 都发生变化（每页 0 个未变化页面）；PDF 每页文本 20/20 不同，PDF 字节两两不同；完整逐页像素数见 `REPORT.md`。
- **页序回归修复**：`defense-12min` 恢复 v2 页序，`page_order_audit=PASS`。
- **负控三条**：删支撑源句 FAIL、三受众 deck 相同 FAIL、v2 页序不一致 FAIL；三条均被捕获（`negative_v4_report.json`）。
- **跨进程**：两个干净目录独立运行完整 3×3，27 个 deck/PDF/PNG 检查字节一致（`cross_process_v4_report.json`）。
- **语言/术语**：英文三受众 `translated_source`，术语锁 PASS；删术语负控 FAIL（`language_terms_v4_report.json`）。

本地三案例是合成回归材料，不是组织方隐藏案例；以上不冒充官方分数。完整命令、逐页数据和 9 套产物见 `REPORT.md` 与 `v4-work/3x3/`。
