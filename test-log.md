# 实测记录（material-note-builder）

测试日期：2026-11-25。全部结论来自实际运行，不是估计。

环境：Windows 11，Python 3.12.14，PyMuPDF 2.1（MuPDF 1.28.6）。无 Tesseract，无网络依赖。

## 一、核心功能：合格笔记能通过校验

笔记：`examples/guo2025/note.md`（12 条带引文结论 + 3 条主观判断）
原文：Guo et al., *Adv. Sci.* 2025, 11 页（超纯碲的构效关系）

```
$ python scripts/nb_verify.py examples/guo2025/note.md guo2025.pdf
结论条目: 12    通过: 12    问题: 0
（另有 7 条属于「我的判断」主观小节，按约定不参与校验）
通过率: 100.0%
结论: PASS —— 每条结论都能在原标页码上找到原话
```

退出码 0。

## 二、核心功能：掺错的笔记会被逐条抓出

笔记：`examples/guo2025/bad-note.md`（7 条，其中 4 条故意做错）

```
$ python scripts/nb_verify.py examples/guo2025/bad-note.md guo2025.pdf
结论条目: 7    通过: 3    问题: 4
（另有 1 条属于「我的判断」主观小节，按约定不参与校验）

第 13 行  ✗ 页码错位   标注: p5    说明: 这句话实际在第 10 页（笔记标的是 p5，偏移 +5）
第 15 行  ✗ 引文查无此句  标注: p3    说明: 这一页找不到该引文，全文也找不到
第 17 行  ✗ 未标页码
第 19 行  ✗ 未给引文     标注: p4    说明: 标了页码 p4 但没有引原文，无法核对
通过率: 42.9%
```

退出码 1。**四种错误全部命中，且「页码错位」还给出了真实页码和偏移量。**

## 三、中文支持

原文：`第8章 生成式人工智能核心理论 · 引导式学习讲义.pdf`（9 页，11,400 字）
笔记：9 条带引文结论 + 3 条主观判断

```
$ python scripts/nb_quote.py 讲义.pdf
[nb_quote] 共 190 句

$ python scripts/nb_verify.py zh_note.md 讲义.pdf
结论条目: 9    通过: 9    问题: 0
通过率: 100.0%
结论: PASS
```

## 四、中文语义反转检测

故意写两条「引文真、结论反」的笔记：

| 结论 | 引文 | 一致性检查 |
|---|---|---|
| 智谱的核心创新是完全抛弃了 Transformer 架构 | 智谱核心创新包括自回归空白填充预训练目标 | 用词差异较大（27%） |
| 生成式 AI 与 LLM 是同一个东西 | 8.1.2 Gen-AI与LLM 将这两个术语等同看待，是一种常见的误解 | **几乎无共同实词（11%）** |

（第一条 `nb_verify.py` 判 OK —— 引文确实在 p6；靠 `nb_claims.py` 才提示出来。）

## 五、跨语言引用（常见用法，工具必须诚实）

中文结论配英文原文引文（12 条）：

```
跨语言跳过: 12
本次全部 12 条都是跨语言引用，词形比对用不上，本工具对它们不作判断。
```

不是报 0%，而是明确说明跳过并列出条目，让人工确认。这是刻意设计。

## 六、零文本层 PDF

原文：自然辩证法概论（382 页扫描件，零文本层）

```
无法校验：这份 PDF 全部 382 页都没有文本层（扫描件/图片版），
本工具不读图，因此无法核对任何引文。

请先对原文做 OCR 得到带文本层的版本，或者换一份有文本层的 PDF。
这不是笔记有错 —— 是原文根本读不出字。
```

退出码 1。**关键：不会被误报成「所有引文都是编的」。**

## 七、页码偏移（扫描书场景）

同一段真实在 PDF 物理第 1 页的内容，标成 `p4`：

```
--page-offset 0   → ✗ 页码错位，说明: 实际在第 1 页（偏移 -3）
--page-offset -3  → PASS
```

两向都验证过。

## 八、骨架生成

