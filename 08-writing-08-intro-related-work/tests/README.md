# 自检素材说明

本目录文件**都是自检用的输入与片段，不是平台正式案例，也不是预制答案**。

| 文件 | 用途 |
|---|---|
| `sample_chunks.json` | 一篇真实论文（Wei & Qin 2022）的文本块，`key=wei2022micro` |
| `sample_source_wang.json` | **合成样例**（非真实文献）：为覆盖「数字能在原文找到」的分支而造的 3 个块，`key=wang2026mic` |
| `sample_plan.json` | 按 CARS 模型写的声明—证据计划（示例） |
| `sample_draft.md` | 由该计划生成的草稿（示例） |
| `sample_keys.json` / `sample_refs.json` | 引用键与元数据（示例） |
| `sample_moves.json` | 修辞移动抽取的示例输出 |
| `result_main.json` / `result_evidence.json` / `result_uncertainty.json` | 三份**片段**，只演示 `make_result.py` 入参格式，不含案例答案 |
| `run_test.sh` | 一条命令跑完整链路：移动抽取 → 大纲/草稿 → 事实性核对（正例+负例）→ 校验 → 案例入口 → 结果信封 |

```bash
bash tests/run_test.sh
```

`sample_source_wang.json` 中的数字（0.25 wt%、53%、24%）只用于验证核对逻辑，**不是真实实验数据**，请勿引用。
