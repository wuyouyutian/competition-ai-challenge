# 示例

| 文件 | 覆盖能力 | 结果（`tests/check.py`） |
|---|---|---|
| `pathway.txt` | 区室更正、反馈环（MYC→EGFR）、磷酸化/抑制/结合、证据线宽 | 32 项通过 / 0 FAIL |
| `naming.txt` | 物种前缀 h/m、别名 p53=TP53、家族 BRCA1/BRCA2、泛素化 | 32 / 0 |
| `encoded.txt` | 表达量→颜色/大小、证据→线宽、三档色阶图例 | 30 / 0（2 skipped） |
| `full.txt` | 表达量/显著性/时间点/证据四类编码 | 30 / 0（2 skipped） |
| `negative_compartment.txt` | 跨膜受体膜外/胞内冲突 | partial，`compartment_conflict` |

v4 新增示例：

| 文件 | 用途 |
|---|---|
| `edit_pathway.txt` + `starting_pathway.svg` + `case_edit.json` | 在已有 SVG 上做 4 条编辑（改名、改表达量、加边、删边） |
| `parse_en.txt` / `parse_zh.txt` / `parse_list.txt` / `parse_unknown.txt` | 英文并列、中文被动+并列、列表声明、未知谓语（覆盖审计） |
| `layout_chain8.txt` / `layout_chain10.txt` / `layout_branch4.txt` | 窄列与密集格的布局压力例 |

运行：

```bash
python scripts/run_case.py --case examples/case_pathway.json --out /tmp/out
python scripts/edit_case.py --case examples/case_edit.json --out /tmp/out
```

输出 `figure.svg/png/pdf`、`spec.json`、`result.json`、`verify_report.md`。示例材料为自造，用于自测接口，不是平台正式案例。