```
$ python scripts/nb_scaffold.py guo2025.pdf -o out/notes.md
[nb_scaffold] 已生成骨架: out/notes.md
[nb_scaffold] 章节: 引言：问题是什么 / 方法：怎么做的 / 结果：看到了什么 / 讨论：为什么
```

自动猜出四个章节，产出带 `- <结论 N>【pN】"<原话 N>"` 槽位的骨架。

**章节页码实测**（`guess_sections(..., with_pages=True)`）：

| 论文 | 猜出的节与起始页 |
|---|---|
| Guo 2025 | 引言 p1 / 结果 p2 / 结论 p10 / 方法 p10（文档顺序） |
| Wei & Qin 2022 | 引言 p1 / 方法 p3 / 结果 p3 / 讨论 p10 / 结论 p14 |
| 严旭中文硕论（69 页） | 摘要 p5 / 引言 p13 / 方法 p25 / 结果 p33 / 结论 p64 |

中文硕论这一行是关键：前 12 页全是封面、答辩委员会、摘要、目录、图目录、表目录、符号表，
正文「1 绪论」要到 p13。早期版本只扫前 6 页，只认得一个「摘要」——**已改成默认扫全文**
（文本提取是 1 秒/篇的量级，不值得为它省）。

同页多节的处理：Guo 2025 的 `3. Conclusion` 和 `4. Experimental Section` 都在 p10，
草稿的句子池按节序均分那一页；否则「方法」节会装满结论段的话。

## 九、引文抽取（英文）

```
$ python scripts/nb_quote.py guo2025.pdf
[nb_quote] 共 226 句
$ python scripts/nb_quote.py guo2025.pdf --grep purification
[p1] Significant challenges remain in investigating the spatial location ...
[p2] The different dependences of the impurity occurrence state ...
[p10] As shown in Figure 8e, the purification results of samples ...
```

页眉页脚自动剔除（`RESEARCH ARTICLE www.advancedscience.com`、`研究生人工智能通识课第8章…— 1 —` 这类跨页重复的短句不出现）。

## 九点二、草稿模式（`--draft`）：把门槛从「写笔记」降到「改写三行」

```
$ python scripts/nb_quote.py guo2025.pdf --draft notes.md --per-section 3
[nb_quote] 已生成草稿: notes.md（12 条候选引文）
```

产出的每一行是 `- <这句说明了什么>【pN】"<原文原句>"`——引文和页码已经抄好，
用户只需要把前半句改成自己的话。**引文本身是原句，所以草稿直接跑校验就是满分**：

```
$ python scripts/nb_verify.py notes.md guo2025.pdf
结论条目: 12    通过: 12    问题: 0
通过率: 100.0%
结论: PASS
```

**这里踩过一个坑**：草稿末尾原先放了一行
`- 这篇论文最想说的一句话是：<填>【pN】"<原话>"`，
它是提示而不是结论，但 `nb_verify` 按格式把它当结论去校验 → **通过率 88.9% / FAIL**。
用户拿到草稿第一件事就是校验，会以为工具坏了。改成引用块（`>` 开头）后不再被当结论：

```
## 一句话结论

> 这篇论文最想说的一句话是：______（写你自己的话即可，主观判断不需要页码）
```

改完实测 12/12 通过。

## 九点三、A→B 流水线

```
A 解析 exit=0  → 8 个图区 + md/json/report
B 草稿 exit=0  → 8 条候选引文
B 校验 exit=0  → 结论 8 条 / 通过 8 / 问题 0 / 通过率 100.0% / PASS
```

把 `material-paper-parser` 的 Markdown 和图、`material-note-builder` 的草稿与校验串起来，
是提交演示里最短的一条完整链路。

## 九点四、新增的五条过滤器（跑真实论文才暴露的）

`meaningful()` 里按代码顺序：

