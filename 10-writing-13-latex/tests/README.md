# 自检素材说明

本目录的文件**都是自检用的输入与片段，不是平台正式案例，也不是预制答案**。

| 文件 | 用途 |
|---|---|
| `sample_draft.md` | 自检草稿（中文，含 `[@key]` 引用、表格、列表） |
| `sample_refs.json` | 对应参考文献（2 条）—— 喂给 `make_bib.py` |
| `sample_refs.bib` | 上面转换后的 BibTeX（供对照检查作者写法） |
| `sample_case.json` | 案例清单样例：`case_id` + 材料路径 + `output_contract`，供 `case_runner.py` 走通 |
| `result_main.json` / `result_evidence.json` / `result_uncertainty.json` | 三份**片段**，只用来演示 `make_result.py` 的入参格式；不含任何案例答案 |
| `run_test.sh` | 一条命令跑完整链路：转换 → 静态检查 → 编译（含 bibtex）→ 案例入口 → 结果信封 → 重复运行 → 压力与模板分支 |
| `check_repeat.py` | 同一工作目录连续运行两次，结果必须一致 |
| `check_stress.py` | 公式、代码环境、缺图、引用、表格对齐与脚注断言 |
| `check_template.py` | 模板分支的宏包补全、脚注配对与告警文件断言 |
| `check_engine.py` | **无 TeX 也能测编译**：造一个假引擎，驱动「失败 / 有 PDF 但引用未解析 / 干净」三条分支，断言错误条数、根因归并、状态判定与 PDF 不伪造 |
| `check_lint.py` | 静态检查负例：表格列数不符、公式缺 label、ctex+inputenc 冲突、hyperref 顺序，并确认正常文本不误报 |
| `logs/broken_log.txt` | 6 条错误的旧式 XeLaTeX 日志（缺宏包/缺字体/数学模式/缺图/派生） |
| `logs/filelineerror_log.txt` | `-file-line-error` 格式日志，同一根因（缺 booktabs）出现三次，用于验证归并 |
| `logs/clean_log.txt` | 无错误、应判 `SUCCESS` 的日志 |
| `logs/partial_log.txt` | 无错误但有未解析引用，应判 `PARTIAL` |
| `stress/` | 合成压力用例，不对应平台正式案例 |

运行：

```bash
bash tests/run_test.sh
```

有 TeX 引擎时脚本会真编译并断言 PDF 里没有 `[?]` 未解析引用；没有引擎时断言"不生成 PDF"。
编译失败路径由 `check_engine.py` 的假引擎覆盖，所以**在任何机器上**都能跑通三条编译分支。

> 日志样本人为命名为 `*_log.txt`：平台提交预检不接受 `.log` 扩展名，改名后仍按文件内容解析，不影响断言语义。
