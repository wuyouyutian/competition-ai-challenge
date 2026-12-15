# 图形摘要 v2 改动与验收摘要

## 改前（v1）→ 改后（v2）

| 判据 | v1 | v2 |
|---|---|---|
| 1 来源闭环 | 4 面板有面板级 line/quote；3 份核心材料中实体 3 个、关系 0 个、数值 7 个，均无逐项 quote；SVG 实体 `data-source="canvas"` | 4 份材料：面板 14/14、实体 34/34、关系 11/11、数值 8/8 逐项 line+quote；`result.sources` 67/67、`result.values` 8/8 带 quote |
| 2 稳定复现 | 3 份 × 2 进程 × 3 文件，16 位截短哈希；无 panel_map 比较；无负控 | 4 份 × 2 独立进程/2 干净目录 × 4 文件（panel_map/SVG/PNG/PDF），完整 SHA-256；负控含改一字节、错行号等 7 条全部 FAIL |
| 3 可编辑源 | 六层 SVG，`<text>`；无改标签重导出测试；verify 12 项且含 `canvas_fit` 恒真、meta 自报几何；无实际 PNG/PDF 检查 | 六层 SVG，`<text>`；改结果标签 `68.4% → 68.4%EDITED` 后 SVG/PDF/PNG 同步变化（PNG 变更 1053 像素）；verify 26 项，实际 SVG 字号/文字框/图例 bbox，PNG 像素/DPI，PDF 打开/字体/文本层/pdf_mode |

## 验收命令

```bash
python tests/autotest.py       # 3 份解析 truth
python tests/coverage.py       # 4 份解析覆盖，含中文实体/多分句/无标签
python tests/determinism.py    # 同进程 SVG 两次
python tests/e2e.py            # 跨进程 4 文件完整哈希
python tests/check.py          # pass>0 + 关键能力门
python tests/negative_ga.py    # 7 条负控必须 FAIL
python tests/edit_test.py      # 改标签重导出三件同步
```

## 原始结果

- `tests/check.md` / `tests/check_report.json`：4 份均 26 pass / 0 fail / 0 缺关键能力。
- `tests/e2e.md` / `tests/e2e_report.json`：4 份 `panel_map.json`、SVG、PNG、PDF 完整哈希一致。
- `tests/negative_ga.md` / `tests/negative_ga_report.json`：7/7 负控被捕获。
- `tests/edit_test.md` / `tests/edit_test_report.json`：SVG/PDF/PNG 均变化，PDF 为 `vector`。
- `tests/coverage.md` / `tests/coverage_report.json`：4 份解析覆盖 PASS。

只声明跨进程，不声称跨机器；材料为自造回归 fixture，不代表组织方隐藏评测分数。
