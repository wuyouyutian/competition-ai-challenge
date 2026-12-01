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


## 8. 2026-12-01 材料一致性核对（新增）与两个抽取错误修复

### 8.1 新增模块

`scripts/material_align.py`：读案例附带的配置文件（json/yaml/toml/ini）、运行日志、代码、CSV，
与正文参数逐项对齐，并生成复现清单。`methods_extract.py` 新增 `--material`，`--case` 模式下自动发现同类文件。

### 8.2 自检

```
python selftest.py
20/20 项通过
```

新增 6 项：材料解析（嵌套键拍平）、冲突判定、等价值判定（`2.5e-3` vs `2.5×10-3`）、
复现清单缺项、无材料时不假装核对、冲突时状态降级并写 `uncertainty`。

### 8.3 两个抽取错误（此前一直存在，本轮修掉）

| # | 现象 | 原因 | 修法 |
|---|---|---|---|
| 11 | `The feed rate was 5 mm/h` 被记成"尺寸 5 mm"，速率类目整篇为空 | 速率正则只认 `mm h−1`、`mm/min`、`kg/h`，没有 `mm/h`；尺寸正则的负向断言只挡 `mm h−1` | 速率加 `mm/cm / (h|min|s)` 分支；尺寸负向断言加 `/\s*(h|min|s)` |
| 12 | `The chamber was evacuated to 10−3 Pa` 被记成"3 Pa"（差三个数量级） | 压力正则只把 `10−3` 当区间的一半，单值形式落到第二分支只取了尾数 | 压力正则加单值 `10\s*[−-]\s*\d+` 分支，值保留 `10−3` 原写法 |

### 8.4 合成案例对齐结果

材料：`config.json`（13 键）+ `run_log.txt`（3 键）+ `train.py`（3 键）；正文为 `examples/input/section.txt`。

| 判定 | 数量 | 例子 |
|---|---:|---|
| 一致 | 6 | `material.purity 5N`、`material.charge_mass_g 200`、`process.zone_length 15`、`process.passes 3` |
| 冲突 | 1 | `process.feed_rate 6` vs 正文 `5 mm/h` → `run_status` 降 `partial` |
| 正文漏写 | 7 | `train.seed 42`、`train.epochs 100`、`train.batch_size 32`、`material.atmosphere`… |

复现清单 7 项：seed / 学习率 / 代码版本 / 环境 已获取（带来源文件）；数据版本 / 运行命令 / 重复次数 标缺失。

### 8.5 本轮边界

- 材料键与正文类目跨语言时不强行映射（`lr` 不会自动等同"学习率"），只报漏写。
- 多份配置并存时会混在一起，需 `--material` 指定本次使用的那份。
- YAML/TOML 只做 `key: value` 与缩进层级的宽松解析，锚点、多行块不处理；解析失败如实记 `error`。

## 9. 2026-12-01 第二轮：示例上跑出来的三处对齐误判

给 `examples/` 补了 `process_config.json` 与 `run_log.txt` 两个合成材料（正文 `10−3 Pa`，
配置故意写 `5e-4`），跑 `--case` 之后对齐结果不对，逐条查下去是三处独立缺陷。

### 9.1 修掉的 bug

| # | 现象 | 根因 | 修法 |
|---|---|---|---|
| 13 | 配置 `chamber_pressure_pa: 5e-4` 与正文 `10−3 Pa` 判成"漏写"，**真冲突被吞掉** | 正文类目名是「压力/真空」，材料侧 `categorize()` 产出「压力」，两侧不同名 → `by_cat.get(cat)` 找不到对照类，跳过冲突分支 | 加 `TEXT_CATEGORY` 别名表与 `norm_category()`，压力/真空、真空度、电流、长度等正文名统一归到材料侧口径 |
| 14 | 材质 `Te`、气氛 `Ar 99.999%` 被判"冲突"，提示语写成"正文该类别写的是 200g" | `categorize()` 拿整条拍平键 `charge.material` 去匹配，命中父级 `charge`（质量词根）→ 归到「质量」类 | 加 `leaf_key()`，类目只看最后一段键名；同时规定**只有数值参数才判冲突**，字符串值最多报漏写/待确认 |
| 15 | `MTI-1200`、`passes: 3`、材料 `length_mm: 590` 全报"正文未写" | ① 非数值只查参数值集合，正文原文根本没参与；② 正文 `50×590 mm` 整体入集合，`590` 单独查不到；③ 正文重复次数写成 `three times` / `3 个样品`，不是数字参数 | ① 加 `str_in_text()` 按词边界查整段正文（`Te` 不会命中 `Tellurium`）；② 加 `text_values()` 拆区间/乘积，但上标式 `10−3`、`2.5×10-3` 不拆；③ `REPEAT_TEXT_RE` 补文字表述，`PASS_KEY` 命中即一致 |

### 9.2 示例对齐结果（修前 → 修后）

| | 修前 | 修后 |
|---|---|---|
| 一致 | 5 | 7 |
| 冲突 | 2（`Te`、`Ar 99.999%` 两处**误报**） | 1（`chamber_pressure_pa`，**真冲突**） |
| 正文漏写 | 5 | 3 |

修前的 2 个"冲突"全是假的，真正的真空度冲突反而混在"漏写"里——这一类误判比漏报更糟：
报告看起来有结论，但结论指错了地方。

### 9.3 补进自检的 7 项

`selftest.py` 由 20 项扩到 **27 项**（27/27 通过），新增：类别判定只看叶键、正文类目名归一、
区间拆分与上标不拆、真冲突没被吞、字符串材质不判冲突、区间尺寸对上、`passes` 不误报漏写。

### 9.4 本轮边界

- 物质名/型号只能按同一写法匹配：正文 `Tellurium powder` vs 材料 `Te` 报"待确认"，不替人判定。
- 区间拆分只处理 `×`、`~`、`-` 分隔的并列数字；"3–5 道次取第 2 道"这类带语义的区间不推断。
- 拆数字会让集合变大，理论上可能放宽匹配；已用上标保护挡住 `10−3` 拆成 10 与 3 这条最危险的路径。

## 10. 2026-12-01 晚：提交预检失败后的一处适配

平台预检拒收 `.log` 扩展名（`unsupported Skill resource: run.log`），本次提交因此未进入沙箱、不扣次数。适配如下：

| 位置 | 改动 | 说明 |
|---|---|---|
| `examples/input/run.log` | 改名 `run_log.txt` | `.txt` 在平台接受范围内；`examples/input/section.txt` 一直是 `.txt`，此前提交正常 |
| `examples/case.json` | `log_file` 指向 `run_log.txt` | |
| `scripts/material_align.py` | 新增 `LOG_NAME` 规则：扩展名是 `.txt` 且文件名含 run/train/log/trace 等词时按**日志**解析 | 否则 `run_log.txt` 会被当成章节正文，材料核对直接失效 |
| `scripts/methods_extract.py` | `load_case()` 的 `.txt` 分支：命中上述规则或 `log_file` 键时进材料列表，不占用 `text_file` | |
| `selftest.py` | 新增 1 项：`run_log.txt` 判为日志、`section.txt` 判为非日志 | 27 → **28/28** |

复测：`python selftest.py` 28/28；`--case examples/case.json` 仍为 9 行参数、材料对齐 7 一致 / 1 冲突 / 3 漏写（材料文件数 2）。
