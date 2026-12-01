# methods-extractor 实测记录

日期：2026-11-26　环境：Windows 11 / PowerShell 7.6.4
主运行时：Python 3.12.14 + pymupdf 2.1
干净环境：`venv_clean`（Python 3.12.14 + pymupdf 1.24.14）

## 1. 自检

```
python selftest.py
10/10 项通过
```

覆盖：章节标题识别、温度 1500~2200℃、真空 2.5×10-3 Pa、速率 5 kg/h 与 1.7 mm/min、设备 ICP-MS/XRD、气氛 高纯氢气、重复次数识别、时间缺项、草稿页码、CSV 写出。

## 2. 真实 PDF

| 样本 | 章节 | 页 | 段落 | 参数句 | 参数行 | 缺项 | 耗时 |
|---|---|---|---:|---:|---:|---:|---:|
| Guo 2025 | 4. Experimental Section | p10 | 6 | 14 | 18 | 1 | 0.90 s |
| 严旭硕论 | 2 实验设备与实验方法 | p25–29 | 59 | 17 | 34 | 0 | 1.35 s |

命令：

```powershell
& $py scripts\methods_extract.py $guo -o <test-dir>\methods\guo
& $py scripts\methods_extract.py $thesis --section "实验设备与实验方法" -o <test-dir>\methods\thesis
```

### 2.1 Guo 2025

- 章节标题 `4. Experimental Section` 在 p10 中部，结束于 p10 底部 `Supporting Information`。
- 4 个小节：Zone Refining Experiments / Preparation of Te Crystals with (012) and (104) Preferred Orientation / Material Characterizations / Computational methods。
- 抽到 18 行：纯度 5N、质量 3.5 kg、尺寸 550/50/50/55/16、速率 25,50,75,100 mm h−1、15 °C cm−1、1.5 mm h−1、压力 2×10−5 Pa、温度 452 °C、气氛 hydrogen、设备 6 个。
- 缺项只有"保温/熔炼时间"：原文确实写 "each experiment was conducted in one pass"，没有给单次时间。
- 干净 venv 复跑：18 参数行、1 缺项。

### 2.2 严旭第 2 章

- 章节标题 `2 实验设备与实验方法` 在 p25 中部，结束于 p30 前（p25–29）。
- 3 个小节：2.1 实验设备 / 2.2 实验材料与实验过程 / 2.3 实验检测与表征方法。
- 抽到 34 行：电压 10–35 kV、电流 0–1000 mA、功率 >70 kW、真空 10-3-10-4 / 2.5×10-3 / 3×10-3 / 500 / 1 Pa、进料 0.1–5 与 5 kg/h、拉锭 1.7 mm/min、频率 200 Hz、烧结 1500–2200 °C、尺寸 φ50×590 / 20×20×5 / 6 mm、纯度 5N、气氛 氢气/真空、时间 10 分钟、质量 1 g、设备 9 个。
- 缺项 0：重复次数由"每组实验测试 3 个样品"识别。
- 干净 venv 复跑：selftest 10/10。

## 3. 开发过程中发现并修掉的 bug

| # | 现象 | 原因 | 修法 |
|---|---|---|---|
| 1 | 严旭章节在 p26 表头 "5 kg/h" 处提前结束 | `TOP_CHAPTER` 把"数字+空格+小写单位"当成下一章 | 限定下一章必须以中文/大写字母开头，且长度 ≤50 |
| 2 | `1.7 mm/min`、`2.1 所示，后续…` 被当成小节标题 | `SUB_CN` 只看"数字.数字 + 空格" | 加标题白名单：长度、标点、首词（所示/中/的/mm/cm/kg/Pa…）过滤 |
| 3 | 表格被抽成"表头+数值+正文"一整句 | PDF 表格按行抽，短行被并进段落 | ≤20 字、无句末标点的短行单独成块 |
| 4 | Guo 的 "high-purity hydrogen gas" 没被识别为气氛 | 气氛词表只有中文/Ar/H2 | 加 hydrogen/argon/nitrogen |
| 5 | 严旭 `10-3-10-4 Pa` 只抽到 `4 Pa` | 压力正则只认 `2×10−5` 形式 | 加 `10-3-10-4` 区间分支，优先匹配 |
| 6 | `3.5 kg` 里的 `k` 被当成温度 K；`202A` 被当成 202 A | 单位正则用了 `re.I`、没要求空格/边界 | 去掉 `re.I`，A/kV/mA 要求前置空格，单位后加字母边界 |
| 7 | 表格里的 `5 kg/h`、`1.7 mm/min` 没进参数表 | 句子切分要求 ≥12 字符，短单元格被丢 | 最短句长放宽到 4，短单元格也能抽 |

