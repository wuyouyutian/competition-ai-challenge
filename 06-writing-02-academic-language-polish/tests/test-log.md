# 实测记录

记录日期：2026-12-02。输入为包内合成中文摘要，非平台正式案例。

## 本轮改了什么

原来这条链路是「analyze_style 找问题 → **模型手写 edits.json** → apply_polish 应用 → guard 核验」。
没有模型介入时，edits.json 没人写，润色只能停在一份问题清单上——平台上跑一次拿不到润色稿。
另外守卫漏了一类：程度副词（`significantly` → `slightly`）不动数字、不动限定词，
却把结论强度改了，原有检查抓不到。

| 位置 | 改动 |
|---|---|
| `scripts/auto_edits.py`（新增） | 问题清单 → 最小编辑。只做确定性替换，每条候选落地前先比对受保护项计数，变了一律丢弃并记原因 |
| `scripts/guard_edits.py` | 新增 `degree` 检查：强度副词按 strong/moderate/weak 三档比较，档位一变就 FAIL |
| `scripts/case_runner.py`（新增） | 读 case.json 一条命令跑全链路并写 result.json |
| `environment/resources.yaml`（新增） | 登记入口、依赖、bundled 清单与限制 |
| `examples/case.json`（新增） | 示意案例清单（含 output_contract） |
| `tests/check_guard.py`、`tests/run_test.sh`（新增） | 守卫红线 + 全链路自检 |

## 实测结果

```bash
bash tests/run_test.sh
```

| 环节 | 结果 |
|---|---|
| `check_guard.py` | **15/15** |
| 一键入口 | 编辑 4 条、守卫 0 FAIL、契约 4 项全填、证据 4 条、状态 `success` |
| 数值保全 | 原文数值集合与润色稿逐一相同 |
| 手工路径回归 | 示例 `edits_example.json` 仍能应用，守卫 0 FAIL |
| 重复运行 | 两次编辑数与状态一致 |

润色效果（示例摘要）：

| 原文 | 润色后 |
|---|---|
| 本文对 AlCoCrFeNi2.1 高熵合金的腐蚀行为进行了研究 | 本文研究了 AlCoCrFeNi2.1 高熵合金的腐蚀行为 |
| 由于微电偶腐蚀的作用，因此导致局部溶解…… | 由于微电偶腐蚀，导致局部溶解…… |
| 可以看出，Nb 微合金化是非常有效地降低了腐蚀电流密度 | Nb 微合金化是显著降低了腐蚀电流密度 |

## 守卫红线（15 项断言里的关键几条）

| 该拦住的 | 结果 |
|---|---|
| 53% → 35% | FAIL `num` |
| 0.28 V → 0.28 mV | FAIL `num` |
| 删掉 1050 °C | FAIL `num` |
| 去掉引文 `[12]` | FAIL `cite` |
| Fig. 3 → Fig. 5 | FAIL `xref` |
| significantly → slightly | FAIL `degree` |
| slightly → markedly | FAIL `degree` |
| 删掉 `may` | FAIL `hedge` |
| not 语义反转 | FAIL `neg` |

| 不该拦的 | 结果 |
|---|---|
| 名词化拆解、删空引导语、was carried out → was performed | 通过 |
| 非常有效地 → 显著（同档 strong） | 通过 |
| 显式 `allow_change` + `allow_change_reason` 后改数值 | 降级为 WARN |

## 修掉的两处问题（跑出来才发现的）

| # | 现象 | 根因 | 修法 |
|---|---|---|---|
| 1 | `apply_polish.py: edits.json must be a list` | auto_edits 输出带元数据的对象，而 apply_polish 要求纯数组 | 主文件写纯数组，丢弃项与统计另存 `edits.json.meta.json` |
| 2 | `build_report.py` 报 `JSONDecodeError` | 它的 `--before/--after` 要的是 analyze_style 的 JSON，不是纯文本 | 润色稿再跑一次 analyze_style 作为 after |

## 已知限制

- 规则表只覆盖常见的中英文冗余/口语化模式；语义改写（重组句子、调整论证顺序）仍需模型或人工。
- 规则未覆盖的问题会写进 `edits.json.meta.json` 的 `skipped`，标「需模型或人工确认」，不硬改。
- 中文个别规则会留下轻微不自然（如「是显著降低了」），因为规则只删词不重排语序；这是"最小编辑"的代价。
- 程度副词分档是人工词表，长尾词（如 `appreciably`）未收录，需按需补充。
- DOCX/PDF 输入依赖 pandoc/pypdf，缺失时报 undetermined 并说明缺什么。
