# 最小调用示例

本文件给出一组**最小可运行示例**：输入、调用方式、示意输出。

> **声明**：下面所有输出都是**示例**，是作者在本机跑随包附带的 `examples/demo.pdf` 时得到的，
> **不是**某个正式案例的评测结果。你自己跑出来的数字会不同（尤其抽样的句子）。

---

## 示例一：从原文抽候选引文（不做判断，只给可引的话）

### 输入

`examples/demo.pdf` —— 随包附带，**约 5 KB / 2 页**，由作者用 pymupdf 现造（无版权问题）。
正文 9 句话，覆盖「引言 / 实验 / 结果与讨论 / 结论」四节。

### 调用

```bash
python scripts/nb_quote.py examples/demo.pdf
```

### 示意输出（**示例**）

```text
[p1] Hydrogen is difficult to remove from tungsten because its solubility in the solid phase is extremely low.
[p1] During electron beam melting the melt is held under high vacuum, so dissolved hydrogen is released into the gas phase before solidification begins.
[p1] This work measures the residual hydrogen content of tungsten rods after one pass of electron beam melting.
[p1] Commercially available tungsten rods of 99.95 wt% purity were used as the starting material for every experiment in this study.
[p1] The melting power was varied between 30 kW and 60 kW while the vacuum stayed below 2e-2 Pa throughout the process.
[p2] The residual hydrogen content decreased from 12.4 ppm to 3.1 ppm after a single melting pass at 45 kW.
[p2] Higher melting power removed hydrogen faster, but the evaporation loss of tungsten also increased sharply above 55 kW.
[p2] Electron beam melting at 45 kW is the best compromise between hydrogen removal and tungsten loss for the rods tested here.
[p2] A second melting pass lowered hydrogen further, at the cost of a longer cycle time.

[nb_quote] 共 9 句
```

---

## 示例二：生成骨架（空槽位，自己填）

```bash
python scripts/nb_scaffold.py examples/demo.pdf -o demo-notes.md
```

```text
[nb_scaffold] 已生成骨架: demo-notes.md
[nb_scaffold] 章节: 引言：问题是什么 / 方法：怎么做的 / 结果：看到了什么 / 结论：所以呢
```

生成的骨架长这样（**示例**，节选）：

```markdown
# demo —— 结构化笔记

## 引言：问题是什么

- <结论 1>【pN】"<原话 1>"
- <结论 2>【pN】"<原话 2>"
- <结论 3>【pN】"<原话 3>"

## 方法：怎么做的
...

## 我的判断（主观，不需要页码）

- 这篇最有价值的地方：
- 可疑或没讲清的地方：
- 跟我们课题的关系：
```

---

## 示例三：直接出草稿（引文已抄好，只差写结论）

这是把「手写笔记」的门槛降到最低的方式：

```bash
python scripts/nb_quote.py examples/demo.pdf --draft demo-draft.md --per-section 2
```

生成的草稿（**示例**，节选）：

```markdown
## 引言：问题是什么

- <这句说明了什么>【p1】"Hydrogen is difficult to remove from tungsten because its solubility in the solid phase is extremely low."
- <这句说明了什么>【p1】"During electron beam melting the melt is held under high vacuum, so dissolved hydrogen is released into the gas phase before solidification begins."

## 方法：怎么做的

- <这句说明了什么>【p1】"Commercially available tungsten rods of 99.95 wt% purity were used as the starting material for every experiment in this study."
...
```

**你只需要把每条前面的「<这句说明了什么>」换成自己的话**，引文和页码已经是原文原话。

---

## 示例四：校验（核心功能）

### 输入

`examples/demo-note.md` —— 随包附带的合格笔记：8 条结论，每条带页码和原文原话，
外加一节「我的判断」（主观内容，不参与校验）。

### 调用

```bash
python scripts/nb_verify.py examples/demo-note.md examples/demo.pdf
```

### 示意输出（**示例**）

```text
=== 笔记溯源校验 ===
笔记: examples/demo-note.md
原文: examples/demo.pdf
结论条目: 8    通过: 8    问题: 0
（另有 3 条属于「我的判断」主观小节，按约定不参与校验）

----------------------------------------------
通过率: 100.0%
结论: PASS —— 每条结论都能在原标页码上找到原话
```

### 掺错的笔记会怎样

同一个 PDF，换成 `examples/demo-bad-note.md`（故意写错四条：一条页码标错、一条编造原文没有的话、
一条标了页码却不引原文、一条不标页码），实际运行输出：

```text
=== 笔记溯源校验 ===
笔记: examples/demo-bad-note.md
原文: examples/demo.pdf
结论条目: 4    通过: 0    问题: 4

第 5 行  ✗ 页码错位
  小节: 结果
  结论: 45 kW 单道次熔炼后，残余氢从 12.4 ppm 降到 3.1 ppm
  标注: p1
  说明: 这句话实际在第 2 页（笔记标的是 p1，偏移 +1）

第 6 行  ✗ 引文查无此句
  小节: 结果
  结论: 提高熔炼功率总是降低所有元素的杂质含量
  标注: p2
  说明: 这一页找不到该引文，全文也找不到：'Higher melting power always reduces the '

第 7 行  ✗ 未给引文
  小节: 结果
  结论: 起始原料纯度是 99.95 wt%
  标注: p2
  说明: 标了页码 p2 但没有引原文，无法核对

第 8 行  ✗ 未标页码
  小节: 结果
  结论: 熔炼功率区间是 30 kW 到 60 kW
  说明: 没有标页码（格式应为【p12】"原文"）

----------------------------------------------
通过率: 0.0%
结论: FAIL —— 有 4 条无法溯源，不能直接当笔记用
（退出码 1）
```

