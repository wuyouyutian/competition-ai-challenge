# SUBMISSION

## 好任务

这个任务解决的是“机制图看起来像图，但无法被逐条核对”的问题。题面列出的典型失败包括：名词被平铺成一圈节点、关系随意连线、激活与抑制不分；通路方向或区室位置画错；图例与颜色/线宽不一致；只有位图没有可编辑源文件；标注数值找不到数据来源。

本作品把一段机制材料转成可编辑 SVG/PDF/PNG，同时把**每个实体、每条边、每个数值、每个编码声明**都落到材料行号和逐字 quote 上；图例由这些已带来源的边和编码生成。对应实现是 `scripts/parse_case.py` 的 `parse_material()`、`scripts/render_svg.py` 的 `render()`、`scripts/verify.py` 的 `check_spec()`；字段定义见 `references/fields.md`。

## 好作品

### 怎么用

```bash
python scripts/run_case.py --case /input/case.json --out /app/output
```

`scripts/load_case.py` 负责解析 `/input/case.json`，支持 `material_path`、`content`、`material_text` 和带文本层的 PDF；`material_path` 可以是 txt/md/pdf。

### 关键流程

1. `parse_case.py`：按行抽实体、边、区室、编码和 metrics；`add_entity()` 维护 `compartment_history`/`compartment_source`，同名实体在后续明确区室行更新。
2. `layout()`：DFS 找反馈边，DAG 最长路径分层，Tarjan SCC 报告；短环同层，长反馈环保留上下游顺序。
3. `render_svg.py`：输出六层 SVG；实体写 `data-entity`/`data-compartment`，边写 `data-rel`/`data-rel-type`/`data-evidence`，图例项写 `data-legend-key`，图例组写 `data-legend-bbox`。
4. `export_assets.py`：SVG → PNG/PDF。
5. `verify.py`：逐项检查来源、区室、SCC、图例 bbox/颜色/线宽、PNG 像素/DPI、PDF 页数/字体嵌入/文本层。

### 输入与输出

输入示例见 `examples/case_pathway.json` 和 `examples/pathway.txt`。输出：

- `figure.svg`：可编辑源文件，文字为 `<text>`；
- `figure.png` / `figure.pdf`；
- `spec.json`：`entities[].source`、`edges[].source`、`metric_sources`、`encoding_source`、`compartment_history`、`legend_items`；
- `verify_report.md`：实体来源表、边来源表、数值与编码来源表、区室冲突、SCC；
- `result.json`：`status`、`checks`、`sources`、`uncertainty`、`compartment_conflicts`。

### 适用条件

适用于材料明确写出关系动词（激活、抑制、磷酸化、泛素化、结合、募集、转运、包含）和区室词（膜外、膜上、胞内、核内）的文本。每条关系需要是简单主动句；实体类型优先按材料明写的“蛋白/基因/受体/激酶”等判定，词表见 `parse_case.py` 的 `GENE_VOCAB`/`PROTEIN_VOCAB`。

## 好效果

不报分数，只列可核验的不变量和可复跑协议。

### 可核验不变量

1. **区室可核对**：`bohrium/bio-v2-evidence/after/pathway/spec.json` 中 EGFR 为 `compartment: "membrane"`、PI3K 为 `"intracellular"`；同一实体的 `compartment_history` 分别记录 `L2 膜外 → L3 膜上` 和 `L3 膜上 → L4 胞内`。`figure.svg` 对应实体的 `data-compartment` 为 `membrane`/`intracellular`；`verify_report.md` 的实体表有“区室证据”列，区分“明确/继承”。
2. **来源逐字可查**：`spec.json` 中每个 `entities[].source`、`edges[].source`、`metric_sources`、`encoding_source` 都有 `line` 和 `quote`；`result.json` 的 `sources` 同时包含 `entities`、`edges`、`metrics`、`encodings` 四类，不再只列实体。`verify.py` 的 `source_verbatim` 检查 quote 是否在原文对应行逐字出现。
3. **图例不越界**：`render_svg.py` 的 `_legend_rows()` 每个图例项一行，`data-legend-bbox` 由实际项目宽度计算；`verify.py` 的 `legend_in_canvas` 读取该 bbox 与画布尺寸比较。`encoded` 的当前 bbox 为 `(70,678,249.5,988)`，画布 `1200x1120`。
4. **假检查会失败**：`verify.py` 的 `scc_detected` 只在 `len(cyc) > 0` 时 PASS，无环记 `skipped`；`compartment_render_match` 逐实体比较 spec 与 SVG；`legend_in_canvas` 对实际 `X*200` 图例返回 FAIL（`bbox=(70,678,1576,708) canvas=1200x840`）；删除 `edge-1.source` 或某个 metric 的 `metric_sources` 时 `source_verbatim` FAIL。
5. **导出有实测**：`verify.py` 用 Pillow 读 PNG 实际像素/DPI，用 `pdfinfo` 查页数、`pdffonts` 查字体嵌入、`pdftotext` 查实体/图例文本层；工具缺失记 `skipped`，不算 PASS。当前 `pathway` 的 PNG 为 `2126x1834`、DPI `299.999`，PDF 2 个字体均为 `emb=yes`。
6. **负例可执行**：`tests/negative_cases.py` 四个负例分别验证 `compartment_conflict`（`partial` + `compartment_conflict`）、边无 quote（`source_verbatim` FAIL）、图例实际超宽（`legend_in_canvas` FAIL）、数值无 source（`source_verbatim` FAIL）。运行输出的 JSON 见 `bohrium/bio-v2-evidence/negative_tests.txt`，四个键均为 `pass: true`。

### 可复跑协议

```bash
cd skill-83d4f050-v2
python tests/check.py
python tests/negative_cases.py

for c in pathway naming encoded full; do
  python scripts/run_case.py --case examples/case_$c.json --out /tmp/bio-$c
done
```

`tests/check.py` 当前输出四例 `0 FAIL`；`tests/negative_cases.py` 退出码为 0；`run_case.py` 生成 `figure.svg`、`figure.png`、`figure.pdf`、`spec.json`、`result.json`、`verify_report.md`。看结果时优先核对 `result.json.checks`、`result.json.sources`、`result.json.uncertainty` 和 `verify_report.md` 的三张来源表。

## 边界

- **复杂区室结构**：只识别显式的“膜外/膜上/胞内/核内”词，不支持多级膜系统、细胞器连续梯度、组织/器官层级；没有区室词时沿用上一行状态，仍可能继承错误。实现见 `parse_case.py` 的 `_zone_of()` 和 `add_entity()`；跨膜受体只在“膜外/胞内”同时出现时记 `compartment_conflict`，其余冲突不推断。
- **非文本输入**：`load_case.py` 只处理文本文件或带文本层的 PDF；扫描图、照片、纯图像 PDF 需要外部 OCR，当前不覆盖。
- **图例极多时**：每个图例项占一行，画布高度随项目数增长；没有多栏压缩、分页或投稿页高约束，极多图例可能得到很高的图。`legend_in_canvas` 只保证不越界，不保证版面美观。
- **语义解析**：边解析基于 `REL_RE` 和 `VERBS`，只覆盖简单主动句；被动句、否定句、跨句并列多实体、长距离指代未覆盖；未做交叉最小化，实体多时连线可能穿过标签。
- **导出格式**：未导出 draw.io/GraphML；PDF 由 SVG 转出，依赖系统 CJK 字体；字体缺失时导出检查可能跳过，不能当作版面已验证。