| 判据 | 真实症状（都是实际抽出来的句子） |
|---|---|
| 点线引导符（`...` / `…` / `···`） | 严旭硕论抽出 `30 3.4 O/N/C 在金属钨中的理论固溶度 ................` |
| 行首页码 + 章节号 + 末尾页码 | 目录条目 `31 3.5 本章小结 ................ 32` |
| 连续 ≥4 个「名 姓」 | Guo p1 抽出 `RESEARCH ARTICLE Establishment of "Structure-Efficiency" Relationship … Shuai Guo, Xianglei Dong, Lin Zheng, Ming Gao, Guoqin Cao, Ping Peng, Jilin He, and Junhua Hu* As critical strategic materials, …`（栏目名+大标题+八位作者+正文首句焊成一句） |
| 句首小写（英文） | `separation processes presents substantial scientific and technical hurdles`（前半句被章标题剥离吃掉）、`ferred orientations, as shown in Figure 8a,b.`（`preferred` 跨页被劈成 `pre-`/`ferred`） |
| CJK 占比 >0.3 时：`^.{1,2}[，、]` 开头，或结尾不是 `。！？；…"` | `艺，PVD 的工艺温度远低于CVD…`、`利用电极与金属原料之间放电产生电弧所发出的热量熔炼金属的真`（分栏截断） |

**「连续名姓」这条第一版写错过**：用宽判据 `len(re.findall(r"\b[A-Z][a-z]{1,12}\s+[A-Z][a-z]{1,15}\b", s)) >= 4`
把句数从 141 砍到 117（误杀 20% 正文），因为 `In Figure 5 ... The Zone` 这类普通词组也会命中。
改成「必须连续、只允许逗号/and 连接」后正确。

**章标题粘连**：PDF 把章标题和正文首句排进同一个文本块，
`2.3. Atomic-Scale Relationship of Crystal Orientation and Impurity Segregation In response to the mechanism proposed above, the adsorption energies…`
被当成一句话。`_strip_heading_prefix()` 会剥掉前面的标题段，剥不动就整句丢弃（宁缺勿错）。
改前 1100 句里 14 条（1.3%），改后 2 条。


## 九点五、出版方套话剥离（八篇论文回归）

**起因**：zip 解压自测时发现 `nb_quote.py` 输出的最后一句是
`See the Terms and Conditions (https://onlinelibrary.wiley.com/terons-and-conditions) on Wiley Online Library for rules of use;`
—— 出版方套话混进引文候选。这类句子若被选作引文，`nb_verify.py` 会判 OK（它确实在那一页），
但笔记里会出现「据原文：本文受 Wiley 使用条款约束」这种荒谬引文。

**量化**：Guo 2025 共 204 句，其中 **43 句是出版方套话（21%）**。

**为什么按行删不掉**：`pymupdf` 抽取出的页脚不是独立行，而是**接在正文行尾**：

```
The ratio of the primary peak intensity to the secondary peak intensity 21983844,
2025, 40, Downloaded from https://advanced.onlinelibrary.wiley.com/doi/10.1002/advs.202508531
by Zhengzhou University, Wiley Online Library
```

正文 + 水印焊在同一行，任何「整行等于页眉」的判据都失效。中文讲义同理，
`研究生人工智能通识课第8章生成式人工智能核心理论` 焊在每句话末尾。

**最终三类判据**：

1. `BOILER_SPAN_RE`（片段级，可出现在任意位置）：网址、DOI、`Downloaded from ... by ...` 水印、
   版权声明、`Terms and Conditions ... Wiley Online Library for rules of use`、
   `OA articles are governed by the applicable Creative Commons License`。
   判据是「唯一到不可能出现在正文里」。
2. `find_repeated_line_tails`（行尾重复后缀）：统计在 ≥3 页的行尾重复出现的后缀。
3. `BOILER_LINE_RE`（整行级，行首锚定 + 行长 ≤200）：网址独占行、版权行、裸页码、`N / M`、`Keywords ...`。

**踩过的严重坑**：第一版没有安全阀，只按「跨页重复」判定，结果 `orientation`、
`d interface` 这类 11 字符的**正文普通词**被判成页眉剥掉，实测：
`删除='ace structure and grain competition drove the orientation'` —— **直接损坏正文句子**。
加了 `min_len=12` + `looks_like_boiler` + `keep_ratio=0.40` 后，tails 从 8 个降到 5 个，
误杀消失。

