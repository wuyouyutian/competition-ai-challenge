---
name: reference-auditor
description: 参考文献与引用管理：把论文文献表与正文引用对起来，核对缺失、未引用、编号断档、重复条目与字段缺失，导出 BibTeX/清单/审计报告，并可生成编号重排稿与改稿说明。适用于数字编号制稿件与 .bib/.ris 文献库。
---

# reference-auditor

**一句话**：把论文的参考文献表和正文引用对起来，输出可用的 BibTeX + 原样清单 + 一份能直接改的审计报告；需要时再给一版编号重排稿。不猜、不改写原文——解析不出的字段留空，并在 `audit.txt` 里报出来。

对应赛题：**参考文献与引用管理**。四类硬伤是本题"对得上 / 编得顺 / 收得净"的最小可执行子集：正文引了文献表没有、文献表有正文没引、编号断档与重复条目、字段缺失。

---

## 一、解决什么问题

| 硬伤 | 本工具的处理 |
|---|---|
| 正文引了、文献表里没有（编号写错、漏条目） | 扫正文 `[n]`/`[n-m]`/`[n,m]`（自动展开区间）与文献表编号比对，列 `missing_cited`，结论判 **FAIL** |
| 文献表有、正文从没引用（凑数文献、删段落忘删条目） | 列 `unused`，并在 `references.md` 逐条标 `⚠ 正文未引用` |
| 编号断档、同一篇文献两个编号 | 列 `gaps`；按 DOI 相同或标题相似度 ≥0.86（且年份相同）判重复，列 `duplicates` 并给出相似度 |
| 缺年份/缺期刊/缺 DOI，中文 GB/T 7714 跨行、带 `[J]/[C]/[D]/[M]` 及复合 `[J/OL]`/`[M/CD]`/`[EB/OL]`/`[DB/OL]`/`[CP/DK]` 标记 | 逐条解析出作者、标题、期刊、年、卷、页、DOI、类型、载体（online/CD-ROM/disk）、URL；缺失项在第五节列出，字段留空不补 |

需要"改"而不只是"查"时，`--fix` 追加两件事：

- **收得净**：DOI 相同或标题相似度 ≥0.95 的重复条目自动合并（保留小编号），合并依据写进 `fix_plan.md`；0.86–0.95 的弱证据不自动合并，留给人工确认。
- **编得顺**：按正文**首次引用顺序**重排编号，同步改写正文引用标记（区间压缩回 `a-b`），未引用条目保留在表尾；输出 `body_fixed.txt` + `refs_fixed.txt` + `refs_fixed.bib`。

## 二、输入

| 输入 | 说明 |
|---|---|
| `论文.pdf` | 稿件本体；需要文本层（扫描件先 OCR） |
| `--refs-file refs.txt` | 文献表纯文本（粘贴/导出），配合 `--body-file` 使用 |
| `--refs-file refs.bib` | BibTeX 文献库，自动转成编号清单后再审计 |
| `--refs-file refs.ris` | RIS 文献库（Web of Science / EndNote 导出），同上 |
| `--body-file body.txt` | 正文本体；不给则只审计文献表 |
| `--case case.json` | 平台案例入口：读 `case_id`、`output_contract` 与材料路径 |
| `--input-id ID` | 平台案例标识；默认用文件名 |
| `--fix` | 追加编号重排稿与改稿说明 |
| `-o out/` | 输出目录，默认 `ref_audit_out/<文件名>/` |

**适用条件**：正文使用 `[n]` / `[n-m]` / `[n,m]` 数字引用。作者-年份制（`(Author, 2020)`）只能导出文献表，不做引用匹配，状态记为 `partial` 并说明。

## 三、输出

| 文件 | 内容 |
|---|---|
| `refs.json` | 结构化条目（含 `raw` 原句）、引用计数、审计结果 |
| `refs.bib` | BibTeX；中文条目可直接给 XeLaTeX/biblatex |
| `references.md` | 原样清单，逐条标 `⚠ 正文未引用 / 缺年份 / 与 [x] 疑似重复` |
| `audit.txt` | 六节审计：缺失引用、未引用、断档、重复、字段缺失、提示 |
| `fix_plan.md` | （`--fix`）编号映射表、重复合并依据、未自动处理项 |
| `refs_fixed.txt` / `refs_fixed.bib` | （`--fix`）按新编号重排的文献表 |
| `body_fixed.txt` | （`--fix`）引用标记同步改写后的正文 |
| `result.json` | 平台结果信封（见 3.1） |

