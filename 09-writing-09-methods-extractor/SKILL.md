---
name: methods-extractor
description: 方法与实验章节写作：定位论文的实验/方法章节，抽出温度、时间、压力、气氛、质量、尺寸、速率、功率、频率、电压电流、纯度与设备等参数，生成逐句带页码的候稿、参数表、六要素覆盖表与数字回溯结果；再把正文参数与案例附带的配置文件、运行日志、代码逐项对齐，标出冲突与漏写，并给出复现清单。缺项与人工确认项显式列出，只搬运不编造。
---

# methods-extractor

**一句话**：把论文里散落在段落中的实验参数抽成一张表，再生成一份逐句带页码、可直接改写的方法章节草稿，核对六类要素是否齐全、数字是否都能回原文找到，并用配置/日志/代码验证正文数值有没有被写错或补出来。

对应赛题：**方法与实验章节写作**。原则是"只搬运、不编造"：草稿里的每一句都是原文，参数表里每一行都能回查到页码，草稿里出现的数字必须能在原文找到；正文数值与配置文件不一致时以材料为准并报警，材料没给的参数不做任何推断。

---

## 一、解决什么问题

写"实验方法"章节时，最耗时的不是写字，而是三件事：

1. **参数散**：温度、时间、压力、气氛、纯度、质量、尺寸、速率、设备型号、表征手段分散在 3–5 页的段落、表格、图注里，写的时候要来回翻。
2. **容易漏**：审稿人常问"重复几次""气氛是什么""设备型号/厂家"，原文没写或写了没注意，返修才发现。
3. **引文对不上**：方法段落改写后，页码丢了，导师/审稿人要求"这句话出自哪里"时说不清。

`methods-extractor` 做六件事：

- 定位 `Experimental Section / Materials and Methods / 实验设备与实验方法` 等章节；
- 按单位抽 11 类参数：温度、时间、压力/真空、气氛、质量、尺寸、速率、功率、频率、电压/电流、纯度，外加设备与表征手段；
- 生成逐句带 `【pN】` 页码的引文草稿 + 参数速查表 + 缺项清单；
- **六要素覆盖表**：按赛题要求的步骤、实验设置、参数、数据集/样品、对照/重复、复现与限制逐项判定，给出页码依据；
- **数字回溯**：草稿正文里出现的每个数字都必须能在原文找到，防止为段落顺畅补出的数值；
- **材料一致性核对**：读案例附带的配置文件、运行日志、代码与数据表，把正文数值与材料逐项对齐（一致 / 冲突 / 正文漏写），并给出复现清单（代码版本、环境、命令、种子、数据版本），材料没给的项标缺失而不是假装核过。

## 二、输入

| 输入 | 说明 |
|---|---|
| `论文.pdf` | 稿件本体；需要文本层（扫描件先 OCR） |
| `--text-file section.txt` | 已切好的章节文本（粘贴/OCR 后），与 PDF 二选一 |
| `--section "实验设备与实验方法"` | 章节标题关键词；默认自动识别 |
| `--case case.json` | 平台案例入口：读 `case_id`、`output_contract` 与材料路径；案例目录里的 `*.json/*.log/*.py/*.csv` 会自动纳入核对 |
| `--material PATH` | 显式指定配置文件/日志/代码/数据表（可多次），覆盖自动发现 |
| `--input-id ID` | 平台案例标识；默认用文件名 |
| `-o out/` | 输出目录，默认 `methods_out/<文件名>/` |

**适用条件**：稿件有真实的实验/方法章节。综述、纯模拟、纯理论论文会被明确拒绝（`undetermined`），不产出掺了文献表的长表。

## 三、输出

| 文件 | 内容 |
|---|---|
| `methods.json` | 结构化：章节、段落、参数行、设备、句子、缺项、六要素覆盖、数字回溯 |
| `methods.csv` | 参数表（Excel 可直接打开），列：类别/参数/值/单位/页码/原文片段 |
| `methods_draft.md` | 按小节组织的原文引文草稿 + 参数速查表 + 缺项清单，逐句带 `【pN】` |
| `report.txt` | 一页纸摘要：章节、段落数、参数行、类别覆盖、缺项 |
| `change_report.md` | 修改记录：产出了什么、六要素覆盖、数字可追溯性、人工确认项 |
| `param_alignment.md` | 正文参数与配置/日志/代码的逐项对齐（一致 / 冲突 / 正文漏写） |
| `repro_checklist.md` | 复现清单：代码版本、环境、命令、种子、数据版本、重复次数 |
| `result.json` | 平台结果信封（见 3.1） |

