---
name: bio-pathway-forge
description: 从生物机制材料（通路描述、图注、关系工作单）生成可编辑的分层 SVG，并导出 PDF/PNG；也支持在一张已有 SVG 上按 edits 指令改标签、数值或连边后重新导出。处理基因/蛋白命名、调控语义端点、区室拓扑与反馈环、数据编码图例，并输出逐项严格校验报告。当用户要求"把这条通路画成机制图"、"画信号通路/机制示意图并导出投稿格式"或"改这张机制图的标签/数值后重新导出"时调用。
---

# 生物机制与通路图（v4）

把一段机制材料变成一张能被逐条质疑的图：实体可回溯、边有语义、布局讲拓扑、图例编码自洽、源文件能改字重导出。v4 在 v3 的严格校验与硬验证之上，补齐三条实际工作流：在既有 SVG 上做保留来源的编辑、分句与被动式/英文关系召回并做材料覆盖审计、以及窄列与密集格下的布局与对比度修复；PDF 改为原始字节可复现。

## 1. 触发条件

- 输入含基因/蛋白/复合物与激活、抑制、磷酸化、泛素化、结合、募集、转运等关系词；
- 需要机制图、通路图、调控网络图，且要 SVG/PDF/PNG；
- 材料里带表达量、显著性、时间点等需要映射到颜色/节点大小/线宽/边框的数据；
- 已经有一张 `data-*` 语义 SVG，需要按 `edits` 改标签/数值/边并保留其余实体不变；或给一张位图/外部 SVG 要求编辑（明确降级并说明）。

纯统计图、纯流程框图和论文排版不在本 Skill 范围。

## 2. 输入契约

三种输入模式，`result.input_mode` 如实记录：

**① source_generate（默认）**

```json
{"case_id": "case-1", "material_path": "pathway.txt", "dpi": 300, "width_mm": 180}
```

也接受 `material_text` 内联，`material_path` 可以是 txt/md/pdf（PDF 需有文本层）。材料按行解析，行内按 `。；，` 分句；一行可含多实体与一个关系动词；`图 N …` 作为标题；`编码：颜色=表达量` 声明数据编码；`表达量 EGFR=8.2` 或列表式 `表达量 EGFR=8.2、AKT=5.1` 给数值；`蛋白：EGFR、AKT` 这样的列表行声明实体。支持主动句、被动句（`X 被 Y 磷酸化` → Y→X）、英文动词（activates/inhibits/phosphorylates/ubiquitinates/binds/recruits/transports/promotes/suppresses 及 `is phosphorylated by`）、箭头式 `A -> B (activation)`，以及 `并/且/而/进而/随后/然后/同时/之后/从而/以及` 连接的并列谓语。

**② starting_figure（在已有图稿上编辑）**

```json
{"case_id": "edit-1", "starting_figure": "starting_pathway.svg",
 "edits": [
   {"op": "rename_label", "entity": "protein-1", "to": "EGF_X"},
   {"op": "set_metric", "entity": "protein-1", "metric": "表达量", "value": 5.0},
   {"op": "add_edge", "from": "protein-2", "to": "gene-4", "type": "activation", "evidence": "inferred"},
   {"op": "remove_edge", "id": "edge-4"},
   {"op": "set_compartment", "entity": "protein-3", "zone": "nucleus"}
 ]}
```

- 起始图键：`starting_figure`/`starting_svg`/`existing_svg`/`figure_in`/`old_svg`，或已知文件名（`starting_pathway.svg`、`starting_figure.svg`、`figure.svg`、`input.svg`）；
- 没有源文本时才会在目录里找 `.svg`；多个候选直接报 `starting_figure_ambiguous`，不取第一个；
- 改不存在的实体/边报 `edit_target_not_found`，退出码非 0；
- 位图起始图记 `starting_figure_raster`、拒绝编辑、不做 OCR 假装；
- 外部 SVG（无 `data-*`）按 `<text>` 重建实体，provenance 记 `inherited`，不冒充 line+quote，不造边；
- 只有 `data-*` 语义完整、带 `data-bbox`/`data-center` 的自家 SVG 才能做几何保留编辑。

