# 最小调用示例

本文件给出一组**最小可运行示例**：输入、调用方式、示意输出。

> **声明**：下面所有输出都是**示例**，是作者在本机跑一份自造测试 PDF 时得到的，
> **不是**某个正式案例的评测结果，也不代表在别的论文上会有相同数字。
> **本提交包为纯文本包，不含任何 PDF/PNG 二进制**（平台不接受二进制资源）。
> 要在本机复现一份等价的测试 PDF，运行 `python selftest.py --keep`，它会自造带章节、正文、
> 真位图与图注的两页 PDF；锁 `pymupdf==1.24.14` 可复现相同字符数。

---

## 示例一：解析一个带图、带表的 PDF

### 输入

**一份自造的两页测试 PDF**（本包不含此文件；用 `python selftest.py --keep` 生成，或用你自己的 PDF）。
示例所依据的那份文件约 47 KB / 2 页，由自造脚本生成（不含任何别人的论文，不涉及版权），
内容刻意覆盖了三件容易出错的事：

| 页 | 内容 |
|---|---|
| p1 | 标题 + `1. Introduction` / `2. Results and Discussion` 两节 + 一张 4×6 带框线表格 |
| p2 | `2.1. Embedded Figure` + 一张**真位图**（灰度渐变）+ 图下方一行 `Figure 1.` 图注 + `4. Conclusion` |

- 页数：2（sha256 随生成过程变化，对本示例不构成约束）

### 调用

```bash
pip install -r requirements.txt          # 等价于 pip install pymupdf==1.24.14

python scripts/mp_parse.py 你的测试.pdf -o out
```

### 示意输出（**示例**）

命令自身的输出：

```text
[mp_parse] 完成
  Markdown: examples/demo_out\demo.md
  JSON    : examples/demo_out\demo.json
  报告    : examples/demo_out\demo.report.txt
  图区    : examples/demo_out\figs (1 个)
```

`examples/demo_out/demo.report.txt`（**示例**）：

```text
文件: examples/demo.pdf
页数: 2
文本块: 15    图区: 1    表格: 1

无文本层页: 无（全书有文本层）
OCR 成功页: 无
OCR 后端: 未使用（本文件全部页面有文本层）

表格: p1 4x6(低可信)
图区清单:
  p2   Fig1.png         Fig.1  Figure 1. Grayscale gradient used only as a synthetic raster object fo...
```

`examples/demo_out/demo.md` 的片段（**示例**）：

```markdown
## [p1] 2. Results and Discussion

[p1] The demo figure on the next page is a synthetic greyscale image inserted as a raster
object. ...

**表格 [p1] Table 1. Synthetic composition of a two-phase alloy (wt%).**

## [p2] 2.1. Embedded Figure

**[p2] Figure 1. Grayscale gradient used only as a synthetic
raster object for figure detection.**

## [p2] 4. Conclusion
```

### 结构化结果（交付要求里的五块）

`examples/demo_out/demo.result.json` 是**实际跑出来的**文件，内容如下（**示例**）：

```json
{
  "input": {
    "path": "examples/demo.pdf",
    "name": "demo.pdf",
    "sha256": "333fc227ef6a5effee1b02ece96e72692e3d6a18589927143e9a33b7969517b9",
    "pages": 2
  },
  "main_result": {
    "text_blocks": 15,
    "section_count": 4,
    "sections": [
      {"title": "1. Introduction", "page": 1},
      {"title": "2. Results and Discussion", "page": 1},
      {"title": "2.1. Embedded Figure", "page": 2},
      {"title": "4. Conclusion", "page": 2}
    ],
    "figure_count": 1,
    "figure_caption_matched": 1,
    "figures": [
      {"page": 2, "number": "1", "file": "Fig1.png",
       "caption": "Figure 1. Grayscale gradient used only as a synthetic\nraster object for figure detection.",
       "bbox": [118.4, 100.0, 417.6, 287.0]}
    ],
    "table_candidates": 1,
    "ocr_pages": [],
    "markdown": "demo.md"
  },
  "evidence": {
    "note": "页码为 PDF 物理页（1-based）。每段正文在 Markdown 里带 [pN] 前缀、在 JSON 里带 page + bbox，可逐条回到原文核对。",
    "items": [
      {"kind": "section", "page": 1, "locator": "## [p1]", "text": "1. Introduction"},
      {"kind": "section", "page": 1, "locator": "## [p1]", "text": "2. Results and Discussion"},
      {"kind": "section", "page": 2, "locator": "## [p2]", "text": "2.1. Embedded Figure"},
      {"kind": "section", "page": 2, "locator": "## [p2]", "text": "4. Conclusion"},
      {"kind": "figure_caption", "page": 2,
       "locator": "p2 bbox=[118.4, 100.0, 417.6, 287.0]",
       "text": "Figure 1. Grayscale gradient used only as a synthetic\nraster object for figure detection."}
    ]
  },
  "status": {
    "state": "success",
    "note": "全部 2 页解析完成，15 个文本块、1 个图区均已定位。",
    "ocr_backend": null,
    "ocr_backends_available": ["windows"],
    "manual_takeover": null
  },
  "uncertainty": {
    "count": 1,
    "items": [
      {"kind": "table_low_confidence", "page": 1,
       "detail": "表格可信度 0.25（小数点在 PDF 里是独立文本层，抽出后与数字分离；已改为只输出指针，不回写单元格）"}
    ]
  },
  "generated_by": "material-paper-parser/mp_parse.py"
}
```

