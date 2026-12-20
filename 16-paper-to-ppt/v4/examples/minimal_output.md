# 最小示例输出（示意，不是正式案例结果）

先运行以下命令生成演示用模板（模板二进制不进入提交包）：

```bash
python examples/make_template.py --out /tmp/template.pptx
python scripts/run_case.py --case examples/minimal_case.json --out /tmp/minimal-out
```

`/tmp/minimal-out/` 中会生成：

- `deck.pptx`：按模板占位符填充的可编辑演示；
- `storyline.json` / `paper.json`：页级主张与逐字证据；
- `result.json`：状态、来源、缺失项、不确定性与 `output_contract`；
- `change_log.json`：模板/起始 deck 与降级记录；
- `preview.pdf` / `preview.png`：渲染预览（若本机有 LibreOffice/poppler）。

`result.json` 的示意片段（字段结构示例；实际值由输入和工具可用性决定）：

```json
{
  "_note": "示意输出，不是正式案例结果",
  "case_id": "minimal-example",
  "status": "ok",
  "sources": [
    {"type": "case_json", "path": "examples/minimal_case.json"},
    {"type": "material", "path": "examples/paper.md", "extraction": "text"},
    {"type": "template", "path": "/tmp/template.pptx"}
  ],
  "uncertainty": [],
  "missing": [],
  "output_contract": {"language": "zh", "notes": true, "previews": ["pdf", "png"], "slide_count_max": 8},
  "context": {"audience": "组会", "time_minutes": 8, "deck_mode": "template", "slide_limit": 8},
  "artifacts": {"deck": {"path": "deck.pptx", "exists": true}}
}
```

页面主张示意（来自示例论文，非正式测试答案）：

- 第 1 页：标题与贡献；claim 逐字取自论文摘要；
- 第 4 页：核心方法；`evidence_refs` 指向 `图 1`/`表 1` 与对应章节；
- 第 5 页：结果证据；claim 为“结果显示肿瘤抑制率提高 68.4%，IC50 降至 0.42 μmol/L。”，`values` 保留原文数值与单位。

注意：以上数值与状态仅用于说明输出结构；实际运行结果以 `result.json` 为准。
