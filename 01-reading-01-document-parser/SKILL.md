---
name: material-paper-parser
description: 把 PDF 解析成「带页码、带图注、图已裁好」的结构化 Markdown：图区单独裁成 PNG 并与图注配对，每段带 [pN] 页号可回查原文，扫描件自动回退 OCR。适用于论文、讲义、技术报告、说明书等带插图的学术/技术 PDF——读文献做笔记、提取实验参数、整理汇报素材、核对引用页码、批量入库前清洗。不适用：公式密集的数学/物理理论论文（公式会乱）、需要精确还原版式的排版任务、手写稿、非 PDF 的输入。
---

# material-paper-parser

面向学术与技术 PDF 的解析器。和通用 PDF 转文本工具的区别只有三点：

1. **图不当垃圾丢掉**：论文与报告的核心信息常常在图里（SEM/TEM 形貌、XRD 峰位、极化曲线、相图、流程框图、显微照片）。本工具把每个图区按 300 dpi 裁成独立 PNG，并把图注和图配好对。
2. **每一块都能追回原页**：输出的每个段落、每条图注都带 `[pN]`（1-based 页号），需要引用或核对时能直接翻回原文，不用在几十页里猜。
3. **拿不到就承认拿不到**：解析质量写进 `.report.txt`——哪些页没有文本层、哪些图没配到图注、哪些表格没抽出来。不编、不猜、不静默丢。

## 什么时候用

- 要精读一篇 PDF 论文，想先拿到「分章节 + 带图」的 Markdown 再开始做笔记
- 要从一堆 PDF 里批量提取结构信息（标题、章节、图注），做文献库或知识图谱的前置清洗
- 汇报要讲某篇文献，需要把图单独裁出来插进 PPT
- 核对某个引用页码对不对（`[pN]` 直接对原页）
- 扫描版老文献（零文本层），需要走 OCR 回退
- 产品说明书、技术手册、招生简章这类**图文混排**的 PDF，要把图和文字分开取用

## 什么时候不要用

- **公式密集的数学/物理理论论文**：本工具不还原 LaTeX 公式，行内公式会被拆成乱码字符。这类论文请用专门的公式识别工具。
- **要精确还原版式**（双栏、脚注、页边引文位置）的排版类任务：本工具按阅读顺序重排，版式信息保留在 `bbox` 里但 Markdown 不复现。
- **手写稿、影印质量极差的扫描件**：OCR 出错率会很高，只能当粗读。
- 输入不是 PDF 的场合（Word/HTML/图片）。

## 怎么用

> 想直接照抄一份完整示例（输入文件、命令、示意输出、怎么读结果），看 `MINIMAL_EXAMPLES.md`。
> 这一节只讲命令本身。

### 在 Harbor 评测环境里跑（比赛/平台调用形态）

平台的每个案例都是同一个形状：输入放 `/input/`，产物落 `/app/output/`。这种情况下用
`scripts/mp_case_runner.py`，不用手动敲 `mp_parse.py`：

```bash
python scripts/mp_case_runner.py
# 等价于：
python scripts/mp_case_runner.py --case /input/case.json --task /input/task.md \
                                 --out /app/output --work /app/work
```

它做四件事，**不做第五件**：

1. 读 `/input/case.json`，按已知键名（`pdf` / `pdf_path` / `document` / `file` / `input` …）
   找 PDF；找不到就扫 `/input/` 目录；**刻意不扫当前目录**——拿错 PDF 比找不到更糟。
2. 读 `case_id`（`case_id` / `id` / `name` 依次尝试；都没有就用文件名），写进结果。
3. 调 `mp_parse.parse()`（解析逻辑一行没重写），再把产物复制到 `/app/output/parsed/`。
4. 写 `/app/output/result.json`，五个必填块齐全：`input` / `main_result` / `evidence` /
   `status` / `uncertainty`，外加 `case_id` 与 `generated_by`。
5. **不编造任何内容**：找不到 PDF 就 `state=refused`，OCR 不可用就 `state=unreadable`，
   有局部缺失就 `state=partial`，异常就 `state=error` 并把 traceback 尾部放进 `uncertainty`。
   四种情况在 `status.state` 上是分开的值，不会被糊成一个「失败」。

`status.state` 的取值与含义：

| state | 含义 | 退出码 |
|---|---|---|
| `success` | 全部页解析完成，图注都配上 | 0 |
| `partial` | 有页缺字 / OCR 出来的字 / 图注没配上 / 表格低可信 —— **可用，但有限制** | 0 |
| `unreadable` | 全是扫描页且 OCR 不可用 —— **没有正文内容，不能当成功** | 0 |
| `refused` | 输入里根本没有 PDF —— 是输入缺失，不是解析失败 | 2 |
| `error` | 解析中途抛异常（traceback 尾部进 `uncertainty`） | 非 0 |

依赖处置顺序（评测镜像是否预装 pymupdf 无法预知）：

