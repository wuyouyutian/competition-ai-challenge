# 示例说明（示意，非平台正式案例）

本目录只放**合成**的最小示例，运行后现场生成输出；不附带任何真实论文的成品，
避免与平台正式测评答案混淆。

| 路径 | 说明 |
|---|---|
| `input/section.txt` | 合成的三小节方法章节（5N 纯度、200 g、5 mm/h、10⁻³ Pa、三次重复），只用于演示接口 |
| `case.json` | 示例 manifest，演示 `case_id` / `output_contract` / 材料路径 |

```bash
python scripts/methods_extract.py --case examples/case.json -o /tmp/example_out
```

预期：9 行参数、六要素覆盖 5 有 1 缺（复现与限制）、数字回溯 0 个找不到；
`result.json` 的 `run_status.state=partial`，因为还有缺项要人工确认。

真实论文上的实测数字见 `SKILL.md` 第六节；那部分是作者运行记录，输出文件不随包提交。
