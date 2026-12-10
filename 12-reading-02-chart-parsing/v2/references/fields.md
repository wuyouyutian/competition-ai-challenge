# result.json 字段定义

一次解析输出一个 JSON 对象。所有坐标保留原图单位：矢量链路是 PDF pt，位图链路是像素。

## 1. 顶层

| 字段 | 类型 | 含义 |
|---|---|---|
| `status` | string | `ok` / `partial` / `failed`。`partial` 表示有结果但存在缺口（缺刻度值、轴类型不明、PDF 回退等），`failed` 表示没有可用结果 |
| `renderer` | string | 实际走通的链路：`vector`（PDF 绘图指令）、`bitmap`（像素）、`bitmap-fallback`（PDF 含嵌入位图，已回退） |
| `fallback_reason` | string? | 仅在 `bitmap-fallback` 出现，写明回退原因，不静默降级 |
| `source_pdf` | string? | 回退时记录原始 PDF 文件名 |
| `file` | string | 输入文件名 |
| `size` / `size_pt` | [w, h] | 位图为像素，矢量为 PDF pt |
| `frame` | object | 轴框：`left/top/right/bottom` |
| `axes` | object | `x`、`left`、`right` 三轴 |
| `series` | array | 曲线列表 |
| `bars` | array | 柱列表（`kind=bar` 时） |
| `words` | array | 仅矢量链路：文字层词框（`text`、`bbox`、`x`、`y`），供 OCR 或单位解析使用 |
| `colors` | array | 仅位图链路：图中检出的系列颜色（十六进制） |

## 2. axes.x / axes.left / axes.right

| 字段 | 类型 | 含义 |
|---|---|---|
| `axis_type` | string | `linear` / `log` / `unknown`。`unknown` 表示刻度不足或冲突，不猜 |
| `basis` | string | 判定依据。线性轴给「相邻刻度差 […]、差值极差比」；对数轴给「相邻刻度比 […]、比值极差比、对数拟合残差 < 线性残差」 |
| `scale` | string | 与 `axis_type` 同值，保留旧字段名兼容 |
| `k` / `b` | float | 标定系数：`value = k * pos + b`；对数轴为 `log10(value) = k * pos + b` |
| `resid` | float | 归一化拟合残差 |
| `lin_resid` / `log_resid` | float? | 两种假设各自的残差，用于说明为什么选这个轴类型 |
| `ticks` | array | 该轴使用的刻度值 |
| `ticks_px` | array | 主刻度的位置；对数轴的次刻度已按刻度线长度剔除 |
| `count_detected` | int | 检测到的刻度数，与 `ticks` 不等时说明存在缺刻度 |

## 3. series[]（曲线）

| 字段 | 类型 | 含义 |
|---|---|---|
| `color` | string | 系列颜色（十六进制） |
| `axis` | string | 该曲线归属的 Y 轴：`left` 或 `right`；双 Y 按绘制顺序分配，需结合图例复核 |
| `n` | int | 点数 |
| `points` | [[x, y], …] | 数据坐标，已按轴标定换算 |
| `evidence` | [[x_px, y_px], …] | 与 `points` 一一对应的原图位置；矢量链路为 PDF pt，位图为像素 |
| `read_method` | [string, …] | 与 `points` 一一对应：`direct`（直接从绘图指令/标记读出）、`interp`（沿笔画逐列采样，点间为插值）、`estimate`（贴轴被遮挡或亚像素估计） |
| `clipped` | [x, …] | 落在轴线上、被轴线覆盖的点，已标 `estimate`，误差统计时应剔除 |

## 4. bars[]（柱）

| 字段 | 类型 | 含义 |
|---|---|---|
| `x` | float | 柱中心对应的分类坐标 |
| `value` | float | 柱顶对应的数值 |
| `err` | float? | 误差线半长（由顶帽位置换算）；无误差线为 `null` |
| `read_method` | string | 柱值读法，通常 `direct` |
| `err_method` | string? | 误差线读法，位图为 `estimate`（顶帽灰度质心），矢量为 `direct` |
| `evidence` | [x0, y0, x1, y1] | 柱/误差线的原图位置 |

## 5. 状态与不确定性

| 情形 | 输出 |
|---|---|
| 刻度值缺失或数量不匹配 | `axes.*.axis_type=unknown`，`status=partial` |
| 找不到轴框 | `status=failed`，`reason` 说明 |
| PDF 含嵌入位图 | `renderer=bitmap-fallback`，`fallback_reason` 说明，结果来自渲染后的位图 |
| 端点贴轴被遮挡 | 点保留在 `points`，`read_method=estimate` 且列入 `clipped` |

## 6. 误差口径（自测用）

- 相对误差 = `|解析 − 真值| / max(|真值|, 2% 轴跨度)`，避免近零值放大百分比；
- 像素误差 = 相对误差换算回图像像素（线性轴 `Δ/|k|`，对数轴 `Δlog10/|k|`）；
- 判失败阈值：位图链路任一比对点 > 3 px（≈0.5% 满量程）；矢量链路 > 1%（实测 0.0019%）。

## 7. elements（图面要素，可选）

| 字段 | 含义 |
|---|---|
| `legend.detected` / `count` / `entries` | 图例是否检出、条目数、每条含 `y` 与色块 bbox；不识别文字 |
| `panels.panels` / `vertical_spines` | 面板数与长轴框线位置；`(a)/(b)` 编号未识别 |
| `significance.detected` / `groups` | 显著性标记组；`groups[].count` 为该组 `*` 个数 |
| `scale_bar.detected` / `length_px` / `bbox` | 比例尺像素长度与位置；数值与单位未读 |

## 8. table_check（图-表比对，可选）

| 字段 | 含义 |
|---|---|
| `checked` | 参与比对的格数 |
| `conflicts[]` | 冲突项：`table_value`、`figure_value`、`delta` |
| `consistent` | 全部一致且至少比对过一格 |
| `status` | `ok` / `no_table_match` |

## 9. consistency（重复解析一致性，可选）

| 字段 | 含义 |
|---|---|
| `compared` | 比对点数 |
| `max_rel` / `mean_rel` | 两次运行的最大/平均相对差 |
| `pass` | 最大相对差 ≤2% |
| `renderer` | 两次运行使用的链路 |

## 10. 多面板与绑定（v2）

| 字段 | 含义 |
|---|---|
| `panels[].id` | 按阅读顺序编号 P1…Pn（左上→右下） |
| `panels[].bbox` | 面板轴框像素坐标 |
| 点/柱的 `panel_id` | 所属面板 |
| `binding.status` | `ok` 或 `undetermined` |
| `binding.basis` | 主票：`color+legend_order` / `duplicate_color` |
| `series[].value_status` | `undetermined` 时 `points` 为空，不输出数值 |