`audit.txt` 结论规则：**FAIL** 有正文引用但文献表没有，或没抽到条目；**WARN** 有未引用/疑似重复/断档/缺年份/缺期刊；**PASS** 以上都没有。**审计结论不等于运行状态**。

### 3.1 结果信封 `result.json`

```json
{
  "schema_version": "1.0", "generated_at": "2026-11-29T00:00:00Z", "skill": "reference-auditor",
  "case_id": "case-01",
  "output_contract": {"refs_bib": "更新后的文献库文件", "audit": "审计报告"},
  "input": {"identifier": "paper.pdf", "type": "pdf", "bytes": 512000, "sha256": "…"},
  "run_status": {"state": "success", "label": "成功",
                 "reason": "解析与审计完成；运行状态不等于审计结论。",
                 "human_takeover": [], "legacy_status": "success"},
  "main_result": {"verdict": "WARN", "ref_count": 25, "cited_total": 25, "cited_unique": 25,
                  "missing_cited": [], "unused": [], "gaps_count": 0, "duplicates_count": 0,
                  "refs_bib": "refs.bib", "audit": "audit.txt", "fix": {"merged": [], "citations_rewritten": 25}},
  "evidence": {"count": 25, "items": [{"claim": "参考文献 [1]：…", "locator": {"page": 11, "ref": 1}}],
               "ref_pages": [11], "citation_contexts": [{"token": "[25]", "context": "…"}]},
  "uncertainty": {"items": [{"kind": "numbering_gap", "detail": "…"}], "unreported": []},
  "artifacts": ["audit.txt", "refs.bib", "refs.json", "result.json"],
  "refs_bib": "refs.bib", "audit": "audit.txt"
}
```

- `output_contract` 原样回显；每个契约字段按同名键回填到顶层，产不出的写进 `uncertainty.unreported` 并把 `success` 降为 `partial`。
- `input` 只记录文件名、字节数与 sha256，不记录作者机器路径。
- `evidence.locator` 用 `page`（PDF 物理页）+ `ref`（文献编号），可回到原文页。
- `evidence.items` 除逐条文献外，还直接带审计结论证据：`missing_cited` 带正文原始 token 与上下文，`unused` 带条目原文摘录与页号，`duplicate` 带两条原文摘录、相似度分值与判定理由，评委只看 `result.json` 即可复核。
- 兼容镜像：`run.status` / `result` 保留旧字段名，旧消费方仍可读。

### 3.2 运行状态口径

| state | label | 含义 | 退出码 |
|---|---|---|---:|
| `success` | 成功 | 解析与审计完成；`main_result.verdict` 仍可能是 FAIL/WARN，那是审计结论 | 0 |
| `partial` | 部分完成 | 文献表抽出了，但正文没有 `[n]` 引用（作者-年份制/括号数字制） | 0 |
| `undetermined` | 无法判断 | 没找到文献区、扫描件无文本层、输入不可读、缺依赖 | 2 |
| `refused` | 拒答 | 明确不适用（当前用 `partial`/`undetermined` 表达，不伪装成功） | — |

### 3.3 异常处理与人工接管

| 情况 | 工具行为 | 人工接管 |
|---|---|---|
| 扫描件 / 零文本层 | `undetermined`，退出 2，仍写 `result.json` | 先 OCR，或用 `--refs-file` 喂文本 |
| 找不到参考文献区 | `undetermined`，`reason` 说明 | 手工指定文献表文本，或检查排版 |
| 正文无 `[n]` 引用 | `partial`，`verdict` 标"引用匹配不适用" | 确认是否作者-年份制 |
| 缺 pymupdf | 自动回退 `pdftotext -layout`；两者都没有才 `undetermined` 并给安装指引 | `pip install pymupdf` 或装 poppler-utils |
| 条目截断/重复 | 仍输出，`uncertainty` 与 `audit.txt` 显式列出，不静默 PASS | 对照原文修条目 |
| 疑似重复但证据弱 | 不自动合并，列进 `fix_plan.md` 待确认 | 人工判断是否同一篇 |
| 审计结论 FAIL/WARN | `run_status` 仍是 `success`，退出 0 | 按 `audit.txt` 改稿 |

