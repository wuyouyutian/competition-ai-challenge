# 约定模板与实现约定

本 Skill 面向“约定双面板模板”的 XRD 图稿包，而不是任意 SVG 编辑器。下面是脚本实际支持的输入约定、数据别名和保守判断边界。

## 输入包

```text
<图稿包目录>/
  figure.svg      待修复矢量图
  figure.png      输入位图（不当作结果）
  data.json       权威数据
  tools/svg2png.py SVG→PNG 转换工具
```

输出目录：

```text
<输出目录>/
  figure.svg
  figure.png
  issues.json
  result.json
```

## data.json 支持的结构

脚本先按常见容器定位样品，再解析字段；不会假定只有一个固定字段名。实际支持：

- 样品容器：`samples`、`patterns`、`curves`、`series`、`xrd_patterns`、`specimens`；也支持顶层样品列表或递归的对象结构。
- 样品字段：`id`/`sample_id`/`sampleId`/`code`/`key`、`name`/`sample_name`/`sampleName`/`label`/`sample_label`/`display_name`/`title`、`color`/`colour`/`line_color`/`lineColor`/`curve_color`/`stroke`。
- 峰位：`peaks`/`peak_positions`/`peakPositions`/`peak_list`/`positions`/`diffraction_peaks`/`annotations`/`peak_labels`、`peaks_deg`/`peaks_degs` 等；峰对象中的位置字段支持 `position`/`pos`/`two_theta`/`twoTheta`/`two_theta_deg`/`2theta`/`theta`/`angle`/`x`/`peak`/`value`，HKL 支持 `hkl`/`miller`/`miller_index`/`indices`/`plane`；也支持纯数字或字符串数组。
- 标准卡片：`standards`/`pdf_cards`/`cards`/`references`/`standard_cards`；卡片字段支持 `card`/`pdf_card`/`pdfCard`/`pdf_number`/`card_number`/`pdf_no`/`pdf`/`pdf_card_number`/`pdf_reference`/`reference`/`standard`/`pdf_card_no`/`card_id` 等。样品内的 `standard`/`pdf_card`/`card`/`pdf` 对象或字符串也会被识别为关联卡片。
- 样品—卡片关联：标准对象的 `sample`/`sample_id`/`sample_name`/`sample_ref`/`owner` 等字段；或样品自身携带的卡片对象；或标准卡片编号/名称的匹配。
- 坐标：`requirements`/`spec`/`expected` 或顶层/坐标对象中的 `x_ticks`/`xticks`/`xTicks`/`x_tick_labels`、`y_ticks`/`yticks`/`yTicks`。
- `output_contract`/`contract`/`outputContract`：原样写入 `result.json` 的 `output_contract` 并提升未知键到顶层。

如果 `data.json` 的字段命名不在上述集合内，脚本不会凭空推断；未确认的部分保留原 SVG 并写入 `result.json.uncertainty`。

## SVG 语义元素

优先使用 `id`、`class`、`data-role`、`data-sample`/`data-sample-id`、`data-curve`/`data-series`、`data-peak`/`data-peak-index`、`data-card`/`data-pdf`、`aria-label` 或祖先 `<g>` 的标识来确定元素属于哪个样品、峰或卡片。

- 曲线：具有至少 5 个坐标点、`fill` 为空/透明且有描边的 `path`/`polyline`；不会修改 `d` 或 `points` 属性。
- 图例：位于 `legend` 上下文、或文本旁有短色块/线段的元素；从最近的色块或颜色唯一匹配确定预期样品。
- 峰位标签：含 `2θ`/`2theta` 或角度数字的 `<text>`；按 `data-peak-index`、角度匹配或剩余顺序唯一分配。
- 标准卡片：含 `PDF`/`JCPDS`/`ICDD` 前缀的编号，或在 `card`/`pdf`/`standard` 上下文中的裸编号；保留前缀和文本前后缀。
- 坐标刻度：`tick`/`xtick`/`ytick`/`xaxis`/`yaxis` 上下文中的纯数字文本；只有数量与期望完全一致时才批量对照。

## 修复与不修复

会修复：

- 图例文字与预期样品名称不一致，且预期样品可由 `id`、色块或完整置换顺序唯一确定；
- 图例色块与预期样品 `color` 不一致；
- 峰位标签中的角度数字或 HKL 与 `data.json` 不一致；
- PDF 标准卡片编号与关联标准卡片不一致；
- 坐标刻度文字与 `data.json` 刻度列表不一致；
- 曲线自身带有明确样品标识时的颜色错配（仅限颜色可由数据唯一确认且属于明显换色）。

不会修复，也不会改动：

- 曲线的 `<path>`/`<polyline>` 几何、坐标位置、数据点顺序和峰位在曲线上的位置；
- 坐标轴范围、面板布局尺寸或任意未经 `data.json` 指定的视觉样式；
- 无法唯一映射的标签、图例、卡片或刻度；
- 输入 `data.json` 自身；也不改变输入包内的文件。

## 渲染

优先调用输入包的 `tools/svg2png.py`，依次尝试：

```text
python tools/svg2png.py input.svg output.png
python tools/svg2png.py --input input.svg --output output.png
python tools/svg2png.py input.svg --output output.png
python tools/svg2png.py --svg input.svg --png output.png
```

只有全部失败时才尝试 ImageMagick `convert`，并在 `result.json.render` 与 `uncertainty` 中显式标出回退来源；`figure.png` 始终由输出 `figure.svg` 生成，不复制旧位图。
