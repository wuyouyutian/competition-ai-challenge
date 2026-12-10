---
name: figure-reader
description: 解析科研图表并输出可复核的结构化数据。PDF 优先读矢量绘图指令（无栅格误差），位图走轴检测与像素标定；支持线性/对数/双 Y 轴、曲线、柱形、误差线，刻度文字用模板匹配识别小数、科学计数与单位前缀。用于回答"这张图里每个点的数值是多少、轴是什么类型、依据在哪"。
---

# 科研图表解析（figure-reader）

## 1. 用途

把一张科研图表读成可复核的结构化数据，而不是一段像总结的文字：

- 轴：类型（线性/对数/双 Y）、刻度起点与间隔、轴名与单位、判定依据；
- 数据：曲线数据点、柱值、误差线、显著性标记所在位置；
- 证据：每个数值对应的原图位置（PDF pt 或像素），可回到图上复核。

适用：折线图、散点图、柱状图、带误差线的统计图、单面板 PDF 图。不适用：显微图像、
无刻度的示意图、需要识别物质组成的光谱定性。

## 2. 触发

Agent 在以下情形调用本技能：

- 用户给出一张图（PDF/PNG/JPG）并要求读数、复现数据、核对趋势；
- 需要判断坐标轴是线性还是对数、是否双 Y；
- 需要把图导出成 CSV/JSON 以便再分析；
- 需要核对"图里的结论是否有数据支撑"。

不触发：纯文字问答、只需要图注翻译、没有数值坐标的示意图。

## 3. 输入契约

运行输入：

| 输入 | 必需 | 说明 |
|---|---|---|
| 图像文件 | 是 | `.pdf` / `.png` / `.jpg` / `.tif`；PDF 优先走矢量链路 |
| `ticks.json` | 是 | 刻度值：`{"x":[…], "y_left":[…], "y_right":[…], "kind":"line"|"bar"}` |
| `dpi` | 否 | 位图渲染/回退时的分辨率，默认 150 |

刻度值来源：平台 `ocr-tool` 的识别结果，或图注/正文给出的刻度；本技能不臆造刻度。
拿不到刻度值时返回 `status=partial`、`axis_type=unknown`，不用像素位置反推数值。

## 4. 输出契约

输出一个 JSON 对象（详见 `references/fields.md`），必须含：

| 字段 | 说明 |
|---|---|
| `status` | `ok` / `partial` / `failed` |
| `renderer` | `vector` / `bitmap` / `bitmap-fallback` |
| `fallback_reason` | 仅回退时出现，写明原因 |
| `frame` | 轴框坐标 |
| `axes.*.axis_type` + `basis` | 轴类型与判定依据（刻度差/比、极差比、拟合残差） |
| `axes.*.ticks` / `ticks_px` | 刻度值与主刻度位置 |
| `series[].points` / `evidence` / `read_method` | 数据点、原图位置、读法（direct/interp/estimate） |
| `bars[].value` / `err` / `evidence` | 柱值、误差线半长、原图位置 |
| `elements` | 图面要素：`legend`、`panels`、`significance`、`scale_bar`（需 `--elements`） |
| `table_check` | 图-表比对：`checked`、`conflicts`、`consistent`（需 `--table`） |
| `consistency` | 重复解析一致性：`max_rel`、`mean_rel`、`pass`（需 `--consistency`） |
| `panels[]` | 多面板：`id`（按阅读顺序 P1…）、`bbox`、`status`；每个点与柱子带 `panel_id` |
| `binding` | 图例绑定：`status`（ok/undetermined）、`basis`、`reason` |
| `series[].value_status` | 同色多系列无法区分时置 `undetermined`，`points` 为空 |

`result.json` 还须回填 `case_id` 与平台 `output_contract` 的全部字段；本技能只负责图表解析
部分，案例级字段由 case runner 汇总。

## 5. 三条链的分派规则

| 输入 | 判定 | 链路 |
|---|---|---|
| `.pdf` 且内容流含路径、无 `/Image` XObject | 纯矢量 | `vector`：pypdf 解析 `m/l/c/re/h`、颜色、线宽、`cm`，文字用 `pdftotext -bbox` |
| `.pdf` 含 `/Image` XObject | 图是位图 | `bitmap-fallback`：`pdftoppm` 渲染后走位图，`fallback_reason` 说明 |
| `.pdf` 矢量解析失败（无轴框） | 不可用矢量 | `bitmap-fallback`，原因写入 |
| `.png` / `.jpg` / `.tif` | 位图 | `bitmap`：灰度长直线找轴框，轴外窄带按长度分主/次刻度，颜色分离系列 |

两条链共用同一套标定与误差口径，`renderer` 字段说明结果来自哪条链。

## 6. 方法要点