> 上面 JSON 为便于阅读做了换行整理，字段与 `examples/demo_out/demo.result.json` 完全一致。
> 五块依次是：`input`（输入标识）/ `main_result`（主结果）/ `evidence`（证据与来源定位）/
> `status`（运行状态）/ `uncertainty`（不确定性）。

### 怎么读这个结果

- **`state: success`** 表示正文与图注都从文本层拿到了，没有需要人工接手的部分。
- **表格虽然抽到了 1 个，但判为低可信** —— 见 `demo.md` 末尾那行
  `> **表格 [p1] 未展开**：小数点在 PDF 里是独立文本层，抽出来会与数字分离（可信度 0.25）`。
  这是设计行为：**宁可告诉你「这张表别直接用」，也不输出一份小数点全错的数据**。
  正文里那份按列排列的原始数值（`Al Co Cr Fe Ni` / `8.52 18.61 16.40 ...`）是完整的，可以对照。
- 想不裁图、只出文本（快很多）：加 `--no-figures`。

---

## 示例二：扫描件（零文本层）走 OCR

### 输入

任一无文本层的 PDF。本包**没有**附带扫描件（体积大且有版权），你可以拿自己的：

```bash
python scripts/mp_parse.py 你的扫描件.pdf
```

### 示意输出（**示例**）

```text
[mp_parse] 完成
  报告    : 你的扫描件.report.txt
  图区    : 你的扫描件_figs (0 个)
```

```text
文件: 你的扫描件.pdf
页数: 3
文本块: 41    图区: 0    表格: 0

无文本层页: 1,2,3
OCR 成功页: 1,2,3
OCR 后端: Windows.Media.Ocr（可用: windows）
```

此时 `status.state` 会是 **`partial`**，`uncertainty` 里每页一条 `ocr_text`，例如：

```json
{"kind": "ocr_text", "page": 1,
 "locator": "p1（OCR）",
 "text": "本页正文来自 OCR 识别，可能有错字，关键数字与专有名词需人工核对。"}
```

**为什么是 partial 而不是 success**：OCR 一定会有错字（实测过「免」被认成「兔」、
「州市」被认成「少卜」、`1959` 被拆成 `1 959`）。

### 你要是没有可用的 OCR 后端

报告会直接说清，而不是假装解析成功：

```text
OCR 后端: 无可用后端（见下方警告）
警告: 有 3 页没有文本层且 OCR 未成功，这些页的内容缺失（不是空页）：1,2,3。
      原因：当前环境没有可用的 OCR 后端。
```

此时 `status.state` 是 **`unreadable`**，`manual_takeover: true`。
见 `CROSS_PLATFORM.md` 装 OCR 后端。

---

## 示例三：自检（不用任何外部文件）

```bash
python selftest.py
```

```text
[OK]   造出的测试 PDF 可打开
[OK]   有文本层
...
[OK]   案例结构化结果 .result.json
[OK]   含 5 个必填块
[OK]   state 合法
[selftest] 通过 18/18
```

这条命令在依赖满足的机器上应该通过；不通过说明环境有问题（PyMuPDF 与 Poppler 都缺、权限、路径），
而不是论文有问题。它自己造 PDF，不读任何外部文件。无 PyMuPDF 时会改跑 Poppler 降级自检。

