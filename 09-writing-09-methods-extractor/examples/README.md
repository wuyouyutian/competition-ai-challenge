# 示例说明（示意，非平台正式案例）

本目录只放**合成**的最小示例，运行后现场生成输出；不附带任何真实论文的成品，
避免与平台正式测评答案混淆。

| 路径 | 说明 |
|---|---|
| `input/section.txt` | 合成的三小节方法章节（5N 纯度、200 g、5 mm/h、10⁻³ Pa、三次重复），只用于演示接口 |
| `input/process_config.json` | 合成的工艺配置（炉型、区熔长度、进料速率、真空度、道次、种子、commit） |
| `input/run_log.txt` | 合成的运行日志（抽真空过程、三道次起止、降温、成品质量） |
| `case.json` | 示例 manifest，演示 `case_id` / `output_contract` / 三类材料路径 |

```bash
python scripts/methods_extract.py --case examples/case.json -o /tmp/example_out
```

预期（本机实测，见 `SKILL.md` 第六节）：

- 9 行参数、6 类；六要素覆盖 5 有 1 缺（复现与限制）；数字回溯 8 个数字 0 个找不到；
- 材料对齐 **7 一致 / 1 冲突 / 3 正文漏写**：冲突项是配置 `chamber_pressure_pa: 5e-4`
  与正文 `10−3 Pa`——这是**故意留的**，用来演示冲突判定和"以材料为准"的处置；
- 复现清单 7 项：`seed` / 代码版本 / 重复次数有来源，环境、数据版本、运行命令标缺失；
- `result.json` 的 `run_status.state=partial`，`uncertainty` 里既有 `param_conflict`
  也有 `repro_gap` 与缺项，交给人工确认。

把配置里的 `5e-4` 改成 `1e-3` 再跑，冲突消失（对齐变成 8 一致 / 0 冲突）、
`uncertainty` 里的 `param_conflict` 不再出现，只剩缺项与复现缺口的 `partial`——
可以用这个验证工具确实在读材料，而不是写死结论。

真实论文上的实测数字见 `SKILL.md` 第六节；那部分是作者运行记录，输出文件不随包提交。