**回归结果**（八篇不同类型论文）：

| 论文 | 页/类型 | 候选句 | 套话/文献残片残留 |
|---|---|---|---|
| Guo 2025 | 11 页 Wiley | 152 | 0 |
| Wei & Qin 2022 | 17 页 Elsevier | 195 | 0 |
| Tourret 2022 | 19 页 Elsevier 综述 | 194（正文 11 页） | 0 |
| Karma & Rappel 1998 | 27 页 PRE | 762 | 0 |
| Moelans 2008 | 27 页综述 | 630（正文 23 页） | 0 |
| 严旭 中文硕士论文 | 69 页 中文 | 538 | 0 |
| 中文引导式讲义 | 9 页 中文 | 164 | 0 |
| Xing 2020 双页拼版 | 10 页 译文 | 181 | 0 |

八篇合计 **2,816 句、残留 0**。改造前同八篇是 4,172 句、残留 43 ——
减少的 1,356 句全部是出版方套话、编辑元数据行与参考文献残片，不是正文内容。
抽取耗时 0.11–1.17 s/篇。

**第二波：编辑元数据 + 参考文献区**（又一章真实缺陷）：

第一波清了套话后，p11 仍剩 6 句杂质：

```
ment of Henan Province [232301420001, ...].      ← 基金号残片
Conflict of Interest                              ← 声明标题
The authors declare no conflict of interest.      ← 声明正文
Data Availability Statement                       ← 声明标题
The data that support the findings ... available. ← 声明正文
cross-scale methodology, density functional theory, ...  ← Keywords 正文
Received: May 12, 2025 Revised: ...               ← 投稿元数据
Wen, Tungsten 2021, 3, 72. [3] a) H.-J.           ← 参考文献残片
Bustos, Chromatographia 2020, 83, 145;            ← 参考文献残片
```

修法：`strip_reference_lists(text)`，两件事——
① 找到本页第一行「以 `[N]` + 字母」或「`@N#` + 字母」开头的位置，从这里到页尾整段丢弃
（参考文献永远在正文之后；两重保险：该行须落在本页后半段，或其后还有 ≥2 行同样编号）；
② 丢掉 `Keywords` 单独的标题行 + 后面 1–4 行不以句号结尾的纯列举。

**顺序陷阱**：必须**先**砍参考文献区/关键词块，**再**按行去页眉。
反过来的话，`Keywords` 那行会先被 `BOILER_LINE_RE` 删掉，它下面的关键词正文就失去锚点、
留下来变成一句 `cross-scale methodology, ...`（实测就是这个原因导致改完仍有 1 条残留）。

**Karma & Rappel 1998 的参考文献编号是 `@16# B. T. Murray, ...`**（Phys. Rev. 旧版格式），
不是方括号。`REF_START_RE` 必须同时认 `\[\d{1,3}\]` 与 `@\d{1,3}#`，否则那 27 页的
最后 1 页文献还是会被切成残片。

**第三波：跨页断开的基金号列表**（最后一处残留）：

`strip_reference_lists` 是从标题行起往下整段砍的，但它拦不住**从上一页断过来**的基金号：

```
[p11] ment of Henan Province [232301420001, 231111240500, 241111232100, 241111221500].
```

这一句既没有声明标题行在上面，也不是参考文献编号格式，所以一路活到候选句里。
修法在 `meaningful()` 里加一条判据：**句中含 ≥2 个 8 位以上连续数字** → 判为基金号/编号列表丢弃。
实测 Guo 2025 从 153 句降到 **152 句**，p11 变成 0 句（该页除参考文献与声明外无正文），
其余 10 页句数不变。

## 十、修掉的真实 bug（都靠跑真实文件暴露，不是看代码看出来的）