强制验证 Poppler 的 bbox、双栏顺序、回退与结果信封：

```bash
MPP_FORCE_POPPLER=1 MPP_NO_AUTOINSTALL=1 \
  python -m unittest discover -s tests -p "test_*.py" -v
```

这些测试在临时目录生成 PDF，结束时删除；`figures` 在降级结果中是 `null`，图区能力写 `unreported`，
不会把“没有检测”写成“0 张图”。

---

## 失败要怎么读

| 你看到的 | 含义 | 怎么办 |
|---|---|---|
| 退出码 2 + `无法打开 PDF（文件损坏、加密或不是 PDF 格式）` | 文件本身打不开 | 换个阅读器确认文件能用 |
| `state: unreadable` | 全部页没有文本层，OCR 也没成 | 装 OCR 后端，见 `CROSS_PLATFORM.md` |
| `state: partial` + `ocr_text` | 有内容但部分来自 OCR | 关键数字回原文核对 |
| `state: partial` + `caption_unmatched` | 有图没配到图注 | 回原文看那几页的图注位置 |
| `state: partial` + `table_low_confidence` | 抽到了表但数值不可信 | 回原文手抄，别用抽出的表格 |
| 报告里 `OCR 后端: 已被调用但没有返回任何文本` | 极可能是 PowerShell 7 执行了 WinRT 脚本 | 见 `CROSS_PLATFORM.md` 第 2 节 |

---

## 本包文件清单（纯文本提交版）

本包只含 UTF-8 文本文件，不含任何 PDF/PNG 二进制：

```
SKILL.md / QUICKSTART.md / MINIMAL_EXAMPLES.md / CROSS_PLATFORM.md
requirements.txt / selftest.py
scripts/  mp_parse.py / mp_verify.py / mp_case_runner.py / mp_winocr.py
environment/resources.yaml
references/figure-types.md
tests/test-log.md / tests/test_poppler.py
examples/  demo_out/*.md|json|report.txt|result.json（早先解析示例的文本产物）
```

`examples/` 下只保留解析结果的文本产物，不含原 PDF，也不含裁出的 PNG 图（平台不接受二进制资源）。
想复现测试 PDF，用 `python selftest.py --keep`；想复现真实论文，请自行下载对应的开放获取论文。

---

## 复现这几组示例

```bash
# 1) 自检（不需要任何外部文件，推荐先跑这条）
python selftest.py
python selftest.py --keep      # 保留它自造的测试 PDF 与解析产物，便于逐项查看

# 2) 解析你自己的 PDF
python scripts/mp_parse.py 你的论文.pdf -o out

# 3) 看结构化结果
cat out/你的论文.result.json

# 4) 独立复核（抽样 OCR 回对，Windows 需 PowerShell 5.1）
python scripts/mp_verify.py 你的论文.pdf out -n 2
```

> 第 4 步在 Windows 上会用 `Windows.Media.Ocr` 重新抽样识别并与解析结果比对。
> 它会在 `out/` 下写 `*.verify.txt` / `*.verify.json`，不需要时删掉即可。

---

## 示例二：Harbor 运行契约（`/input/case.json` → `/app/output/result.json`）

比赛平台的每个案例都是这个形状：输入在 `/input/`，产物要落到 `/app/output/result.json`。
`scripts/mp_case_runner.py` 就是这一层的适配器，**解析逻辑全部复用 `mp_parse.py`，不重写一行**。

### 输入（**示例**，作者在 `<测试目录>` 造的目录）

```
input/
├── case.json     {"case_id":"case-demo-001","title":"示例案例","pdf":"demo.pdf"}
├── task.md       示例任务说明：解析 demo.pdf。
└── demo.pdf      自造的测试 PDF（用 `python selftest.py --keep` 生成；本包不含二进制）
```

### 调用

```bash
python scripts/mp_case_runner.py \
    --case /input/case.json \
    --task /input/task.md \
    --out  /app/output \
    --work /app/work
```

不带参数时默认值就是上面这套路径，所以在容器里直接 `python scripts/mp_case_runner.py` 即可。

### 示意输出（**示例**）

命令自身输出：

