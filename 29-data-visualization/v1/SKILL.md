---
name: "research-data-visualization-v1"
description: "科研数据可视化 Skill：读取 /input/case.json、task.md 与真实数据（CSV/TSV/Excel/JSON/SQLite），记录清洗口径、缺失/异常/重复/日期/类别过多处理与统计方法，按数据类型和分析目的推荐图型、说明编码与不推荐图型，生成坐标轴/单位/图例/误差线定义/显著性/n/统计方法图注，检查字号留白/色盲与灰度/面板编号，导出 300dpi PNG + 矢量 PDF/SVG，交付实际图表、绘图代码和镜像 output_contract 全部字段的 result.json；不编造数据、报价、审批或评分。"
---

# 科研数据可视化

## 用途与边界

把固定科研数据做成可投稿/可复核的图件，输出必须是真实图表文件 + 绘图代码 + 可独立阅读图注 + 结构化 `result.json`，而不是一段“建议用柱状图”的文字。覆盖五个方向：

1. **图表选择**：按数据类型（连续、分类、时间序列、多变量、分组、长/宽表）与分析目的（分布、比较、相关、趋势、构成）选图，说明推荐理由与为何不选饼图、双轴、3D、气泡/面积等。
2. **编码方式**：位置/长度为主，颜色+形状+线型冗余；处理类别过多（排序条/前 N + 显式 Other/小多图）、量纲差异、双轴（不用，改小多图或标准化）、对数轴（逐图记录，默认不用）；不做面积/角度夸张。
3. **标注与图注**：坐标轴标目与单位（来自数据字典/列名）、图例、误差线明确定义（均值 ± SEM）、显著性、样本量 n、统计方法与 p 值；每条图注脱离正文可读。
4. **可读性**：单栏 3.5 in/双栏 7 in，字号≥7 pt、线宽≥0.7 pt、留白与浅网格、Okabe-Ito 色盲友好 + 灰度可辨的标记/线型冗余、面板编号 A/B/…。
5. **发表级导出**：每图 PNG 300 dpi + 矢量 PDF + SVG；PDF 字体 Type 42 嵌入并检查；中文用 Noto Sans CJK JP/可用 CJK 字体回退并记录；确定性元数据保证重复运行一致。

**数据真实性与边界**：只使用输入的真实数据（Concrete/Iris/Wine/CSV/SQLite 等组织方材料）；不生成/补造数据、不编报价/实测/审批、不伪造引用或评分。本 Skill 不负责实验设计、统计方法创新、论文写作或图像后期美化；不做 OCR。

## 运行方式（DeepSeek Harness 必读）

运行时 Skill 位于 `/skills/weekly-skill`，输入 `/input`，输出 `/app/output`：

1. **完整读取输入**：读取 `/input/case.json`、`/input/task.md`，以及 `/input` 下真实数据文件/材料（CSV/TSV/TXT/XLSX/XLS/JSON/SQLite；PDF/文档作为来源材料记录）。不得假设数据内容或样例答案。查看 `case.json` 的 `output_contract`、`required_columns`、`data_dictionary`、`target`/`group` 等提示。
2. **执行确定性脚本**（在 Skill 根目录）：

   ```bash
   cd /skills/weekly-skill
   python3 scripts/visualize_data.py /input/case.json /input/task.md /app/output
   ```

   目录形式：

   ```bash
   python3 scripts/visualize_data.py /input /app/output
   ```

   仅用预装库：pandas 2.3、numpy 2.3、matplotlib 3.10、seaborn 0.13、scipy 1.16、Pillow、openpyxl、sqlite3（标准库）；无网络、无随机、不调用模型 API、不读取凭据。预算 64 次模型请求 / 900 秒 / 16384 tokens（脚本本身不消耗模型请求）。
3. **检查 `/app/output`**：
   - `result.json`：`case_id`、`status`、`summary`、`data_profile`、`cleaning_report`/`cleaning_log`、`statistics`、`figures`/`figure_specs`、`captions`、`chart_selection`、`encoding_decisions`、`readability_checks`、`export_specs`、`code`、`artifacts`、`sources`、`uncertainty`、`change_records`、`pending_review`、`checks`、`output_contract` 镜像字段；
   - `figures/`：每图 `.png`（300 dpi）、`.pdf`（矢量、字体嵌入）、`.svg`（矢量）；
   - `data/raw_snapshot.csv`、`data/cleaned_data.csv`、`cleaning_report.json`、`statistics.json`；
   - `plot_specs.json`、`figure_captions.json`；
   - `code/visualize_data.py`（完整可复跑流水线）、`code/plot_figures.py`、`code/README.md`。
4. **交付**：向用户报告数据概况、清洗口径、推荐图型与被否图型、选中的图件/图注、统计方法、可读性/导出检查、异常与待复核、`result.json` 路径。只报告 `result.json` 和图件实际支持的内容。

退出码：`0` 为 `completed`/`partial` 且已写结果；`1` 为 `failed`（仍尽量写带 pending 的结果）。

