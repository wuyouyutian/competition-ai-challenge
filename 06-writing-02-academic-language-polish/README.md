# 学术语言润色 Skill（Academic Language Polish）

## 一条命令跑完

```bash
python scripts/case_runner.py --case /input/case.json --out /app/output --work /app/work
```

链路：`analyze_style`（找问题）→ `auto_edits`（规则式最小编辑，落地前做受保护项预检）→
`apply_polish`（应用）→ `guard_edits`（语义保全核验）→ `build_report`（前后对比）→ `make_result`（信封）。

没有模型介入也能出润色稿：`auto_edits.py` 只做确定性替换，每条候选在落地前比对
数值/单位、引文、图表指向、限定词、否定、程度强度六类计数，任何一类变化就丢弃并记原因。
改不动的就不改——宁可交一份改动很少的稿，也不交一份读起来漂亮但动了事实的稿。

自检：`bash tests/run_test.sh`（守卫红线 15/15 + 全链路 + 数值保全 + 手工路径回归）。

## 解决了什么问题

人工润色有两个常见失败：遗漏问题改不干净，以及**改过头**——顺手删掉限定词、抹平引文、把 `suggest` 写成 `show`，结论被悄悄加强却无人发现。本 Skill 把流程拆成四段：脚本做确定性检测，模型逐条确认并标注修改类型，脚本按偏移安全应用，**守卫逐条比对受保护语义**，最后生成可核验的前后对比报告。

## 输入输出

| 项目 | 说明 |
|---|---|
| 输入 | `.docx` / `.pdf` / `.md` / `.txt` 草稿，或直接粘贴的文本；`/input/case.json` 提供 `case_id` 与 `output_contract` |
| 中间产物 | `glossary.json`（术语表）、`before.json`（问题清单）、`edits.json`（模型确认的修改）、`changelog.json`（含类型与位置）、`guard.json`（语义守卫） |
| 输出 | `润色稿.txt`、`润色报告.md`、`润色报告.html`、`result.json` |

## 使用方法

```bash
SK=academic-language-polish
mkdir -p work output

python $SK/scripts/doc_extract.py draft.docx -o work/blocks.json
python -c "import json;d=json.load(open('work/blocks.json',encoding='utf-8'));open('work/draft.txt','w',encoding='utf-8').write('\n\n'.join(b['text'] for b in d['blocks']))"

python $SK/scripts/build_glossary.py work/draft.txt -o work/glossary.json --check
python $SK/scripts/analyze_style.py work/draft.txt -o work/before.json --lang auto --glossary work/glossary.json
# 模型按 references/style_guide_*.md 写出 work/edits.json（每条带 type）

python $SK/scripts/apply_polish.py --original work/draft.txt --edits work/edits.json \
  -o output/润色稿.txt --changelog work/changelog.json --recheck --guard work/guard.json

python $SK/scripts/build_report.py --before work/before.json \
  --after output/polished_report.json --changelog work/changelog.json \
  --glossary work/glossary.json --guard work/guard.json \
  --original work/draft.txt --polished output/润色稿.txt \
  -o output/润色报告.md --html output/润色报告.html

python $SK/scripts/make_result.py --skill academic-language-polish \
  --input work/draft.txt --case /input/case.json \
  --main work/main_result.json --evidence work/evidence.json \
  --uncertainty work/uncertainty.json --guard work/guard.json \
  --status success --artifact output/润色稿.txt --output output/result.json
```

> `--recheck` 把 `polished_report.json` 写在**润色稿同目录**（上例为 `output/polished_report.json`），`build_report` 的 `--after` 要指向同一路径。

在对话中直接说「帮我润色这段英文摘要并说明改了什么」即可触发。

## 关键设计

- **语义守卫**：`guard_edits.py` 对每条编辑比对六类受保护内容——数值、单位、引文、图表/公式指向、限定词、否定/范围。删除 `may`、把 `suggest` 改成 `show`、抹掉 `[12]`、改动 `53%` 都会判 FAIL；确实需要改则用 `allow_change` + `allow_reason` 显式放行。守卫 FAIL 时 `make_result` 拒绝标记 `success`。
- **可审计的最小编辑**：每条修改记录 `type`（语法/术语统一/语气语域/冗余精简/长句拆分/标点格式/中译英改写/需作者确认）、段落号、字符偏移、行号与前后各 60 字上下文。
- **术语表驱动的一致性**：规范写法取草稿高频形式，脚本不发明术语；变体在检测阶段即被列为问题。
- **契约对齐**：`result.json` 带 `case_id` 与 `output_contract` 声明的字段；缺失字段进 `uncertainty.unreported` 而不是留空冒充。

## 自检

```bash
bash examples/smoke_test.sh
```

跑通「检测 → 修改 → 守卫 → 报告 → 结构化结果」全链路，并断言：问题数下降、守卫对破坏性编辑报 FAIL、合法编辑 0 FAIL。不保存任何成品答案。

## 边界与限制

- 检测是启发式，有误报漏报；语义判断依赖执行模型。
- 守卫只覆盖可机械识别的要素，不判断论证是否成立。
- 不检查科学正确性、查重与引用真伪。

## 依赖与版本

Python 3.9+，仅标准库。PDF 依次尝试 `pdftotext -layout` → `workbuddy-pdf` → `pypdf`；`.docx` 用标准库 `zipfile` 读取 `word/document.xml`。