```text
[mp_parse] 完成
  Markdown: /app/work/parsed/demo.md
  JSON    : /app/work/parsed/demo.json
  报告    : /app/work/parsed/demo.report.txt
  图区    : /app/work/parsed/figs (1 个)
[mp_case_runner] case_id = case-demo-001
[mp_case_runner] state   = success
[mp_case_runner] 结果    = /app/output/result.json
```

`/app/output/result.json` 的骨架（**示例**，省略了长数组）：

```json
{
  "case_id": "case-demo-001",
  "input": {
    "case_json": "/input/case.json",
    "pdf": "/input/demo.pdf",
    "pdf_name": "demo.pdf",
    "sha256": "333fc227ef6a5effee1b02ece96e72692e3d6a18589927143e9a33b7969517b9",
    "pages": 2,
    "found_by": "case.json 的键 'pdf'"
  },
  "main_result": {
    "text_blocks": 15, "section_count": 4,
    "sections": [{"title": "1. Introduction", "page": 1}, "..."],
    "figure_count": 1, "figure_caption_matched": 1,
    "figures": [{"page": 2, "number": "1", "file": "Fig1.png", "caption": "Figure 1. ...", "bbox": "..."}],
    "table_candidates": 1, "ocr_pages": [],
    "markdown": "demo.md", "markdown_rel": "work/parsed/demo.md", "parsed_dir": "parsed/"
  },
  "evidence": {
    "note": "页码为 PDF 物理页（1-based）。每段正文在 Markdown 里带 [pN] 前缀、在 JSON 里带 page + bbox，可逐条回到原文核对。",
    "items": [{"kind": "section", "page": 1, "locator": "## [p1]", "text": "1. Introduction"}, "..."]
  },
  "status": {
    "state": "success",
    "note": "全部 2 页解析完成，15 个文本块、1 个图区均已定位。另有 1 张表因小数点在 PDF 里是独立文本层（或排版非标准表），只输出了指针、未回写单元格，数值请回原文核对。",
    "ocr_backend": null,
    "ocr_backends_available": ["windows"],
    "manual_takeover": null,
    "exit_code": 0
  },
  "uncertainty": {
    "count": 1,
    "items": [{"kind": "table_low_confidence", "page": 1, "detail": "表格可信度 0.42（小数点在 PDF 里是独立文本层..."}]
  },
  "generated_by": "material-paper-parser/mp_case_runner.py"
}
```

### 同一入口在三种真实版式上的实测（**示例**，本机 Windows + pymupdf 1.24.14）

| 输入 | 页数 | 耗时 | state | 文本块 | 章节 | 图区/配对 | 表格 |
|---|---|---|---|---|---|---|---|
| 期刊论文（Adv. Sci. 11 页，英文单栏） | 11 | 7.2 s | `success` | 232 | 9 | 8/8 | 0 |
| 双栏 PRE（Phys. Rev. E 27 页） | 27 | 12.1 s | `success` | 832 | 8 | 24/24 | 9（全低可信） |
| 中文硕论（69 页，扫描+文本混合） | 69 | 20.2 s | `success` | 1,968 | 48 | 34/34 | 8（全低可信） |

> 这三行是**作者本机跑出来的示例数字**，不是你提交后平台会得到的分数，也不构成任何成绩声明。
> 页码、块数会随 pymupdf 版本浮动（1.24 与 2.1 的块数差约 20%，全文字符数差 1 个字符）。

### 三种失败各自的样子（**示例**）

| 情况 | `status.state` | `status.note` 片段 | 退出码 |
|---|---|---|---|
| `/input` 里没有 PDF | `refused` | 「没有可解析的 PDF：case.json 与 /input 目录里都没有 PDF。这不是解析失败，是输入缺失。」 | 2 |
| PDF 全是扫描页且 OCR 不可用 | `unreadable` | 「全部 N 页都没有文本层，且 OCR 未能取出文字。这份解析结果没有正文内容，不能当作已解析成功。」 | 0 |
| 部分页缺字 / 图注没配上 / 表格低可信 | `partial` | 「N 页的正文来自 OCR…关键数字与专有名词需人工核对」等 | 0 |
| 解析中途抛异常 | `error` | 「解析抛异常：<异常>」+ `uncertainty.items[].detail` 带 traceback 尾部 | 非 0 |

材料缺失、无法判断、运行失败这三种情况在 `status.state` 上是分开的三个值，不会混成一个「失败」。

