# S02 计算与输入契约

本文件记录 `plot_cycles.py` 的实际判定规则，便于审阅和复核；运行时不需要读取本文件。

## 列名与单位

脚本先把列名做 Unicode NFKC、大小写归一化和标点剥离，按“精确名 → 前缀/包含关键词”的顺序识别以下角色：

- 循环：`cycle`、`cycle_number`/`cycle_index`/`cycle_no`/`cyc`、`循环`；
- 工步：`step`/`step_index`/`step_no`/`step_id`；
- 类型：`step_type`/`mode`/`type`/`state`/`charge_discharge`/`工步类型`；
- 电流：`current`/`current_mA`/`current_A`/`I`/`I/mA`/`电流`；
- 容量：`capacity`/`capacity_mAh`/`capacity_Ah`/`specific_capacity`/`capacity_mAh_g`，以及独立的 `charge_capacity`/`discharge_capacity` 系列；
- 电压：`voltage`/`voltage_V`/`Ewe/V`/`potential`；
- 时间：`time`/`time_s`/`time_h`/`time_min`/`Time/s`/`时间`。

容量列名中的单位优先于配置中的 `input_capacity_unit`，其次使用 `input_capacity_unit`，最后才使用 `output_capacity_unit` 或按是否有活性物质量作保守假设；所有假设都写入 `uncertainty`/`warnings`。

## 工步与循环

1. 显式工步类型先判定 `charge`、`discharge`、`rest`；`discharge` 在 `charge` 之前匹配，避免子串误判。
2. 没有显式类型的行由电流符号补全。正/负电流的约定优先读取配置中的 `charge_current_sign`/`current_sign_convention`，否则从已经有明确类型的行推断；若完全无法推断，默认正电流为充电并在 `uncertainty` 留痕。
3. 同一循环、同一工步内如果有部分行有类型，使用该工步的多数类型补全其余行。
4. 没有循环列时，才根据“放电结束转入下一次充电”或工步号回退分段推断循环编号；有循环列时严格沿用列值，不改写循环编号。
5. 有效循环必须同时具有正值的充电容量和放电容量；不完整循环保留在 `cycles` 中，`valid=false`，缺失容量为 `null`，图中留空。

## 容量与效率公式

设活性物质量 $m$ 的单位为 g，记录容量为 $Q$：

- 绝对容量 `mAh`：$C_{\text{spec}} = Q(\mathrm{mAh}) / m(\mathrm{g})$；
- `Ah`：先 $Q \times 1000$ 得 mAh，再除 $m$；
- `Ah/kg` 与 `mAh/g` 数值相同；`Ah/g`、`mAh/mg` 乘 1000 转为 `mAh/g`；
- `mAh/cm²` 是面容量，若没有电极面积则不做质量换算，并记录限制；
- 每个工步取工步内绝对累计容量最大值；若同一循环有多个同类型工步且每个工步从近零重新起算（典型 CC+CV），将各工步容量相加；若容量跨工步持续累计，则取整体最大值；
- 电流–时间积分回退：$\Delta Q = \sum |I_{\mathrm{mA}}| \Delta t_{\mathrm{h}}$（mAh）。

库仑效率默认：

$$
\mathrm{CE} = \frac{Q_{\mathrm{discharge}}}{Q_{\mathrm{charge}}} \times 100\%
$$

配置为 `charge_over_discharge` 时反向计算；分母为零或缺失时结果为 `null`。

容量保持率：

$$
R_n = \frac{Q_{\mathrm{selected},n}}{Q_{\mathrm{selected},\mathrm{baseline}}} \times 100\%
$$

其中 `baseline` 由 `retention_baseline` 指定，`selected` 由 `capacity_type` 指定；目标循环由 `target_cycle` 指定。基准或目标缺失时结果为空，不替换成其他循环。

## 图稿

- `figure.svg` 使用 Matplotlib Agg 后端生成；目标宽度取自 `figure_width`（默认 8 in），高度约为宽度的 0.46 倍；
- 左图优先画目标循环的充电/放电电压–比容量曲线；没有电压/容量记录时改为画所选容量–循环曲线；
- 右图为所选容量（左 y 轴）与库仑效率（右 y 轴）随循环变化，缺失循环为断开的空段；
- 图中轴标签包含容量单位和 `Coulombic efficiency (%)`；`result.json` 保存同样的数值口径和来源字段。

## 缺失和失败语义

- 缺失单元格、缺失循环、缺少目标/基准循环写入 `missing`/`metrics.missing_cycles`；
- 有效循环存在但部分循环缺失时 `status=partial`，仍写出图稿，返回码为 0；
- 无法读取 CSV/JSON、没有可识别容量/电流列、没有任何有效循环或图稿生成失败时 `status=failed`，返回非零码；
- 不进行插值、不填补缺失测量值、不把缺失点画成 0。
