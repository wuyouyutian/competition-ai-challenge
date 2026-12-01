# 快速试用（给第一次拿到这个包的人 / AI 助手看）

这个包里是一个可运行的 Skill：**把带插图的 PDF 解析成「带页码、带图注、图已裁好」的结构化 Markdown**。

下面三步，5 分钟内能确认它在你这里能不能跑。

---

## 第 0 步：装依赖

完整功能只需要一个 Python 库（不装但有 Poppler 时也能做受限文本解析）：

```bash
pip install pymupdf
```

没有 pymupdf 时，只要系统里有 `pdftotext`（poppler-utils），工具会按
`-bbox-layout → -bbox → -layout` 降级：前两种出正文、`[pN]` 页码、行级 bbox 和启发式多栏顺序，
并保留图注/表注候选；只有 `-layout` 时没有坐标。图区检测、裁图、图区配对与表格结构均标为
`unreported`，`state=partial`，不会用 `pdftoppm` 猜图区。

国内网络慢就加镜像：

```bash
pip install pymupdf -i https://pypi.tuna.tsinghua.edu.cn/simple
```

Python 3.9 以上即可。**不需要联网、不需要 API key、不需要 GPU。**

---

## 第 1 步：跑自检（不依赖任何外部文件）

```bash
python selftest.py
```

它会自己在临时目录里造一份两页的测试 PDF（带章节、段落、一张位图、图注），跑完整解析链，然后逐项核对 22 个检查点。无 PyMuPDF 时自动改跑 Poppler 降级自检；独立的 Poppler 坐标/栏序/失败回退测试见下。

**预期输出**（当前版本在 Windows + Python 3.12 + PyMuPDF 2.1 上的实际结果）：

```
通过 22 / 22
结论：这个包在你当前环境可以正常工作。
```

如果出现 `FAIL`，把那几行原文贴出来就行——脚本已经把失败原因写在行尾。

想看中间产物长什么样，加 `--keep`：

```bash
python selftest.py --keep
```

会打印临时目录路径，里面有 `.md` / `.json` / `.report.txt` / `figs/*.png`（图区 PNG 仅完整 PyMuPDF 路径产生）。

强制 Poppler 回归测试（运行时生成双栏与空页 PDF，自动清理）：

```bash
MPP_FORCE_POPPLER=1 MPP_NO_AUTOINSTALL=1 \
  python -m unittest discover -s tests -p "test_*.py" -v
```

Windows PowerShell 下可用 `$env:MPP_FORCE_POPPLER="1"` 与 `$env:MPP_NO_AUTOINSTALL="1"` 设置同样开关。

---

## 第 2 步：拿你自己的 PDF 跑

```bash
python scripts/mp_parse.py 你的论文.pdf
```

默认输出到 `./mp_out/<文件名>/`：

```
<文件名>.md           结构化 Markdown（章节标题 + 段落 + 图注，全部带 [pN]）
<文件名>.json         完整结构化数据（blocks / figures / report），供程序读取
<文件名>.report.txt   质量报告（一眼看清哪些地方不可靠）
figs/Fig1.png ...     裁好的插图（300 dpi）
```

也可以只用自检脚本验一份真实文件：

```bash
python selftest.py --pdf 你的论文.pdf
```

---

## 第 3 步：看结果对不对

打开 `.md`，检查三件事：

1. **章节标题**是否是 `## [p3] 2.1. Structure-Efficiency Relationships` 这种带页码的形式；
2. **图注**是否跟着图出现，且在 `.report.txt` 的「图区清单」里能看到 `p3 Fig1.png Fig.1 Figure 1. Impurity analysis of...`；
3. **正文里的「Fig. 2 shows that...」**有没有被误当成图注加粗（不该被误判）。

再打开 `.report.txt`，重点看三行：

| 行 | 含义 |
|---|---|
| `文本块: N   图区: M   表格: K` | 抽到多少内容 |
| `OCR 后端: ...` | 扫描件走了哪条 OCR 路径；有文本层的文件会写「未使用」 |
| `图区清单:` / `未配到图注的图区:` | 图注配没配上；配不上会写原因（如「整版插图页（图注可能在前一页）」） |

---

## 需要特别注意的两件事

### 1. 表格数值不可信

如果 `.report.txt` 里某张表带 `(低可信)`，或 `.md` 里出现这行警告：

> ⚠ **数值不可直接引用**：本表小数点在 PDF 里被排成独立文本层，抽出后与数字分离（例如原文 8.52 会被抽成 "852 ."）。

**一定回原文核对。** 这是 PDF 排版的固有特性，不是这个工具的 bug——数字本身没错，但小数点位置会丢，量级就变了。

### 2. 扫描件要有人工复核

零文本层的扫描 PDF 会走 OCR。中文识别率不错，但形近字会错（实测把「免」认成「兔」、「州市」认成「少卜」、`1959` 拆成 `1 959`）。**关键数字和术语请对一眼原文。**

OCR 后端按平台自动挑：
- Windows：用系统内置 `Windows.Media.Ocr`（离线、免费、无需安装）
- Linux/macOS：需要系统装 `tesseract` 和中文包（`apt install tesseract-ocr tesseract-ocr-chi-sim`）
- 一个都没有时**不会静默丢内容**，`report.txt` 会明确写「有 N 页没有文本层且 OCR 未成功，这些页的内容缺失（不是空页）」

---

## 命令速查

```bash
python selftest.py                      # 自检，不需要任何文件
python selftest.py --keep               # 自检并保留输出
python selftest.py --pdf 论文.pdf        # 用真实文件自检
python scripts/mp_parse.py 论文.pdf      # 解析
python scripts/mp_parse.py 论文.pdf -o out/论文   # 指定输出目录
python scripts/mp_parse.py 论文.pdf --ocr         # 强制走 OCR
python scripts/mp_parse.py 论文.pdf --ocr-backend windows   # 指定 OCR 后端
python scripts/mp_verify.py 论文.pdf out/论文 -n 8          # 抽样复核解析质量
```

`--help` 看全部参数。

---

## 如果出问题

把这三样发回来就够定位：

1. `python selftest.py` 的完整输出
2. Python 版本（`python -V`）和系统（Windows / macOS / Linux）
3. `pip show pymupdf` 的版本号