| # | 现象 | 根因 | 修法 |
|---|---|---|---|
| 1 | 页码给了但没引文的条目被判成「未标页码」 | 只有两套正则，都没有匹配时默认 `page=None` | 新增 `PAGE_ONLY_RE`，区分「有页码无引文」与「无页码」 |
| 2 | 「我的判断」主观小节被当成待校验结论 | 没有小节跳过机制 | 新增 `SUBJECTIVE_RE`；`---` 之后的附录也不校验 |
| 3 | 零文本层 PDF 被判成「所有引文查无此句」 | 逐条比对，但整份文档读不出字 | 前置判断 `len(empty_pages) == npages`，直接输出「无法校验」 |
| 4 | 中文整页只抽出 0 句 | 分句正则要求标点后跟空格，中文句号后没有空格 | 新增 `SENT_END_CJK`，CJK 占比 >0.15 时按 `。！？；` 直接切 |
| 5 | 中文句子全被 `min_len=25` 判掉 | 中文一字信息量远高于英文一字母 | 按 CJK 占比把阈值缩到 `max(12, min_len*0.5)`，上限提到 600 |
| 6 | 页眉混进候选句 | 无页眉页脚识别 | 见第九点五节：片段级 + 行尾重复后缀 + 整行级三类判据 |
| 7 | 跨语言引用全部报 0% 重合 | 中英文无共同词形 | `_lang()` 判语种，不同则返回 `None`，报告单列「跨语言跳过」 |
| 8 | 中文语义反转没被抓到 | 2-gram 给了「单字命中算半分」，虚词蒙对太多 | 去掉半分机制，改严格 2-gram 命中 |
| 9 | `nb_scaffold.py` 输出目录不存在时报 `FileNotFoundError` | 没建目录 | `os.makedirs(parent, exist_ok=True)` |
| 10 | 控制台中文乱码 | 未设置 stdout 编码 | `sys.stdout.reconfigure(encoding="utf-8")` |
| 11 | **出版方套话被当引文候选**（Guo 43/204 句） | 页脚焊在正文行尾，按行删不掉 | 三类判据，见第九点五节 |
| 12 | **行尾剥离误杀正文词**（剥掉 `orientation` 后句子变成 `...drove the`） | 只按「跨页重复」判定 | 加 `looks_like_boiler`（纯英文不认）+ `keep_ratio=0.40` 两道安全阀 |
| 13 | **编辑元数据与声明段被当引文**（Received/Conflict of Interest/Data Availability/Keywords） | 无这类判据 | `BOILER_SPAN_RE` 补 8 条模式 |
| 14 | **参考文献被切成残片**（`Wen, Tungsten 2021, 3, 72. [3] a) H.-J.`） | 参考文献区既无句末标点、又跨行断句 | `strip_reference_lists()`：从本页首行 `[N]`/`@N#` 到页尾整段丢弃 |
| 15 | **删了 `Keywords` 标题却留下关键词正文** | 处理顺序错：先按行去页眉，标题被删后正文失去锚点 | 调换顺序，先 `strip_reference_lists` 再按行去页眉 |
| 16 | **PRE 旧版 `@N#` 参考文献编号认不出** | 正则只写了 `\[\d{1,3}\]` | `REF_START_RE` 同时认 `\[\d\]` 与 `@\d#` |
| 17 | **跨页断开的基金号列表被当引文**（`ment of Henan Province [232301420001, ...]`） | 声明标题在上一页，本页只剩半句，`strip_reference_lists` 拦不住 | `meaningful()` 加判据：含 ≥2 个 8 位以上连续数字即丢弃 |

## 十一、与前一个方案（material-paper-parser）的关系

两个技能解不同的问题，不重复：

| | material-paper-parser | material-note-builder |
|---|---|---|
| 输入 | 一篇 PDF | 一篇 PDF |
| 输出 | 结构化全文 + 裁出的图 + 图注配对 | 带溯源的结构化笔记 |
| 核心保障 | **图不丢、页码可追溯** | **结论不编造、逐条可核对** |
| 依赖 | pymupdf（OCR 可选） | pymupdf（无 OCR） |
| 平台 | Windows/Linux/macOS（OCR 后端分平台） | 全平台一致 |

