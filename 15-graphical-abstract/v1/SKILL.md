---
name: graphical-abstract-forge
description: 把论文摘要/正文材料解析成图形摘要的四要素（研究问题、方法路线、核心结果、结论）与 3–4 个面板映射，保留逐字证据与数值来源，输出 panel_map.json。当用户要求"做一张图形摘要/Graphical Abstract"时调用。
---

# 图形摘要（v1：四要素解析、面板映射、确定性渲染与自检）

## 用途与边界

输入一段研究材料，输出 `panel_map.json`、六层 SVG、300 dpi PNG 与矢量 PDF，以及 `result.json`（status、sources、uncertainty、change_records）和逐项自检报告。

不负责：统计结论、实验设计、论文排版。

## 输入

纯文本，可含 `研究问题：`、`方法路线：`、`核心结果：`、`结论：` 等标签，也可无标签由关键词判定。首行 `图 N …` 作为标题。

## 输出

`panel_map.json`，字段见 `references/panel_map.md`。面板固定 P1–P4 左到右，阅读顺序写入 `reading_order`。

## 规则

- **四要素**：按关键词判定，每行按 `。；` 分句，每个 role 只取首个匹配句；标题行跳过。
- **不编造**：缺哪个要素，该面板 `missing=true`，并在 `missing` 记 `element:<role>`。
- **数值**：带单位记 `ok`；无单位记 `undetermined` 并写原因，不画；数值必须能在原文逐字找到。
- **确定性**：实体按 `(首次出现位置, 字典序)` 排序，面板 id 与顺序固定，输出 JSON 用 `sort_keys=True`。

## 渲染与确定性

- 六层：`layer-panels`、`layer-entities`、`layer-arrows`、`layer-labels`、`layer-legend`、`layer-annotations`。
- 坐标统一 `f"{v:.3f}"`；id 用递增计数器（`panel-1`、`value-1`、`legend-1`），属性顺序手写，输出不经过 set 或 `dict.values()`。
- 画布 1200×700；面板总宽超界时按比例收缩，字号不随缩放低于 8 pt，缩放系数写入 `data-scale` 与 meta。
- 图例与数值编码一一对应：每个可画数值一条图例，另注「长度=数值；颜色=数值」。

## 调用

```bash
python scripts/parse_ga.py examples/full.txt --out /tmp/panel_map.json --case-id full
python tests/autotest.py
python tests/determinism.py
python tests/e2e.py
```

## 自测

解析层：三份材料逐条比对面板顺序、missing、数值状态、逐字证据，3/3 通过。
导出与端到端：SVG/PNG/PDF 两种格式均已验证；同一材料在两个独立进程中渲染，三种格式 SHA-256 全部一致（PNG 重存去掉元数据、PDF 去掉生成时间戳）。
渲染层：每份 12 项检查（四要素、缺项声明、要点逐字、数值可追溯、数值数一致、最小字号、缩放、画布不溢出、文字不超框、图例覆盖、不编造、两次 SVG 字节级一致），三份均 12/12、0 FAIL；两次 SVG 一致；4 面板未触发缩放（scale=1.000），6 面板合成用例 scale=0.717 且字号仍为 8 pt。

## 已知限制

- 四要素靠关键词，材料若用“背景/结果与讨论”等写法需扩展词表；
- 一句含多个要素时只归给第一个匹配的 role；
- 面板固定四列横向，未做纵向或多行布局；
- 缩放只按面板宽度计算，未按文字长度动态收缩；
- PNG 为 300 dpi 位图，PDF 由 SVG 转出，字体依赖系统安装；
- 方法参数只进文字，未做尺寸/时长图标。