**③ structured_source（结构化输入）**

```json
{"case_id": "s-1",
 "entities": [{"id": "e1", "label": "EGFR", "type": "protein", "compartment": "membrane"}],
 "relations": [{"from": "e1", "to": "e2", "type": "activation", "evidence": "strong"}],
 "metrics": {"EGFR": {"表达量": 8.2}}}
```

`entities`/`relations`/`metrics` 直接进 `run_case`，来源标 `structured`，不伪造行号与 quote。

## 3. 输出契约

| 文件 | 内容 |
|---|---|
| `figure.svg` | 六层可编辑源文件：背景、区室、实体、关系、文本、图例；`<metadata id="bio-spec-meta">` 保存指标与来源以便往返 |
| `figure.png` / `figure.pdf` | 300 dpi 位图与矢量导出；PDF metadata 固定（CreationDate/ModDate/Creator/Producer），原始字节可复现 |
| `spec.json` | 实体、关系、区室、层级、SCC、编码、逐项来源；含 `compartment_history`、`metric_sources`、`encoding_source`、`encodings.size.map`、`coverage` |
| `result.json` | 状态、`input_mode`、计数、编码、真实校验项、四类来源、覆盖审计、不确定性 |
| `verify_report.md` | 逐项检查，以及实体来源表、边来源表、数值与编码来源表、区室冲突、SCC 与导出参数 |

## 4. 五项能力

| 能力 | 做法 | v4 边界 |
|---|---|---|
| 命名 | 先看材料明写：蛋白/受体/激酶/转录因子/酶→蛋白，基因/mRNA/转录/位点→基因；再用常见词表；都没有→`undetermined`，正体加红色问号角标并入 missing。基因斜体、`h/m/r` 小字号前缀、别名归一、`A/B` 家族、`A:B` 复合物；物种前缀实体在小写核心查不到词表时回退用全名查一次 | 词表只覆盖常见实体；未判定实体不猜类型 |
| 语义 | 8 类边：activation、inhibition、phosphorylation(P)、ubiquitination(Ub)、binding(双圆点)、recruitment(虚线)、transport、containment；证据档 strong/direct/inferred；分句后主动式、被动式、英文动词、箭头式都抽边；停用词（并/且/而/进而/随后/同时/的/区室词等）不成为实体；区室只作用于本分句，同行后续无主语分句继承最近主语 | 否定句未单独建模；证据档由“显著/强”与“可能/推测”触发，其余记 direct |
| 拓扑 | 膜外/膜上/胞内/核内四条区室带；同名实体在后续明确区室行更新，跨膜受体优先 `membrane`；跨膜受体同时出现膜外/胞内→`compartment_conflict` 并入 `missing`；DFS 回边后最长路径分层；Tarjan SCC 报告；无环时 SCC 记为 `skipped`；v4 列宽 `min(210, 1000/n_lev)`，列宽不足时按比例缩 base 框（size 相对比例不变），同格实体数超过 `floor(band_h/74)` 时加高该区室带并把图例下移 | 只按显式区室词更新；未写区室词的实体继承上一行并记录 `compartment_source` |
| 编码 | 颜色→表达量；节点大小→表达量（`size.map`、实体 `data-node-scale` 与尺寸图例）；线宽→证据强度（1.6/2.2/2.8）；边框粗细→显著性；虚线分组框→时间点；每个数值与编码声明都有 `source{line,quote}`；图例每项一行，带真实几何与来源行；v4 实体标签按自身 fill 亮度选白/黑字，WCAG 对比度 ≥4.5 | 时间点用分组框，未做连续时间色阶 |
| 可编辑 | 语义化 `data-entity`/`data-rel`/`data-legend-key`/`data-from`/`data-to`/`data-verb`、六层命名、文字全部 `<text>`、字体族可替换；实体框带 `data-bbox`/`data-center` 全精度几何；`starting_figure` 编辑后未编辑实体的 x/y/w/h 与 `data-source` 原样保留（`edit_preserved` 校验）；导出检查 PDF 字体嵌入/文本层与 PNG 实际像素/DPI | 未导出 draw.io/GraphML；位图不编辑 |

