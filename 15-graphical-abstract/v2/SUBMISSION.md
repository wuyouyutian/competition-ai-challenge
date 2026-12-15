# SUBMISSION（v2）

## 好任务

图形摘要的难点不是把摘要排成四栏，而是图中每个实体、关系、数值都能回到材料中的具体行和原句，同时图本身是可继续编辑的源文件，并且同一输入能稳定复现。v2 保留 v1 的四要素、P1–P4 固定阅读顺序和六层 SVG，补上逐项来源、严格几何校验、改标签重导出和跨进程完整哈希验证。

## 好作品

唯一主入口：

```bash
python scripts/run_ga.py --case examples/case_full.json --out /tmp/ga-out
```

产出 `panel_map.json`、`graphical_abstract.svg`、`graphical_abstract.png`、`graphical_abstract.pdf`、`render_meta.json`、`result.json`、`verify_report.md`。

v2 的关键实现：

1. **逐项来源闭环**：实体、关系、数值都有 `source{line,quote}`；`result.sources` 和 `result.values` 逐项带 `quote`。
2. **严格校验**：`line+quote` 逐项验证；实际 SVG 字号、文字框、图例 bbox 从几何重算；检查 PNG 实际像素/DPI、PDF 打开/页数/字体嵌入/文本层/`pdf_mode`。
3. **可编辑源真实验证**：六层 SVG 文字均为 `<text>`；改 `value-1` 标签后重新导出，SVG/PDF/PNG 同步变化；若 PDF 走 `export_internal` 的 raster 回退，结果明确记录 `pdf_mode=raster`，不冒充矢量。
4. **稳定复现**：两个独立进程、两个干净目录比较 `panel_map.json`、SVG、PNG、PDF 的完整 SHA-256；只声明跨进程，不声称跨机器。
5. **负控**：改一字节、错行号、错 quote、缺实体/关系来源属性、实际字号降到 6、raster 模式自报等 7 条均按预期 FAIL。
6. **解析覆盖**：中文实体、多分句归属、无标签多要素句、`undetermined` / `missing` 状态保留。

## 好效果（本地固定 fixture，非官方评分）

- 4 份材料逐项来源：面板 14/14、实体 34/34、关系 11/11、数值 8/8；`result.sources` 67/67 带 `quote`，`result.values` 8/8 带 `quote` 与 `source`。
- 4 份材料均 26 pass / 0 fail，19 个关键能力门全部出现。
- 跨进程：4 份 × 4 文件（`panel_map.json`、SVG、PNG、PDF）完整哈希一致。
- 负控：7/7 被捕获；基线 26 pass / 0 fail。
- 改标签：`68.4% → 68.4%EDITED`，SVG/PDF/PNG 三件同步变化，PNG 变更 1053 像素，`pdf_mode=vector`。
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
```
