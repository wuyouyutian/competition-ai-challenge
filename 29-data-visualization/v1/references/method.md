# 方法、规则与失败处理

## 1. 输入与来源

`scripts/visualize_data.py` 读取 `case.json`、`task.md` 与 `/input` 下真实数据：

- 数据文件发现：显式路径（`dataset`/`database`/`data_file` 等字符串）、`/input` 下 `.csv/.tsv/.txt/.xlsx/.xls/.json/.sqlite/.db`；排除输出树（含 `result.json` 的目录、`out/output/outputs`）避免把上次产物当输入。
- CSV 依次尝试 UTF-8-sig/UTF-8/GB18030/GBK/Big5/Latin-1 与分隔符嗅探；Excel 用 openpyxl；JSON 列表记录或嵌套表；SQLite 只读连接，列出 table/view，对每个表执行 `SELECT * FROM "name"` 并记录 `sql_queries`/schema；无写入。
- 多表时按“行数×数值列数”选主表，同时保留 `tables` 清单；无可用表返回 `failed` 并写 pending，不生成假图。
- `sources` 记录 case/task/data 文件、sha256、字节数、解析状态；材料不足进入 `uncertainty`。

## 2. 清洗口径（raw snapshot 保留）

- `data/raw_snapshot.csv` 保存读入的原始表；`data/cleaned_data.csv` 保存清洗后快照；二者哈希/行列写入结果。
- 重复列名去重后缀并记录；日期列 `pd.to_datetime(errors="coerce", format="mixed")`，失败计数并记录 min/max；对象列仅当 ≥80% 非空值可数值解析时转换，非法值→NaN 并计数（原始值在 raw snapshot）。
- 精确重复行：删除并记录 count/indices/首条保留；缺失：不插补，各统计/图使用自身非缺失 n；IQR 异常值：1.5×IQR 标记但保留，不自动删除/winsorize；常量列/类别基数记录；类别 >8 提示，>15 警告并采用前 15 + 显式 Other（完整计数保留在 `statistics.categorical_counts` 与 `cleaning_report.category_cardinality`）。
- 所有动作写入 `cleaning_report.cleaning_actions` 与 `cleaning_policy`，不静默修改。

## 3. 图表选择与编码

- 分布：直方图 + KDE 小多图 + 中位数线；避免饼图、3D 直方图。
- 分组比较：均值 ± SEM 点/误差线 + 抖动个体点，标注每组 n、检验与 p；避免无误差线柱状图、饼图。
- 连续关系：散点 + OLS 线 + 95% 置信带（n≥3 且 x 有方差），颜色+标记形状区分 ≤8 组；避免双轴、气泡面积、3D。
- 多变量：Pearson 相关热图，色标固定 [-1,1]，≤15 变量标注数值；避免椭圆/面积相关图、3D 曲面。
- 构成：排序水平条 + 精确计数；>15 类别前 15 + Other；避免饼图/3D 堆积。
- 时间：真实日期轴折线 + 观测点；≤8 组按颜色+标记；避免双轴/3D  ribbon。
- 编码：位置/长度为主；颜色与形状/线型冗余（Okabe-Ito）；类别 >8 用排序条/小多图/前 N+Other；双轴不用；对数轴逐图记录、默认不用；不做面积/角度定量编码。

## 4. 标注与图注

每图 `caption` 独立可读：图号/标题、所示变量与单位（来自数据字典或列名，缺失不编造）、n（逐面板/组）、误差线定义（均值 ± SEM）、统计检验与 p、显著性星号、数据来源与清洗/异常说明、面板 A/B/…。图注同时写入 `figure_captions.json` 与 `captions`。

## 5. 统计方法

- 描述：n/missing/mean/SD/SEM/median/IQR/min/max。
- 分组：两组 Welch t + Mann-Whitney 敏感性；≥3 组单因素 ANOVA + Kruskal-Wallis + η²，3–6 组 Bonferroni 两两 Welch；3≤n≤5000 做 Shapiro-Wilk 并记录；不自动删异常值。
- 相关：Pearson/Spearman（成对完整观测 + 成对 n + p），输出矩阵与 top pairs。
- 回归：数值目标对全部数值特征 OLS（`numpy.linalg.lstsq`，截距+特征），输出 R²/调整 R²/系数/SE/t/p/方程；明确仅观察性关联、非因果、需查共线性/残差。
- 结果不替代预注册分析或专家复核；小样本/重复测量/混杂被标注限制。

## 6. 可读性与发表级导出

- 字体：Latin 用 DejaVu Sans；CJK 用 Noto Sans CJK JP（缺失则回退 AR PL KaitiM GB/DejaVu/Arial，记录 fallback）；base 8 pt、tick 7 pt、最小线宽 0.7 pt；单栏 3.5 in、双栏 7 in；浅网格 alpha≤0.35；top/right spines 移除；多面板 A/B/…。
- 导出：每图 PNG 300 dpi + PDF + SVG；PDF `pdf.fonttype=42`、SVG `svg.fonttype=none`；PDF/SVG 固定 CreationDate/Date 和 `svg.hashsalt`，保证重复运行文件/结果字节一致。
- `pdffonts` 可用时检查字体嵌入并记录；不可用则 `checked=false`，不伪称已嵌入。
- 可读性检查记录调色板亮度、相邻亮度差、CVD/灰度冗余、字号/线宽/宽度/面板标签；`export_specs` 记录格式/DPI/宽度/字体/嵌入状态。

## 7. 输出契约与状态

- 支持 JSON Schema、`fields`、`required_fields`、顶层映射、字符串 JSON、task 围栏 JSON；contract 字段原样镜像顶层；`checks.contract_fields_present/missing/unresolved` 记录状态。
- 状态：`completed`（数据可读、至少一图、无缺失必需列/关键 pending）；`partial`（缺列、缺契约、图失败、极少行、部分材料问题）；`failed`（无可用数据表/核心读入失败）；partial 仍需明确 pending/uncertainty。
- 失败/异常：未读取到数据、读 CSV 失败、字体缺失、图失败、缺列、行数<3、SQLite 表为空都写入 `pending_review`/`warnings`/`uncertainty`，已可读部分继续生成图件。