## 5. 严格校验（v4）

- `_source_ok()` 同时校验 `line` 和该行内的 `quote`：错行号、quote 在全文别处但不在本行，均 FAIL；`edit`/`inherited`/`structured` 等 provenance 无 quote 时记 skipped 并在 detail 写明数量，不冒充逐字命中。
- 实体/边 `data-source` 必须与 spec 行号一致；缺失 `data-compartment` 或边 `stroke-width` 等属性直接 FAIL。
- 图例 bbox 由 SVG 实际几何独立重算；`data-legend-bbox` 只作为自报值，不能替代重算，且自报不得小于实际几何。
- 图例颜色/线宽/尺寸比对实际 `fill`/`stroke`/`stroke-width`/`data-node-scale`；实体 `fill` 与 color map、实体缩放与 size map 逐项比对。
- v4 新增：`material_coverage`（材料行反查 spec 来源，含标题/编码/数值行；未覆盖行写入 `coverage.uncovered` 并进 `missing`）、`edit_preserved`（未编辑实体 x/y/w/h 与 `data-source` 与起始图一致，容差 0.05px）、`layout_no_overlap`（实体矩形两两相交=0）；`edge_semantics` 改为 ≥1 种边型（无边记 skipped）；`level_compact` 只报告不 FAIL（列宽 ≥ 62.5px 即 ≤16 层）。
- `tests/check.py` 要求 `pass > 0` 且五项能力均触发；skipped 不计入 pass，不能掩盖缺口；`verify.py` 中工具缺失仅为 skipped，不算 PASS。

## 6. 调用

```bash
python scripts/run_case.py --case examples/case_pathway.json --out /app/output
python scripts/edit_case.py --case examples/case_edit.json --out /app/output   # 编辑分支
python tests/check.py                 # 四份材料，五项能力
python tests/negative_cases.py        # v2 四个负例
python tests/strict_negative_cases.py # 六条严格负例
python tests/hard_verify.py           # 两进程两目录原始字节哈希、编辑重导出、size 实测
python tests/edit_v4.py               # S1 编辑分支验收
python tests/parse_v4.py              # S2 解析召回与覆盖审计
python tests/layout_v4.py             # S3 布局与对比度
```

`tests/hard_verify.py` 额外依赖 `numpy`；正常运行 Skill 只需 Python 标准库、Pillow、cairosvg 或 matplotlib。

## 7. 方法要点

