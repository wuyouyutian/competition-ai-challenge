# SUBMISSION（v5）

## 好任务

学术 PPT 模板题的核心不是换主题色，而是把论文材料或已有起始 deck 真正迁移到目标模板：指定模板的 master/layout/theme 继承真实发生，页面内容与源材料逐项对得上，整册导出件可复核，并且起始 deck 的页序、notes、图片、表格和图表不能被静默丢掉。

v5 针对“v4 只从 source 重新生成、`adapt_deck.py` 没有接入唯一入口”的缺口，做了一根杠杆和两道门禁：

- **一根杠杆：真实输入双分支**（template 与 starting deck 显式字段/结构探测；起始 deck 整册改造；无起始 deck 才 source 生成）；
- **门禁 1：页级证据契约**（claim、正文、数字、图号/表号、notes 逐项 `line + quote` 精确绑定 + 全量负控）；
- **门禁 2：3×3 矩阵 + 跨进程归一化哈希**（3 类材料 × source / starting deck / missing-layout fallback）。

## 好作品

唯一主入口仍是：

```bash
python scripts/run_case.py --input /input --output /app/output
```

`run_case.py` 的流程：

1. `input_select.py` 从 `template_path`、`starting_deck`、`old_deck` 等显式字段或结构探测区分模板与起始 deck；缺显式模板时不再取第一个 `.pptx`，歧义直接报错。
2. 存在起始 deck 时：`adapt_deck.py` 按 `presentation.xml sldIdLst` 取页序，抽取标题、正文、notes、图片、原生表格、缓存图表数据，调用 `build_v2.py` 映射到目标模板；不能保留的写 `dropped_content`。
3. 不存在起始 deck 时：`plan_deck.py` 从 source 生成页级主张、source locator 和 notes。
4. `evidence_audit.py` 为每页建立 `claim/body/numbers/refs/notes` 的 `line + quote` 契约；quote 必须是对应行原文的精确子串；`source_identity` 绑定 source SHA-256。
5. `build_v2.py` 保留模板布局、主题字体/色、占位符类型与几何，生成原生表格、chart PNG、图片与 notes。
6. `export_deck.py` 导出 PDF 与 300-dpi PNG；`verify_template.py` / `verify_export.py` 检查继承链、占位符、文字边界、Title/Body 重叠、PDF/PNG。
7. `audit_visible.py` 检查可见蓝块、字号、内容对账；`evidence_audit.py` 检查逐项证据；只要任一失败，`result.status` 为 FAIL。

v5 明确保留 v4 的四项可见保真：

- `placeholder_blue_pixels = 0`（空 tbl/chart 占位符改为不可见 `p:pic` 保类型/几何，真实表格仍用原生 `<a:tbl>`）；
- 字号违规 0（优先模板 `font_pt`，仅容量不足时降级并记录）；
- 内容对账 100%（逐页 claim/refs/numbers/notes）；
- `run_case.py` 单入口（两份分支共用）。

## 好效果（本地固定三案例，非官方评分）

本地三案例为 `lab-7min`（6 页）、`defense-12min`（9 页）、`review-5min`（5 页），合计 20 页；它们是回归材料，不是组织方固定案例，不冒充官方得分。

v4 可见保真回归：

| 指标 | v4 回归值 |
|---|---:|
| placeholder blue pixels（合计） | 0 |
| 字号违规（20 页） | 0 |
| 内容对账通过页 | 20/20 |
| `run_case.py` 单入口 | PASS（两分支） |
| 模板检查 / 导出检查 | PASS / PASS（三案例） |

v5 双分支与门禁（详见 `V5_ACCEPTANCE.md`、`tests/v5_matrix_report.json`、`tests/negative_v5_report.json`、`tests/v5_repro_report.json`、`tests/v5_input_order_report.json`）：

- 3×3 矩阵 9/9 通过：`lab_7min`/`defense_12min`/`review_5min` × `source_generate`/`starting_deck`/`missing_layout_fallback`；每格均检查可见保真、证据契约、模板/导出与负例；
- 起始 deck 案例页序按 `sldIdLst` 保留；`dropped_content` 记录表+图冲突/多余对象；表、图、notes、正文与标题抽取后证据绑定通过；
- 负控 8 项全部被指定 check ID 抓住：`alter_claim`/`wrong_line`/`wrong_quote`/`swap_figure_table`/`delete_notes`/`forge_source`/`body_wrong_quote`/`notes_wrong_line`；
- 跨进程哈希：source/starting deck/missing-layout fallback 三分支的 `deck.pptx`、PDF、PNG（像素归一化）、审计 JSON（路径归一化）全部相等；
- 输入角色探测：非默认文件名可区分模板/起始 deck；两个无显式模板候选会报 `template_not_explicit_or_ambiguous`，不按排序取第一个。

## 没有代码支撑 / 已知限制

- 本地三案例与合成模板是回归材料，不是平台官方测试案例或官方得分。
- 每页当前只挂一个主资产（table/chart/image 冲突时保留优先级最高者，其余写 `dropped_content`）；原生 chart XML 不重建，读取缓存值后以 PNG 兜底。
- 起始 deck 无 notes 时生成最小非空 note 并写入 `notes_filled`，不冒充原 notes。
- 字体只检查 PDF 嵌入，不保证目标机器安装字体。
