# 示意输出（示例，不是正式案例结果）

本目录是对 `examples/workorder_relation.txt` 的一次实际运行的复制，用来说明接口与产物形态：

| 文件 | 说明 |
|---|---|
| `figure.svg` | 分层 SVG，5 个 `layer-*` 组，图元带 `data-source="L<n>"` |
| `figure.png` | 由该 SVG 渲染（200 dpi 示例）；**PNG 不入包**，按下方命令本地生成 |

复现命令：

```bash
python scripts/case_runner.py --case examples/case.json --out /tmp/out --work /tmp/work --dpi 200
```

正式运行会额外产出 `figure.png`、`figure.pdf`、`spec.json`、`verify_report.md` 与 `result.json`。提交包只保留文本资源，二进制产物在运行时生成。

**该输出仅为示例，不得当作平台固定案例的结果或评分依据。**
