# material-paper-parser

> 一个面向学术与技术 PDF 的**结构化解析 Skill**：把论文拆成「带页码、带图注、图已裁好」的 Markdown，并把每个案例的结果整理成可直接核验的 `result.json`。
>
> 本仓库是「玻尔高校挑战赛 · 郑大分站赛」阅读01｜文献文档解析 赛题的参赛作品。

## 这个 Skill 解决什么问题

通用 PDF 工具把「正文」抽出来就算完事。但读一篇材料/物理论文时，真正费时间的是下面这几件事，它们恰好都在正文之外：

| 痛点 | 通用工具 | 本 Skill |
|---|---|---|
| 论文的图（SEM 形貌、XRD 峰位、极化曲线、相图、流程框图） | 一律当图片丢掉，或只给一个位置 | 按图区裁成 300 dpi PNG，并与图注**逐条配对** |
| 想引用原文某一句，要翻回 PDF 找它在第几页 | 输出里没有任何页码 | 每个文本块带 `[pN]` 页码与 bbox，可回查 |
| 扫描件（老论文、硕博论文）整个没有文本层 | 输出空白，用户以为是空页 | 自动回退 OCR（Windows 用系统 OCR，Linux/macOS 用 Tesseract），并在报告里写清哪几页来自 OCR |
| 表格数字抄进笔记后发现量级全错 | 不知道哪里错了 | 检测「小数点在 PDF 里是独立文本层」这个陷阱，抽不准就只给指针、**不回写单元格** |

三条设计原则：**不猜**（拿不到就留空并写进报告）、**页码可追溯**（每段带 `[pN]`）、**图优先**（图区单独裁出、图注与正文引用互链）。

## 快速开始

```bash
pip install -r material-paper-parser/requirements.txt   # 只依赖 pymupdf
cd material-paper-parser
python selftest.py                # 自检 22 项，不依赖任何外部文件
python scripts/mp_parse.py 你的论文.pdf
```

输出：`你的论文.md`（结构化正文）、`.json`（完整 blocks + figures）、`.report.txt`（质量报告）、`.result.json`（案例结构化结果）、`figs/Fig1.png…`

在比赛/平台的运行契约下（`/input/case.json` → `/app/output/result.json`）：

```bash
python scripts/mp_case_runner.py --case /input/case.json --task /input/task.md \
    --work /app/work --out /app/output
```

完整说明见 [`material-paper-parser/SKILL.md`](material-paper-parser/SKILL.md)。

## 实测效果

九篇真实论文（英文期刊 / 中文硕论 / 双栏物理刊 / 扫描件 / 双页拼版译文）：

- **图注配对 139 / 142 = 98%**
- **页码标记**逐段保留，扫描件回退 OCR 后仍可回查
- 质量复核（抽样重渲染 + OCR 字符多重集比对）：`recall 0.938 / precision 0.894`

横向对比（同一批 PDF，同一台机器）：

| 样本 | 本 Skill | pymupdf4llm | pdfplumber |
|---|---|---|---|
| Guo 2025（英文期刊 11 页） | **8 图 / 8 配** | 0 图 / 0 配 | 19 图 / **0 配** |
| 中文硕论 69 页 | **34 图 / 34 配** | 0 图 / 0 配 | 37 图 / **0 配** |
| Karma & Rappel 1998（双栏 PRE） | **24 图 / 24 配** | 0 图 / 0 配 | 24 图 / **0 配** |
| 扫描件 3 页（零文本层） | **2,603 字**（OCR） | 6 字符 | 0 字符 |
| 页码标记 `[pN]` | **有** | 无 | 无 |

- 安装体积：本 Skill + `pymupdf==1.24.14` = **57 MB**（1 个 wheel，零额外依赖）；MinerU 267 MB、marker-pdf 287 MB。
- 代价：比纯文本抽取慢 2–3 倍，这 2–3 倍花在「300 dpi 渲染图区 + 图注配对」上；只要文本不需要图，用 `--no-figures`。

## 目录结构

```
material-paper-parser/
├── SKILL.md                    # Skill 本体（平台读这个）
├── QUICKSTART.md               # 三步上手
├── MINIMAL_EXAMPLES.md         # 最小调用示例（含 Harbor 契约示例）
├── CROSS_PLATFORM.md           # 跨机器/跨平台兼容与已知限制
├── requirements.txt            # 依赖锁定
├── environment/resources.yaml  # 资源入口声明（平台约定）
├── scripts/
│   ├── mp_case_runner.py       # Harbor 入口：case.json → result.json
│   ├── mp_parse.py             # 解析器主体
│   ├── mp_verify.py            # 解析质量复核（独立 OCR 比对）
│   └── _winocr.ps1             # Windows OCR 后端包装
├── references/figure-types.md  # 学术文档常见图型与解析难点
├── tests/test-log.md           # 14 节实测记录（含 16 个已修 bug）
├── selftest.py                 # 22 项自检
└── examples/                   # 随包示例
```

## 已知限制（主动写清）

| 限制 | 表现 | 处理 |
|---|---|---|
| 表格数值 | 小数点在 PDF 里常是独立文本层，抽出后 `8.52` 变成 `852 .` | 检测到就只输出指针，不回写单元格，提示回原文核对 |
| 公式密集的论文 | 上下标、希腊字母会乱 | 声明为不适用场景 |
| 双栏排版 | 偶有左右栏交错 | 已按「同栏 30% 重叠」判据优化，仍有已知残例 |
| 图注不在文本层 | 会全部报「无图注」 | 报告里明说，不假装配对成功 |
| 手写稿、非 PDF 输入 | 不支持 | — |

## 环境要求

- Python ≥ 3.9
- `pymupdf==1.24.14`（唯一依赖，单 wheel 零额外依赖）
- OCR（仅扫描件需要）：Windows 用系统 `Windows.Media.Ocr`，**必须由 PowerShell 5.1 调用**（PowerShell 7 没有 WinRT 投影，会静默返回空文本）；Linux/macOS 装 `tesseract-ocr` + 中文语言包

细节见 [`material-paper-parser/CROSS_PLATFORM.md`](material-paper-parser/CROSS_PLATFORM.md)。

## 许可

仅供学习交流使用。