## 4. 已知边界

- 不理解语义，只按"数字 + 单位 + 邻近词"归类；同一句多个参数可能归错类。
- 数值不归一化：`10-3-10-4 Pa` 原样保留，不擅自改上标。
- 表格抽取有噪声，CSV 是草稿表；表头词可能进正文块。
- 生物医学单位（cells/mL、ng/µL、rpm）未覆盖。
- 扫描件不 OCR。
- 缺项清单是提醒，不是判定；换措辞可能漏。

## 5. 产物位置

- 示例输出（guo2025）：`methods.json` 13,976 B、`methods.csv` 3,263 B、`methods_draft.md` 3,835 B、`report.txt` 290 B
- 示例输出（yanxu-ch2）：`methods.json` 31,490 B、`methods.csv` 9,640 B、`methods_draft.md` 6,816 B、`report.txt` 324 B

## 6. 扩样 8 篇（2026-11-26 追加，全部真跑）

| 样本 | 结果 | 段落 | 参数行 | 缺项 |
|---|---|---:|---:|---:|
| Guo 2026（Wiley） | `2. Experimental procedures` p2 | 78 | 14 | 5 |
| Tourret 2022（综述） | 明确拒绝：综述文章 | — | — | — |
| Wei 2022（综述） | 明确拒绝：综述文章 | — | — | — |
| Chen 2002（综述） | 明确拒绝：综述文章 | — | — | — |
| Moelans 2008（综述） | 明确拒绝：综述文章 | — | — | — |
| Qin 2026（综述） | 明确拒绝：综述文章 | — | — | — |
| Kamunur 2026（综述） | 明确拒绝：综述文章 | — | — | — |
| Xing 2020（相场模拟） | 报“没找到 Experimental Section”；无实验章节，建议 `--section` | — | — | — |

结果目录：`<test-dir>\methods_more3\`。

### 6.1 扩样暴露并修掉的 bug

| # | 现象 | 原因 | 修法 |
|---|---|---|---|
| 8 | `4. Results` / `5. Discussion` 拦不住，Wei 的 `3. Methods` 一直收到 p16 | `TOP_CHAPTER` 只认“数字+空格”，`4. Results` 的第一 token 是 `4.`，被 `"." not in ...` 排除 | 允许 `4.` / `4` 两种编号；按编号大于当前章节停止 |
| 9 | 综述里的 `Method`（单数）被当成实验方法，输出 335–426 段 | 把“方法综述小节”当成了“实验章节” | 加综述识别：首页含 Review/综述/Progress in Materials，且标题不含 Experimental/实验 → 明确拒绝 |
| 10 | Guo 2026 的 `2. Experimental procedures` 找不到 | `EN_MAIN` 只认 `Experimental` / `Experimental Section` | 扩为 `Experimental (Section|Procedures|Methods|Setup|Details)` |

### 6.2 扩样后仍存的边界

- D 只适合有真实实验章节的论文；综述、纯模拟、纯理论论文会明确报错，这是设计选择，不是缺陷。
- 综述若确有想抽的“方法”小节，可用 `--section "3. Methods"` 强制指定，但输出会包含该小节全部段落，需人工筛。
- Guo 2026 的 p2 是双栏排版，78 段里含图表说明；参数表 14 行可用，草稿需人工删图注。

## 7. `result.json` 信封回归（2026-11-26）

`methods_extract.py` 新增 `--input-id` 和 `write_case_result`。每个案例输出 `result.json`：

| 样本 | `input.id` | `run.status` | 主结果 | 退出码 |
|---|---|---|---|---:|
| Guo 2025（p10，6 段） | `guo2025` | `partial` | `param_count=18`，`missing=[保温/熔炼时间]` | 0 |
| Qin 2026（综述） | `qin2026` | `unavailable` | `result=null`，`reason=综述文章，没有实验章节` | 2 |

失败信封的 `artifacts` 只列实际存在的 `result.json`。`selftest.py` 仍 10/10。