1. 能 `import pymupdf` → 完整解析（图区裁切、表格、图注配对）；
2. 不能 import 时先尝试一次 `pip install pymupdf==1.24.14`（上限 90 秒，`MPP_NO_AUTOINSTALL=1` 可关），
   装上了就按完整路径跑；
3. 装不上但有 Poppler → 依次尝试 `pdftotext -bbox-layout`、`-bbox`，最后才退回 `-layout`。

Poppler 降级模式仍是 **`partial`（全页无文字则 `unreadable`）**，但不再只有无坐标纯文本：

- `pdftotext-bbox-layout`：用 Python 标准库解析 XHTML，输出行级 `page + bbox`、`reading_order` 与栏号；
  行左边界簇用于双栏/多栏排序，跨栏行作为分界。该顺序是可回查的启发式结果，不是精确版面重建。
- `pdftotext-bbox`：没有 `line` 元素时由 word 的基线和大空隙重建行；仍保留坐标并做多栏排序。
- `pdftotext-layout`：只有旧版 Poppler 可用时继续出正文与 `[pN]`，但 `bbox=None`，不声称完成多栏重排。
- 图注/表注可识别为 `figure_caption` / `table_caption` 候选并保留坐标；**不发现图区、不裁图、不做图区—图注配对**。
  `report.capabilities` 与 `uncertainty` 将 `figure_regions` / `figure_cropping` / `caption_matching` 标为
  `unreported`，结果中的 `figures` / `figure_count` 为 `null`，不是误报“原文有 0 张图”。表格结构同样为
  `unreported`，没有高风险地猜跨行跨列。
- 外部命令失败会记录退出码/诊断并继续尝试下一级；全部失败则报错。全部页无文字时输出 `unreadable`，
  不生成看似成功的空正文。可用 `MPP_FORCE_POPPLER=1 MPP_NO_AUTOINSTALL=1` 强制复现降级链路。

平台 `result.json` 里另有一套四态字段 `run_status.state`（`success` / `partial` / `undetermined` / `refused`），
由上面这套解析状态映射而来：`success→success`、`partial→partial`、`refused→refused`、
`unreadable`/`error`→`undetermined`。原始值保留在 `run_status.legacy_state`，两套口径都能对得上。

依赖声明与镜像里预装的运行时写在 `environment/resources.yaml`（题面点名的资源入口）。
**pymupdf 缺失不再意味着不可用**：Poppler 优先给正文、页码、行级 bbox 与启发式栏序；
只有 `-layout` 时才没有坐标。图区能力始终诚实标为 `unreported`，状态保持 `partial`。

### 第一步：自检（可选，但推荐）

```bash
python selftest.py
```

不需要准备任何文件——脚本会自造一份测试 PDF 跑完整链路。全部通过则说明环境没问题。
另有强制 Poppler 的坐标、双栏顺序、`-bbox`/`-layout` 回退、空页状态与 Harbor 信封回归测试：

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

测试 PDF 只在临时目录生成，结束后自动删除；提交包不放 PDF/PNG。

### 基本用法

```bash
python scripts/mp_parse.py 论文.pdf
```

默认输出到 `./mp_out/<文件名>/`：

```
<文件名>.md           结构化 Markdown（章节标题 + 段落 + 图注，全部带 [pN]）
<文件名>.json         完整结构化数据（blocks / figures / report），供程序读取
<文件名>.report.txt   解析质量报告（一眼看清哪些地方不可靠）
<文件名>.result.json  案例结构化结果（五块：输入标识/主结果/证据定位/运行状态/不确定性）
figs/Fig1.png ...     裁好的插图（300 dpi）
```

指定输出目录：

```bash
python scripts/mp_parse.py 论文.pdf -o ./out/guo2025
```

### 强制走 OCR

PDF 有文本层但文本层是乱的（例如扫描后 OCR 过一遍的伪文本层）时：

```bash
python scripts/mp_parse.py 论文.pdf --ocr --dpi 250 --lang zh-Hans-CN
```

默认策略是「有文本层就用，没有才 OCR」，`--ocr` 强制全页 OCR。想指定后端可加 `--ocr-backend windows`（或 `pymupdf_tesseract` / `pytesseract`）。

### 复核解析质量

`.md` 读起来通顺不代表解析对了——文本层本身可能缺字。复核器会抽样若干页重新渲染 + OCR，和解析结果做字符覆盖率比对：

```bash
python scripts/mp_verify.py 论文.pdf ./mp_out/论文名
```

输出 `<文件名>.verify.txt`：

```
页级明细：
  p2   recall=0.97  precision=0.92  OK
  p5   recall=0.84  precision=0.96  WARN   ← 这一页偏低，可能漏了内容
汇总：recall=0.938 precision=0.894 最差单页 recall=0.844
结论：WARN
```

- `recall` 低 → 解析漏掉了 OCR 认得出来的字（漏内容）
- `precision` 低 → 解析里混进了 OCR 对不上的字（乱码/串行）
- 结论 `FAIL` 时退出码为 1，可直接接入批处理流水线做门禁