1. **命名归一**：先读别名行建映射，再抽实体；基因名斜体、蛋白名正体，物种前缀单独成 `tspan`，评审在 SVG 里能直接改。
2. **分句与语义判定**：行内按 `。；！？` 与英文句点、`，,` 切句，再按“连接词+动词”切并列谓语；主动式按首个动词切左右操作数，被动式 `X 被 Y 磷酸化` 反向成 Y→X，英文 `A activates B and C` 拆出 A→B、A→C；`A -> B (type)` 按括号标签定型；操作数清洗去掉连接词、证据副词、行首区室词、`的转录/的表达` 等尾缀，再用停用词表和区室词表过滤；区室只作用于本分句（无区室词时用本句最早区室词或继承默认）。
3. **语义判定**：动词表映射到边类型；磷酸化/泛素化在靶端加 P/Ub 标；结合用双圆点无箭头；募调用虚线；转运用双箭。
4. **拓扑**：区室由句内最早显式空间词决定，同名实体在后续明确区室行更新；跨膜受体在膜外配体句中优先归 `membrane`，只有明确出现“跨膜受体同时在膜外/胞内”才记冲突；DFS 回边先摘除再分层，SCC 用 Tarjan 单独报告。布局按 `col_w=min(210,1000/n_lev)` 算列宽，`base_w=min(150, col_w-20)`、`base_h=base_w*62/150` 同比缩放；每个 (层级, 区室) 格的容量是 `floor(band_h/74)`，超限时该区室带加高到 `n*74+8`，图例起点 `max(700, bottom+30)` 随之下移。
5. **编码**：材料声明的 `编码：` 行决定映射；表达量归一化到 [0,1] 同时映射颜色深浅与节点大小；没有表达量值的实体使用中性中点尺寸（0.89）；证据强度映射 1.6/2.2/2.8 三档线宽；每个指标/编码值写 `metric_sources`/`encoding_source`；标签墨色按 fill 相对亮度在 `#FFFFFF`/`#000000` 间选，保证对比度 ≥4.5。
6. **校验**：层数、实体/边精确覆盖、`data-source` 行号、截断 quote 逐字校验、基因斜体、别名解析、SCC/回边（无环 skipped）、区室合法/一致/冲突、边色/线宽/属性齐全、图例重算 bbox/实际样式/尺寸图例、实体矩形不重叠、材料行覆盖审计、PNG 像素与 DPI、PDF 字体/文本层；工具缺失记 skipped，不算 PASS；编辑模式另比未编辑实体几何与来源。
7. **编辑保留**：`read_svg_spec.py` 读自家 SVG 的实体几何（优先 `data-bbox`/`data-center` 全精度）、指标（`<metadata>` 优先，缺失时从 fill/size/图例文本反推）与来源；`edit_case.py` 应用 5 种操作后把未编辑实体冻结进 `fixed_boxes`，渲染时覆盖布局结果，`verify.py` 用 `edit_preserved` 复核。
8. **硬验证**：`tests/hard_verify.py` 用两个独立进程、两个干净目录分别跑四份材料，SVG/PNG/PDF 一律比较原始字节 SHA-256（PDF 的 CreationDate/ModDate/Creator/Producer 已在导出端固定，不再做任何规范化）。跨进程不等于跨机器；本包不声称做过真实跨机器实验。

## 8. 异常处理

| 情况 | 处置 |
|---|---|
| 材料无关系动词 | 只出实体清单与区室，`status=partial`，`missing` 记 `relations`，不连线 |
| 未知谓语/无法解析的行 | 行进入 `coverage.uncovered`，`missing` 记 `material_line_uncovered:L{n}`，`material_coverage` FAIL，`status=partial` |
| 实体别名无法归一 | 保留原样并在 `missing` 记 `alias_unresolved` |
| 环过长（>3 节点） | 保留上下游层级，回边右侧绕行并标"反馈" |
| 编码声明缺数据 | 图例只写映射名，不写数值范围，`missing` 记 `encoding_no_data` |
| 跨膜受体同时出现膜外/胞内 | 记 `compartment_conflict`，保留候选区室，`status=partial`，不静默选一个 |
| 实体/边/数值缺 quote 或错行 | `source_verbatim` FAIL；若走 `run_case`，`status=partial` |
| 图例超出画布或自报 bbox 过小 | `legend_in_canvas` / `legend_bbox_match` FAIL；渲染端每项一行并重算几何 |
| 目录里有多个候选 SVG | 报 `starting_figure_ambiguous` 并列出候选，不取第一个 |
| 编辑目标 id 不存在 | 报 `edit_target_not_found`，退出码 1 |
| 起始图是位图 | 记 `starting_figure_raster`，拒绝编辑，不做 OCR 假装 |
| 外部 SVG 无 `data-*` | 按 `<text>` 重建实体、provenance=`inherited`、不造边；`edit_preserved` 记 skipped |
| 层级多导致列宽变窄 / 同格实体挤带 | 列宽与 base 框等比缩小、区室带加高、图例下移；`layout_no_overlap` 复核 0 相交 |
| 导出工具缺失 | 对应检查记 `skipped`，不计入 PASS |
| 导出失败 | 回退 matplotlib/内置渲染器，`renderer` 与 `fallback_reason` 写入 result |

## 9. 已知限制

