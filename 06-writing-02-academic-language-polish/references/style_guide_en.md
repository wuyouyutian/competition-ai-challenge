# English Academic Style Guide

## 1. Concision（简洁）

| 原表达 | 建议 | 原因 |
|---|---|---|
| in order to | to | 冗余介词短语 |
| due to the fact that | because | 冗长因果连接 |
| it is important to note that ... | Notably, ... / 直接陈述 | 空引导句 |
| utilize / utilize(d) | use / used | 大词不增加 precision |
| a lot of | many / much / numerous | 口语化 |
| has the ability to | can | 冗长谓语 |
| at this point in time | now | 冗长状语 |
| make X become Y | make X Y / become Y | 冗余动词 |

## 2. Voice and tone（语态与语体）

- 避免缩写：`can't → cannot`，`it's → it is`。
- 多数材料/工程期刊接受 `we`，但避免第一人称单数 `I`；无主语时用 `This work` / `The results`。
- 被动语态不是错误，但连续 3 句以上被动会削弱可读性；把「我们做了什么」改为主动，把「发生了什么」保留被动。
- 句首避免 `And / But / So / Also`；用 `However / Therefore / In contrast / Furthermore`。
- 40 词以上长句应拆分，保留 because / whereas / thereby 等逻辑关系词。

## 3. Precision（准确）

- `significant` 仅在有统计检验支持时使用；程度变化用 `substantially / moderately / slightly`。
- 因果强度分层：`prove > demonstrate > show > suggest > indicate > correlate with`；证据不足时不要升级为 `prove`。
- 保留限定词：`may / can / likely / generally / in this work`，不得在润色中删除。
- 数值、单位、误差、样品编号、公式编号、引文标注一律不改；数值与单位间留半角空格（`101.86 MPa`）。

## 4. Terminology（术语）

- 同一概念全文一种写法：`phase-field` 不要与 `phase field` 混用；`EHEA` 首次出现写全称。
- 缩写首次出现给全称：`laser directed energy deposition (LDED)`；后文使用缩写。
- 化学式和相符号保持原样：`AlCoCrFeNi2.1`、`FCC + BCC`、`Cr³⁺`（或期刊要求的上标格式）。

## 5. Common pitfalls for Chinese authors（中式英语高频问题）

| 典型表达 | 建议 |
|---|---|
| `This paper studies ...` | `This study investigates ...` / `Here, we investigate ...` |
| `With the development of ...` | 直接给出背景事实，删除套话 |
| `It is known that ...` | 补引用或改为具体事实陈述 |
| `The result is obvious` | `The results show ...` + 数据 |
| `very good / very large` | `excellent / substantial`，或给出具体数值 |
| `residual stress is reduced 50%` | `residual stress is reduced by 50%` |
| 句末 `respectively` 位置错 | `A and B are X and Y, respectively.` |

## 6. Tense（时态）

- 公认事实、普遍规律：现在时（`HEAs exhibit ...`）。
- 本文具体实验操作与结果：过去时（`samples were fabricated ...`, `EBSD revealed ...`）。
- 本文结论或普适推论：现在时（`These results suggest ...`）。

## 7. 润色原则

1. 只改语言，不改科学内容、结论强度和数值。
2. 每处修改都要给出理由，便于作者复核。
3. 对拿不准的术语或专业表达保留原文，在报告中标注「需作者确认」。

## 8. Semantic guard（语义守卫）

`scripts/guard_edits.py` compares every `old`/`new` pair for six protected classes:

| Class | Examples | Polishing rule |
|---|---|---|
| `num` | 53%, 298 K, 1.35 × 10⁻⁷ | never change a value or unit |
| `cite` | [12], [12,13], \cite{di2026} | never drop or invent a citation |
| `xref` | Fig. 3, Table 2, Eq. (1), \ref{fig3} | never renumber or remove |
| `hedge` | may, might, could, likely, suggest, indicate, up to, at least, generally | never delete (strengthens) or add (weakens) |
| `neg` | not, no, never, only, solely, without | never flip polarity or scope |

A dropped hedge is the most common silent error: `results suggest` → `results show` turns a
correlation into a claim. If the author explicitly wants such a change, mark the edit with
`"allow_change": ["hedge"], "allow_reason": "作者确认"`; otherwise the guard reports FAIL and
the run status is downgraded to `partial`.