## 输出格式

### Markdown

```markdown
# 论文标题

> 由 material-paper-parser 解析：11 页，232 个文本块，8 个图区

## [p1] 1. Introduction

[p1] 正文段落……

## [p3] 2.1. Structure-Efficiency Relationships

[p3] 正文段落……

**[p3] Figure 1. Impurity analysis of samples at different fusion rates. a) Impurity content. b) Impurity removal rate.**
```

- 章节标题格式 `## [pN] 标题`，`N` 是 PDF 页号（从 1 开始）
- 图注格式 `**[pN] 图注原文**`，粗体，位置保持在原文出现处
- 正文段落逐段以 `[pN]` 开头（`grep "\[p12\]"` 就是第 12 页的全部内容），段内不换行硬折（PDF 里的行尾连字符已处理）

### JSON

```json
{
  "file": "论文.pdf",
  "pages": 11,
  "blocks": [
    {"page": 1, "bbox": [72.0, 90.5, 523.3, 128.7], "type": "text",
     "section": "1. Introduction", "text": "正文……"}
  ],
  "figures": [
    {"page": 3, "bbox": [88.2, 300.1, 512.0, 560.4], "src_px": [2001, 758],
     "caption": "Figure 1. Impurity analysis……", "file": "Fig1.png", "number": "1"}
  ],
  "report": {"no_text_pages": [], "ocr_pages": [], "captions_unmatched": [], "tables": [], "warnings": []}
}
```

- `bbox` 是 PDF 用户空间坐标 `[x0, y0, x1, y1]`，可直接喂给 pymupdf 做二次裁剪或高亮；Poppler bbox 行块同样是 points、左上角原点。仅 `-layout` 时 `bbox=null`
- Poppler 行块另有 `reading_order`（全文递增）与 `column`（`0`=跨栏，`1..N`=从左到右），`source` 标明实际引擎
- `src_px` 是原始图像像素尺寸，判断插图清晰度够不够时看这个
- 图注没配到时 `caption` 为空串、`number` 为 null，同时在 `report.captions_unmatched` 里留记录；无 PyMuPDF 时图区整体 `unreported`，不会生成伪造的 `figures[]`

### 质量报告

```
文件: 论文.pdf
页数: 11
文本块: 232    图区: 8    表格: 0

无文本层页: 无（全书有文本层）
OCR 成功页: 无

表格: p12 29x2
图区清单:
  p3   Fig1.png      Fig.1  Figure 1 Impurity analysis of samples at different fusion rates……
  p3   Fig2.png      Fig.2  Figure 2 Microscopic morphology analysis……
  p18  Fig_unnum03.png  (无编号)  (无)

未配到图注的图区:
  p18  Fig_unnum03.png  bbox=[132.1, 95.0, 317.4, 553.9]  整版插图页（图注可能在前一页）
```

报告里出现「整版插图页」是正常情况：这张图画满了整页，图注印在上一页，工具如实标注而不是硬凑一个错的图注。

### 案例结构化结果（`<stem>.result.json`）

除了上面三份产物，每次运行还会**额外**写一份 `<stem>.result.json`，用于「每个案例返回一份结构化结果」的场合（比赛、批处理、上游系统对接）。五块固定：

| 块 | 内容 |
|---|---|
| `input` | 输入标识：`path` / `name` / `sha256` / `pages` |
| `main_result` | 主结果：`text_blocks` / `section_count` / `sections[]` / `figure_count` / `figure_caption_matched` / `figures[]` / `table_candidates` / `caption_candidates[]` / `capabilities` / `ocr_pages` / `markdown`。Poppler 不知道图区/表格结构时相应字段为 `null`，而非 0 |
| `evidence` | 证据与来源定位：`items[]`，每条 `kind`（`section` / `figure_caption`）+ `page` + `locator` + `text` |
| `status` | 运行状态：`state` ∈ `success` / `partial` / `unreadable`；`note` 一句话说明；`ocr_backend`（**只有真的调用了 OCR 才非 null**）；`manual_takeover`（需人工接管时给字符串，否则 null） |
| `uncertainty` | 不确定性：`count` + `items[]`，`kind` ∈ `missing_page` / `ocr_text` / `caption_unmatched` / `table_low_confidence` / `capability_unreported` / `warning` / `none`；另有 `unreported[]` 记契约字段里没产出的项 |
| `run_status` | 平台四态：`state` / `label` / `reason` / `human_takeover[]` / `legacy_state` |
| `output_contract` | `case.json` 里的契约原样回显，并按同名键把 `markdown` / `figures` / `pages` / `case_id` 回填到顶层 |
| `artifacts` | 本次产物清单（`result.json`、`parsed/<stem>.md` 等），只用相对路径 |

**三种状态的含义（这是交付要求里「材料缺失、无法判断、运行失败要分别说明」的落点）**：