## 四、调用方式

平台案例（一条命令）：

```bash
python scripts/case_runner.py --case /input/case.json --out /app/output --work /app/work
```

分步调用：

```bash
# 1. PDF 稿件：审计 + 生成编号重排稿
python scripts/ref_audit.py 论文.pdf --fix -o out/
# 2. 纯文本：文献表 + 正文
python scripts/ref_audit.py --refs-file refs.txt --body-file body.txt --fix -o out/
# 3. 文献库导出：BibTeX / RIS（自动转成编号清单）
python scripts/ref_audit.py --refs-file refs.bib --body-file body.txt --fix -o out/
```

最小调用示例（**示意输出，不是正式测评结果**）：

```
输入：refs.txt（6 条）+ body.txt（正文 3 句，含 [1-2]、[4]、[1]、[6]）
命令：python scripts/ref_audit.py --refs-file refs.txt --body-file body.txt --fix -o out/
示意：audit.txt 结论 WARN（[3] 与 [1] 重复、[5] 未引用）；
      out/body_fixed.txt 的 [1-2]→[1,2]、[4]→[3]、[6]→[4]；
      out/refs_fixed.txt 5 条（[3] 并入 [1]）；
      out/result.json 的 run_status.state=success、main_result.verdict=WARN。
```

## 五、方法

1. **定位文献区**：找 `References/Bibliography/参考文献` 标题；没有标题时找连续 `[1] [2] [3]` 序列（Wiley 排版）；遇到致谢/附录即停。页脚水印只剔除「整行就是 URL」与下载/版权/页码行，条目正文里的 URL 与期刊缩写（如 `Adv. Sci.`）不剔除。
2. **解析条目**：编号 → 作者、标题、期刊、年、卷、期、页、DOI、类型（`[J]/[C]/[D]/[M]` 或 `@article/@inproceedings`）。跨行拼接后再拆字段，拆不出就留空。
3. **扫正文引用**：正则抓 `[n]`、`[n-m]`、`[n,m]`；排除数学区间（前置 `∈ = < > ±`）与晶向/晶面指数（`[100]` 且邻近 orient/lattice/晶向等词）。
4. **去重**：DOI 相同判同一篇；否则标题去标点后 `SequenceMatcher` ≥0.86 且年份相同/缺失判疑似重复。
5. **编号重排**（`--fix`）：正文首次出现顺序决定新编号；重复条目映射到保留编号；未引用条目排在表尾；正文标记按映射改写并压缩区间。
6. **导格式**：`refs.bib` 只做字段搬运，不补不猜；`.bib`/`.ris` 输入先转成编号清单再走同一审计流程。

## 六、实际测试

作者原始测试（2026-11-26，Windows 11 / Python 3.12 / pymupdf 2.1；干净 venv 仅 pymupdf 1.24.14 复跑通过）：

| 样本 | 页数 | 文献条数 | 正文引用 | 结论 | 耗时 |
|---|---:|---:|---|---:|---:|
| Guo 2025（Wiley 英文） | 11 | 25 | 25 处 / 25 个编号 | PASS | 1.02 s |
| 严旭（中文硕士论文） | 69 | 72 | 72 处 / 72 个编号 | WARN（[14] vs [24] 相似度 0.87） | 1.47 s |
| 人造反例（selftest） | — | 6 | 5 处 | FAIL（引用了 [7]，文献表没有） | <0.1 s |

扩样 8 篇（Elsevier/Wiley/MDPI/Annual Reviews/中文，英中对照与 `1.` 编号均有）：8/8 抽出文献表并生成 `refs.bib`/`references.md`/`audit.txt`；其中 Chen 2002 为作者-年份制正文（引用匹配不适用，记 `partial`），Tourret 2022、Xing 2020 因英中对照出现编号重复，均在 `audit.txt` 显式写出，不静默 PASS。

本轮（2026-11-29，Linux，**无 pymupdf**）复测：

