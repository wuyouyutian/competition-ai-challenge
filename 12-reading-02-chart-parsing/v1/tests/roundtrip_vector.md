# 矢量 PDF 回环比对（真值 → PDF → 绘图指令 → 数据）

| 项目 | 说明 |
|---|---|
| 输入 | make_figures.py 同时输出的 PDF（matplotlib PDF backend） |
| 解析 | scripts/pdf_reader.py：pypdf 读内容流，解析 m/l/c/re、颜色、线宽、cm 变换 |
| 文字 | pdftotext -bbox 取刻度词框；字体子集由文字层处理，不把字形当路径 |
| 坐标 | PDF pt，y 轴向上；与位图链路共用 axis_scale 标定 |
| 误差口径 | |Δ| / max(|真值|, 0.2% 轴跨度) |

## 一、解析状态

| 图 | renderer | status | 判定轴类型 | 真值轴类型 | 系列/柱数 |
|---|---|---|---|---|---|
| linear | vector | ok | left:linear | left:linear | 1/0 |
| logy | vector | ok | left:log | left:log | 1/0 |
| dual | vector | ok | left:linear, right:linear | left:linear, right:linear | 2/0 |
| bars | vector | ok | left:linear | left:linear | 0/5 |

## 二、误差

| 图 | 比对对象 | 最大相对误差 | 平均相对误差 |
|---|---|---|---|
| linear | 11 点 | 0.000000% | 0.000000% |
| logy | 11 点 | 0.001886% | 0.000291% |
| dual | 22 点 | 0.000000% | 0.000000% |
| bars | 5 根柱 | 0.000000% | 0.000000% |

## 三、结论

四图共 54 个比对点：最大相对误差 0.001886%，平均 0.000059%；renderer={'vector'}。

矢量链路没有栅格化误差，残差只来自 PDF 浮点与刻度标签定位；
与位图链路（最大 5.244%、最大 2.14 px）相比，同一批图上的误差低 2–3 个数量级。

## 四、限制

- 只验证自造的单面板 PDF；真实论文 PDF 的 cm 嵌套、裁剪路径与嵌入位图尚未覆盖。
- 双 Y 系列归属按绘制顺序（先左后右），真实图需结合图例复核。
- 若 PDF 内含位图，入口回退位图链路并在 renderer 标 `bitmap-fallback`。
