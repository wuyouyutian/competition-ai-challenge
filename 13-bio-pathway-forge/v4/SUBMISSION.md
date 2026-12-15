# SUBMISSION（v4）

## 好任务

生物机制图与通路图不是装饰性插图，而是一份可以被逐条质疑的机制陈述。v4 在 v3 的诚实闭环上补四件事：已有图稿的保留来源编辑、分句/被动/英文关系召回与材料覆盖审计、窄列与密集格的可读性修复、以及导出 PDF 的原始字节确定性。公开可核验的证据只有本仓库的脚本、示例与本地报告；本文件不写任何未在平台出分的分数。

## 好作品

调用入口不变：

```bash
python scripts/run_case.py --case examples/case_pathway.json --out /app/output
python scripts/edit_case.py --case examples/case_edit.json --out /app/output
```

v4 四条工作线：

1. **输入双分支（source 生成 vs starting figure 编辑）**
   - `load_case.py` 识别 `starting_figure`/`starting_svg`/`existing_svg`/`figure_in`/`old_svg` 与已知文件名；无文本材料时才扫目录，多候选报 `starting_figure_ambiguous`，不取第一个；
   - 新增 `read_svg_spec.py`（自家格式往返：`data-bbox`/`data-center` 全精度几何、`<metadata id="bio-spec-meta">` 指标与来源）与 `edit_case.py`（`rename_label`/`set_metric`/`add_edge`/`remove_edge`/`set_compartment`；坏 id 报 `edit_target_not_found` 且退出码 1）；
   - `render_svg.py` 补 `data-from`/`data-to`/`data-label`/`data-verb`；`run_case.py` 按 `input_mode` 分派（`source_generate`/`starting_figure`/`starting_figure_raster`/`structured_source`）；
   - `verify.py` 新增 `edit_preserved`：未编辑实体 x/y/w/h 与 `data-source` 必须与起始图一致（容差 0.05px），共 5/5 通过；
   - 外部 SVG（无 `data-*`）按 `<text>` 重建实体、provenance=`inherited`，不冒充 line+quote、不造边；位图记 `starting_figure_raster`、拒绝编辑、不做 OCR；
   - `case.json` 自带 `entities`/`relations`/`metrics` 时真正进入 `run_case`（`structured_source`），来源标 `structured`。

2. **解析召回与覆盖审计**
   - `parse_case.py` 行内按 `。；，` 分句，再按“连接词+动词”切并列谓语；支持主动式、被动式 `X 被 Y 磷酸化` → Y→X、英文动词表与 `is phosphorylated by`、`A -> B (type)` 箭头；停用词与区室词过滤；区室只作用于本分句；同行无主语分句继承最近主语；
   - 新增 `coverage` 字段（`claimed_lines`/`uncovered`/`ignored_lines`），未覆盖的实质行记 `material_line_uncovered:L{n}` 并入 `missing`，`verify.py` 新增 `material_coverage`；无关系的清单输入补 `missing.relations`；
   - `edge_semantics` 改为 ≥1 种边型（无边记 skipped）；`level_compact` 改为列宽报告、不 FAIL。

3. **可读性**
   - `render_svg.py` 列宽 `min(210, 1000/n_lev)`，列宽不足时 `base_w=min(150, col_w-20)`、`base_h=base_w*62/150` 同比缩放（size 相对比例不变）；同一 (层级, 区室) 格超过 `floor(band_h/74)` 时把该区室带加高到 `n*74+8`，图例起点与画布高随之下移；
   - 实体标签墨色按自身 fill 相对亮度在 `#FFFFFF`/`#000000` 间选，WCAG 对比度 ≥4.5；
   - `verify.py` 新增 `layout_no_overlap`：实体矩形两两相交=0。

4. **PDF 原始字节确定性**
   - `export_assets.py` 的 matplotlib 导出固定 `CreationDate`/`ModDate`/`Creator`/`Producer`；
   - `tests/hard_verify.py` 去掉 PDF 规范化，直接比较 SVG/PNG/PDF 原始字节 SHA-256，仍为 12/12。