1. **轴类型**：用刻度像素与刻度值分别做线性/对数拟合，比较归一化残差；同时检查相邻刻度差
   或比值是否稳定，作为可读的判定依据。残差接近或刻度不足时输出 `unknown`。
2. **主刻度**：对数轴的次刻度会混入，按刻度线长度（矢量）或外侧窄带长度（位图）剔除。
3. **曲线**：按颜色分离；位图逐列取中位行，矢量直接取路径顶点。
4. **柱与误差线**：柱顶取两侧列避开误差线；顶帽用灰度质心取亚像素位置。
5. **贴轴点**：落在轴线上的端点被轴线遮挡，标 `estimate` 并列入 `clipped`，不计入误差统计。
6. **图面要素**：图例按「同色小色块 + 右侧文字 + 左缘对齐」检测；面板数按长轴框线计；
   显著性标记用 `*` 字模匹配并合并成组；比例尺找图内孤立水平粗线并给出像素长度。
7. **图-表比对**：读原始 CSV，逐格与图上的柱值/曲线值比对，冲突单独列出，不用表覆盖图。
8. **一致性**：同一输入重复解析两次逐点比较；另做 150 dpi 与放大 4/3 两档敏感性检查。

## 7. 误差口径

自测（四张已知真值的自造图）：

| 链路 | 比对点 | 最大相对误差 | 平均相对误差 | 最大像素误差 |
|---|---|---|---|---|
| 矢量 PDF | 54 | **0.0019%** | 0.00006% | — |
| 位图 | 53 | 5.244% | 0.678% | 2.14 px |

- 相对误差 = `|解析 − 真值| / max(|真值|, 2% 轴跨度)`，避免近零值放大百分比；
- 位图另有像素误差，用于识别"1 px 量化"造成的百分比放大；
- 判失败：位图 > 3 px（≈0.5% 满量程），矢量 > 1%。

## 8. 已知限制

| 情形 | 行为 / 影响 |
|---|---|
| 刻度值缺失 | `status=partial`、`axis_type=unknown`，不猜数值 |
| 9 pt 以下小字 | 模板 OCR 识别率 38%；11 pt 62%，14 pt 96%。真实 300 dpi 图刻度通常 ≥20 px |
| 中文轴名/单位 | 未做中文字模，走平台 `ocr-tool`；本技能只解析 ASCII 数字与单位前缀 |
| PDF 含嵌入位图 | 回退位图链路，`renderer=bitmap-fallback`，精度按位图口径 |
| 双 Y 系列归属 | 按绘制顺序（先左后右），真实图需结合图例复核 |
| 多面板 / 子图 | 未拆分面板；整图只按一个轴框解析 |
| 旋转刻度、反色、粘连字符 | 未覆盖 |
| 真实论文 PDF 的嵌套 `cm`、裁剪路径 | 未覆盖；自造图只验证了平移型 `cm` |
| 图例文字 | 只检测色块与文字排布，不识别图例标签，因此不建立「图例标签→系列」映射；曲线穿过文字区时可能多检 |
| 同色多系列 | 位图链路暂不能按线型拆分同色多线，已加 undetermined 保护，避免输出错数 |
| 多面板 | 只支持共享边框或规则网格；不等宽面板、嵌入小图未覆盖 |
| 子图编号 | 面板数按轴框计；`(a)/(b)` 等编号文字未做识别 |
| 比例尺数值 | 只给像素长度；`10 μm` 这类数值与单位需 OCR 接入 |

## 9. 自测与示例

```bash
FIG_DIR=./figures python tests/make_figures.py       # 生成四张图（PNG+PDF）与真值
FIG_DIR=./figures python tests/roundtrip.py          # 位图回环，写 tests/roundtrip.md
FIG_DIR=./figures python tests/roundtrip_vector.py   # 矢量回环，写 tests/roundtrip_vector.md
python tests/ocr_eval.py                             # 刻度识别率，写 tests/ocr.md
python scripts/read_chart.py linear.pdf --ticks examples/ticks.json
python scripts/analyze.py figure.png --ticks ticks.json --table data.csv --elements --consistency
```

最小调用示例见 `examples/README.md`，示意输出见 `examples/example_output.json`（已标明为示例）。

## 10. 目录

```
SKILL.md                 本文件
references/fields.md     result.json 字段定义
scripts/read_chart.py    统一入口，按输入分派
scripts/pdf_reader.py    矢量链路
scripts/figure_reader.py 位图链路：轴检测、标定、曲线/柱/误差线
scripts/tick_ocr.py      刻度标签模板识别
scripts/elements.py      图例/面板/显著性/比例尺检测
scripts/table_check.py   图-表一致性
scripts/consistency.py   重复解析一致性
scripts/analyze.py       完整入口（数值+要素+表+一致性）
examples/                最小调用示例（含示意输出）
tests/                   四张自造图的回环与 OCR 评测
```