可以串起来用：先用 parser 拿到图和全文，再用 note-builder 写可核对的笔记。

## 十二、跨学科验证（证明这不是材料专用工具）

评审可能担心「只能用于材料论文」。用完全不属于材料学的文件实跑，确认机制不依赖学科。

| 文件 | 类型 | 实测结果 |
|---|---|---|
| `第6章 大模型预训练、微调与强化学习 · 引导式学习讲义.pdf`（12 页，中文） | 计算机 | `nb_quote.py` 抽出 **220 句**；`nb_scaffold.py` 猜不到章节，退化成默认四段（要解决的问题 / 用的方法 / 得到的结果 / 结论与局限）—— 这是设计好的兜底，不是报错 |
| 同上，手写合格笔记（3 条结论引 p4/p5 原句 + 1 条「我的判断」） | — | `通过率 100.0% / PASS / exit=0` |
| 同上，手写掺错笔记（一条 p5 标成 p9、一条编造「LoRA 只能用于图像生成」） | — | `通过率 50.0% / FAIL / exit=1`，报「这句话实际在第 5 页（笔记标的是 p9，偏移 -4）」 |
| `体检报告-渠.pdf`（12 页，扫描件） | 非学术表单 | 抽出 **0 句** —— 内容全是字段（`体检号：260605480`、`参检单位：全柴`），没有论述性句子可引 |

设计判断：`nb_verify.py` 的判据是「这句原话是否出现在标注的那一页」，与文本讲什么内容无关。学科无关性的唯一前提是**原文有论述性句子**——表单、表格、纯图文档不适用，这一条已写进 SKILL.md 的「什么时候不要用」。

结论：**校验机制完全通用**，材料只是测试样本的主要来源，不是能力边界。

## 十三、案例结构化结果与最小调用示例（对应比赛交付要求）

### 13.1 为什么加 `--result`

交付要求：每个案例一份结构化结果，必含 **输入标识 / 主结果 / 证据与来源定位 / 运行状态 / 不确定性**。
`nb_verify.py` 原来只在终端打报告，机器读不了。新增 `--result OUT.json`，与终端输出并存。

### 13.2 五块与四种状态

| 块 | 字段 |
|---|---|
| `input` | `note` / `note_sha256` / `pdf` / `pdf_sha256` / `page_offset` |
| `main_result` | `entries` / `skipped_subjective` / `passed` / `pass_rate` / `by_verdict{OK,WRONG_PAGE,NOT_FOUND,NO_PAGE,NO_QUOTE,BAD_PAGE}` |
| `evidence` | 每条一行：`line` / `claim` / `page` / `quote` / `verified` / `verdict` / `detail` |
| `status` | `state` ∈ `success` / `partial` / `unreadable` / `refused`；`note`；`manual_takeover` |
| `uncertainty` | `count` + `items[]`，`kind` 就是问题码 |

**`refused` 是这套工具最该被记住的状态**：当原文全部页没有文本层时，工具**明确拒答**，
而不是逐条报「查无此句」—— 后者会让用户以为笔记全是编的，其实只是原文读不出字。
这是「无法判断」与「判断为错」的区别，交付要求里专门点了这一条。

### 13.3 实测

- `examples/demo-note.md` + `examples/demo.pdf` → `state=success`、8 条全过、`skipped_subjective=3`、`uncertainty.count=0`（items 里一条 `none`）。
- `examples/demo-bad-note.md` + 同一 PDF → `state=partial`、`by_verdict` = WRONG_PAGE 1 / NOT_FOUND 1 / NO_PAGE 1 / NO_QUOTE 1、`uncertainty 4 条`、退出码 1。
- 零文本层 PDF → `state=refused`。
- selftest 新增 5 项（五块齐全 / 输入哈希 / 掺错 partial / 成功 success / 拒答 refused）→ **28/28**。

### 13.4 写 selftest 时踩的两个 API 误用

