# 跨机器兼容性说明

这份文档回答一个问题：**换一台机器，这个包还能不能跑？** 里面的每一条都是实测踩出来的，不是推测。

---

## 一、依赖：两个都装得下，但差 1.6 倍

| 装什么 | 体积 | 额外依赖 | 说明 |
|---|---|---|---|
| `pymupdf==1.24.14` | **57 MB**（单包） | **0 个** | 推荐。实测 selftest 17/17、真实期刊 8 图全配对、扫描件 OCR 3/3 |
| `pymupdf`（默认装最新 2.1） | **91 MB** | 8 个（`networkx` `numpy` `onnxruntime` `psutil` `pymupdf-layout` `pymupdf4llm` `pymupdf_layout` `pyyaml` `tabulate`） | 2.1 起 PyMuPDF 拆了布局分析包，体积和依赖都变重 |

**两个版本都能跑，功能一致。** 区别只有一处：**文本块切分粒度**。同一篇 11 页论文，2.1 切出 232 块，1.24 切出 183 块——但全文**字符数几乎相同（47,034 vs 47,035）**，说明只是合并了相邻块，没有丢内容。图区配对两边都是 8/8。

建议在 `requirements.txt` 或文档里写：

```
pymupdf==1.24.14
```

想用最新版就写 `pymupdf>=1.24`，不要写死 2.x。

---

## 二、Windows 上的 OCR：只能用它，不能换

Windows 内置 OCR（`Windows.Media.Ocr`）是本工具在 Windows 上唯一的扫描件方案，**零依赖、不联网、免费**。但它有一个硬约束：

### 必须是 Windows PowerShell 5.1，不能用 pwsh 7

| 解释器 | 结果 |
|---|---|
| `C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe`（5.1） | **正常**，OCR 出文字 |
| `pwsh.exe`（PowerShell 7.x） | **静默失败**：`[Windows.Media.Ocr.OcrEngine]` 类型解析不了，报 `Unable to find type`，但**进程退出码仍是 0**，一个字都不返回 |

原因：WinRT 类型投影是 .NET Framework 的能力，PowerShell 7 跑在 .NET Core 上没有这套投影。

**这个坑我踩过并修了**：早期版本用 `shutil.which("powershell") or shutil.which("pwsh")`，只要 PATH 里有 pwsh 就认为后端可用，然后拿到空文本、还以为是「PDF 是空白页」。现在改成：

- 只按**绝对路径**找 `System32\WindowsPowerShell\v1.0\powershell.exe`（兼容 32 位 Python 再加 `Sysnative`）
- **刻意不回退到 pwsh**
- `mp_parse.py` 与 `mp_verify.py` 用**同一套**定位逻辑（早先只改了 mp_parse，复核器还写死 `"powershell"`，在 PATH 里没有它的环境会直接 `FileNotFoundError` 崩掉）
- 找不到就在报告里写清楚「当前环境没有可用的 OCR 后端」，而不是给空结果
- 调用了但返回空文本时，也在报告里追加一段解释，明确指出「脚本可能被 pwsh 执行了」

自查一条命令：

```bash
python -c "import shutil,sys; print(sys.platform); print(shutil.which('powershell')); print(shutil.which('pwsh'))"
```

如果 `powershell` 是 `None` 而 `pwsh` 有值，扫描件的 OCR 就用不了（有文本层的 PDF 不受影响）。

### 中文语言包

`Windows.Media.Ocr` 需要系统装了对应语言的 OCR 包：

- 设置 → 时间和语言 → 语言和区域 → 中文（简体，中国）→ 语言选项 → **光学字符识别**（OCR）勾上
- 没装时脚本会回退到 `TryCreateFromUserProfileLanguages()`，可能拿到英文引擎——中文会认成乱码
- 脚本自带回退，但**回退成功不等于识别正确**

---

## 三、Linux / macOS

有文本层的 PDF：**和 Windows 完全一样**，直接能用。

扫描件（零文本层）：需要系统装 Tesseract 和中文包。

```bash
# Ubuntu / Debian
sudo apt install tesseract-ocr tesseract-ocr-chi-sim

# macOS
brew install tesseract tesseract-lang
```

装好后本工具会**自动检测并启用** `pymupdf_tesseract` 后端，不用改任何配置。

验证：

```bash
python -c "import shutil; print(shutil.which('tesseract'))"
tesseract --list-langs | grep chi_sim
```

一个后端都没有时，报告会明确写：

> 当前环境没有可用的 OCR 后端：Windows 内置 OCR 仅限 win32，Tesseract 需另装二进制（并配中文语言包 chi_sim）。无文本层的扫描件将无法解析……

**不会静默丢内容。** 这是设计选择：宁可报错，不要让人以为 PDF 是空页。

---

## 四、每个平台的实际能力矩阵

| 场景 | Windows | Linux / macOS |
|---|---|---|
| 有文本层的 PDF（绝大多数期刊论文） | ✅ 完整 | ✅ 完整 |
| 扫描件，已装 OCR | ✅ Windows.Media.Ocr | ✅ Tesseract |
| 扫描件，未装 OCR | ⚠️ 报告写明「无法 OCR」，正文缺失可见 | ⚠️ 同左 |
| 图区裁剪 + 图注配对 | ✅ | ✅ |
| 表格结构识别 | ⚠️ 不可靠（见下） | ⚠️ 同左 |

---

## 五、已知不适用的场景（主动写清楚，不藏）

1. **表格数值不可信。** 材料/工程期刊常把小数点排成独立文本层，`8.52` 会被抽成 `852 .`——数字全对但量级全错。工具会在报告和 Markdown 里打 `⚠ 数值不可直接引用` 警告，但**最终必须回原文核对**。
2. **公式密集的理论论文**（数学、物理）会乱。上下标、希腊字母、分段函数在纯文本抽取里没有可靠表示。
3. **双栏排版的块顺序**按「先 y 后 x」排，偶尔左右栏交错。可读，但不完美。
4. **图注不在文本层**（图注是图片的一部分）时，会全部报「同页无图注」。工具如实报告，不假装成功。
5. **手写稿、非 PDF 输入**不支持。

---

## 六、一次自查全部环境项

```bash
python selftest.py
```

它会检查：依赖能否导入、关键文件是否齐全、两个脚本能否启动、能否解析、页码标记、章节识别、图区裁剪、图注配对、JSON 输出、复核器、错误处理。共 17 项。

平台相关的项会自动跳过或给出说明，不会因为环境不同就报假 FAIL。
