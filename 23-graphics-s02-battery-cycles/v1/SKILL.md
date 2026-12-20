---
name: "graphics-s02-battery-cycles-v1"
description: "读取电池测试 CSV 与 JSON 作图配置，识别充放电工步和有效循环阶段，按活性物质量及单位换算比容量，严格按配置计算循环编号、容量保持率基准、容量类型和库仑效率，生成 figure.svg（可另出 PNG 预览）和 result.json；数据缺失不补造、不插值、不虚报。"
---

# S02｜电池充放电与循环性能作图

## 用途与边界

输入是一份电池测试记录 CSV 和一份 JSON 作图配置。脚本从 CSV 识别充放电工步、有效循环和容量记录，按配置的活性物质量、容量单位、保持率基准、容量类型、库仑效率定义和目标图宽生成图稿与结果报告。

运行时入口在**提交包根目录**：

```text
plot_cycles.py <数据.csv> <要求.json> <输出目录>
```

在 Skill 被加载后，从包根目录执行：

```bash
python plot_cycles.py data.csv requirements.json outdir
```

输出目录包含：

- `figure.svg`：充放电与循环性能图稿；
- `figure.png`：可选的 PNG 预览（不作为必要输出）；
- `result.json`：平台统一结果字段、配置口径、逐循环计算值、缺失项和检查结果。

严格边界：

- 不进行未知材料识别、电化学机理分析或新的材料学结论。
- 不补造缺失测量值，不对缺失循环做插值或把缺失点当作 0；缺失循环在图中留空，并在 `result.json` 的 `missing`/`metrics.missing_cycles` 记录。
- 不擅自改变配置指定的循环编号、保持率基准、容量类型或库仑效率定义；无法唯一判断的工步或配置项保留在 `uncertainty`/`missing` 中。
- 不声称支持所有电池测试仪的私有原始格式；只处理题目约定的带列名 CSV 与 JSON 配置。

## 输入：CSV

脚本按 UTF-8（含 BOM）、GB18030 和 Latin-1 依次尝试读取 CSV，自动识别逗号、分号、制表符和竖线分隔符；首行必须是列名。支持的列名变体包括（不区分大小写、空格、下划线和常见单位后缀）：

- 循环列：`cycle`、`cycle_number`、`cycle_index`、`cycle_no`、`cyc`、`循环` 等。
- 工步列：`step`、`step_index`、`step_no`、`step_id`、`工步` 等。
- 工步类型列：`step_type`、`mode`、`type`、`state`、`charge_discharge`、`operation`、`工步类型` 等；值可为 `charge`/`discharge`/`CC`/`CV`/`rest` 及常见中文“充电”“放电”“静置”。
- 电流列：`current`、`current_mA`、`current_A`、`I`、`I/mA`、`电流`；根据单位换算为 mA。
- 容量列：通用水性容量 `capacity`、`capacity_mAh`、`capacity_Ah`、`specific_capacity`、`capacity_mAh_g` 等；也支持独立的 `charge_capacity`/`discharge_capacity` 及其单位变体。
- 电压列：`voltage`、`voltage_V`、`Ewe/V`、`potential`、`电压`。
- 时间列：`time`、`time_s`、`time_h`、`time_min`、`Time/s`、`时间` 等。

容量单位可由列名（如 `mAh`、`Ah`、`mAh/g`、`Ah/kg`、`mAh/mg`、`mAh/cm2`）或配置中的 `input_capacity_unit` 提供。脚本兼容“绝对容量 + 活性物质量换算比容量”和“已是比容量”的记录方式；若记录只有电流和时间而没有容量列，可在每个工步内用电流对时间积分得到容量。

无法识别的列或缺失的必要列会写入 `missing`，不会猜测列含义。

## 输入：requirements.json

支持字段及常见别名：

| 配置项 | 作用与取值 |
|---|---|
| `active_mass` / `active_material_mass` / `active_mass_mg` / `active_mass_g` 及 `active_mass_unit` / `mass_unit` | 活性物质量及单位（`mg`、`g`、`kg`、`ug`）；嵌套对象 `{"value": 5, "unit": "mg"}` 也支持 |
| `target_cycle` / `target_cycles` / `selected_cycle` / `representative_cycle` | 目标循环；支持整数、列表、`first`/`last`/`max` 以及 `cycle_3` 形式 |
| `retention_baseline` / `baseline_cycle` / `capacity_retention_baseline` | 容量保持率基准；支持 `first`/`initial`/`cycle_1`、`max`/`maximum`、`cycle_N` 或整数 |
| `capacity_type` / `capacity_metric` / `capacity_basis` | 采用容量：`charge`、`discharge`、`specific` 或 `average`；未指定时按 `discharge` |
| `coulombic_efficiency` / `ce_definition` / `coulombic_efficiency_definition` | 库仑效率定义：默认 `discharge_over_charge`（放电/充电×100%）；支持 `charge_over_discharge`（充电/放电×100%） |
| `output_capacity_unit` / `specific_capacity_unit` / `capacity_unit` | 输出容量单位；默认 `mAh/g`（`Ah/kg` 数值等价） |
| `figure_width` / `fig_width` / `width` / `target_width` | 目标图宽；可带 `in`/`cm`/`mm` 单位，默认 8 in |