- `success` —— 全部页有文本层、图注都配上、无警告。
- `partial` —— 有内容但**必须人工过一遍**：OCR 页（有错字风险）、未配到图注的图、低可信表格、或解析警告。`note` 会逐项列出来。
- `unreadable` —— 全部页无文本层且 OCR 未成功。**这份结果没有正文，不能当解析成功用**。
- 文件打不开（损坏/加密/非 PDF）时属于「运行失败」，与 `unreadable`（文件能开但读不出字）是两回事：
  经 `scripts/mp_case_runner.py` 调用时会写 `result.json`（`run_status.state=undetermined` + `uncertainty` 里的错误说明）；
  直接跑 `scripts/mp_parse.py` 命令行时按 CLI 习惯退出码 2 并打印中文错误。

实测（自造的两页测试 PDF，用 `python selftest.py --keep` 生成）：`state=success`、`uncertainty.count=1`（表格低可信）、`evidence.items` 5 条。**本提交包为纯文本，不含 demo.pdf 或任何二进制**；示例输出片段见 `MINIMAL_EXAMPLES.md`。

## 实测效果

用**九篇**真实论文跑过（都是本机 Zotero / 下载目录里的原文，覆盖英文期刊、中文硕论、中英对照译文、双页拼版）：

| 论文 | 页数 | 图区 | 图注配对 | 检出的表 |
|---|---|---|---|---|
| Guo 2025, *Adv. Sci.*（超纯 Te 的构效关系） | 11 | 8 | **8/8** | 0（本文的表是图里的） |
| Wei & Qin 2022（共晶高熵合金微电偶腐蚀） | 17 | 14 | **14/14** | 3 |
| Chen 2002, *Annu. Rev. Mater. Res.*（相场模型综述） | 29 | 5 | 4/5（第 5 张是整版插图页） | 1 |
| Karma & Rappel 1998, *Phys. Rev. E.*（枝晶相场） | 27 | 24 | **24/24** | 9 |
| 中文硕士学位论文（电子束熔炼提纯钨） | 69 | 34 | **34/34** | 8 |
| Moelans 2008, *Calphad*（相场导论综述） | 27 | 12 | **12/12** | 0 |
| Qin 2026（Cu 富集析出相场模拟） | 22 | 9 | **9/9** | 2 |
| Tourret 2022 中英对照译文 | 19 | 12 | **12/12** | 2 |
| Xing 2020 双页拼版译文 | 10 | 24 | 22/24 | 0 |

合计 **142 个图区、139 个配上图注 = 98%**。三个没配上的：Chen 2002 那张整版插图页（工具已标注「图注可能在前一页」），Xing 2020 首页的两张**图形摘要**（Graphical Abstract，原文本来就没有图注，工具标注「可能是首页图形摘要」）。

**表格是明确的弱项，不要指望它**：九篇合计检出 25 个「表格」，可信度阈值 0.5 只有少数通过——且多为误判（期刊版权信息框、参考文献列表被当成两列表）。真正的数据表几乎全部失败，原因是（1）学术与工程类文档的表常没有框线，（2）小数点被排版引擎单独放在一个文本层，抽出后与数字分离。

所以：**图和图注可信，表格不可信**。需要表格数据时请回原文手工录入。工具会在每张表上方打印警告，别绕过它。

零文本层扫描件测试：一本 382 页的中文扫描教材抽 3 页，全部无文本层 → OCR 全部成功 → 中文逐字间的空格已合并，输出可直接检索。

**跨学科验证**（确认这不是材料专用工具）：同一套代码跑非材料文件，机制全部照常工作——

| 文件 | 类型 | 结果 |
|---|---|---|
| 大模型课程讲义（12 页，中文） | 计算机，有文本层 | 367 块 / 图区 2，`图6.1 LoRA 作用位置`、`图6.2 PPO 三阶段` 都配上图注；章节 `6.1`–`6.3.3` 全部认出 |
| 技师学院招生画册（8 页） | 图文混排，**零文本层** | OCR 8/8 成功，裁出 40 个图区 |
| 专业招生目录（2 页） | 表格为主 | 45 块 / 表格 1 个，可信度机制正常触发「低可信」 |
| 医院体检报告（12 页） | 扫描件，非学术 | OCR 12/12 成功，字段清晰可读（但这类表单没有论述性段落，图注配对无意义） |

图注配对、页码追溯、OCR 回退都不依赖学科，只依赖「这是不是带插图的页面」。

## 横向对比（这才是「改善」的证据）

上面都是绝对值。要判断改善多大，得跟同类工具在同一批文件上比。**以下全部是本机实跑**，同一台机器、同一批 PDF、同一个 Python 环境，脚本见 `bench_compare.py`。

### 四个指标

| 指标 | 为什么用它 |
|---|---|
| 图注配对率 | 材料/工程论文的信息在图的图注里。抽不到图注 = 图是死的 |
| 页码保留 | 写笔记、做汇报要能回查原文。没有页码就只能整篇翻 |
| 耗时 | 一篇 69 页硕论要跑几分钟，决定批量处理的可行性 |
| 安装体积 | 决定别人愿不愿意装。这是「别人能否受益」的第一道门槛 |

