---
name: process-flow-forge
description: 把实验步骤、技术路线或装置清单解析成可复核的 diagram_spec（步骤、阶段、实体、端口、连接与逐字来源），生成 SVG/PDF/PNG，并检查来源覆盖、关系证据、方向、字体与导出完整性。用于“把这段步骤/路线/装置关系画成可编辑图”的任务。
---

# 实验步骤、技术路线与简化装置关系图（A+）

## 用途与边界

输入 `/input/case.json`，或一份文本/Markdown/PDF 材料，输出：

- `diagram_spec.json`：步骤、阶段、实体、连接和来源；
- `flow.svg` / `flow.pdf` / `flow.png`：步骤流程图（有编号步骤时）；
- `route.svg` / `route.pdf` / `route.png`：技术路线图（有显式阶段时）；
- `apparatus.svg` / `apparatus.pdf` / `apparatus.png`：简化装置关系图（有实体/连接时）；
- `result.json`：状态、检查、缺口、来源和真实导出元数据。

本版覆盖：

1. 带编号步骤的主序列、并行、循环、终止；
2. 显式阶段的技术路线（目标、方法、输入、输出、依赖、里程碑）；
3. **最小装置实体层**：部件清单 + 端口 + 连接 + medium + 方向；
4. 每个步骤、阶段、实体、连接都有 `source_span`（行号 + 原文片段）；
5. SVG/PDF/PNG 导出和 PDF 字体/文本/PNG DPI 检查。

**不覆盖**：装置的空间装配、端口几何对齐、局部放大、三维结构、扫描图识别。装置视图只做“左列部件、右侧端口连接”的线性关系表达，不冒充空间装配图。若材料只有装置照片而没有可读清单，状态应为 `partial`，不得编造部件。

## 输入约定

支持以下形式，按顺序解析：

1. `material_path` / `source_path`：相对 `case.json` 的文本、Markdown 或 PDF；
2. `content` / `text` / `material_text`：内联材料；
3. `files[]`：第一个 `.txt` / `.md` / `.pdf`；
4. `case.json` 同目录下唯一的 `.txt` / `.md` / `.pdf`。

PDF 先用 `pdftotext -layout`，失败再用 `pypdf`；两条都失败时报 `CaseInputError`，不把空文本当成功。

## 调用

```bash
python scripts/run_case.py --case /input/case.json --out /app/output
```

只解析：

```bash
python scripts/parse_process.py examples/linear.txt --out /tmp/process_spec.json
python scripts/parse_stages.py examples/stages_three_phase.txt
python scripts/parse_apparatus.py examples/spike_apparatus.json
```

自测：

```bash
python tests/autotest.py
python tests/aplus_e2e.py
```

## 结构与规则

### 步骤层

编号样式：带圈数字 ①–⑳、`1.` / `1、` / `1)`、`Step N`、`步骤 N`。保留原文编号样式。相邻步骤默认 `next`；并行关键词生成 `parallel`；`返回第 k 步` 生成 `loop_back`；终止词生成 `terminate`。

边必须带：

```json
{"from":"S1","to":"S2","kind":"next","explicit":false,
 "relation_quote":"② ...","source_span":{"line":3,"quote":"② ..."}}
```

`explicit=false` 表示只是相邻推断，渲染为虚线；不得把它说成原文已写出的连接。

### 阶段层

识别 `阶段 1`、`阶段一`、`Phase 1`、`Stage 1` 标题，以及标题下的 `目标/方法/输入/输出/依赖/里程碑` 标签。缺字段写入 `missing`，不补内容。`依赖` 中的 `T1`/`阶段 1` 必须能对到已有阶段。

### 装置层

支持结构化字段：

```json
{"entities":[{"id":"E1","label":"进料泵","kind":"pump","ports":["in","out"],
              "source_span":{"line":2,"quote":"- 进料泵"}}],
 "connections":[{"id":"C1","from":"E1","to":"E2","from_port":"out","to_port":"in",
                 "medium":"料液","direction":"forward","explicit":true,
                 "source_span":{"line":5,"quote":"管路 A 进：..."}}]}
```

也支持简单文本：

```text
装置清单：
- 进料泵
- 反应器
- 收集瓶
管路 A 进：进料泵 -> 反应器；介质：料液
管路 B 出：反应器 -> 收集瓶；介质：产物
```

只有箭头/管路行才生成连接；相邻两个部件不会自动连边。没有 medium 时保留空值，不补“物料”。`direction=reverse` 时按反方向画箭头。

## 错误处理

- 材料缺失：`status=error`，返回具体路径/抽取错误；
- 识别到阶段词但没有阶段标题：`missing.stages`，状态 `partial`；
- 装置端点对不上实体：`connection_endpoints` FAIL，状态 `partial`；
- 长文本：节点高度按换行增长，不截断；PDF 文本检查验证全文可提取；
- 字体：优先 Noto CJK；PDF 字体检查失败则状态 `partial`，不把方框字当成功；
- 导出：`pdfinfo` / `pdffonts` / `pdftotext` / Pillow 不可用时相应检查记为 `skipped`，不伪造 PASS。

## 已知限制

- 装置图不做空间装配和端口对齐；复杂装置需要人工确认布局；
- 阶段依赖只解析显式 `T1`/`阶段 1`，不推断隐含依赖；
- 文本材料若没有编号步骤、阶段标题或装置清单，无法可靠结构化；
- PDF 是文本层抽取，不处理纯扫描件；扫描件应返回 `partial` 并说明；
- 流程图单列 + 一层并行，复杂嵌套/条件分支仍需扩展。

## 证据

- `tests/autotest.py`：三份步骤材料的解析真值对照；
- `tests/aplus_e2e.py`：步骤、阶段、装置 spike、长文本、PDF 输入五类端到端；
- `result.json` 的 `checks` 区分 `pass` / `fail` / `skipped`，`missing` 非空时状态为 `partial`。
