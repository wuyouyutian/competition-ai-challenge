---
name: process-flow-forge
description: 把工艺/实验步骤描述解析成可复核的步骤结构（编号、顺序、并行、循环、终止）并生成流程图的中间表示；保留原文编号样式与逐字证据，输出 process_spec.json。当用户要求"把这段实验步骤画成流程图/技术路线图"时调用。
---

# 实验步骤流程图（v1：解析、布局、自检与导出）

## 用途与边界

输入一段带编号的工艺/实验步骤描述，输出 `process_spec.json`、分层 SVG、300 dpi PNG 与矢量 PDF，以及逐项校验报告。

不负责：装置结构装配、材料流向、阶段路线图；不判断实验方案科学性。

## 输入

纯文本，步骤以带圈数字、`1.`、`Step 1` 或 `步骤 1` 编号；一步可跨多行，后续行自动并入当前步。

## 输出

`process_spec.json`，字段见 `references/process_spec.md`。每条步骤与每条边都带 `evidence{line, quote}`，`quote` 为原文逐字片段。

## 识别规则

- **编号**：五种样式，保留原文写法（带圈不改阿拉伯数字）。
- **类型**：含「同时/分别/并行」→ parallel；含「重复/直至/返回第/循环」→ loop；含「达到/完成/结束/终止」→ terminal；其余 normal。
- **边**：相邻 `next`；并行段 `parallel`；终止步前一条记 `terminate`；`返回第 k 步` 生成 `loop_back`。
- **缺口**：循环缺次数、返回目标不存在、并行后无汇合，写入 `missing`，不补连接。

## 调用

```bash
python scripts/parse_process.py examples/loop.txt --out /tmp/spec.json --case-id loop
python scripts/run_case.py --case examples/case_parallel.json --out /tmp/out
python tests/autotest.py
```

## 自测

解析层：三份材料逐条比对真值，3/3 通过、0 FAIL。
布局与校验：三份材料各 7 项检查（编号连续、编号与顺序一致、逐字证据、回边目标、终止来源、并行可达汇合点、无孤儿断头）全部 0 FAIL；并行段每个步骤独立成节点，汇合点在其后。

## 已知限制

- 一步跨多行时按“非编号行并入上一步”处理，若材料用小标题分段会误并；
- 并行只按关键词识别，未分析“A 与 B 同时”中的具体参与者；
- 循环嵌套、条件分支（if/else）未覆盖；
- 分支（if/else）与嵌套循环未覆盖；
- 布局只支持单列主序列 + 一层并行，复杂汇合会拥挤。