### 3.1 结果信封 `result.json`

```json
{
  "schema_version": "1.0", "generated_at": "2026-11-29T00:00:00Z", "skill": "methods-extractor",
  "case_id": "case-m-01",
  "output_contract": {"draft": "方法章节成稿", "param_table": "参数表"},
  "input": {"identifier": "paper.pdf", "type": "pdf", "bytes": 512000, "sha256": "…"},
  "run_status": {"state": "partial", "label": "部分完成",
                 "reason": "参数表已生成，但有 3 项缺项、1 类要素不全，需人工确认。",
                 "human_takeover": ["…"], "legacy_status": "partial"},
  "main_result": {"section": "4. Experimental Section", "range": "p10-p10",
                  "para_count": 6, "param_count": 18, "param_categories": ["时间", "温度"],
                  "missing": ["未找到：保温/熔炼时间"],
                  "coverage": {"步骤": "covered", "复现与限制": "missing"},
                  "grounding": {"draft_numbers": 8, "unmatched": []},
                  "materials": [{"name": "config.json", "kind": "config", "params": 13, "error": null}],
                  "param_alignment": {"available": true, "consistent": 6,
                                      "conflict": 1, "text_missing": 7},
                  "repro": {"items": 7, "missing": ["数据版本", "运行命令"]},
                  "draft": "methods_draft.md", "change_report": "change_report.md",
                  "param_alignment_report": "param_alignment.md",
                  "repro_checklist": "repro_checklist.md"},
  "evidence": {"count": 18, "items": [{"claim": "温度 452 °C（原文：…）",
                                       "locator": {"page": "p10", "category": "温度"}}],
               "param_pages": ["p10"]},
  "uncertainty": {"items": [{"kind": "coverage_gap", "detail": "复现与限制：章节正文里没有找到相关表述"}],
                  "unreported": ["要素语义：覆盖表按关键词判定，是否真的写清仍需人工读一遍"]},
  "artifacts": ["change_report.md", "methods.csv", "methods.json", "methods_draft.md", "result.json"]
}
```

- `output_contract` 原样回显；契约字段按同名键回填到顶层（参数条数、章节名、成稿文件名、覆盖表），产不出的写进 `uncertainty.unreported`。
- `input` 只记文件名、字节数、sha256，不记作者机器路径。
- `evidence.locator` 用 `page`（PDF 物理页）+ `category`，可回到原文页。

### 3.2 运行状态口径

