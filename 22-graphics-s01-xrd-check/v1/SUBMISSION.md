# SUBMISSION（S01 / v1）

## 好任务

XRD 图稿交付中常见的错误并不在实验曲线本身，而在拼图、图例和标注：峰位标签标错、样品名称与曲线对应关系混淆、PDF 标准卡片编号写错、图例色块与曲线颜色不一致，或者坐标刻度与数据不符。这些错误只靠人工逐项比对容易漏掉，直接重绘又可能损坏原本正确的曲线和版面。

本题面向约定双面板 XRD 模板的图稿包：输入 `figure.svg`、`figure.png`、`data.json` 和 `tools/svg2png.py`，要求对照 `data.json` 找出问题，只修正有数据依据的错误，保留正确的曲线几何、数据位置和合规内容，并重新导出一致的 `figure.png`，同时提交逐项 `issues.json`。明确不处理未知物相识别、晶体结构分析、科学结论生成、任意科研图修复或实验曲线的重新采样。

## 好作品

### 入口与文件分工

- `SKILL.md`：说明运行时入口、输入输出、检查顺序、判断规则和能力边界。
- `scripts/fix_figure.py`：唯一运行时脚本：

```text
fix_figure.py <图稿包目录> <输出目录>
```

- `references/template_contract.md`：记录支持的 `data.json` 字段别名、SVG 语义元素约定、修复/不修复边界和渲染回退规则。
- `examples/minimal/`：自备的正向合成样例（含 `figure.svg`、`data.json`、`tools/svg2png.py`），用于本地自检；不包含二进制结果。
- `tests/self_check.py`：本地合成样例、幂等性、卡片互换和失败路径检查。
- `GITHUB_URL.txt`：提交目标与 `SKILL.md` 两行。

### 主要步骤

1. 解析 `data.json`，标准化样品（名称、标识、颜色、峰位、HKL、关联卡片）、PDF 标准卡片、坐标刻度和版面元数据；兼容题目声明范围内的样品数量和名称、峰位、刻度、卡片与单/双栏变化。
2. 解析 `figure.svg`，通过 `id`/`class`/`data-*`、图例色块和文字上下文建立元素与样品的对应关系；保留原始 XML 根属性、曲线路径和图元。
3. 只对能由 `data.json` 唯一确认的元素修复：
   - 图例文字和色块对照样品名称/颜色；
   - 峰位标签对照样品峰位和 HKL；
   - PDF 标准卡片编号对照关联标准；
   - 坐标刻度文字对照数据刻度列表；
   - 曲线仅在自身具有明确样品标识且颜色可由数据唯一判定时修正描边。
4. 写回 `figure.svg`，优先调用输入包的 `tools/svg2png.py` 重新生成 `figure.png`；提供工具不可用时才回退 ImageMagick，并在 `uncertainty`/`render` 标明。
5. 写出 `issues.json`（逐项 `element`、`problem`/`issue`、`expected`、`actual`、`fix`、`status`，以及 `summary`）和符合统一字段的 `result.json`；对无法唯一映射的元素不猜测，保留原样并记录不确定项。

### 可复用与保守性

- 不写死样例的样品名称、峰位、颜色、卡片编号或画布尺寸；从 `data.json` 读取并根据元素语义匹配。
- 不修改 `<path d>`/`<polyline points>` 等曲线几何，不修改 `data.json`，不改变坐标范围或布局。
- 无法确认的标签、卡片、图例或刻度保持原样，避免误报和误改。
- 所有报告中的实测渲染和检查结果来自实际输出文件；缺少 `data.json`、SVG 无法解析或 PNG 未生成时返回 `failed`/`partial`，不伪造 `ok`。

## 好效果

以下为本地自备合成样例的实际验证，不是组织方固定案例，也没有官方基准分数：

- 正向样例 `examples/minimal`：实际检出并修复 5 项，类型为 `sample_name`、`legend_color`、`peak_label`、`pdf_card`、`axis_tick`；`result.json` 为 `status=ok`，输出 `figure.svg` 可被 XML 解析，`figure.png` 由修复后的 SVG 通过样例 `tools/svg2png.py` 重新渲染（1350×540，非空白）。
- 曲线保持检查：修复前后 `curve-s1`/`curve-s2` 的 SVG `d` 属性完全一致；没有修改实验曲线几何。
- 幂等性检查：把修复后的 `figure.svg` 与原 `data.json` 再交给脚本，检出 0 个问题。
- 卡片互换检查：将两个有效 PDF 卡片编号互换后实际修复 2 项。
- 失败路径检查：缺少 `data.json` 时返回 `status=failed` 和非零退出码，没有生成虚假的 `ok` 报告。
- 本地渲染使用 `examples/minimal/tools/svg2png.py` 的 ImageMagick 调用；若换到提供工具可用的平台，脚本优先使用平台工具。EPS/矢量以外的任意图形修复、未知物相和晶体结构分析不在能力范围内。