| 用例 | 结果 |
|---|---|
| `python selftest.py` | 13/13 项通过（原 10 项 + 编号重排 + 合并计数 + 契约回填） |
| 最小 PDF（1 页 3 条文献，`pdftotext` 回退路径） | 文献 3 条 / 引用 3 处 / WARN，`--fix` 正常出稿 |
| `refs.bib` 输入 + 正文 | 2 条 / 2 处 / PASS，`refs_fixed.txt` 字段完整（作者、标题、卷期页、DOI） |
| `case_runner.py` + `case.json`（4 个契约字段） | `case_id=case-ref-01`，`success`，契约 4/4 回填，evidence 6 条 |

## 七、参赛要求对照

| 要求 | 现在有没有 | 具体到什么程度 |
|---|---|---|
| 可运行 | 有 | 仅 Python + 标准库；PDF 读入用 pymupdf，缺则回退 `pdftotext`；无 API key、无模型 |
| 可复用 | 有 | 换稿件只改路径；PDF/文本/`.bib`/`.ris` 四种入口；GB/T 7714、Wiley/IEEE、MDPI `1.` 编号均跑过 |
| 使用说明 | 有 | 本文件：输入、输出、命令、结论规则、状态口径、边界、自检 |
| 输入输出 | 有 | 输入见第二节；输出 5–9 个文件，字段用途见第三节 |
| 实际测试 | 有 | 作者 2 篇真实 PDF + 8 篇扩样 + 1 个人造反例；本轮 4 项复测 |

## 八、边界与已知限制

- 只支持数字编号制正文；作者-年份制只导出文献表，不做匹配（`partial`），不瞎猜。
- 英中对照 PDF 会尝试跳过中文译文块；译文与英文混排同一行时编号仍可能重复，审计会显示断档/重复，需人工确认。
- 扫描件零文本层不处理（OCR 需外部工具）。
- Wiley/IEEE 旧式多子条目（a)–f)）按一个编号审计，不拆子条目；BibTeX 整条原文放 `title`，避免造出假作者。
- 页码是 PDF 物理页，不是期刊印刷页码。
- 重排只处理 `[n]` 标记；图注、表注、脚注里的引用若也是 `[n]` 会被一并改写，若使用 `\cite{}` 等命令则不在处理范围。
- 重复判定阈值 `0.86`（报疑似）/`0.95`（自动合并）已暴露为 CLI 参数 `--dup-threshold` / `--merge-threshold`；DOI 判重前会先归一化（去 `https://doi.org/`、`http://dx.doi.org/` 前缀，URL 解码 `%28` 等，去首尾空白，统一小写）。
- 解析不出的字段留空，不补、不猜。
- 文献区收集在遇到致谢/附录/作者简介/基金项目/利益冲突/Data availability/Supplementary/About the authors/作者贡献等后续小节时停止；单篇超过 800 条或 40 秒即截断，并在 `audit.txt` 与 `result.json` 的 `uncertainty` 里写明截断位置，绝不静默 PASS。

## 九、文件结构

```
reference-auditor/
├── SKILL.md
├── environment/resources.yaml      # 资源入口（依赖、系统工具、IO、体积自查）
├── requirements.txt
├── scripts/
│   ├── ref_audit.py                # 解析 + 引用扫描 + 去重 + 重排 + 结果信封
│   └── case_runner.py              # 平台入口：case.json -> result.json
├── selftest.py                     # 自检（含编号重排与契约回填）
├── tests/test-log.md               # 测试记录
└── examples/
    ├── case.json                   # 示例 manifest（合成数据）
    ├── input/{refs.txt,body.txt}   # 最小调用示例的输入
    └── {guo2025,yanxu-thesis}/     # 示意输出（非平台正式测评答案）
```

> `examples/` 里的输出是**示意/回归样例**，不是平台正式测评答案；平台给定案例请用同样命令现场运行，不能拿示例输出代替。

## 十、自检

```bash
python selftest.py            # 不依赖 PDF，跑通解析/引用/去重/重排/契约回填
python scripts/case_runner.py --case examples/case.json --out /tmp/out   # 案例入口冒烟
```

自检全部通过即环境正常；若 PDF 输入报"需要 pymupdf 或 pdftotext"，按提示安装任一即可。
