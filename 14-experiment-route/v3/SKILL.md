---
name: process-flow-forge
description: 把实验步骤、技术路线、装置清单与故障诊断材料解析成可复核的 diagram_spec（步骤、阶段、实体、端口、连接、故障链与逐字来源），生成 SVG/PDF/PNG，并严格检查 line+quote、source hash、端口定位、跨进程复现与导出完整性。
---

# 实验步骤、技术路线、简化装置与故障诊断图（v3）

## 用途与边界

输入 `/input/case.json`，或文本/Markdown/PDF 材料，输出：

- `diagram_spec.json`：步骤、阶段、实体、连接、故障诊断五类记录和来源；
- `flow.svg` / `flow.pdf` / `flow.png`：步骤流程图；
- `route.svg` / `route.pdf` / `route.png`：技术路线图；
- `apparatus.svg` / `apparatus.pdf` / `apparatus.png`：简化装置关系图；
- `diagnosis.svg` / `diagnosis.pdf` / `diagnosis.png`：可编辑故障诊断矩阵/图；
- `result.json`：状态、检查、缺口、来源和真实导出元数据。

v3 新增三块：

1. **故障诊断层**：`faults` / `symptoms` / `causes` / `checks` / `actions` 五类记录，每条带 `source_span`（line + 完整 quote）、`explicit` / `inferred`、`uncertainty`，并定位到实体和已声明端口；支持结构化字段与“故障模式/故障现象/可能原因/检查方法/处理措施”文本段。
2. **严格 line+quote + source hash**：行号必须在材料范围内，quote 必须是该行精确子串，保留完整关系句，`source_hash = sha256(quote)`；修掉固定 `True` 的 `edge_inferred_visible` / `direction_visible`，改为检查实际 SVG 的虚线与方向属性。
3. **复现与负控**：两进程两目录比较 SVG/PNG 与规范化 PDF metadata 后的哈希；改实体标签后 SVG/PDF/PNG 同步变化；负控覆盖错行号、quote 不在本行、悬空端点、不存在端口、缺失依赖及两个渲染检查。

**不覆盖**：装置的空间装配、端口几何对齐、局部放大、三维结构、扫描图识别。装置图仍是关系图。

## 输入约定

1. `material_path` / `source_path`：文本、Markdown 或 PDF；
2. `content` / `text` / `material_text`：内联材料；
3. `files[]`：第一个 `.txt` / `.md` / `.pdf`；
4. `case.json` 同目录下唯一的 `.txt` / `.md` / `.pdf`；
5. 故障诊断既可从文本解析，也可由 `case.json` 的 `diagnosis` 或顶层 `faults/symptoms/causes/checks/actions` 直接给出。

## 调用

```bash
python scripts/run_case.py --case /input/case.json --out /app/output
python tests/autotest.py
python tests/aplus_e2e.py
python tests/v3_hard_verify.py
```

只解析故障：

```bash
python scripts/parse_faults.py examples/fault_apparatus.json
```

## 结构规则

- 步骤边：`from/to/kind/explicit/relation_quote/source_span`，严格绑定 quote 所属行。
- 阶段：`source_span` 保存起始行+该行 quote，`evidence.quote` 保留完整多行阶段原文块。
- 装置：`entities[]` 带 `ports`；连接端口必须在实体端口表中。
- 故障：五类记录均有 `id/label/fault_id/entity/entity_label/port/target/explicit/inferred/relation_mode/uncertainty/source_span`；故障通过 `symptom_ids/cause_ids/check_ids/action_ids` 汇总。
- 缺失字段、无源 quote、定位不到实体/端口、链引用不存在均写入 `missing`，状态降为 `partial`。

## 实测（v3 本地）
- 故障诊断：`faults=1, symptoms=2, causes=2, checks=2, actions=2`，9/9 条定位到实体+端口。
- 严格 line+quote：故障样例 14/14、linear 9/9、stages 3/3，合计 26/26。
- 跨进程哈希：9/9 文件一致（PDF 先固定 metadata）。
- 改标签重导出：SVG/PDF/PNG 3/3 同步变化。
- 负控：7/7 捕获；v2 导出端到端 7/7 案例不退化。
