# 自测

## 解析真值

```bash
python tests/autotest.py
```

三份步骤材料的编号、顺序、类型、边集合和 `missing` 与 `truth/*.json` 对照。

## A+ 端到端

```bash
python tests/aplus_e2e.py
```

输出 `tests/aplus_report.json`，覆盖：

- 步骤：linear / parallel / loop（loop 必须为 partial）；
- 技术路线：`stages_three_phase.json`；
- 装置 spike：`spike_apparatus.json`；
- 长文本：PDF 全文可提取；
- PDF 输入：`pdftotext` 适配。

测试只在临时目录写图，不把正式输出放进 Skill 包。
