# SUBMISSION（S02 / v1）

## 好任务

电池循环测试的 CSV 记录经常来自不同测试仪：列名和单位不统一，充电/放电工步有显式标签也有只记录电流符号的，循环还可能缺少某个工步或某个容量。人工把这些数据换算成比容量、保持率和库仑效率时，容易把充放电方向、活性物质量单位或保持率基准算错；直接套用同一段作图代码，也会把缺失数据错误地补成点。

本题面向约定格式的电池测试 CSV 与 JSON 作图配置：读取技术要求中的活性物质量及单位、目标循环、保持率基准、容量类型、库仑效率定义和目标图宽，识别充放电工步与有效循环，按配置计算比容量、容量保持率和库仑效率，生成 `figure.svg`（可另生成 PNG 预览）和 `result.json`。不进行未知材料识别、电化学机理分析或新的材料学结论；不补造缺失测量值，也不把仪器私有格式当作通用输入。

## 好作品

### 入口与文件分工

- `SKILL.md`：说明运行时入口、CSV 列名和单位变体、配置字段、计算规则、图示口径和能力边界。
- 根目录 `plot_cycles.py`：唯一运行时入口，直接放在提交包根目录：

```text
plot_cycles.py <数据.csv> <要求.json> <输出目录>
```

- `references/calculation_contract.md`：记录列名识别、工步/循环判定、容量换算、库仑效率/保持率公式和缺失语义。
- `examples/minimal/`：自备的合成工步 CSV 与 JSON 配置，用于本地自检；不包含生成后的 SVG/PNG。
- `tests/self_check.py`：在临时目录运行基础样例、干净变体和缺失 CSV 失败路径。
- `requirements.txt`：Matplotlib/NumPy 与可选 PNG 的 Pillow 依赖。
- `GITHUB_URL.txt`：提交目标与 `SKILL.md` 两行。

### 主要步骤与判断规则

1. **读取与归一化**：兼容 UTF-8（含 BOM）、GB18030、Latin-1；自动识别逗号/分号/制表符/竖线；按列名变体识别循环、工步、类型、电流、容量、电压、时间列。
2. **工步识别**：优先使用类型文字；缺失时从已标记行的电流符号推断正负电流约定，补全未标记行；静置/rest 不参与容量和效率。只有在没有循环列时才用充放电转换回退分段，有循环列时不改写循环编号。
3. **容量与单位换算**：绝对容量 mAh/Ah 除以活性物质量（mg/g/kg/ug 统一到 g）得到 mAh/g；识别已是 mAh/g、Ah/kg 或 mAh/mg 的记录；没有容量列时可用电流–时间积分回退。多个 CC/CV 工步按是否重新起算容量决定求和或取最大值。
4. **有效循环与缺失**：一个循环必须同时有正充电容量和正放电容量才标记有效；缺失工步/容量保留为 `null`、`valid=false` 并在图中留空，不插值、不补 0。缺失循环、缺失目标或基准写入 `missing` 与 `uncertainty`。
5. **配置口径**：`capacity_type` 控制循环容量和保持率采用的充电/放电容量；`retention_baseline` 控制保持率基准；`coulombic_efficiency` 控制库仑效率公式；`target_cycle` 控制目标循环和左图电压曲线；`figure_width` 控制图宽。基准或目标缺失时返回 `null` 并记录，不替换其他循环。
6. **图稿**：左图优先画目标循环的充电/放电电压–比容量曲线；没有电压/容量记录时改画容量–循环曲线。右图画所选容量（左 y 轴）和库仑效率（右 y 轴），缺失循环断线；图注给出基准、目标保持率和目标 CE。
7. **报告**：`result.json` 写入 `case_id`、`status`、`challenge_id`、`sources`、`metrics`、逐循环 `cycles`、`figure`/`artifacts`/`checks`、`uncertainty`/`missing`/`warnings` 与 `output_contract`；SVG/PNG 的存在性、XML 和尺寸来自实际输出文件。

### 复用方式

脚本不写死样例的循环数、活性物质量、峰位/容量值或列名；配置和 CSV 通过别名/单位识别接入新案例。没有匹配到所需列、目标或基准时，保留缺失标记而不是猜测。

## 好效果

以下为本地自备合成样例的实际验证，不是组织方固定数据或官方评分。公开 Wenyon 数据集在本环境因缺少 Vouch 会话无法拉取，因此使用了按题面字段自建的样例。

- 基础样例 `examples/minimal/cycles_raw.csv`：5 个循环的工步记录，其中第 3 圈只有充电工步；脚本返回 `partial`，`metrics.missing_cycles=[3]`，目标循环 2 的放电比容量为 470 mAh/g、相对第 1 圈（460 mAh/g）保持率 102.17%、库仑效率 95.92%；第 3 圈放电容量、CE 和保持率均为 `null`，没有被插值或填 0。`figure.svg` 可解析，`figure.png` 为可选预览。
- 干净变体（移除第 3 圈，使用嵌套 `active_material_mass`、充电容量、`charge_over_discharge` 和 `baseline=max`）：返回 `ok`，目标为最后一个循环 5，基准为循环 1，目标充电容量 440 mAh/g，保持率 88.0%，库仑效率 115.79%。
- 其他实际跑通的变体：无容量列但含电流/时间的工步积分；独立 `charge_capacity_mAh`/`discharge_capacity_mAh` 列；嵌套质量配置与 mm 图宽。
- 失败路径：缺失 CSV 时返回 `status=failed` 且非零退出码，不生成虚假 `ok`。
- 本地运行 `python tests/self_check.py` 通过；自检使用合成数据，不声称官方分数或未运行过的外部软件验证。
