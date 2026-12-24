# 提交说明｜科研数据可视化

提交目录对应 GitHub：`29-data-visualization/v1`。
入口：`scripts/visualize_data.py`；说明：`SKILL.md`；GitHub 声明：`GITHUB_URL.txt`。

## 好任务

科研数据可视化不是“画张图”。真实链条是：读数据字典/字段语义 → 处理缺失、异常、重复、日期与类别 → 确认统计口径 → 选图型与编码 → 标轴/单位/图例/误差线/显著性/n/统计方法 → 检查字号、留白、灰度与色觉可读性 → 导出 300dpi PNG 或矢量图 → 保留可复跑代码、清洗日志和图注。

现有 Agent 的典型失败：把无序分类画成饼图、把时间序列画成并列柱、截断基线/把对数轴当线性轴、类别过多仍硬塞颜色、误差线不说明 SD/SEM/CI、图注缺 n/单位/统计方法、导出低清/中文乱码/字体未嵌入、换台机器重跑又得到另一张图或另一个数字。本题要求对固定科研数据（UCI Concrete 1030、Iris 150、Wine 178、SQLite 等真实快照）完成实际清洗、统计、绘图、代码与图注交付。

## 好作品

### 目录结构

```text
SKILL.md
SUBMISSION.md
GITHUB_URL.txt
requirements.txt
scripts/visualize_data.py
rules/visualization_rules.json
schemas/result.schema.json
references/method.md
references/output_contract.md
examples/minimal/{README.md,case.json,task.md,data.csv,result.example.json,figure_captions.example.json}
tests/self_check.py
```

全部为 UTF-8 文本，无二进制、无符号链接、无凭据；≤50 文件、每文件 ≤500KB、总量 ≤2MB。运行时图表 PNG/PDF/SVG 属于 `/app/output` 产物，不放进提交包。

### 关键流程

1. **真实输入发现与加载**：`case.json` 显式路径 + `/input` 下 CSV/TSV/TXT/XLSX/XLS/JSON/SQLite；排除输出树，避免把上次产物当输入；CSV 多编码/分隔符探测；SQLite 只读 `SELECT *` 并记录表清单/查询/schema；无可用表 `failed` + pending，不生成假图。
2. **保留原始表 + 透明清洗**：写 `data/raw_snapshot.csv` 与 `data/cleaned_data.csv`；精确重复删除（count/indices 记录）；缺失不插补（逐统计/图 n）；数值转换只对 ≥80% 可解析列，非法值→NaN 并记录；日期解析失败计数；IQR 异常只标记不删；常量列/类别基数记录；类别 >8 提示、>15 警告并采用前 15 + 显式 Other。
3. **大小写/中文/长宽表兼容**：中文列名保留并用 CJK 字体绘制；长表检测 `variable`+`value`(+group) 后保留长表 cleaned_data 并按均值透视分析，记录 `long_pivot_note`；缺 `required_columns`（来自 case 或 task 声明）进入 `pending_review`/`uncertainty` 且状态 `partial`，已有列继续出图。
4. **统计**：描述统计（n/mean/SD/SEM/median/IQR/min/max）；两组 Welch t + Mann-Whitney 敏感性；多组 ANOVA + Kruskal-Wallis + η²，3–6 组 Bonferroni 两两 Welch；3≤n≤5000 Shapiro-Wilk；Pearson/Spearman 相关（成对 n/p）；数值目标 OLS（截距+全部数值特征，`numpy.linalg.lstsq`，R²/系数/SE/p；仅观察性关联）。
5. **图表选择与编码**：分布=直方图+KDE 小多图；分组=均值 ± SEM 点/误差线+抖动个体点；关系=散点+OLS+95%CI；相关=固定 [-1,1] 热图；构成=排序水平条+计数；时间=日期轴折线+观测点。编码以位置/长度为主，Okabe-Ito 颜色 + 标记/线型冗余；类别 >8 用排序条/前 N+Other/小多图；不用双轴、面积/角度定量编码、3D、饼图；对数轴按图记录、默认不用。
6. **图注**：每条图注独立可读，包含图号/标题、变量与单位（来自数据字典或列名）、n（逐面板/组）、误差线定义（均值 ± SEM）、统计检验与 p、显著性星号、来源与清洗/异常说明；同步写 `figure_captions.json` 与 `captions`。
7. **发表级导出**：每图 `.png` 300dpi + `.pdf`（Type 42 字体嵌入、`pdffonts` 检查）+ `.svg`（固定 hashsalt、无日期元数据）；单栏 3.5in/双栏 7in；base 8pt/tick 7pt/最小线宽 0.7pt；多面板 A/B/…；PDF/SVG 确定元数据使重复运行字节一致。
8. **可复跑产物**：`plot_specs.json`、`figure_captions.json`、`statistics.json`、`cleaning_report.json`、`code/visualize_data.py`（完整流水线）、`code/plot_figures.py`、`code/README.md`、`data/*.csv`、`artifacts`（路径/bytes/sha256）。
9. **契约**：支持 JSON Schema、`fields`、`required_fields`、顶层字段映射、字符串 JSON；全部 `output_contract` 字段原名镜像顶层；`figures`/`figure_files`/`artifacts`/`captions`/`statistics`/`cleaning_report`/`code`/`export_specs`/`readability_checks` 等宽别名；单数 `figure`/`caption` 按声明类型返回值；无法映射字段写中性值并进入 `pending_review`，状态 `partial`。

