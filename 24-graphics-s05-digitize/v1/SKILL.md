---
name: "graphics-s05-curve-digitize-v1"
description: "从二维折线图或竖棒图 PNG/JPG 与配套 meta.json 恢复可辨认的曲线/竖棒数据，输出固定表头 series,x,y 的 data.csv、文字为可编辑 <text> 且数据对象为 <path>/<polyline>/<rect> 的真矢量 figure.svg，以及记录坐标标定、提取和检查信息的 result.json；不嵌入原始位图、不补造不可见数据。"
---

# S05｜曲线图片的数据恢复与可编辑重绘

## 用途与边界

输入是一张二维折线图或竖棒图图片（PNG/JPG）和一份配套的 `meta.json`。脚本结合 `meta.json` 的坐标刻度、轴类型、轴名称、系列名称/颜色/图表类型完成像素到数值的标定，按颜色和空间位置分离系列，恢复可辨认的数据点，并重绘成可编辑的 SVG 和 CSV。

运行时入口在**提交包根目录**：

```text
digitize.py <图片> <meta.json> <输出目录>
```

在包根目录执行：

```bash
python digitize.py image.png meta.json outdir
```

输出目录包含：

- `data.csv`：固定表头 `series,x,y`，长表格式；
- `figure.svg`：可编辑矢量重绘图，文字使用 `<text>`，曲线使用 `<path>`/`<polyline>`，竖棒使用 `<rect>`；
- `result.json`：平台统一结果字段、标定参数、系列摘要、缺失/不确定信息与输出检查。

严格边界：

- 恢复的是图片中视觉上能够辨认的曲线/竖棒数据，是对原图的估读，不等于找回原始测量记录。
- 不将原 PNG/JPG 位图整体或局部嵌入 SVG 冒充矢量；`figure.svg` 中不允许出现 `<image>` 或 base64 图像数据。
- 不扩展到自然照片、概念插画或复杂工程图纸；不进行 OCR 文字识别或任意曲线拟合建模。
- 不凭空补造图例遮挡、裁切或空白区域中的数据；缺失区间保留为断线/缺失记录。
- 只处理题目声明的二维折线图或竖棒图；横轴按线性轴处理，纵轴支持线性、对数，或按坐标框高度比例表示。

## 输入：图片与 meta.json

### 图片

接受 PNG/JPG（以及 Pillow 可读取的其他常规栅格图）并与白色背景合成透明通道。脚本根据 `meta.json` 的 `plot_box`/`plot_bbox`/`plot_area` 或图片中可见的长坐标轴线确定绘图区，并在绘图区内提取数据；图例区域优先使用 `legend_box`/`legend_bbox`，缺失时尝试保守检测并排除短色块簇。

### meta.json 字段

脚本对字段名做归一化（忽略大小写、空格、下划线和连字符），支持常见别名和嵌套写法：

- **绘图区**：`plot_box`、`plot_bbox`、`plot_area`、`axes_box`、`chart_area`、`roi`；可为 `[left, top, right, bottom]`、`{left, top, right, bottom}`、`{x, y, width, height}`，也支持归一化 `[0,1]` 坐标。
- **图例**：`legend_box`、`legend_bbox`、`legend_area`、`legend` 下的 `bbox`。
- **横轴 / 纵轴**：`x_axis`/`y_axis`（或 `axes.x`/`axes.y`、`x`/`y`）以及 `x_...`/`y_...` 顶层键：
  - `label`/`name`/`title`（轴名称）；
  - `scale`/`scale_type`/`axis_type`/`type`：`linear`、`log`/`log10`、`height_fraction`/`frame_fraction`/`proportional`/`height_ratio`；
  - `ticks`/`major_ticks`/`tick_values` 加可选 `tick_pixels`/`tick_positions`/`pixels`，或刻度条目 `{"value": ..., "pixel": ...}` / `[value, pixel]`（也兼容 `[pixel, value]` 并会自动根据单调性和图框位置判定方向）；
  - `limits`/`range`/`min`/`max`、`lim`；可选 `pixel_limits`/`pixel_min`/`pixel_max`。
- **系列**：`series`/`data_series`/`curves`/`lines`/`bars`（列表或名称到样式映射），每项包含 `name`/`label`、`color`/`colour`/`hex`/`stroke`、`chart_type`/`type`/`kind`/`plot_type`（`line` 或 `bar`）及可选 `line_width`/`linestyle`。
- **其他**：`title`/`figure_title`/`chart_title`、`case_id`/`id`。

如果 `meta.json` 只给刻度数值而没有像素位置，脚本会将首末刻度映射到绘图区边界（并在 `result.json` 标记这是近似）；没有任何可用刻度/范围时退回坐标框比例并记录不确定性。没有 `plot_box` 时会尝试从图片的深色长轴线检测绘图区。

## 主要步骤与判断规则