也兼容嵌套配置（例如 `active_material.mass`、`retention.baseline`、`capacity.type`、`figure.width`）和配置中的 `title`/`sample_name`。

## 计算规则

1. **工步识别**：先使用显式类型列/工步文字；没有类型文字时，从已标记充放电行的电流符号推断正电流代表充电还是放电，再用电流符号补全其余行。静置/rest/OCV 工步不参与容量与库仑效率。若类型和电流都缺失，保留为不确定，不凭循环顺序硬造容量。
2. **有效循环阶段**：每个循环至少需要正的充电和放电容量才标记为有效。循环不完整时保留该循环的缺失标记，不插值、不把缺失容量填 0；循环编号沿用 CSV 的循环列（不擅自重编号）。
3. **单位换算**：
   - 绝对容量 `mAh`：比容量 = 容量(mAh) / 活性物质量(g)。
   - `Ah` → `×1000 mAh`；`Ah/kg` 与 `mAh/g` 数值等价；`Ah/g` 与 `mAh/mg` → `×1000 mAh/g`。
   - 已是 `mAh/g` 的记录不重复除以质量。
   - 每个工步取工步内累计容量最大值；同一循环的多个同类型工步（如 CC+CV）仅在容量在工步间重新起算时求和，否则取累计最大值。
   - 缺少容量列但存在电流和时间时，按工步内 `|I|×Δt` 积分得到 mAh，再按活性物质量换算比容量，并记录方法。
4. **库仑效率**：默认 `放电比容量 / 充电比容量 × 100%`；配置为 `charge_over_discharge` 时按 `充电比容量 / 放电比容量 × 100%`，分母为 0 或缺失时返回 `null` 并记录缺失，不补造。
5. **容量保持率**：`目标循环采用的容量 / 基准循环采用的容量 × 100%`；基准由配置的 `retention_baseline` 决定，目标由 `target_cycle` 决定。基准或目标缺失时报告 `null`，不替换为其他循环。
6. **图示口径**：
   - 左图：若数据有电压并存在目标循环记录，画该循环的充电/放电电压–比容量曲线；否则画选择的容量–循环曲线。
   - 右图：循环性能图，左 y 轴画配置选择的容量类型（同时以淡虚线给出另一容量类型作背景），右 y 轴画按配置定义计算的库仑效率；缺失循环留空断线。
   - 图中坐标单位和标注使用配置口径；`result.json` 同时给出逐循环数值、目标循环指标、基准和缺失列表。

## 结果文件

`result.json` 包含：

- `case_id`、`challenge_id`、`status`（`ok`/`partial`/`failed`）、`sources`；
- `metrics`：容量类型、库仑效率定义、基准循环、目标循环、目标容量/保持率/库仑效率、有效/总循环数、缺失循环、缺失单元格数、活性物质量与容量单位；
- `cycles`：逐循环的充电/放电容量、选择容量、库仑效率、容量保持率和缺失项；
- `figure`、`artifacts`、`checks`（SVG XML/尺寸与可选 PNG 实际文件检查）；
- `uncertainty`、`missing`、`warnings` 和配置的 `output_contract`（若有）。

`status=ok` 表示有效循环与目标/基准均可用且图稿成功生成；存在数据缺失但不影响图稿生成时为 `partial`，仍正常写出结果；无法读取输入或无法生成图稿时为 `failed` 且返回非零退出码。

## 示例与本地自检

`examples/minimal/cycles_raw.csv` 是一个带第 3 圈缺失放电记录的合成电池工步样例，`examples/minimal/requirements.json` 给出活性物质量 5 mg、目标循环 2、基准循环 1、放电容量和标准库仑效率定义：

```bash
python plot_cycles.py \
  examples/minimal/cycles_raw.csv \
  examples/minimal/requirements.json \
  /tmp/s02-minimal-out
```

本地自检：

```bash
python tests/self_check.py
```

自检会验证基础样例、缺失循环留空、清理后的干净样例和缺失 CSV 的失败路径；所有验证均基于自备合成数据，不代表组织方评分。

## 限制

- 只支持带列名 CSV；不解析仪器私有二进制文件或没有表头的文件。
- 只按题目定义的电荷容量/比容量语义作图，不进行倍率、温度、循环寿命模型拟合或新的电化学结论。
- 目标循环没有电压记录时会省略电压曲线而保留循环曲线，并写入 `uncertainty`，不会用其他循环代替。
- 透明/复杂排版的图像细节不属于本 Skill 的输出要求；`figure.svg` 是主要图稿，PNG 只是可选预览。
