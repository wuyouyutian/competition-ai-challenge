---
name: "xrd-figure-check-repair-v1"
description: "对约定双面板模板的 XRD 图稿包（figure.svg、figure.png、data.json、tools/svg2png.py）对照 data.json 检查并修复峰位标签、样品名称、PDF 标准卡片编号、图例颜色和坐标刻度等不一致，导出修复后的 figure.svg 与重新渲染的 figure.png，并写出逐项 issues.json 和 result.json；不修改实验曲线数据，不做晶体结构分析或未知物相识别。"
---

# XRD 图稿自查与修复

## 用途与边界

输入是约定双面板模板的 XRD 图稿包，包含：

- `figure.svg`：待检查的矢量图稿；
- `figure.png`：输入位图（仅用于说明原始包，不作为修复结果沿用）；
- `data.json`：样品、峰位、标准卡片、版面/坐标等权威数据；
- `tools/svg2png.py`：平台提供的 SVG→PNG 转换工具。

输出：

- `figure.svg`：只修复有数据依据的错误后的矢量图；
- `figure.png`：由修复后的 `figure.svg` 重新导出的位图；
- `issues.json`：逐项列出元素、问题、依据、实际值与修复；
- `result.json`：平台统一结果记录。

严格限制：

- 只处理约定的 XRD 双面板图稿模板，不扩展成任意科研图修复。
- 不修改实验曲线数据、路径几何、峰位在曲线上的数据位置；不改写 `data.json`。
- 不自动识别未知物相，不做晶体结构分析，不提出新的材料学结论。
- 每项修改必须能指向 `data.json` 中的样品/峰位/卡片/坐标值；无法唯一确认的元素保持原样，写入 `uncertainty`，不猜测。
- 没有对未实际调用的外部软件声称兼容；`result.json` 记录实际使用的渲染工具。

## 运行时入口

```text
fix_figure.py <图稿包目录> <输出目录>
```

在 Skill 被加载后执行：

```bash
python scripts/fix_figure.py <图稿包目录> <输出目录>
```

不要把输入包里的旧 `figure.png` 复制成结果；输出目录的 `figure.png` 必须由修复后的 `figure.svg` 重新渲染。

## 检查与修复顺序

1. **读取权威数据**：解析 `data.json` 中的样品（名称、标识、颜色、峰位、HKL/标注）、标准卡片（PDF/JCPDS 编号及峰位）、坐标刻度和版面元数据；兼容常见键名和别名。
2. **解析 SVG 语义**：保留原始 SVG 根属性、路径和图元；通过 `id`、`class`、`data-*`、图例色块和文字上下文建立元素与样品的对应关系。
3. **图例与样品名称**：对照 `data.json` 的样品名称和颜色修复图例文字、图例色块；如果名称与色块互相矛盾，只在能由元素标识、色块或完整置换顺序唯一确定预期样品时修改。曲线路径几何始终不改；只有曲线自身带有明确样品标识、且颜色可由数据唯一判定时才调整其描边颜色。
4. **峰位标签**：按样品标识/峰索引/角度匹配；对照 `data.json` 的峰位与 HKL，修正峰位数值和可确定的 HKL 标注。格式上保留原有小数位和前后缀，不把角度标签改写成另一种排版风格。
5. **PDF 标准卡片**：按元素样品关联、标准卡编号或顺序匹配标准卡片；修正 PDF/JCPDS 卡片编号，保留 `PDF#` 等前缀和原有文本前后缀。
6. **坐标刻度**：如果 `data.json` 给出明确的 `x_ticks`/`y_ticks` 且 SVG 中对应刻度数量一致，修正不一致的刻度文字；无法对应时保留原样并记录。
7. **写回并重新渲染**：写出修复后的 `figure.svg`；优先调用输入包的 `tools/svg2png.py`（依次尝试常见 CLI 形式），只有提供工具失败时才使用 ImageMagick 作为回退并在 `result.json`/`uncertainty` 中说明。
8. **自检**：输出 SVG 必须能被 XML 解析；输出 PNG 必须存在、非空且非空白；`issues.json` 与 `result.json` 必须可解析。出错时仍尽量写失败诊断，不伪造成 `ok`。

## 报告格式

`issues.json`：

```json
{
  "issues": [
    {
      "id": "issue-001",
      "type": "peak_label",
      "element": "peak-s1-1",
      "element_id": "peak-s1-1",
      "tag": "text",
      "problem": "peak label does not match data.json peak position/annotation",
      "expected": {"position": 25.3, "hkl": "(012)"},
      "actual": "2θ = 20.0° (012)",
      "fix": "set peak label to '2θ = 25.3° (012)'",
      "status": "fixed"
    }
  ],
  "items": [],
  "summary": {"total": 1, "fixed": 1, "by_type": {"peak_label": 1}}
}
```

每个问题都同时提供 `element`（优先使用元素或最近祖先的 `id`，没有时用 `xpath`）、`problem`（也写为 `issue`）、`expected`、`actual`、`fix`、`status`。`items` 是 `issues` 的别名；`summary` 汇总总数和按类型计数。

`result.json` 保持统一字段：`case_id`、`status`、`sources`、`uncertainty`、`missing`、`artifacts`、`output_contract`、`checks`、`issues_summary`，并记录实际渲染方式。`status` 只有在 SVG 可解析、PNG 已生成时才为 `ok`，否则为 `partial` 或 `failed`。

## 典型用法

```bash
python scripts/fix_figure.py examples/minimal /tmp/xrd-minimal-out
```

`examples/minimal/` 提供一个正向合成样例（含错误需要修复）和平台所需文件；本地自检：

```bash
python tests/self_check.py
```

## 判断原则

- 只改文字节点、图例色块和具有明确语义映射的描边属性；不重写 `<path d>`、不重新采样曲线、不修改轨迹点。
- 对 `data.json` 中没有的值、没有唯一映射的元素、或结构不符合约定模板的图稿，保留原样并写入 `uncertainty`；不把猜测当成修复。
- `figure.svg` 和 `figure.png` 必须来自同一份修复后的 SVG；不能保留旧 PNG。
- 运行时不读取凭证，不把账号、令牌或 API Key 写入任何输出或 `SUBMISSION.md`。