### 实测结果（4 篇，覆盖英文期刊 / 中文硕论 / 双栏物理刊 / 扫描件）

| 样本 | 本工具 | pymupdf4llm | pdfplumber |
|---|---|---|---|
| **Guo 2025**（英文期刊，11 页） | **8 图 / 8 对** ≈7s | 0 图 / 0 对 ≈5s | 19 图 / **0 对** ≈2s |
| **严旭**（中文硕论，69 页） | **34 图 / 34 对** ≈20s | 0 图 / 0 对 ≈16s | 37 图 / **0 对** ≈8s |
| **Karma & Rappel 1998**（双栏 PRE，27 页） | **24 图 / 24 对** ≈12s | 0 图 / 0 对 ≈10s | 24 图 / **0 对** ≈6s |
| **扫描件 3 页**（零文本层） | 0 图，但**正文 2,603 字抽出来了**（md 2,618 字符，含 3 条页码）≈5s | **6 字符**（等于空）≈1s | **0 字符**（空）≈0s |
| **页码保留** | **每段都带 `[pN]`**（232 / 1,968 / 832 处） | **0** | **0** |

耗时逐次浮动 ±30%（同一台机器、同一批文件，重复跑出来的数就不一样），所以这里只给量级。配对率、页码保留、输出字符数这些**计数类指标是确定的**，多次重跑完全一致。

三个关键事实：

1. **两个通用工具都配不上图注。** pdfplumber 能检出 `page.images` 的数量（19/37/24 个），但那只是「这页有几张位图」——它不知道哪段文字是这张图的图注，也不会把图裁出来存成文件。pymupdf4llm 默认 `write_images=False`，图片直接不输出。
2. **两个通用工具都不保留页码。** 输出是一整篇连续 Markdown，想问「这句话在第几页」只能自己数。
3. **扫描件上差距最大。** pymupdf4llm 输出 6 个字符、pdfplumber 输出 0 个字符——不是它们的 bug，是它们没有 OCR 回退。本工具走 Windows 内置 OCR，同一份文件抽出了 2,603 字正文。

### 安装体积（`pip download` 实测，含全部依赖）

| 方案 | 体积 | 额外依赖包 |
|---|---|---|
| **本工具 + `pymupdf==1.24.14`** | **57 MB** | **0 个** |
| 本工具 + `pymupdf` 2.1（默认装最新） | 91 MB | 8 个（含 `onnxruntime`） |
| pymupdf4llm | 91 MB | 同 2.1 |
| pdfplumber | 21 MB | 7 个 |
| MinerU（magic-pdf） | **267 MB** | 56 个 |
| marker-pdf | **287 MB** | 86 个 |

本工具用 `pymupdf==1.24.14` 时比 MinerU 小 **4.7 倍**、比 marker 小 **5 倍**，且零额外依赖。两个版本功能一致，只是 2.1 把布局分析拆成了独立包。

### 该怎么看这张表

**不吹「全面超越」**：pdfplumber 在纯文本抽取上比本工具快 2–3 倍（它不做图区切分和 OCR），体积也最小。如果你的任务只是「把 PDF 变纯文本」，用 pdfplumber 更合适。

**这 2–3 倍的耗时是买图注的钱，不是白慢的**：本工具对每一页都要
① 用 `get_images()` 拿所有位图 → ② 按面积/位置过滤掉 logo、装饰线、分隔符 →
③ 把剩下的图区按 300 dpi 渲染成 PNG（一篇 11 页论文出 8 张图，合计 15 MB）→
④ 在同一页的文本块里找图注、按「同页 + 同栏 + 纵向最近」配对。
第 ③ 步是主要成本。可以关：`--no-figures` 只出文本，速度就和 pymupdf4llm 持平。
反过来 pdfplumber 不做这些，所以它快——但也就没有图。

**本工具的差异只在这四件事**：图区裁成文件、图注配到图上、每段带页码、扫描件自动 OCR。**如果这四件事里你一件都不需要，就不该用这个工具。**

### 中文与双栏：两个真跑过的例子

**中文硕士论文**（69 页，电子束熔炼提纯钨）：

| 现象 | 本工具的处理 |
|---|---|
| 章节编号是「1 绪论」「2.1 电子束熔炼原理」 | `SECTION_PAT` 认阿拉伯编号和「第 X 章」，不依赖英文词 |
| 两字标题「摘要」「结论」「讨论」 | 已支持。**早期版本要求编号后 ≥3 字，两字标题全挂**——一个真实 bug，已修 |
| 问句形式的引导语「1. 大模型预训练的任务与全流程是什么？」 | 问号结尾一律不当章节标题（否则目录会被这些问句灌满） |
| 正文行里含 method/results 等词 | 「不带编号的行必须短于 32 字符」才当标题，避免把 `This multi-scale research method and the structure-function` 判成「方法」节 |