| state | label | 含义 | 退出码 |
|---|---|---|---:|
| `success` | 成功 | 章节定位、参数抽取、六要素齐全、数字全部可回溯、与材料无冲突 | 0 |
| `partial` | 部分完成 | 参数表已生成，但有缺项/要素不全/数字存疑/**正文与材料数值冲突**，需人工确认 | 0 |
| `undetermined` | 无法判断 | 找不到实验章节、综述被拒、扫描件无文本层、缺依赖 | 2 |
| `refused` | 拒答 | 明确不适用（当前用 `undetermined` 表达，不伪造参数表） | — |

### 3.3 异常处理与人工接管

| 情况 | 工具行为 | 人工接管 |
|---|---|---|
| 找不到实验章节 | `undetermined`，退出 2，仍写 `result.json` | 用 `--section` 指定准确标题，或确认论文没有实验章节 |
| 综述/纯模拟/纯理论 | 明确拒绝，`undetermined`，不输出空参数表 | 换论文；确需某方法小节时 `--section` 强制指定后人工筛 |
| 扫描件无文本层 | `undetermined` | 先 OCR，或把章节文本用 `--text-file` 喂入 |
| 缺 pymupdf | 自动回退 `pdftotext -layout`；两者都无才 `undetermined` | `pip install pymupdf` 或装 poppler-utils |
| 参数有缺项 | `partial`，`missing` 列表写缺项 | 按 `methods_draft.md` 末尾清单回原文/问作者 |
| 六要素不全 | `partial`，`coverage` 标 `missing`/`partial` | 按 `change_report.md` 第 4 节补写 |
| 草稿数字原文查不到 | `partial`，`grounding.unmatched` 列出 | 该数字要么来自原文、要么删掉，不能保留 |
| **正文数值与配置/日志冲突** | `partial`，`param_alignment.md` 标"冲突"，`uncertainty` 记 `param_conflict` | 以材料为准改正文，或说明为何不同；不能两个值并存 |
| **材料未提供某参数** | 该项不判定，复现清单标缺失 | 不要补写数值；确实需要时向作者索取 |
| 表格/图注噪声 | 仍输出，`partial`，报告注明 | 人工删 `methods_draft.md` 中的图注行 |

## 四、调用方式

平台案例（一条命令）：

```bash
python scripts/methods_extract.py --case /input/case.json -o /app/output
```

分步调用：

```bash
python scripts/methods_extract.py 论文.pdf -o out/
python scripts/methods_extract.py 论文.pdf --section "实验设备与实验方法" -o out/
python scripts/methods_extract.py --text-file section.txt -o out/
python scripts/methods_extract.py --text-file section.txt \
  --material config.json --material run.log -o out/     # 带材料做一致性核对
```

最小调用示例（**示意输出，不是正式测评结果**）：

```
输入：examples/input/section.txt（合成的 3 小节方法章节，含 5N 纯度、200 g、5 mm/h、10−3 Pa、三次重复）
命令：python scripts/methods_extract.py --case examples/case.json -o /tmp/example_out
示意：methods.csv 9 行参数；六要素覆盖 5 有 1 缺（复现与限制）；
      change_report.md 第 3 节写"草稿 8 个数字，原文找不到 0 个"；
      result.json 的 run_status.state=partial（有缺项，需人工确认）。
      若同目录另有 config.json / run.log，会额外产出 param_alignment.md 与 repro_checklist.md。
```

## 五、方法

1. **定位章节**：标题正则匹配 `Experimental/Materials and Methods/Methods/实验设备与实验方法/材料与方法` 等；找不到时按 `--section` 关键词；遇到结论/参考文献/致谢即停。
2. **切块**：按段落、小节标题、表格行、图注分开，保留页码；图注单独标记，避免混入参数表。
3. **抽参数**：11 类单位正则 + 设备关键词（`Bridgman furnace`、`ICP-MS`、`XRD`…）；每条参数记 值/单位/页码/原句。
4. **六要素覆盖**：步骤、实验设置、参数、数据集/样品、对照/重复、复现与限制逐项用关键词在章节正文里找依据，命中 ≥2 处记 `covered`，1 处记 `partial`，0 处记 `missing`。
5. **数字回溯**：把草稿正文（去掉标题、引用块、`【pN】` 标记）里的数字与原文数字比对，列出原文找不到的。
6. **出稿**：`methods_draft.md` 按小节排列原文句子 + 参数速查表 + 缺项清单；`change_report.md` 记录覆盖与确认项。
7. **读材料**：案例附带的配置文件（json/yaml/toml/ini）拍平成 `a.b.c` 键值；日志取每行 `key=value` 的最后一次出现（跳过 loss/acc 这类指标）；代码取赋值与 argparse 默认值（跳过函数调用）；CSV/TSV 取列名与行数。
8. **对齐**：把材料参数按语义归到正文类目（`feed_rate`→速率、`vacuum_pa`→压力、`seed`→独立项），再按值比较——值在正文出现即一致（相对误差 ≤2%，`1e-3` 与 `0.001`、`10−3`、`2.5×10-3` 视为等价）；材料有值而正文同类目写的是别的值即**冲突**；材料有而正文完全没提即**漏写**。类目只看键名最后一段（`charge.material` 由 `material` 决定，不被父级 `charge` 带偏），正文的「压力/真空」与材料侧的「压力」按同一类处理。

## 五之二、材料一致性的判定口径

| 判定 | 含义 | 该怎么处理 |
|---|---|---|
| 一致 | 材料值与正文值相等（含等价写法、区间/乘积中的一段） | 无需改动，可直接引用 |
| **冲突** | 材料有该值，正文同类目写的是另一个值 | 正文数值必须改回材料值，或说明为何与配置不同；此时 `run_status` 降为 `partial` |
| 漏写 | 材料有该参数，正文完全没提 | 补进方法章节；尤其 seed、轮次、批大小这类复现必需项 |
| 待确认 | 物质名（材质/气氛）正文换了全称或元素符号 | 只提示"正文没有同一写法"，是否同一物质由人判断 |
| 不判定 | 材料未提供该参数 | 不做推断，也不在报告里假装核过 |

三条硬规矩（都是误判换来的）：

- **只有数值参数才判冲突。** 材质 `Te`、气氛 `Ar 99.999%` 这类字符串，正文没写同一写法只是漏写，不能说"正文写错了"。
- **类目必须先归一。** 正文把压力叫「压力/真空」，材料键叫 `vacuum_pa`，两侧不同名时不归一会让真冲突被当成漏写——这比误报更危险，等于把问题藏起来。
- **区间/乘积要拆开比。** 正文写 `50×590 mm`，材料写 `length_mm: 590` 是同一个尺寸；但 `10−3`、`2.5×10-3` 这种上标丢失的写法不能拆，否则 10 和 3 会污染数字集合。

复现清单固定查 6 项：代码版本、环境、运行命令、随机种子、数据版本、重复次数。命中即给值与来源文件，未命中标"缺失"——缺失表示材料确实没提供，需作者补或在正文注明未报告。正文用文字表述的重复（`three times`、`三次`、`3 个样品`）也算命中，不因材料里 `passes: 3` 而误报漏写。

## 六、实际测试

作者原始测试（2026-11-26，Windows 11 / Python 3.12.14 / pymupdf 2.1；干净 venv 仅 pymupdf 1.24.14 复跑通过）：

| 样本 | 章节 | 页 | 段落 | 参数行 | 缺项 | 耗时 |
|---|---|---|---:|---:|---:|---:|
| Guo 2025 | `4. Experimental Section` | p10 | 6 | 18 | 1（未找到保温/熔炼时间） | 0.90 s |
| 严旭硕论 | `2 实验设备与实验方法` | p25–29 | 59 | 34 | 0 | 1.35 s |

扩样 8 篇：Guo 2026（Wiley）定位 `2. Experimental procedures`，78 段 / 14 参数行 / 5 缺项；Tourret、Wei、Chen、Moelans、Qin、Kamunur 六篇为综述，工具明确报"综述文章，没有实验章节可抽"；Xing 2020 为相场模拟，报"没找到 Experimental Section"。即：对有真实实验章节的论文可用，对综述/纯模拟明确拒绝。

本轮（2026-11-29，Linux，**无 pymupdf**）复测：

| 用例 | 结果 |
|---|---|
| `python selftest.py` | 14/14 项通过（原 10 项 + 六要素覆盖 + 数字回溯 + 契约回填 + 修改记录） |
| `--case` + 合成章节（3 小节，5N/200 g/5 mm·h⁻¹/10⁻³ Pa/三次重复） | 9 行参数、6 类；覆盖 5 有 1 缺；数字回溯 8 个数字 0 个找不到 |
| 手写最小 PDF（pdftotext 回退） | 章节定位正常，参数与页码正确 |

本轮（2026-12-01）材料一致性复核：

| 用例 | 结果 |
|---|---|
| `python selftest.py` | **27/27**（原 14 项 + 材料解析 / 冲突判定 / 等价值 / 复现清单 / 无材料不假装核对 / 冲突降级 6 项 + 类目归一 / 叶键判定 / 区间拆分 / 真冲突不被吞 / 字符串不判冲突 / 区间尺寸对上 / passes 不误报 7 项） |
| 合成案例（章节 + `config.json` + `run.log` + `train.py`） | 3 个材料文件解析出 19 个键；对齐 **6 一致 / 1 冲突 / 7 正文漏写**；复现清单 7 项，4 项有来源 |
| 冲突用例：配置 `feed_rate: 6`、正文 `5 mm/h` | 判**冲突**，`run_status` 降 `partial`，`uncertainty` 记 `param_conflict` |
| 等价值：配置 `2.5e-3`、正文 `2.5×10-3 Pa` | 判**一致**（上标丢失不误报） |
| 无材料（只给章节文本） | `param_alignment.available=false`，报告写明"只做正文内部核对"，不输出空表 |
| `--case examples/case.json`（含 `process_config.json` + `run.log`） | **7 一致 / 1 冲突 / 3 漏写**；冲突项 `chamber_pressure_pa 5e-4` vs 正文 `10−3 Pa` |

本轮修掉的三处误判（都是在示例上跑出来的，不是自检里想出来的）：

| # | 现象 | 根因 | 修法 |
|---|---|---|---|
| 13 | 配置 `5e-4 Pa` 与正文 `10−3 Pa` 判成「漏写」，真冲突被吞掉 | 正文类目叫「压力/真空」，材料侧归成「压力」，两侧不同名找不到对照类 | `norm_category()` 别名归一表 |
| 14 | 材质 `Te`、气氛 `Ar 99.999%` 判「冲突」，说"正文该类别写的是 200g" | `categorize()` 拿整条键 `charge.material` 匹配，被父级 `charge`（质量词根）带偏 | `leaf_key()` 只取最后一段键名 |
| 15 | 设备型号 `MTI-1200`、尺寸 `590`、`passes: 3` 全报「正文未写」 | 非数值只查参数值集合；区间型 `50×590` 不拆；重复次数正文写成 `three times` | 字符串按词查整段正文；`text_values()` 拆区间（上标式不拆）；`REPEAT_TEXT_RE` 补文字表述 |

本轮同时修掉两个抽取错误：此前 `5 mm/h` 会被记成"尺寸 5 mm"、`10−3 Pa` 会被记成"3 Pa"。现在前者归速率、后者归压力/真空并保留 `10−3` 原写法（不擅自归一化），对齐时按等价数值比较。

## 七、参赛要求对照

| 要求 | 现在有没有 | 具体到什么程度 |
|---|---|---|
| 可运行 | 有 | 仅 Python + 标准库；PDF 读入 pymupdf 优先、缺则 `pdftotext` 回退；无模型/API |
| 可复用 | 有 | 换论文改路径；中英文都跑过；`--section` 指定任意标题；`--text-file` 喂任意文本 |
| 使用说明 | 有 | 本文件：输入、输出、章节规则、参数类别、六要素口径、状态口径、边界 |
| 输入输出 | 有 | 1 个 PDF/文本 → 5 个文件，字段与列名都写明 |
| 实际测试 | 有 | 作者 3 篇真实 PDF + 8 篇扩样；本轮 3 项复测 + 6 项材料一致性复核，另修 3 处对齐误判 |
| 参数可核验 | 有 | 每一行参数带页码与原句；给了配置/日志/代码时逐项对齐，冲突与漏写分开报 |
| 可复现 | 有 | `repro_checklist.md` 固定查代码版本/环境/命令/种子/数据版本/重复次数，缺的标缺失 |

## 八、边界与已知限制

- 章节定位靠标题正则；标题写法太偏（如 "Fabrication details"）时用 `--section` 指定。
- 只抽"数字 + 单位"和明确设备关键词；纯文字描述（"高温下缓慢熔化"）不会变成参数。
- 六要素覆盖是**关键词判定**，不是语义理解：写了"限制"一词就算命中，是否写清仍需人读一遍（`uncertainty.unreported` 已注明）。
- 数值不做归一化：PDF 里上标丢失时 `10-3-10-4 Pa` 原样保留，不擅自改写。
- 表格抽取有噪声：短行被当成独立单元，表头词也会进 CSV；`methods.csv` 是草稿表，不是终稿。
- 不做 OCR；扫描件先 OCR。
- 页码是 PDF 物理页，不是期刊印刷页码。
- 缺项清单是提醒不是判定：原文换措辞（如 "held for 2 h"）可能识别不到，需人工确认。
- 材料解析是宽松解析：JSON 走标准库，YAML/TOML/INI 只认 `key: value` 与缩进层级，复杂锚点/多行字符串不做处理；解析失败的文件会带 `error` 记录，不静默跳过。
- 参数对齐靠"语义类目 + 数值比较"：`learning_rate` 与"学习率"这类跨语言同名映射不做推断；类目表覆盖温度/时间/压力/速率/质量/纯度/功率/频率/电压电流/尺寸/轮次，表外的键只报"漏写"，需人工判断是否真是同一参数。
- 物质名、设备型号这类字符串只能按同一写法匹配：正文写 `Tellurium powder`、材料写 `Te` 时会报"待确认"，工具不替人判定二者是否同一物质。
- 冲突判定的前提是材料确实对应同一实验；同一案例给了多份配置（不同组实验）时会互相混淆，需用 `--material` 指定本次用到的那份。

## 九、文件结构

```
methods-extractor/
├── SKILL.md
├── environment/resources.yaml      # 资源入口（依赖、系统工具、IO、体积自查）
├── requirements.txt
├── scripts/methods_extract.py      # 定位/抽参/覆盖/回溯/结果信封
├── scripts/material_align.py       # 配置·日志·代码解析、参数对齐、复现清单
├── selftest.py                     # 自检（27 项断言，不需要 PDF）
├── tests/test-log.md               # 测试记录
└── examples/
    ├── README.md                   # 示例说明（合成数据，非测评答案）
    ├── case.json                   # 示例 manifest
    └── input/
        ├── section.txt             # 合成方法章节
        ├── process_config.json     # 合成工艺配置（与正文留了一处真空度冲突）
        └── run.log                 # 合成运行日志（真空、速率、道次）
```

> `examples/` 里的输出是**示意/回归样例**，不是平台正式测评答案；平台给定案例请用同样命令现场运行。

## 十、自检

```bash
python selftest.py                     # 不需要 PDF
python scripts/methods_extract.py --case examples/case.json -o /tmp/example_out
```

自检全部通过即环境正常；若 PDF 输入报"需要 pymupdf 或 pdftotext"，按提示安装任一即可。
