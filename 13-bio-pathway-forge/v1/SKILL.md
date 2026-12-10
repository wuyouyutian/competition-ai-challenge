---
name: bio-pathway-forge
description: 从生物机制材料（通路描述、图注、关系工作单）生成可编辑的分层 SVG，并导出 PDF/PNG；处理基因/蛋白命名、调控语义端点、区室拓扑与反馈环、数据编码图例，并输出逐项校验报告。当用户要求"把这条通路画成机制图"、"画信号通路/机制示意图并导出投稿格式"时调用。
---

# 生物机制与通路图

把一段机制材料变成一张能被逐条质疑的图：实体可回溯、边有语义、布局讲拓扑、图例编码自洽、源文件能改字重导出。

## 1. 触发条件

- 输入含基因/蛋白/复合物与激活、抑制、磷酸化、泛素化、结合、募集、转运等关系词；
- 需要机制图、通路图、调控网络图，且要 SVG/PDF/PNG；
- 材料里带表达量、显著性、时间点等需要映射到颜色/线宽/大小的数据。

纯统计图、纯流程框图和论文排版不在本 Skill 范围。

## 2. 输入契约

```json
{"case_id": "case-1", "material_path": "pathway.txt", "dpi": 300, "width_mm": 180}
```

也接受 `material_text` 内联。材料按行解析，一行可含多实体与一个关系动词；`图 N …` 作为标题；`编码：颜色=表达量` 声明数据编码；`表达量 EGFR=8.2` 给数值。

## 3. 输出契约

| 文件 | 内容 |
|---|---|
| `figure.svg` | 六层可编辑源文件：背景、区室、实体、关系、文本、图例 |
| `figure.png` / `figure.pdf` | 300 dpi 位图与矢量导出 |
| `spec.json` | 实体、关系、区室、层级、SCC、编码、来源行 |
| `result.json` | 状态、计数、编码、校验项、来源、不确定性 |
| `verify_report.md` | 逐项检查、实体表、关系表、SCC 与导出参数 |

## 4. 五项能力（v1 实现程度）

| 能力 | 做法 | v1 边界 |
|---|---|---|
| 命名 | 先看材料明写：蛋白/受体/激酶/转录因子/酶→蛋白，基因/mRNA/转录/位点→基因；再用常见词表；都没有→`undetermined`，正体加红色问号角标并入 missing。基因斜体、`h/m/r` 小字号前缀、别名归一、`A/B` 家族、`A:B` 复合物 | 词表只覆盖常见实体；未判定实体不猜类型 |
| 语义 | 8 类边：activation、inhibition、phosphorylation(P)、ubiquitination(Ub)、binding(双圆点)、recruitment(虚线)、transport、containment；证据档 strong/direct/inferred | 证据档由"显著/强"与"可能/推测"触发，其余记 direct |
| 拓扑 | 膜外/膜上/胞内/核内四条区室带；DFS 找回边后最长路径分层；Tarjan SCC 报告；短环（≤3 节点）同层，长反馈环靠右侧回边绕行 | 未做交叉最小化；区室按句内关键词就近归属 |
| 编码 | 颜色/节点大小→表达量，线宽→证据强度，边框粗细→显著性（***/**/*），虚线分组框→时间点；图例由 `encodings` 生成 | 时间点用分组框，未做连续时间色阶 |
| 可编辑 | 语义化 `data-entity`/`data-rel`、六层命名、文字全部 `<text>`、字体族可替换 | 未导出 draw.io/GraphML |

## 5. 调用

```bash
python scripts/run_case.py --case examples/case_pathway.json --out /app/output
python tests/check.py        # 三份材料，五项能力自测
```

## 6. 方法要点

1. **命名归一**：先读别名行建映射，再抽实体；基因名斜体、蛋白名正体，物种前缀单独成 `tspan`，评审在 SVG 里能直接改。
2. **语义判定**：动词表映射到边类型；磷酸化/泛素化在靶端加 P/Ub 标；结合用双圆点无箭头；募调用虚线；转运用双箭。
3. **拓扑**：区室由句内空间词决定；DFS 回边先摘除再分层，避免反馈环把层级拉爆；SCC 用 Tarjan 单独报告，短环同层相邻。
4. **编码**：材料声明的 `编码：` 行决定映射；表达量归一化到 [0,1] 映射颜色深浅与节点大小；证据强度映射线宽，并在图例解释。
5. **校验**：层数、`data-source` 覆盖、斜体基因、物种前缀、别名解析、SCC/回边、区室数、边类型数、编码图例、PNG/PDF 与 dpi。

## 7. 异常处理

| 情况 | 处置 |
|---|---|
| 材料无关系动词 | 只出实体清单与区室，`status=partial`，不连线 |
| 实体别名无法归一 | 保留原样并在 `missing` 记 `alias_unresolved` |
| 环过长（>3 节点） | 保留上下游层级，回边右侧绕行并标"反馈" |
| 编码声明缺数据 | 图例只写映射名，不写数值范围，`missing` 记 `encoding_no_data` |
| 导出失败 | 回退 matplotlib/内置渲染器，`renderer` 与 `fallback_reason` 写入 result |

## 8. 已知限制

- 基因/蛋白只按材料明写与常见词表判定，词表外实体标 `undetermined`，不靠大小写猜；
- 区室按句子关键词就近归属，跨句的主语继承未做；
- 布局未做交叉最小化，实体多时连线会穿过标签；
- 未导出 draw.io/GraphML；PDF 由 SVG 转出，字体需系统安装；
- 证据强度只区分三档，未接文献证据等级。

## 9. 自测

`tests/check.py` 跑三份材料：`pathway`（区室、反馈环、四类边）、`naming`（物种前缀、别名、家族、泛素化）、`encoded`（表达量颜色/大小、证据线宽）。当前三例均 0 FAIL。

## 10. 目录

```
SKILL.md
references/fields.md      spec 与 result 字段
scripts/parse_case.py     命名、语义、区室、SCC 布局、编码
scripts/render_svg.py     六层 SVG
scripts/export_assets.py  SVG → PNG/PDF（cairosvg→matplotlib→内置）
scripts/verify.py         校验与报告
scripts/run_case.py       案例入口
examples/                 三份材料与调用示例
tests/check.py            五项能力自测
```