**这是本工具的价值所在**：它不是帮你写笔记，而是**在你说「原文这么讲」的时候，回原文核一遍**。
四条错法覆盖了 AI 写笔记最常见的四类问题：页码记错、编造原文、只给页码不给原话、干脆不标来源。

---

## 示例五：结构化结果（交付/批处理用）

```bash
python scripts/nb_verify.py examples/demo-note.md examples/demo.pdf --result demo.result.json
```

`demo.result.json` 的五块（**示例**）：

```json
{
  "input": {
    "note": "examples/demo-note.md",
    "note_sha256": "…",
    "pdf": "examples/demo.pdf",
    "pdf_sha256": "…",
    "page_offset": 0
  },
  "main_result": {
    "entries": 8,
    "skipped_subjective": 3,
    "passed": 8,
    "pass_rate": 1.0,
    "by_verdict": {"OK": 8, "WRONG_PAGE": 0, "NOT_FOUND": 0,
                   "NO_PAGE": 0, "NO_QUOTE": 0, "BAD_PAGE": 0}
  },
  "evidence": {
    "items": [
      {"line": 7, "claim": "钨中的氢很难去除…", "page": 1,
       "quote": "Hydrogen is difficult to remove from tungsten…",
       "verified": true, "verdict": "OK", "detail": ""}
    ]
  },
  "status": {
    "state": "success",
    "note": "8 条结论全部在原标页码上找到原话。",
    "manual_takeover": null
  },
  "uncertainty": {"count": 0, "items": []},
  "generated_by": "material-note-builder/nb_verify.py"
}
```

**四种 `state` 的含义**：

| state | 含义 | 怎么办 |
|---|---|---|
| `success` | 每条都在标注页找到原话 | 可以用 |
| `partial` | 有结论对不上（编造 / 页码错 / 缺页码 / 缺引文） | 按 `uncertainty.items` 逐条改 |
| `refused` | **无法判断**：原文全部页无文本层 | 这不是笔记有错，换有文本层的 PDF 或先 OCR |
| `unreadable` | 文件读不出（极少见） | 检查文件是否损坏/加密 |

> 文件本身打不开（路径错、损坏、加密）时，程序以退出码 2 报中文错误且不产 JSON —— 这是「运行失败」，
> 与 `refused`（文件能开、但原文读不出字）是两回事。

---

## 示例六：可选的一致性提示（补 verify 的盲区）

`nb_verify` 只保证「引文在这一页」，不保证「结论是这句引文推出来的」。`nb_claims` 补这个：

```bash
python scripts/nb_claims.py examples/demo-note.md
```

```text
带引文的结论: 8
用词重合度偏低: 0
几乎无重合: 0
跨语言跳过: 8

说明: 本次全部 8 条都是跨语言引用（中文结论 + 英文引文），
     词形比对用不上，本工具对它们不作判断。
```

**跨语言时它明确说自己不判** —— 而不是假装判了。同语言时才会给重合度：

```text
[X] 第 12 行  几乎无共同实词（重合 11%）
    结论: 智谱的核心创新是完全抛弃了 Transformer 架构
    引文: 智谱核心创新包括自回归空白填充预训练目标
    说明: 结论和引文说的不是同一件事，请人工确认
```

---

## 示例七：自检（不用任何外部文件）

```bash
python selftest.py
```

```text
[OK]   造出的测试 PDF 可打开
[OK]   抽到候选引文  —— 8 句
[OK]   合格笔记全部通过  —— OK=5/5 通过率 100.0%
[OK]   掺错笔记被判失败  —— 通过率 20.0%
...
[selftest] 通过 28/28
```

它在任何机器上都应该通过；不通过说明环境有问题，不是论文有问题。

---

## 随包示例文件清单

```
examples/demo.pdf                 约 5 KB   自造的两页示例原文（无版权问题）
examples/demo-note.md             针对它的合格笔记（8 条全过）
examples/guo2025/note.md          真实期刊笔记样例（12 条全过）
examples/guo2025/bad-note.md      故意掺错的笔记（4 处被抓）
```

`examples/guo2025/` 下的两份笔记指向 Guo et al., *Adv. Sci.* 2025, e08531（开放获取），
**原 PDF 不随包分发**。想复现那份样例，自行下载原文放到 `examples/guo2025/note.pdf`。
只想验证工具能跑，用 `demo.pdf` + `demo-note.md` 即可。

---

## 复现这几组示例

```bash
# 1) 自检（不需要任何外部文件）
python selftest.py

# 2) 抽候选引文
python scripts/nb_quote.py examples/demo.pdf

# 3) 出草稿
python scripts/nb_quote.py examples/demo.pdf --draft demo-draft.md --per-section 2

# 4) 校验合格笔记
python scripts/nb_verify.py examples/demo-note.md examples/demo.pdf

# 5) 出结构化结果
python scripts/nb_verify.py examples/demo-note.md examples/demo.pdf --result demo.result.json

# 6) 一致性提示
python scripts/nb_claims.py examples/demo-note.md
```