## 输入识别

- `case_id`/`id`/`task_id`；`output_contract`（JSON Schema、`fields`、`required_fields`、顶层字段映射、字符串 JSON、`task.md` 围栏 JSON）。
- 数据文件由显式路径、`database`/`dataset` 字段或 `/input` 下 `.csv/.tsv/.txt/.xlsx/.xls/.json/.sqlite/.db` 发现；SQLite 用只读 `sqlite3` 执行 `SELECT *` 并记录表名/查询/模式；不回写数据库。
- 长表检测：`variable`/`measure`/`metric` + `value`（+ 可选 `group/condition`）；长表保留原始 cleaned_data，并按均值透视供宽表统计/绘图，透视口径记录在 `data_profile.long_pivot_note`。
- 缺列：`required_columns`/`expected_columns`/`analysis_columns` 及 `task.md` 的 “required columns” 声明会校验；缺失列进入 `pending_review`/`uncertainty`，状态 `partial`，已有列继续出图。
- 中文列名/日期：保留原始列名；日期解析失败计数并记录；画图使用 CJK 字体回退。

## 清洗与统计口径（不静默修改）

- `data/raw_snapshot.csv` 保留原始表；`data/cleaned_data.csv` 是清洗后快照；两者 hash/行数/列数写入结果。
- 清洗规则与记录：精确重复行删除（计数、索引、首条保留）；缺失不插补（逐统计/图报告非缺失 n）；对象列仅当 ≥80% 非空值可数值解析时转换，非法值→NaN 并计数（原始值保留在 raw snapshot）；日期解析失败计数；IQR（1.5×IQR）异常值只标记不删除；常量列/类别基数记录；类别>8 提示、>15 警告并采用前 15 + 显式 Other（完整计数保留在统计中）。
- 统计：描述统计（n/mean/SD/SEM/median/IQR/min/max）；两组 Welch t 检验、多组单因素 ANOVA + Mann-Whitney/Kruskal-Wallis 敏感性、3≤n≤5000 的 Shapiro-Wilk、3–6 组 Bonferroni 两两 Welch；Pearson/Spearman 相关（成对完整 n 与 p）；数值目标 OLS（截距+所有数值特征，`numpy.linalg.lstsq`，R²、系数/SE/p；仅观察性关联，不宣称因果）。
- 每个图注包含 n、误差线定义、统计方法/p 值、数据来源与清洗/异常说明；图件使用同一清洗数据，保证图-数-表一致。

## 输出核心字段

- `case_id`、`status`、`summary`、`counts`、`data_profile`、`cleaning_report`、`cleaning_log`、`statistics`；
- `figures`、`figure_files`、`figure_specs`、`captions`/`figure_captions`、`plot_manifest`；
- `chart_selection`（推荐与被否图型）、`encoding_decisions`、`readability_checks`、`export_specs`；
- `artifacts`、`code`/`code_files`、`reproducibility`、`quality_checks`/`checks`；
- `warnings`、`pending_review`、`uncertainty`、`sources`、`change_records`、`review_report`；
- `table`/`tables`、`sql_queries`、`database`、`raw_snapshot`、`cleaned_data`、`task_requirements`、`data_dictionary`；
- 所有 `output_contract` 字段原名镜像顶层；`checks.contract_fields_present`/`missing`/`unresolved` 记录状态。

## 文件结构

```text
SKILL.md                         本文件
SUBMISSION.md                    提交说明（好任务/好作品/好效果）
GITHUB_URL.txt                   GitHub 路径与入口声明（两行）
requirements.txt                 依赖说明（仅预装库）
scripts/visualize_data.py        唯一运行入口：加载/清洗/统计/选图/绘图/导出/契约
rules/visualization_rules.json   选图、编码、图注、可读性、导出、清洗、统计规则
schemas/result.schema.json       输出结构
references/method.md             方法、图型规则、失败处理与限制
references/output_contract.md    输出契约适配
examples/minimal/                合成最小示例（非真实 UCI 数据/非正式答案；仅文本）
tests/self_check.py              8 组合成回归自检
```

## 已知限制

- 不联网、不 OCR、不替代领域统计/伦理/安全审查；数据字典/单位缺失时 `_label` 不强造单位，落入 `data_profile.units` 的未知并提醒确认。
- 通用图型库覆盖常见连续/分类/日期/长表场景；高度专业图型（如空间地图、生存曲线、森林图、复杂多组学热图）需要按领域扩展，脚本会记录不适用而不是硬画。
- 统计检验为默认描述/推断策略，不是预注册分析计划；小样本、非独立/重复测量、混杂与多重比较需专家复核，结果中的 p 值与假设检查均标注方法。
- 类别折叠（>8 组只显示前 8+Other 或 >15 类别前 15+Other）只影响显示；完整计数保留在 `statistics.categorical_counts`/`cleaning_report.category_cardinality`，不改变原始数据。
- 导出字体嵌入用 `pdffonts` 检查；无该工具时记录未检查，不伪称已嵌入。