- 基因/蛋白只按材料明写与常见词表判定，词表外实体标 `undetermined`，不靠大小写猜；
- 主语继承只在同一行内跨分句生效，跨行主语继承仍未做；否定句未单独建模；区室按显式区室词更新，未写区室词的实体沿用上一行状态并在 `compartment_source` 标继承；
- 布局未做交叉最小化，实体多时连线会穿过标签；
- 外部 SVG（无 `data-*`）只按 `<text>` 重建实体，不推断边，也不做几何保留编辑；
- 未导出 draw.io/GraphML；PDF 由 SVG 转出，字体需系统安装；
- 证据强度只区分三档，未接文献证据等级；
- 跨进程重建只在本机/两干净目录验证，不是跨机器证明。

## 10. 自测

`tests/check.py` 跑四份材料：`pathway`（区室、反馈环、四类边）、`naming`（物种前缀、别名、家族、泛素化）、`encoded`（表达量颜色/大小、证据线宽）、`full`（四类编码）。v4 当前 pathway 32/0/0、naming 32/0/0、encoded 30/0/2、full 30/0/2（pass/fail/skipped），总 FAIL 0（比 v3 各 +2：`material_coverage`、`layout_no_overlap`）。

- `tests/strict_negative_cases.py`：六条严格负控 6/6；旧 `tests/negative_cases.py` 4/4。
- `tests/hard_verify.py`：四份材料 × 两进程/两干净目录，SVG/PNG/PDF 原始字节 **12/12** 一致，`mismatches=[]`，编辑重导出 PASS，size 档 `0.780/0.890/0.922/1.000`。
- `tests/edit_v4.py`：12 项验收全过（`input_mode=starting_figure`、4 条 edits、`edits_failed=[]`、未编辑 5/5 实体几何与 `data-source` 原样、PDF 含新标签、PNG 差异 bbox 在实体框内、`data-node-scale` 0.890→0.862 且尺寸图例 3 档、两次运行 SVG/PNG sha256 相等、坏 id/多 SVG/位图/外部 SVG/结构化输入各自按预期）。
- `tests/parse_v4.py`：7 项全过（en 5 实体/4 边；zh 6 实体/6 边、停用词不成实体、AKT→EGFR 磷酸化、PTEN/AKT/FOXO1 落 intracellular；list 4 实体/0 边且 `missing` 非空；unknown 行 `coverage.uncovered=[L2]`、`status=partial`）。
- `tests/layout_v4.py`：4 项全过（chain8/chain10/branch4 重叠对 0；四份旧例标签最小对比度 5.352–7.253，均 ≥4.5）。

报告：`tests/hard_verify_report.json`、`tests/strict_negative_report.json`、`tests/edit_v4_report.json`、`tests/parse_v4_report.json`、`tests/layout_v4_report.json`。

## 11. 目录

```
SKILL.md
SUBMISSION.md
GITHUB_URL.txt
references/fields.md      spec 与 result 字段
scripts/parse_case.py     命名、分句与语义、区室、SCC 布局、编码、结构化输入
scripts/render_svg.py     六层 SVG、动态列宽/区室带、对比度标签、尺寸图例
scripts/export_assets.py  SVG → PNG/PDF（cairosvg→matplotlib→内置），PDF metadata 固定
scripts/verify.py         严格校验、三张来源表、覆盖审计、`edit_preserved`、`layout_no_overlap`
scripts/run_case.py       案例入口，按 input_mode 分派
scripts/load_case.py      case.json/文本/PDF、starting_figure 判别、结构化输入
scripts/read_svg_spec.py  自家/外部 SVG 往返读取
scripts/edit_case.py      starting_figure 编辑分支
examples/                 四份材料、编辑示例、解析与布局示例、case json
tests/check.py            五项能力自测
tests/negative_cases.py   v2 负例
tests/strict_negative_cases.py  六条严格负控
tests/hard_verify.py     两进程原始字节哈希、编辑重导出、size 实测
tests/edit_v4.py          S1 编辑分支验收
tests/parse_v4.py         S2 解析召回与覆盖审计验收
tests/layout_v4.py        S3 布局与对比度验收
```
