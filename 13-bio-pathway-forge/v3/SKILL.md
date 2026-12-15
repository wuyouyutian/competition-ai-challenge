---
name: bio-pathway-forge
description: 从生物机制材料（通路描述、图注、关系工作单）生成可编辑的分层 SVG，并导出 PDF/PNG；处理基因/蛋白命名、调控语义端点、区室拓扑与反馈环、数据编码图例，并输出逐项严格校验报告。当用户要求"把这条通路画成机制图"、"画信号通路/机制示意图并导出投稿格式"时调用。
---

# 生物机制与通路图（v3）

把一段机制材料变成一张能被逐条质疑的图：实体可回溯、边有语义、布局讲拓扑、图例编码自洽、源文件能改字重导出。v3 在 v2 的证据闭环上补严格校验、尺寸编码和跨进程硬验证；不把“文件存在”或“自报 bbox”当成通过。

## 1. 触发条件

- 输入含基因/蛋白/复合物与激活、抑制、磷酸化、泛素化、结合、募集、转运等关系词；
- 需要机制图、通路图、调控网络图，且要 SVG/PDF/PNG；
- 材料里带表达量、显著性、时间点等需要映射到颜色/节点大小/线宽/边框的数据。

纯统计图、纯流程框图和论文排版不在本 Skill 范围。

## 2. 输入契约

```json
{"case_id": "case-1", "material_path": "pathway.txt", "dpi": 300, "width_mm": 180}
```

也接受 `material_text` 内联，`material_path` 可以是 txt/md/pdf（PDF 需有文本层）。材料按行解析，一行可含多实体与一个关系动词；`图 N …` 作为标题；`编码：颜色=表达量` 声明数据编码；`表达量 EGFR=8.2` 给数值。

## 3. 输出契约

| 文件 | 内容 |
|---|---|
| `figure.svg` | 六层可编辑源文件：背景、区室、实体、关系、文本、图例 |
| `figure.png` / `figure.pdf` | 300 dpi 位图与矢量导出 |
| `spec.json` | 实体、关系、区室、层级、SCC、编码、逐项来源；含 `compartment_history`、`metric_sources`、`encoding_source`、`encodings.size.map` |
| `result.json` | 状态、计数、编码、真实校验项、四类来源、不确定性 |
| `verify_report.md` | 逐项检查，以及实体来源表、边来源表、数值与编码来源表、区室冲突、SCC 与导出参数 |

## 4. 五项能力

| 能力 | 做法 | v3 边界 |
|---|---|---|
| 命名 | 先看材料明写：蛋白/受体/激酶/转录因子/酶→蛋白，基因/mRNA/转录/位点→基因；再用常见词表；都没有→`undetermined`，正体加红色问号角标并入 missing。基因斜体、`h/m/r` 小字号前缀、别名归一、`A/B` 家族、`A:B` 复合物 | 词表只覆盖常见实体；未判定实体不猜类型 |
| 语义 | 8 类边：activation、inhibition、phosphorylation(P)、ubiquitination(Ub)、binding(双圆点)、recruitment(虚线)、transport、containment；证据档 strong/direct/inferred | 证据档由“显著/强”与“可能/推测”触发，其余记 direct |
| 拓扑 | 膜外/膜上/胞内/核内四条区室带；同名实体在后续明确区室行更新，跨膜受体优先 `membrane`；跨膜受体同时出现膜外/胞内→`compartment_conflict` 并入 `missing`；DFS 回边后最长路径分层；Tarjan SCC 报告；无环时 SCC 记为 `skipped` | 只按显式区室词更新，未写区室词的实体继承上一行并记录 `compartment_source` |
| 编码 | 颜色→表达量；**节点大小→表达量**（已实现：`size.map`、实体 `data-node-scale` 与尺寸图例）；线宽→证据强度（1.6/2.2/2.8）；边框粗细→显著性（***/**/*）；虚线分组框→时间点；每个数值与编码声明都有 `source{line,quote}`；图例每项一行，带真实几何与来源行 | 时间点用分组框，未做连续时间色阶 |
| 可编辑 | 语义化 `data-entity`/`data-rel`/`data-legend-key`、六层命名、文字全部 `<text>`、字体族可替换；导出检查 PDF 字体嵌入/文本层与 PNG 实际像素/DPI；改标签后重新导出同步变化见 `tests/hard_verify.py` | 未导出 draw.io/GraphML |

## 5. 严格校验（v3）

- `_source_ok()` 同时校验 `line` 和该行内的 `quote`：错行号、quote 在全文别处但不在本行，均 FAIL。
- 实体/边 `data-source` 必须与 spec 行号一致；缺失 `data-compartment` 或边 `stroke-width` 等属性直接 FAIL。
- 图例 bbox 由 SVG 实际几何独立重算；`data-legend-bbox` 只作为自报值，不能替代重算，且自报不得小于实际几何。
- 图例颜色/线宽/尺寸比对实际 `fill`/`stroke`/`stroke-width`/`data-node-scale`；实体 `fill` 与 color map、实体缩放与 size map 逐项比对。
- `tests/check.py` 要求 `pass > 0` 且五项能力均触发；skipped 不计入 pass，不能掩盖缺口；`verify.py` 中工具缺失仅为 skipped，不算 PASS。