产出：48 个章节、34 个图区 **34/34** 配到图注、8 个表格候选。

**双栏物理刊**（Karma & Rappel 1998, *Phys. Rev. E*, 27 页）：

| 现象 | 本工具的处理 |
|---|---|
| 图注在图**上方**（PRE 惯例） | 支持，但加 200pt 罚分——能选下方就不选上方 |
| 图注在**左侧栏**、与图垂直重叠 | 早期只判「上方/下方」，垂直重叠就直接丢弃，Qin 2026 因此 6/9。**已修**：左右栏两种位置都支持 |
| 同页左右两栏各有一张图、两个图注 | 加横向重叠判据：图注与图的 x 区间必须重叠超过 30% 才算同栏，否则配错栏 |
| 左右栏文字交错 | 按 y 再 x 排序，偶有交错。这是已知限制，用 `.json` 的 `bbox` 自己排更可靠 |

产出：24 个图区 **24/24** 配到图注、9 个表格候选。

### 跟另一个包串起来用

本包只负责「读得准」，不负责「结论可信」。要连成一条链，用同赛题第 3 题那个包
`material-note-builder`（检查笔记有没有编造）：

```bash
# 1) 本包：PDF → 带页码、带图注、图已裁好的结构化 Markdown
python mp_parse.py 论文.pdf -o parsed/
#   → parsed/论文.md（每段带 [pN]）
#   → parsed/figs/Fig1.png …（图已裁好，图注已配上）
#   → parsed/论文.report.txt（质量报告：缺了什么，为什么缺）

# 2) 那个包：按章节直接出「引文已抄好」的笔记草稿
python nb_quote.py 论文.pdf --draft notes.md

# 3) 那个包：逐条回原文校验（引文在这一页吗、结论有没有编）
python nb_verify.py notes.md 论文.pdf
```

实测这条链在 Guo 2025（11 页）上跑通：本包出 8 张图 **8/8** 配图注；
那个包出 8 条草稿引文，直接校验 **8/8 通过、pass_rate=100%**。
两个包都只依赖 pymupdf，装一次两边都能跑。


质量复核：Guo 2025 抽样 8 页 `recall=0.938 / precision=0.894`，结论 WARN（最差单页 0.844）。这个数值反映了 OCR 自身认错字的水平，不是解析器的问题——但它说明**本工具的产出必须人工过一遍关键数字**，不能当 OCR 的替代品。中英混排的扫描件尤甚：实测画册把「免」认成「兔」、「州市」认成「少卜」、`1959` 拆成 `1 959`。

## 处理逻辑要点

### 章节识别
- 阿拉伯编号：`1. Introduction`、`2.1. Structure-Efficiency Relationships`（标题折行时会拼接）
- 罗马数字：只认全大写词，避免把参考文献里的作者名 `C. T. Liu` 当成章节
- 无编号标题（`Abstract`、`References`、`Acknowledgments`）单独匹配

### 图区识别
- 用 pymupdf 的块类型 + 图像 bbox 判定，不靠像素分析
- 排除：页眉 logo、整页扫描底图（页面无原生文本层且图区 >70%）、面积不到页面 0.6% 的装饰件
- 图注配对：同页、横向必须同栏（用中心点判，不用宽度比例）、按纵向距离由近到远；四种位置都支持——图注在图下方（容许 12pt 重叠，中文排版常见）、在图上方（加 200pt 惩罚，优先选下方）、在左侧栏、在右侧栏
- 图注识别三条排除/拆分（都是实跑中文硕论时踩出来的）：
  - **目录区的图目录不认**：带点线引导符（`图 1.8 论文的结构关系图 ...... 13`）的行是目录条目；含「图目录 / List of Figures」标题的整页、以及紧接的续页（满页「图 x.x …」却没有图区）也整体降级为正文。页码是目录页而非正文页，认成图注会污染下游
  - **图注块尾巴上的章标题拆出来**：PDF 会把「图 1.8 … / Fig. 1.8 … / 2 实验设备与实验方法」合成一个块，章标题会被图注吃掉，现在按行拆开、bbox 按行数比例切开
  - **图号要分级**：「图 1.8」的编号是 `1.8` 而不是 `1`，否则同章 8 张图的 `number` 全撞在一起

### 文本清理
- 行尾连字符：`struc-` + `ture` → `structure`
- 中文逐字空格合并（Windows OCR 的特性，`绪 论 科` → `绪论科`）
- 保留原始标点，不做「智能」改写

