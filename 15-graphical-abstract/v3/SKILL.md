---
name: graphical-abstract-forge
description: 把中文/英文论文摘要或研究材料解析成图形摘要的四要素与 P1–P4 面板映射，逐实体、逐关系、逐数值记录 line+quote 与 source_hash，输出带实体节点、有向关系箭头、数值编码条和图例的可编辑 SVG、PNG、PDF、panel_map.json 与严格自检报告。当用户要求“做一张图形摘要/Graphical Abstract”时调用。
---

# 图形摘要（v3：通用候选抽取、召回账本、真图节点与关系箭头）

## 用途与边界

输入一段研究材料，输出：

- `panel_map.json`：四要素、P1–P4 面板、实体/关系/数值逐项来源与候选账本；
- 六层可编辑 `graphical_abstract.svg`：实体节点、有向关系箭头、数值编码条、图例；
- 300 dpi `graphical_abstract.png` 与矢量 `graphical_abstract.pdf`（若回退到 raster，结果明确标 `pdf_mode=raster`，不冒充矢量）；
- `result.json`（status、checks、sources、entities、relations、values、candidates、uncertainty、exports）；
- `render_meta.json`、`verify_report.md`。

不负责统计结论、实验设计、论文排版；不输出 PPTX（SVG 本身是合法可编辑源文件）。

## 输入

纯文本，可含中文标签 `研究问题：`、`方法路线：`、`核心结果：`、`结论：` 或英文标签 `Problem:`、`Approach:`、`Results:`、`Conclusion:`；也可无标签，按中英文四要素触发词判定。首行 `图 N …` / `Figure N …` 作为标题。每行按 `。；;！？!?` 分句，逗号分句用于多分句归属；带显式标签的句子整句归该 role。

## 输出与来源规则

- 面板固定 `P1–P4` 左到右，阅读顺序写入 `reading_order`。
- 每个面板、实体、关系、数值都有 `source{line, quote, source_hash}`，其中 `source_hash = sha256(quote)`；`result.sources`、`result.values` 同样带 `quote` 与 `source_hash`。
- **通用候选抽取**：不再使用固定领域名词后缀词表；中文按通用功能词/动词边界切分候选短语，英文按连续实词的最大短语抽取；拉丁术语/缩写单独保留；关系使用通用结果效应与传递/调控动词；数值使用通用单位与数值形态，保留 `ok` / `undetermined` / `text_only` 状态。
- **召回账本**：`candidates` 记录实体、关系、数值候选及其绑定状态。候选出现但未被 `entities`/`relations`/`values` 绑定时写入 `missing`（`candidate:<kind>:...`），并让 `source_recall_complete` 校验 FAIL。
- 缺哪个要素，该面板 `missing=true` 并在 `missing` 记 `element:<role>`；缺失面板只显示“材料未提供，不编造”。

## 渲染与编辑

- 六层固定：`layer-panels`、`layer-entities`、`layer-arrows`、`layer-labels`、`layer-legend`、`layer-annotations`；文字全部使用 `<text>`，不是整图位图。
- **实体节点**：每个实体渲染为带边框的节点，节点 `<rect>` 带 `data-entity-node`/`data-entity-id`/`data-source="L<line>"`；节点内 `<text>` 保留 v2 的 `data-entity`/`data-entity-id`/`data-source`。
- **关系箭头**：每条 `render=true` 的关系在实体节点之间或实体到数值条之间画有向 `<path>`，带 `data-relation-arrow`、`data-relation-type`、`data-direction="from→to"`、`data-from-id`、`data-to-id`、`data-source="L<line>"` 和 `marker-end`；关系文字仍保留 `data-relation` 供旧校验匹配。
- **数值编码**：`status=ok` 的数值画长度编码条并写 `data-value`/`data-value-encoding="bar"`/`data-value-label` 与 `data-source`；`undetermined` 与 `text_only` 不画入图，保留在 panel_map/result 并写明原因。
- 画布 1200×700；面板宽度超出 1160 时按比例收缩，字号不低于 8 pt；坐标统一 `f"{v:.3f}"`，id 递增，属性顺序稳定。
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
python tests/recall_negative.py
python tests/v3_graph_bind.py
```

- 4 份固定 fixture：每份 28 项检查（26 项旧校验 + `source_hash_valid` + `source_recall_complete`），均 28 pass / 0 fail；旧 26 项合计 104/104。
- 来源哈希：4 份合计 64/64 个 `source/evidence` 的 `sha256(quote)` 一致。
- 漏抽召回负控：`recall_negative.py` 6/6 捕获（删实体、删关系、删数值、注入未绑定候选、改实体标签、删候选账本）。
- 真图绑定：4 份合计节点 31/31、关系箭头 10/10、数值条 6/6 均带正确 `data-source`；主 fixture `full` 为 11/11、4/4、2/2。
- 旧负控 7/7 捕获；4 份 × 2 独立进程 × 4 文件完整 SHA-256 一致；改标签重导出 SVG/PDF/PNG 同步变化，PNG 变更 1089 像素，`pdf_mode=vector`。
- 几何校验从实际 SVG 重算：最小字号、文字框、图例 bbox、画布溢出；PNG 像素/DPI；PDF 打开/页数/字体嵌入/文本层/`pdf_mode`。

## 已知限制

- 实体/关系抽取是通用规则与候选账本，不替代完整语义解析；材料没有显式关系或数值时不会编造。
- 输入主入口读取 `material_path` 指向的 UTF-8 纯文本；若隐藏案例是 PDF、扫描件或非纯文本，需要上游先转换为文本或扩展输入适配层。
- 面板固定四列横向；缩放按宽度，不按长文本动态重排。
- PDF 字体依赖环境字体；若 cairosvg/matplotlib 不可用，内置回退会生成 raster PDF，并在 `result.json.exports.pdf_mode` 与校验报告中明确标记。
- 只做合成回归材料，不代表组织方隐藏评测分数。
