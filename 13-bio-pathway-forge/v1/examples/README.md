# 示例

| 文件 | 覆盖能力 | 结果 |
|---|---|---|
| `pathway.txt` | 区室、反馈环（MYC→EGFR）、磷酸化/抑制/结合、证据线宽 | 16 项通过 / 0 FAIL |
| `naming.txt` | 物种前缀 h/m、别名 p53=TP53、家族 BRCA1/BRCA2、泛素化 | 16 / 0 |
| `encoded.txt` | 表达量→颜色/大小、证据→线宽、三档色阶图例 | 17 / 0 |

运行：

```bash
python scripts/run_case.py --case examples/case_pathway.json --out /tmp/out
```

输出 `figure.svg/png/pdf`、`spec.json`、`result.json`、`verify_report.md`。示例材料为自造，用于自测接口，不是平台正式案例。
