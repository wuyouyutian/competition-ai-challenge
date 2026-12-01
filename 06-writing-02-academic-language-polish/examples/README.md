# 最小调用示例（示意，非平台正式案例）

本目录是一组**示意输入、调用方式与自检脚本**；输出仅为示例，不是平台正式案例结果。平台会用固定的 3 个案例另行运行 Skill。

## 输入

- `case.txt` —— 一段带典型问题的中文学生草稿：

```
本文对 AlCoCrFeNi2.1 高熵合金的腐蚀行为进行了研究。由于微电偶腐蚀的作用，
因此导致局部溶解非常明显的发生。可以看出，Nb 微合金化是非常有效地降低了
腐蚀电流密度。
```

- `edits_example.json` —— 模型确认后的修改清单（每条带 `type`），可直接用于演示。

## 调用（在 Skill 根目录执行）

```bash
SK=.
mkdir -p work output
cp examples/case.txt work/draft.txt

# 1) 术语表
python $SK/scripts/build_glossary.py work/draft.txt -o work/glossary.json --check

# 2) 检测（注入术语表）
python $SK/scripts/analyze_style.py work/draft.txt -o work/before.json \
  --lang auto --glossary work/glossary.json

# 3) 模型按 references/style_guide_*.md 写 work/edits.json（示例见 examples/edits_example.json）
cp examples/edits_example.json work/edits.json

# 4) 应用 + 语义守卫 + 复检
python $SK/scripts/apply_polish.py --original work/draft.txt --edits work/edits.json \
  -o output/润色稿.txt --changelog work/changelog.json \
  --recheck --guard work/guard.json

# 5) 报告（--after 指向润色稿同目录的 polished_report.json）
python $SK/scripts/build_report.py --before work/before.json \
  --after output/polished_report.json --changelog work/changelog.json \
  --glossary work/glossary.json --guard work/guard.json \
  --original work/draft.txt --polished output/润色稿.txt \
  -o output/润色报告.md --html output/润色报告.html

# 6) 结构化结果（--case 透传 case_id 与 output_contract）
python $SK/scripts/make_result.py --skill academic-language-polish \
  --input work/draft.txt --case /input/case.json \
  --main work/main_result.json --evidence work/evidence.json \
  --uncertainty work/uncertainty.json --guard work/guard.json \
  --status success --artifact output/润色稿.txt --output output/result.json
```

## 示意输出（示例，非真实案例结果）

润色稿（示例）：

```
本文研究了 AlCoCrFeNi2.1 高熵合金的腐蚀行为。微电偶腐蚀导致明显的局部溶解。Nb 微合金化显著降低了腐蚀电流密度。
```

报告中的修改清单（示例，节选）：

| # | 类型 | 位置 | 修改前 | 修改后 | 理由 |
|---|---|---|---|---|---|
| 1 | 冗余精简 | 段1·偏移0 | 本文对……进行了研究。 | 本文研究了……。 | 拆解名词化结构 |
| 2 | 长句拆分 | 段1·偏移33 | 由于……因此导致……的发生。 | 微电偶腐蚀导致明显的局部溶解。 | 删除重复因果标记 |
| 3 | 语气语域 | 段1·偏移60 | 可以看出，……是非常有效地降低了…… | ……显著降低了…… | 删除空引导句与口语化程度词 |

语义守卫（示例）：`0 FAIL / 0 WARN`，即未改动数值、单位、引文、图表指向、限定词与否定范围。

## 自检

```bash
bash examples/smoke_test.sh
```

断言四件事：问题数下降、合法编辑守卫 0 FAIL、破坏性编辑（删限定词与引文）守卫 FAIL>0、`result.json` 带 `case_id` 与 `output_contract` 字段且守卫 FAIL 会把状态降为 `partial`。脚本不保存任何成品答案。
