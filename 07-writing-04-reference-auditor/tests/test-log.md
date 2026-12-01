# reference-auditor 实测记录

日期：2026-11-26　环境：Windows 11 / PowerShell 7.6.4
主运行时：Python 3.12.14 + pymupdf 2.1
干净环境：`D:\ds\mp_test\venv_clean`（Python 3.12.14 + pymupdf 1.24.14，无其他包）

## 1. 自检

```
python selftest.py
10/10 项通过
```

自检覆盖：条目数、`[1-2]` 区间展开、引用缺失、未引用、重复、BibTeX 6 条、清单 6 行、FAIL 结论、中文期刊名、年份/卷解析。

## 2. 真实 PDF

| 样本 | 路径 | 页 | 文献 | 正文引用 | 结论 | 耗时 |
|---|---|---:|---:|---:|---|---:|
| Guo 2025 | `*.pdf` | 11 | 25 | 25 处 / 25 编号 | PASS | 1.02 s |
| 严旭硕论 | `电子束熔炼提纯金属钨过程中气体及金属杂质去除机制研究_严旭.pdf` | 69 | 72 | 72 处 / 72 编号 | WARN | 1.47 s |

命令：

```powershell
& $py scripts\ref_audit.py $guo -o D:\ds\mp_test\ref\guo
& $py scripts\ref_audit.py $thesis -o D:\ds\mp_test\ref\thesis
```

### 2.1 Guo 2025（Wiley，p11 无 `References` 标题）

- 参考文献区从 p11 的 `[1]` 开始，靠"后半本 + [1] 后至少 3 个编号"兜底识别。
- 25 条全部有年份；正文 25 处引用覆盖全部 25 个编号。
- [1]–[3]、[5]、[8]–[10]、[13]、[16]、[17]、[21]、[22] 是 a)–f) 多子条目，无 `[J]` 标记；BibTeX 整条原文放 `title`，加 `note`，不硬拆。
- 页脚 Wiley 下载水印、`e08531 (11 of 11)`、`© 2025 ...` 等重复行被跨页频次过滤掉。

### 2.2 严旭（中文 GB/T 7714，p66–69）

- 72 条（不是 66；以实测为准），编号 [1]–[72] 连续，无断档。
- 72 条全部有年份；[67] 是报告类，无期刊名，已在"缺期刊/出版方"列出。
- 正文引用 72 处，覆盖 72 个编号；`[1-3]`、`[4-5]`、`[17-20]` 等区间正确展开。
- 重复：[14] 与 [24] 均为 Bozhko 2008, *J. Crystal Growth* 311(1): 1–6，题名分别为 "Study on the growth…" 与 "On the growth…"，相似度 0.87，抓到。
- 原文页码是 PDF 物理页；p66 起"参 考 文 献"标题带空格，正则已覆盖。

## 3. 干净环境复跑

```
D:\ds\mp_test\venv_clean\Scripts\python.exe scripts\ref_audit.py $guo -o D:\ds\mp_test\clean\ref_guo
[ref-audit] 文献 25 条，正文引用 25 处，结论 PASS
D:\ds\mp_test\venv_clean\Scripts\python.exe selftest.py
10/10 项通过
```

只依赖 pymupdf；无 API、无模型、无数据库。

## 4. 开发过程中发现并修掉的 bug

| # | 现象 | 原因 | 修法 |
|---|---|---|---|
| 1 | Guo 完全找不到参考文献区 | `REF_ENTRY_RE.findall` 用了 `^` 但没 `re.MULTILINE`，只能匹配整段开头 | 正则加 `re.M` |
| 2 | `[0]` 被当成正文引用，Guo 判 FAIL | 数学区间 `k ∈[0, 1]` 被 `CITE_RE` 抓到 | 前置字符 `∈=<>≤≥` 过滤 + 含 0 编号整条丢弃 |
| 3 | Wiley 条目 BibTeX 作者变成 `a) A. Arora, P` | 无 `[J]` 标记时硬拆作者/标题 | 无类型条目整条原文放 `title`，不造作者 |
| 4 | `References` 标题在目录页出现时会选错 | 总取第一个标题 | 优先取后半本的标题，找不到再回退 |
| 5 | 中文条目"研究进展 [J]." 的 `[J]` 前有空格 | 类型正则允许空格，标题尾部留空格 | `strip()` 后再入库 |

## 5. 已知边界

