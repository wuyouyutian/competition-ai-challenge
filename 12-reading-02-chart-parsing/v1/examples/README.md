# 最小调用示例

## 输入

- 图：`linear.pdf`（由 `tests/make_figures.py` 生成的四张自造图之一，矢量 PDF）
- 刻度：`ticks.json`

```json
{"x": [0, 2, 4, 6, 8, 10], "y_left": [0, 5, 10, 15, 20, 25], "kind": "line"}
```

## 一行命令

```bash
python scripts/read_chart.py linear.pdf --ticks ticks.json > parsed.json
```

## 示意输出

`example_output.json` 是**示例，不是正式案例结果**，且为便于阅读把 11 个点截成了 3 个（`n` 仍为 11）。

关键片段：

```json
{
 "status": "ok",
 "renderer": "vector",
 "frame": {"left": 57.6, "bottom": 38.02, "right": 414.72, "top": 304.13},
 "axes": {
  "left": {
   "axis_type": "linear",
   "basis": "相邻刻度差 [5, 5, 5, 5, 5]，差值极差比 1.000",
   "k": 0.3758, "b": -14.2857
  }
 },
 "series": [{
  "color": "#1F77B4", "axis": "left", "n": 11,
  "points": [[0.0, 3.0], [1.0, 5.0], [2.0, 7.0], "…"],
  "evidence": [[57.6, 91.24], [93.31, 69.95], [129.02, 48.66], "…"],
  "read_method": ["direct", "direct", "direct", "…"]
 }]
}
```

## 生成输入

```bash
FIG_DIR=./figures python tests/make_figures.py   # 写 PNG（位图链路）与 PDF（矢量链路）
FIG_DIR=./figures python tests/roundtrip.py      # 位图回环
FIG_DIR=./figures python tests/roundtrip_vector.py
python tests/ocr_eval.py                          # 刻度识别
```

测试图不入包（平台只收文本资源），需要时用上面命令重新生成。
