# 科研图表解析 Skill（figure-reader）

把科研图表读成可复核的结构化数据：轴类型与刻度、曲线数据点、柱值与误差线，并保留原图位置。

- 矢量 PDF 优先读绘图指令，**误差 0.0019%**（54 个比对点，平均 0.00006%）
- 位图走轴检测 + 像素标定，误差 0.678%（53 个比对点，最大 2.14 px）
- 刻度文字用模板匹配识别小数、科学计数与单位前缀；14 pt 识别率 96%

## 目录

```
v1/
├── SKILL.md                 用法、触发、输入输出契约、分派规则、误差口径、限制
├── references/fields.md     result.json 字段定义
├── scripts/
│   ├── read_chart.py        统一入口：PDF/PNG 自动分派
│   ├── pdf_reader.py        矢量链路（pypdf 内容流 + pdftotext 词框）
│   ├── figure_reader.py     位图链路（轴检测、标定、曲线/柱/误差线）
│   ├── tick_ocr.py          刻度标签模板识别
│   ├── elements.py          图例/面板/显著性/比例尺检测
│   ├── table_check.py       图-表冲突比对
│   ├── consistency.py       重复解析一致性
│   └── analyze.py           完整入口（数值+要素+表+一致性）
├── examples/                最小调用示例与示意输出
└── tests/                   四套自测与报告
```

## 快速使用

```bash
python scripts/read_chart.py figure.pdf --ticks ticks.json > parsed.json
python scripts/analyze.py figure.png --ticks ticks.json --table data.csv --elements --consistency
```

`ticks.json`：

```json
{"x": [0, 2, 4], "y_left": [0, 5, 10], "kind": "line"}
```

刻度数值由平台 `ocr-tool` 或图注提供；拿不到时返回 `status=partial`、`axis_type=unknown`，不反推。

## 自测

```bash
FIG_DIR=./figures python tests/make_figures.py
FIG_DIR=./figures python tests/roundtrip.py
FIG_DIR=./figures python tests/roundtrip_vector.py
FIG_DIR=./figures ELEM_DIR=./elements python tests/coverage_eval.py
python tests/ocr_eval.py
```

测试用 PNG/PDF 不入库，可用 `make_figures.py` 重新生成。

## 主要限制

- 图例只检测色块与文字排布，不识别图例文字，未建立「图例标签→系列」映射；
- 子图编号只按轴框计面板数，`(a)/(b)` 文字未识别；
- 比例尺只给像素长度，数值与单位需 OCR；
- 9 pt 以下刻度识别率 38%（14 pt 为 96%）；
- 真实论文 PDF 的嵌套 `cm`、裁剪路径、多面板未覆盖。
