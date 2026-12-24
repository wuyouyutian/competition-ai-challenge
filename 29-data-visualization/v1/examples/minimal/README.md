# 最小示例（合成样例，非真实 UCI 数据/非正式答案）

`data.csv` 是接口与回归自检用的 18 行合成数据，不代表真实 UCI Iris 或任何正式案例结果。`result.example.json` 为紧凑示意输出；完整运行会在 `/app/output` 生成 5 张图（PNG/PDF/SVG）、`data/*.csv`、`code/`、`plot_specs.json`、`figure_captions.json`、`statistics.json`、`cleaning_report.json` 等实际文件。提交包只包含文本，运行产物不放进包内。

在 Skill 根目录运行：

```bash
python3 scripts/visualize_data.py examples/minimal/case.json examples/minimal/task.md /tmp/example-viz-out
```

示例预期 `status=completed`、`figures` 有 5 个（分布/散点/分组/相关热图/类别计数）、每个图有 300dpi PNG + PDF/SVG、图注含 n 与统计方法、`chart_selection` 说明推荐与不推荐图型、`cleaning_report` 记录清洗规则、`code` 指向可复跑代码。
