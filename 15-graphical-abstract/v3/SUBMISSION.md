# SUBMISSION（v3）

## 好任务

图形摘要的难点不是把摘要排成四栏，而是图中的每个实体、关系与数值都能回到材料中的具体行和原句，同时图本身可继续编辑，并且同一输入能稳定复现。v3 保留 v2 的四要素、P1–P4 阅读顺序、逐项 `line+quote`、严格几何/导出校验、改标签重导出和跨进程哈希；新增两项：通用中英文候选抽取 + 漏抽召回账本，以及实体节点/有向关系箭头/数值编码条的真图渲染。

## 好作品

唯一主入口：

```bash
python scripts/run_ga.py --case examples/case_full.json --out /tmp/ga-out
```

产出 `panel_map.json`、`graphical_abstract.svg`、`graphical_abstract.png`、`graphical_abstract.pdf`、`render_meta.json`、`result.json`、`verify_report.md`。

v3 的关键实现：

1. **通用抽取与召回**：去掉固定领域名词后缀词表；中文按通用功能词/动词边界切候选短语，英文按连续实词最大短语抽取；关系/数值使用通用规则；`candidates` 账本记录实体/关系/数值候选，出现但未绑定即写入 `missing` 并让 `source_recall_complete` FAIL。
2. **来源哈希**：所有 source/evidence 增加 `source_hash = sha256(quote)`；`result.sources` 与 `result.values` 同步带 `source_hash`。
3. **真图结构**：实体从文字行升级为带边框节点；`render=true` 的关系画为带 `data-relation-type`/`data-direction` 的有向箭头（实体→实体或实体→数值条）；数值条保持长度编码和图例；每个节点/箭头/数值条都带 `data-source="L<line>"`，同时保留 v2 的 `<text>` 与六层结构。
4. **严格校验**：保留 v2 的 26 项检查（line+quote、实际 SVG 几何、PNG 像素/DPI、PDF 打开/字体/文本层/vector、图例/画布/缺失面板等），新增 `source_hash_valid` 与 `source_recall_complete`，共 28 项。
5. **稳定复现**：两个独立进程、两个干净目录比较 `panel_map.json`、SVG、PNG、PDF 的完整 SHA-256；PDF metadata 固定；只声明跨进程，不声称跨机器。
6. **旧负控不退化**：改一字节、错行号、错 quote、缺实体/关系来源属性、实际字号降到 6、raster 模式自报等 7 条仍全部 FAIL；另加 6 条漏抽召回负控。

## 好效果（本地固定 fixture，非官方评分）

- 4 份材料：实体 31、关系 11、数值 8（另有 `undetermined` 1 个、`text_only` 1 个）；逐项 `line+quote` 与 `source_hash` 检查，合计 64/64 个 source/evidence 哈希一致。
- 4 份材料每份 28 pass / 0 fail：其中旧 26 项合计 104/104；新增 `source_hash_valid`、`source_recall_complete` 全 pass。
- 漏抽召回负控：6/6 被捕获，均失败于 `source_recall_complete`。
- 真图绑定：4 份合计节点 31/31、关系箭头 10/10、数值条 6/6；主 fixture `full` 为节点 11/11、箭头 4/4、数值 2/2。
- 旧负控：7/7 被捕获；基线 28 pass / 0 fail。
- 改标签：`68.4% → 68.4%EDITED`，SVG/PDF/PNG 三件同步变化，PNG 变更 1089 像素，`pdf_mode=vector`。
- 跨进程：4 份 × 2 独立进程 × 4 文件完整哈希一致（16/16 文件哈希一致）。
- 材料为自造回归 fixture，不代表组织方隐藏评测分数。

## 复现命令

```bash
python scripts/parse_ga.py examples/full.txt --out /tmp/panel_map.json --case-id full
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