保留的 v2/v3 修复：同名实体区室更新与 `compartment_history`/`compartment_source`、跨膜受体冲突、Tarjan SCC、四类来源（实体/边/数值/编码）、`_source_ok()` 行号+quote 双校验、缺属性直接 FAIL、图例 bbox 独立重算、`size=表达量` 实体缩放与三档尺寸图例、无环 SCC 记 `skipped`、partial/missing 诚实状态、txt/md/PDF 输入。

## 好效果（本地校准，不是官方分数）

### 严格闭环数字（`tests/check.py`，v4）

| 案例 | pass | fail | skipped | 状态 |
|---|---:|---:|---:|---|
| pathway | 32 | 0 | 0 | partial（mTOR 类型未定） |
| naming | 32 | 0 | 0 | success |
| encoded | 30 | 0 | 2 | success（无环，SCC/反馈边不适用） |
| full | 30 | 0 | 2 | partial（XYZ1 类型未定） |

四例均 0 FAIL，五项能力全部触发；与 v3 的 30/30/28/28 相比各 +2，来自新增的 `material_coverage` 与 `layout_no_overlap`。

### 严格负控

`python tests/strict_negative_cases.py` 退出 0，六条全部按预期 FAIL（错行号、quote 不在本行、缺 `data-compartment`/`stroke-width`、图例自报 bbox、color map 不一致、导出失败）；旧 `tests/negative_cases.py` 4/4 捕获。

### 两进程两目录原始字节哈希

`python tests/hard_verify.py`：四份材料 × 两个独立进程/两个干净目录，SVG/PNG/PDF **12/12** 原始字节一致（不再规范化 PDF metadata），`cross_process.mismatches=[]`；编辑重导出 PASS；size 档 `0.780/0.890/0.922/1.000`。只声称同机跨进程两干净目录，不声称跨机器。

### v4 新增验收

| 测试 | 结果 | 要点 |
|---|---|---|
| `tests/edit_v4.py` | 12/12 | `input_mode=starting_figure`，4 条 edits、`edits_failed=[]`；未编辑 5/5 实体几何与来源原样；`pdftotext` 含 `EGF_X`；仅改名场景 PNG 差异 bbox `[259,301,402,345]` 在实体框 `[209.4,296.6,445.9,394.3]` px 内；`data-node-scale` 0.890→0.862 且尺寸图例 3 档；两次运行 SVG/PNG sha256 相等；坏 id/多 SVG/位图/外部 SVG/结构化输入各自按预期 |
| `tests/parse_v4.py` | 7/7 | en 5 实体/4 边（activation×2、inhibition、AKT→mTOR 磷酸化）；zh 6 实体/6 边、`进而/并/膜上/的转录` 不成实体、AKT→EGFR 磷酸化、PTEN/AKT/FOXO1 落 intracellular；list 4 实体/0 边且 `missing` 非空；unknown 行 `coverage.uncovered=[L2]`、`status=partial` |
| `tests/layout_v4.py` | 4/4 | chain8（8 实体，修复前 5 对相交）、chain10（10 实体，修复前 9 对）与 branch4（7 实体，触发区室带加高 190→304px）重叠对均为 0；encoded 最小标签对比度 5.352，naming/pathway/full 为 7.253/7.253/5.352 |

报告：`tests/hard_verify_report.json`、`tests/strict_negative_report.json`、`tests/edit_v4_report.json`、`tests/parse_v4_report.json`、`tests/layout_v4_report.json`。

## 边界

- 主语继承只在同一行内跨分句生效；跨行主语继承、否定句未建模；词表外实体仍记 `undetermined`，不猜类型。
- 区室只按显式区室词更新；无区室词时继承上一行并写 `compartment_source`，可能继承错误。
- 不支持多级膜系统/细胞器连续梯度；扫描图或无文本层 PDF 需外部 OCR；位图不做编辑。
- 外部 SVG（无 `data-*`）只按 `<text>` 重建实体，不推断边，也不做几何保留编辑。
- 布局未做交叉最小化；图例每项一行，图例多时画布变高。
- 未导出 draw.io/GraphML；PDF 依赖系统 CJK 字体。
- 硬验证为同机两进程、两干净目录；未做真实跨机器实验，不声称跨机器一致。
- 示例与测试是自造校准材料，不是平台正式案例；v4 尚未提交平台评分，本文件不写未出分的分数。