### OCR 回退
- 只在页面**原生文本层为空**时触发（用 `page.get_text()` 判断，不看你已经 OCR 的结果）
- 自动挑当前环境能用的后端，优先级：① Windows 内置 `Windows.Media.Ocr`（PowerShell 源码内嵌在 `scripts/mp_winocr.py`，运行时落临时文件，不联网、不要 API key）→ ② pymupdf 自带的 Tesseract 接口（需系统有 `tesseract`）→ ③ `pytesseract`（同样需 `tesseract` 二进制）
- 一个后端都没有时**不会静默丢内容**：`.report.txt` 会写「有 N 页没有文本层且 OCR 未成功，这些页的内容缺失（不是空页）」并给出原因
- 中文语言包：Windows 需系统已安装 `zh-Hans-CN`（没有则回退到用户配置语言）；Tesseract 需 `chi_sim` 语言包，工具会自动把 `zh-Hans-CN` 译成 `chi_sim+eng`
- 可强制指定后端：`--ocr-backend windows|pymupdf_tesseract|pytesseract`

## 失败与限制（一段话说完）

| 情形 | 本工具的行为 | 你该做什么 |
|---|---|---|
| 文件损坏 / 加密 / 不是 PDF | 退出码 2，中文错误，不产任何产物 | 换文件或先解密 |
| 全部页无文本层且无 OCR 后端 | `state=unreadable`，报告明说「这些页的内容缺失，不是空页」 | 按 `CROSS_PLATFORM.md` 装 OCR 后端 |
| 部分页走 OCR | `state=partial`，每页一条 `ocr_text` 不确定性 | 关键数字与专有名词回原文核对 |
| 图没配到图注 | 图仍裁出，`report.captions_unmatched` 记录，`state=partial` | 回原文看那几页的图注位置 |
| 表格抽出来但不可信 | **不输出表格数据**，只留一行指针；`state=partial` | 回原文手抄（本页正文里通常有一份按列排列的原始数值） |
| 公式密集论文 | 行内公式会被拆成乱码 | 换专门的公式识别工具 |
| 手写稿 / 影印质量极差 | OCR 错字率高，只能粗读 | 人工录入 |
| 无 PyMuPDF，仅 Poppler | 文本、页码优先保留；bbox 与栏序取决于 `-bbox*` 是否可用；图区/裁图/配对/表格结构为 `unreported`，状态 `partial` | 安装 PyMuPDF 后重跑完整路径 |
| Poppler 所有命令均失败 | 中文错误列出各次失败，不写看似成功的空结果 | 修复 `pdftotext` 或安装 PyMuPDF |

一句话：**凡是拿不到或不确定的，都会写进 `report.txt` / `.result.json` 的 `uncertainty`，不会静默变成一个漂亮但错的结果。**

## 常见问题

**Q: 图注配到了错的图怎么办？**
A: 图注配对是「同页 + 同栏 + 纵向最近」的启发式。同一页有多张图、图注又集中排在页面底部时，仍可能错位。检查 `.report.txt` 的图区清单，对照页码翻原文最快。

**Q: 图注明明在图上，却报「同页无图注」？**
A: 先确认它是不是被控制字符污染了——有些排版软件会在「图」和编号之间插入不可见的 `\x01`/`\x03`（实测 Xing 2020 的译文里 `图7` 原始串就是 `'图\x017...'`）。工具已经会先剥掉 C0/C1 控制字符再匹配；如果你自己写正则处理这类文本，记得同样先剥一遍。

**Q: 输出的 Markdown 里中文段落的顺序乱了？**
A: 双栏排版（尤其 *Phys. Rev.* 系列）按 y 坐标再 x 坐标排序，偶有左右栏交错。此时用 `.json` 的 `bbox` 自己重排更可靠。

**Q: 表格里的数字读起来不对，`8.52` 变成了 `852 .`？**
A: 这是 PDF 的排版特性：很多期刊把小数点单独排成一个文本层，抽出后小数点和数字分离。工具会检测这种情况并在该表上方打印「数值不可直接引用」的警告。**含数值表的论文，表内数字必须回原文核对**——这是本工具目前最明确的失败模式，不要绕过这条警告。

**Q: 表格只给了尺寸没给内容？**
A: `find_tables()` 只对原生数字版 PDF 有效。扫描件、以及用线框画的表（很多期刊的 EDS 成分表、规格参数表）抽不到结构。表格数据目前需要人工录入。

**Q: 报 `缺少 pymupdf`？**
A: 工具会先自动尝试 `pip install pymupdf==1.24.14`（限时 90 秒）；装不上且系统有 `pdftotext` 时
按 `-bbox-layout → -bbox → -layout` 降级。前两种有行级 bbox 和启发式栏序，最后一种只有正文与页码；
图区、裁图、图区配对和表格结构都明确为 `unreported`，状态 `partial`。所有外部命令失败才报错。

**Q: 报 OCR 失败 / 找不到语言？**
A: 先看 `.report.txt` 里的「OCR 后端」那一行——它会告诉你这台机器上探测到了哪个后端。Windows 上确认「设置 → 时间和语言 → 语言」里装了中文（简体）的「光学字符识别」可选功能；Linux/macOS 上要装 `tesseract` 二进制 + `chi_sim` 语言包（`apt install tesseract-ocr tesseract-ocr-chi-sim`），工具会自动改用 Tesseract 后端。一个都没有时只处理有文本层的 PDF，扫描件会在报告里明确标记为「内容缺失」，不会假装解析成功。