## 6. 调用

```bash
python scripts/run_case.py --case examples/case_pathway.json --out /app/output
python tests/check.py                 # 四份材料，五项能力
python tests/negative_cases.py        # v2 四个负例
python tests/strict_negative_cases.py # v3 六个严格负例
python tests/hard_verify.py           # 两进程两目录哈希、编辑重导出、size 实测
```

`tests/hard_verify.py` 是测试脚本，额外依赖 `pypdf`、`numpy`；正常运行 Skill 只需 Python 标准库、Pillow、cairosvg 或 matplotlib。

## 7. 方法要点

1. **命名归一**：先读别名行建映射，再抽实体；基因名斜体、蛋白名正体，物种前缀单独成 `tspan`，评审在 SVG 里能直接改。
2. **语义判定**：动词表映射到边类型；磷酸化/泛素化在靶端加 P/Ub 标；结合用双圆点无箭头；募调用虚线；转运用双箭。
3. **拓扑**：区室由句内最早显式空间词决定，同名实体在后续明确区室行更新；跨膜受体在膜外配体句中优先归 `membrane`，只有明确出现“跨膜受体同时在膜外/胞内”才记冲突；DFS 回边先摘除再分层，SCC 用 Tarjan 单独报告。
4. **编码**：材料声明的 `编码：` 行决定映射；表达量归一化到 [0,1] 同时映射颜色深浅与节点大小；没有表达量值的实体使用中性中点尺寸（0.89）；证据强度映射 1.6/2.2/2.8 三档线宽；每个指标/编码值写 `metric_sources`/`encoding_source`。
5. **校验**：层数、实体/边精确覆盖、`data-source` 行号、截断 quote 逐字校验、基因斜体、别名解析、SCC/回边（无环 skipped）、区室合法/一致/冲突、边色/线宽/属性齐全、图例重算 bbox/实际样式/尺寸图例、PNG 像素与 DPI、PDF 字体/文本层；工具缺失记 skipped，不算 PASS。
6. **硬验证**：`tests/hard_verify.py` 用两个独立进程、两个干净目录分别跑四份材料；PDF 规范化 `CreationDate` 后比较 SVG/PDF/PNG SHA-256。跨进程不等于跨机器；本包不声称做过真实跨机器实验。

## 8. 异常处理

| 情况 | 处置 |
|---|---|
| 材料无关系动词 | 只出实体清单与区室，`status=partial`，不连线 |
| 实体别名无法归一 | 保留原样并在 `missing` 记 `alias_unresolved` |
| 环过长（>3 节点） | 保留上下游层级，回边右侧绕行并标"反馈" |
| 编码声明缺数据 | 图例只写映射名，不写数值范围，`missing` 记 `encoding_no_data` |
| 跨膜受体同时出现膜外/胞内 | 记 `compartment_conflict`，保留候选区室，`status=partial`，不静默选一个 |
| 实体/边/数值缺 quote 或错行 | `source_verbatim` FAIL；若走 `run_case`，`status=partial` |
| 图例超出画布或自报 bbox 过小 | `legend_in_canvas` / `legend_bbox_match` FAIL；渲染端每项一行并重算几何 |
| 导出工具缺失 | 对应检查记 `skipped`，不计入 PASS |
| 导出失败 | 回退 matplotlib/内置渲染器，`renderer` 与 `fallback_reason` 写入 result |

## 9. 已知限制

- 基因/蛋白只按材料明写与常见词表判定，词表外实体标 `undetermined`，不靠大小写猜；
- 区室按显式区室词更新；跨句主语继承仍未做，未写区室词的实体沿用上一行状态并在 `compartment_source` 标继承；
- 布局未做交叉最小化，实体多时连线会穿过标签；
- 未导出 draw.io/GraphML；PDF 由 SVG 转出，字体需系统安装；
- 证据强度只区分三档，未接文献证据等级；
- 跨进程重建只在本机/两干净目录验证，不是跨机器证明。

## 10. 自测

`tests/check.py` 跑四份材料：`pathway`（区室、反馈环、四类边）、`naming`（物种前缀、别名、家族、泛素化）、`encoded`（表达量颜色/大小、证据线宽）、`full`（四类编码）。v3 当前 pathway 30/0/0、naming 30/0/0、encoded 28/0/2、full 28/0/2（pass/fail/skipped），总 FAIL 0。`tests/strict_negative_cases.py` 六条严格负控均捕获；`tests/hard_verify.py` 输出见 `tests/hard_verify_report.json`。

## 11. 目录

```
SKILL.md
SUBMISSION.md
references/fields.md      spec 与 result 字段
scripts/parse_case.py     命名、语义、区室、SCC 布局、编码
scripts/render_svg.py     六层 SVG、尺寸图例
scripts/export_assets.py  SVG → PNG/PDF（cairosvg→matplotlib→内置）
scripts/verify.py         严格校验与三张来源表
scripts/run_case.py       案例入口
scripts/load_case.py      /input/case.json、文本/PDF 适配
examples/                 四份材料、负例与调用示例
tests/check.py            五项能力自测
tests/negative_cases.py   v2 负例
tests/strict_negative_cases.py  v3 六条严格负控
tests/hard_verify.py      两进程哈希、编辑重导出、size 实测
```