- 作者-年份制（Author, 2020）不支持；正文没找到 `[n]` 时会在第六节提示。
- 扫描件零文本层不处理；先 OCR 或 `--refs-file`。
- Wiley/IEEE 多子条目按一个编号审计，不拆 a)–f)；BibTeX 只做整条占位。
- 页码是 PDF 物理页，不是期刊印刷页。
- 重复阈值 `--dup-threshold`（0.86）/`--merge-threshold`（0.95）已暴露为 CLI 参数；DOI 判重先归一化（去 doi.org/dx.doi.org 前缀、URL 解码、去首尾空白、统一小写）。

## 6. 产物位置

- `examples/guo2025/`：`refs.json` 18,868 B、`refs.bib` 8,142 B、`references.md` 4,811 B、`audit.txt` 507 B
- `examples/yanxu-thesis/`：`refs.json` 55,426 B、`refs.bib` 21,510 B、`references.md` 11,424 B、`audit.txt` 558 B

## 7. 扩样 8 篇（2026-11-26 追加，全部真跑）

| 样本 | 页 | 文献 | 正文引用 | 结论 | 耗时 |
|---|---:|---:|---:|---|---:|
| tourret2022 | 19 | 408 | 399 | WARN | 29.06 s |
| wei2022 | 17 | 90 | 88 | WARN | 0.57 s |
| xing2020 | 10 | 50 | 33 | WARN | 0.73 s |
| chen2002 | 29 | 192 | 0 | WARN | 0.69 s |
| guo2026 | 12 | 51 | 51 | WARN | 0.39 s |
| qin2026 | 22 | 81 | 81 | WARN | 0.82 s |
| moelans2008 | 27 | 204 | 202 | WARN | 7.72 s |
| kamunur2026 | 27 | 90 | 90 | WARN | 2.81 s |

结果目录：`D:\ds\mp_test\ref_more\<样本>\`（各含 `refs.json`、`refs.bib`、`references.md`、`audit.txt`）。

### 7.1 扩样暴露并修掉的 bug

| # | 现象 | 原因 | 修法 |
|---|---|---|---|
| 6 | Qin / Kamunur / Chen 的文献表 0 条 | 只认 `[n]`，不认 MDPI/Annual Reviews 的 `1.` 编号 | 增加 `DOT_ENTRY_RE`，同一编号下续行合并；`10.1016/j...` DOI 行不再被当成编号 |
| 7 | Qin 正文的 `[100]` 被当成缺失引用 | 材料论文里 `[100]` 是晶向指数 | 仅当编号属于常见 Miller 指数且上下文含 orientation/axis/plane/晶向/晶面时过滤 |
| 8 | Tourret 只收到 p11 的 32 条，p12+ 丢失 | p11 英文文献表后紧跟中文译文“致谢”，被当成文献区结束 | 英文文档中检测中文译文块并跳过整块，下一页继续收英文；中文文献表首条本身是中文时关闭跳过 |

### 7.2 扩样后仍存的边界

- Tourret 是英中对照 PDF：408 条（实际约 400 条），编号有重复/断档，`audit.txt` 会列出，不会静默 PASS。
- Chen 2002 是 Annual Reviews 作者-年份/括号数字制：文献表 192 条能导出，正文引用不匹配（0 处），属于“不支持但明说”。
- Xing 2020 是英中对照，50 条里 16 条正文未引用，需人工判断是综述性引用还是译文导致的编号错位。

## 8. `result.json` 信封回归（2026-11-26）

平台要求每个案例返回“输入标识 / 主结果 / 证据定位 / 运行状态 / 不确定性”。本轮给 `ref_audit.py` 加了 `--input-id` 和 `write_case_result`，每次运行都额外写 `result.json`：

| 样本 | `input.id` | `run.status` | 主结果 | 退出码 |
|---|---|---|---|---:|
| Guo 2025（25 条 / 25 处） | `guo2025` | `success` | `verdict=PASS`，`missing=0`，`unused=0` | 0 |
| 合成 FAIL（正文引 `[2]`，表里只有 `[1]`） | `failcase` | `success` | `verdict=FAIL`，`missing=[2]` | 0 |
| scan3.pdf（3 页扫描件） | `scan3` | `unavailable` | `result=null`，`reason=没找到参考文献区` | 2 |

失败信封的 `artifacts` 只列实际存在的 `result.json`，不再列没生成的 `refs.json`；该点已用 `D:\ds\mp_test\result_schema\c_scan3b` 复跑确认。`selftest.py` 仍 10/10。