### 输出核心字段

`case_id`、`status`、`summary`、`counts`、`data_profile`、`cleaning_report`/`cleaning_log`、`statistics`、`figures`/`figure_files`/`figure_specs`、`captions`、`chart_selection`、`encoding_decisions`、`readability_checks`、`export_specs`、`artifacts`、`code`/`code_files`、`reproducibility`、`quality_checks`/`checks`、`warnings`、`pending_review`、`uncertainty`、`sources`、`change_records`、`review_report`、`table`/`tables`/`sql_queries`/`database`、`output_contract` 与全部契约镜像字段。

## 好效果

### 本地自检（全部为合成样例，非真实 UCI 数据/非正式答案）

运行 `python3 tests/self_check.py`，8 组全部通过：

1. **宽表**（Iris 结构）：3 组、4 数值列；检出实际图 PNG/PDF/SVG（PNG 校验 300 dpi 元数据）、5 张图、完整图注/代码/清洗/统计；组均值与 fixture 手算一致；契约全部镜像；字体嵌入检查通过。
2. **长表**：`subject/group/variable/value`；检测 `layout=long`，透视/分组分析成功，图件与契约完整。
3. **缺列**：`required_columns` 含缺失列；`status=partial`、`pending_review`/`uncertainty` 记录缺失列，已有列仍出图不崩溃。
4. **中文列名 + 日期 + 18 类别 + 缺失/异常/重复**：CJK 字体图与中文图注；重复行计数/索引、异常值 column 标记、缺失格计数、日期解析、类别基数与 `too_many_categories` 警告全部记录；异常值不删除、缺失不插补。
5. **SQLite**：只读 `SELECT *`、表清单/查询记录、实际图件生成。
6. **不同 `output_contract`**：JSON 字符串 Schema、`properties`/`required`、`fields` 映射均镜像，字段类型正确。
7. **确定性**：同一输入两次运行 `result.json` 逐字节一致；图件由于固定 PDF/SVG 元数据也字节一致（`artifacts.sha256` 一致）。
8. **包约束**：≤50 文件、每文件 ≤500KB、总量 ≤2MB、无符号链接、全部文本扩展名。

### 评分项对应

- **实际效果（40）**：真实文件读入/清洗/统计/图表/代码/图注闭环；图注有 n、单位、SEM、检验/p；300dpi PNG + 矢量 PDF/SVG；result.json 逐元素可核对。
- **使用增益（25）**：一条命令完成数据发现、清洗日志、统计、选图、实际绘图、导出、代码和契约镜像；减少手工重画/格式/字体/核对返工。
- **创新增益（15）**：图型选择规则与不推荐图型说明；编码（形状/线型冗余、类别策略、无面积/角度/双轴）；图注自动生成；PDF/SVG 确定性与字体嵌入检查；清洗动作与异常不静默。
- **可靠体验（10）**：离线、无随机、两次一致；长/宽表、缺列、中文、日期、类别过多、缺失异常重复、SQLite 均有专门处理与测试；失败/部分结果有 pending/uncertainty。
- **生态贡献（10）**：`SKILL.md`、规则词表、Schema、方法/契约文档、最小示例和自检脚本可直接复用。
- **GitHub（5）**：`GITHUB_URL.txt` 两行声明。

### 边界

未使用官方隐藏案例或基础 Agent 对照数据做线上运行；以上均为脚本生成的合成样例，不代表真实 UCI 数据结果、真实论文、真实报价/审批或平台正式评估。脚本不联网、不 OCR、不做领域专家统计/伦理审查；无法确认的统计假设/单位/来源进入 `uncertainty`/`pending_review`，不伪造评分、数据或引用。