1. **读取与校验**：读取 meta 和图片，统一图像方向、透明通道和 RGB；校验必需字段；无法读取或没有系列时返回 `failed`。
2. **绘图区与图例**：优先使用 meta 的绘图区/图例框；否则检测长轴线作为图框；图例框和检测到的图例色块区域不参与数据提取。
3. **坐标标定**：
   - 有像素刻度和数值刻度时，用最小二乘拟合 `value = a·pixel + b`；对数轴拟合 `log10(value) = a·pixel + b`。
   - 有轴范围和绘图区时，将范围端点映射到图框边界（x 左→右，y 下→上；对数轴取 log10）。
   - 仅有刻度数值时按首末刻度映射到图框，并记录近似警告。
   - `height_fraction` 轴按坐标框高度比例换算：默认底边为 0、顶边为 1；如果 meta 给出显式范围/刻度则按显式范围标定。
   - 每条坐标轴在 `result.json` 中记录 `scale`、`method`、`slope`、`intercept`、拟合残差和刻度对。
4. **颜色分离**：将系列颜色解析为 RGB；对绘图区内像素按“颜色距离或颜色到背景的抗锯齿混合残差”匹配最近系列，排除背景、图框、坐标轴和图例。颜色接近的系列会给出警告/不确定性，无法归属的像素不强行分配。
5. **折线数据提取**：按 x 像素列取对应系列掩膜的中心线 y；遇到多簇像素时按前一点连续性选择簇；真实空白/遮挡间隙断开为多个线段，不跨空白插值。输出 `series,x,y`，保留线段顺序和缺失区间。
6. **竖棒数据提取**：对每个竖棒系列做连通域分析，按列顶/底轮廓拆分相邻棒，取棒矩形中心为 x、棒顶为 y；保留原棒宽用于重绘；过滤太小的噪点。
7. **SVG 重绘**：使用纯 XML 写出 SVG：
   - 文字全部为 `<text>`（轴标签、刻度、标题、图例），不转曲；
   - 折线数据为 `<path>`（或可兼容的 `<polyline>`），竖棒为 `<rect>`；
   - 不写入 `<image>`、base64 或原始位图；
   - 坐标框、刻度、轴名称、范围、颜色、图例和柱宽根据标定与配置对应。
8. **结果检查**：重新解析 `data.csv` 与 `figure.svg`，检查表头、XML 合法性、文本元素数、数据矢量对象数、`<image>` 数和 base64 命中，并写入 `result.json`。

## 结果文件说明

- `data.csv`：固定表头 `series,x,y`；每行是一个恢复点/竖棒；`series` 名称来自 meta，保持顺序。
- `figure.svg`：真矢量重绘，`checks` 中记录实际 `text`、`path`、`polyline`、`rect` 和 `image` 计数。
- `result.json`：
  - `case_id`、`challenge_id`、`status`（`ok`/`partial`/`failed`）、`sources`；
  - `plot_box`、`legend_box`、`calibration.x/y`；
  - `series`（名称、颜色、图表类型、方法、点数、线段数/竖棒数、数值范围）；
  - `summary`、`figure`、`artifacts`、`checks`；
  - `uncertainty`、`missing`、`warnings` 和 meta 的 `output_contract`（若有）。

`status=ok` 表示标定有效、所有系列都有数据且 SVG 检查通过；`partial` 表示有缺失系列/较弱标定但仍生成输出；`failed` 表示无法读取输入或无法提取/重绘，返回非零退出码。

## 示例与本地自检

包内不存放二进制测试图片。`tests/self_check.py` 在临时目录生成已知真值的合成 PNG/JPG 并运行脚本，覆盖：

- 线性多系列折线图（3 个交叉颜色系列、图例框）和 PNG/JPG；
- 对数 y 轴；
- 坐标框高度比例 y 轴；
- 分组竖棒图（2 个颜色系列）；
- 真实断线间隙保持；
- 缺少 plot_box 时的图框检测回退；
- 缺失输入失败路径；
- CSV 表头、刻度像素→数值误差、SVG 无 `<image>`/base64、文字 `<text>`、数据对象 `<path>`/`<rect>`。

运行：

```bash
python tests/self_check.py
```

所有自检均使用自备合成数据，不代表组织方公开数据或官方评分。

## 已知限制

- 依赖 meta 或图像中可辨认的坐标轴/刻度；没有刻度像素信息时按边界映射只能是近似。
- 图例位于绘图区且 meta 未给图例框时，自动图例检测是保守启发式，可能误伤极短的曲线段，详见 `uncertainty`。
- 两条系列颜色几乎相同、或同一颜色多条曲线时无法可靠区分；会被标记为警告/缺失。
- 竖棒图按常见竖直柱处理；复杂堆叠/三维/横向棒图不在可靠支持范围。
- 图片被裁切、文字/水印覆盖曲线或线条透明度过低时，被遮挡部分不会被臆造。
