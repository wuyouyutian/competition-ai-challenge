---
name: graphical-abstract-forge
description: 把论文摘要/正文材料解析成图形摘要的四要素（研究问题、方法路线、核心结果、结论）与 P1–P4 面板映射，逐实体、逐关系、逐数值记录 line+quote 来源，输出可编辑 SVG、PNG、PDF、panel_map.json 与严格自检报告。当用户要求"做一张图形摘要/Graphical Abstract"时调用。
---

# 图形摘要（v2：逐项来源闭环、严格几何校验、改标签重导出）

## 用途与边界

输入一段研究材料，输出：

- `panel_map.json`：四要素、P1–P4 面板、逐实体/关系/数值来源；
- 六层可编辑 `graphical_abstract.svg`；
- 300 dpi `graphical_abstract.png` 与矢量 `graphical_abstract.pdf`（若回退到 raster，结果明确标 `pdf_mode=raster`，不冒充矢量）；
- `result.json`（status、checks、sources、entities、relations、values、uncertainty、exports）；
- `render_meta.json`、`verify_report.md`。

不负责统计结论、实验设计、论文排版；不输出 PPTX（SVG 本身是合法可编辑源文件）。

## 输入

纯文本，可含 `研究问题：`、`方法路线：`、`核心结果：`、`结论：` 标签，也可无标签按关键词/关系词判定。首行 `图 N …` / `Figure N …` 作为标题。每行按 `。；;` 分句，逗号分句用于多分句归属；带显式标签的句子整句归该 role，无标签时按四要素词表打分。

## 输出与来源规则

- 面板固定 `P1–P4` 左到右，阅读顺序写入 `reading_order`。
- 每个面板、实体、关系、数值都有 `source{line,quote}`；`panel_map.json` 与 `result.sources`、`result.values` 逐项带 quote。
- 实体按 `(首次出现位置, 字典序)` 稳定排序；中文实体从名词后缀/显式关系主语提取，拉丁实体从 `[A-Za-z][A-Za-z0-9\-+/]{1,}` 提取；单位 token 不作为实体。
- 关系来自显式关系动词：结果效应（主语+提高/降低/升高/达到等+数值）以及递送/限制/抑制/激活/结合/促进/介导/靶向；不编造未出现的关系。
- 数值：结果带单位记 `ok` 并画；无单位记 `undetermined` 并写原因，**不画**；approach 参数记 `text_only`，只随文字展示。`undetermined` 与 `missing` 不因排版被删除。
- 缺哪个要素，该面板 `missing=true` 并在 `missing` 记 `element:<role>`；缺失面板只显示“材料未提供，不编造”。

## 渲染与编辑

- 六层固定：`layer-panels`、`layer-entities`、`layer-arrows`、`layer-labels`、`layer-legend`、`layer-annotations`；文字使用 `<text>`，不是整图位图。
- 画布 1200×700；面板宽度超出 1160 时按比例收缩，字号不低于 8 pt；坐标统一 `f"{v:.3f}"`，id 递增，属性顺序手写。
- 面板/实体/关系/数值/图例节点带 `data-source="L<line>"`；实体带 `data-entity-id`，数值带 `data-value`/`data-value-label`，关系带 `data-relation`。
- 图例逐值一条，注明「长度=数值；颜色=数值」。

## 主入口

```bash
python scripts/run_ga.py --case examples/case_full.json --out /tmp/ga-out
```

主入口一次产出 `panel_map.json`、SVG、PNG、PDF、`render_meta.json`、`result.json`、`verify_report.md`；单独解析：

```bash
python scripts/parse_ga.py examples/full.txt --out /tmp/panel_map.json --case-id full
```

## 自测与硬验证

```bash
python tests/autotest.py
python tests/coverage.py
python tests/determinism.py
python tests/e2e.py
python tests/check.py
python tests/negative_ga.py
python tests/edit_test.py
```

- 解析覆盖：4 份材料（含无标签多分句 `mixed_unlabeled`），实体/关系/数值逐项 line+quote 检查。
- 严格校验：每份 26 项，四份均 26/26、0 FAIL；`check.py` 要求 `pass > 0` 且关键能力 ID 全部触发。
- 几何校验从实际 SVG 重算：最小字号、文字框、图例 bbox、画布溢出；不再使用 `canvas_fit` 恒真检查。
- 跨进程：两个独立进程、两个干净目录跑 4 份材料，比较 `panel_map.json`、SVG、PNG、PDF 的完整 SHA-256；只声明跨进程，不声称跨机器。
- 负控：改一字节、错行号、错 quote、缺实体/关系 `data-source`、实际字号降到 6、raster 模式自报等，均必须 FAIL。
- 编辑测试：把结果标签 `68.4%` 改为 `68.4%EDITED` 后重新导出，SVG/PDF/PNG 同步变化（PNG 变更像素数记录在 `tests/edit_test_report.json`）。
- 导出检查：PNG 实际像素/DPI；PDF 打开/页数/字体嵌入/文本层；`pdf_mode` 明确记录，`raster` 不冒充 `vector`。

## 已知限制

- 关系抽取是显式动词规则，不替代完整语义解析；材料没有显式关系时不会生成关系。
- 面板固定四列横向；缩放按宽度，不按长文本动态重排。
- PDF 字体依赖环境字体；若 cairosvg/matplotlib 不可用，内置回退会生成 raster PDF，并在 `result.json.exports.pdf_mode` 与校验报告中明确标记。
- 只做合成回归材料，不代表组织方隐藏评测分数。