**Q: 报告说「OCR 后端已被调用但没有返回任何文本」，但文件确实不是空白？**
A: 大概率是 **PowerShell 7（pwsh）** 顶替了 Windows PowerShell 5.1。WinRT 的 `[Windows.Media.Ocr.OcrEngine]` 类型只在 .NET Framework 的 PowerShell 5.1 下可用，pwsh 7 解析失败后会静默返回空文本、且退出码仍是 0。本工具只按绝对路径找 `System32\WindowsPowerShell\v1.0\powershell.exe`，**刻意不回退到 pwsh**。如果报这个错，检查该文件是否存在：

```bash
python -c "import os; print(os.path.exists(r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'))"
```

详细的跨平台行为、语言包安装、依赖体积对比见 `CROSS_PLATFORM.md`。

## 目录结构

```
material-paper-parser/
├── SKILL.md                 本文件
├── QUICKSTART.md              三步上手 + 常见问题（给第一次用的人看）
├── MINIMAL_EXAMPLES.md          最小示例：普通调用 + Harbor 契约调用（输入 / 命令 / 示意输出，标明为示例）
├── CROSS_PLATFORM.md            Windows/Linux/macOS 差异、依赖锁版本、语言包、已知不适用场景
├── requirements.txt         依赖：pymupdf==1.24.14（单 wheel、零额外依赖、57 MB）
├── selftest.py              自检脚本：自己造样本跑全链，无需任何外部文件
├── bench_compare.py         横向对比：本工具 vs pymupdf4llm / pdfplumber，四项指标
├── bench_size.py            安装体积测量（pip download，不改环境）
├── environment/
│   └── resources.yaml       资源入口：依赖版本、预装运行时、输入输出约定、预算与规模自查
├── scripts/
│   ├── mp_case_runner.py    Harbor 入口：/input/case.json → /app/output/result.json
│   ├── mp_parse.py          主解析器（真正的解析逻辑都在这里）
│   ├── mp_verify.py         解析质量复核器
│   └── mp_winocr.py         Windows.Media.Ocr 包装（PowerShell 源码内嵌，运行时落临时文件）
├── references/
│   └── figure-types.md      学术/技术文档常见图类型与解析注意事项
├── tests/
│   ├── test_poppler.py      运行时生成双栏/空页 PDF，强制 Poppler 回归测试
│   └── test-log.md          九篇真实论文 + 四个跨学科文件的实测记录与复现命令
└── examples/
│   └── demo_out/            合成 demo PDF 的解析产物（.md/.json/.report.txt/.result.json，示例）

  注：提交包为纯 UTF-8 文本，不含 PDF/PNG 二进制（平台不接受二进制 Skill 资源）。
      要生成测试 PDF 与裁图，运行 `python selftest.py --keep`；示例输出见 MINIMAL_EXAMPLES.md。
```

## 先自检，再使用

拿到包先跑这一条，不需要准备任何文件：

```bash
python selftest.py
```

它会在临时目录自造一份两页测试 PDF（章节 + 段落 + 一张位图 + 图注），跑完整解析链，逐项核对 22 个检查点（依赖、文件齐全、Harbor 契约文件、三个脚本的 `--help`、解析、页码标记、章节识别、图区裁出、图注配对、正文不误判、JSON、复核器、案例结构化结果、**Harbor 端到端 case.json→result.json**、**缺 PDF 时如实拒绝**、错误处理）。全部通过时输出：

```
通过 22 / 22
结论：这个包在你当前环境可以正常工作。
```

用真实文件验同理：`python selftest.py --pdf 论文.pdf`

## 环境要求

- Python 3.9+
- `pymupdf` —— **完整路径的 Python 依赖**。推荐锁 `pymupdf==1.24.14`（单包 57 MB、零额外依赖）；装最新版 2.1 也能跑（91 MB、带 8 个依赖），功能一致，只有文本块切分粒度略粗
- 没有 PyMuPDF 时可用系统 `pdftotext`（Poppler）完成受限文本解析；优先 `-bbox-layout`，坐标与栏序能力见上文
- OCR 是**可选增强**，按平台自动挑：
  - Windows：用系统内置 `Windows.Media.Ocr`，需装中文（简体）OCR 语言包，**且必须由 Windows PowerShell 5.1 执行（不能用 pwsh 7）**
  - Linux / macOS：装 `tesseract` 二进制与 `chi_sim` 语言包后自动启用

平台差异、依赖锁版本、每个平台的能力矩阵、已知不适用场景，见 `CROSS_PLATFORM.md`。
  - 都没有：只处理有文本层的 PDF，扫描件在报告里明确标注「内容缺失」

依赖少是刻意的：这个工具要在别人的机器上一次装好就能跑，不能要求 GPU、不能要求联网、不能要求 API key。完整路径只需 `pymupdf`；无它时才依赖可选的系统 Poppler。OCR 能力有则用、无则明确告警，绝不假装成功。