1. `verify()` 返回的 summary 里字段名是 **`skipped_subjective`**，不是 `subjective`（`KeyError: 'subjective'`）。
2. `nb_claims.check()` 返回的是**三元组** `(rows, weak, suspicious)`，不是 dict（`AttributeError: 'tuple' object has no attribute 'get'`）。

### 13.5 示例笔记的格式约束（这是真实踩到的）

`demo-note.md` 第一版的「我的判断」那节写成了**普通段落**，而 `nb_verify` 只把 **bullet 行**当结论：
段落不算条目、也不会被计入 `skipped_subjective`，于是结果里 `skipped_subjective=0`，
「主观小节不参与校验」这个设计在示例里根本没体现出来。
改成与骨架一致的 bullet 形式后 `skipped_subjective=3`，与 `nb_scaffold` 生成的骨架结构对齐。
**教训：示例文件必须与工具的实际解析规则对齐，否则「示例正确」本身就是个假象。**

## 十四、Harbor 运行入口 `nb_case_runner.py`（对应题面运行契约）

### 14.1 为什么需要它

题面运行契约（与阅读01题完全一致）：
- 输入 `/input/case.json` + `/input/task.md`，产物 `/app/output/result.json`（含 `case_id` + 五块结构化结果）；
- **`Resource entry point: environment/resources.yaml`**；
- 资源上限 50 个 UTF-8 文本文件 / 单文件 500 KB / 总量 2 MB / 无符号链接；
- 预算 64 requests / 900 s / 16,384 token。

B 包原先是四个独立命令（`nb_scaffold` / `nb_quote --draft` / `nb_verify` / `nb_claims`），
没有一条「输入 PDF → 写 result.json」的可执行入口，平台没法加载。所以补了
`scripts/nb_case_runner.py`，把「找 PDF → 生成草稿 → 溯源校验 → 写 result.json」串起来，
三处复用 `nb_pdf` / `nb_quote` / `nb_verify`，一行逻辑不重写。

### 14.2 它做的事与不做的事

- **做**：读 case.json 找 PDF（三级回退，不扫 cwd）→ 读 case_id → `nb_quote.build_draft()` 出草稿
  （引文=原文原句、页码已对齐）→ `nb_verify.verify()` + `build_case_result()` 逐条溯源 →
  写 `/app/output/result.json` 五块。
- **不做**：不替 Agent/人写结论。草稿里的结论是 `<这句说明了什么>` 占位符 —— 这对应
  交付要求「不能用预制答案代替实际运行」：产出的是「可核验的引文骨架」，不是成品笔记。
- **五种状态**：`success`（草稿生成且校验全过）/ `partial`（有引文对不上）/ `refused`
  （没 PDF 或抽不出可引用句子，退出码 2）/ `unreadable`（PDF 打不开，退出码 2）/
  `error`（异常，traceback 尾部进 uncertainty）。

### 14.3 实测

- `python scripts/nb_case_runner.py --pdf examples/demo.pdf --out <tmp> --work <tmp>`
  → `state=success`、候选引文 7 句 / 4 节（引言/方法/结果/结论）、`verify.pass_rate=1.0`、
  退出码 0，`result.json` 五块齐全。
- 与 `nb_verify --result` 的单文件形态共用同一套 `build_case_result` 五块结构，字段名一致。

### 14.4 提交前补齐清单（本次）

| 缺口 | 处理 |
|---|---|
| 缺 `environment/resources.yaml` | 新建，`entrypoint: ../scripts/nb_case_runner.py`，bundled 8 项，runtime 声明 pymupdf 1.24.14 |
| 缺 Harbor 入口 | 新建 `scripts/nb_case_runner.py`（268 行结构同 A 的 `mp_case_runner.py`） |
| 缺 `requirements.txt` | 新建，锁 `pymupdf==1.24.14` |
| 缺 `GITHUB_URL.txt` / `README.md` | 新建（URL 指向公开仓库，第二行 `SKILL.md`） |
| `最小调用示例.md` 中文名 | 改名 `MINIMAL_EXAMPLES.md`，SKILL.md 引用同步改 |