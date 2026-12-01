# 最小调用示例（示意，非平台正式案例）

本目录是一组**示意输入与调用方式**；输出仅为示例，不是平台正式案例结果。平台会用固定的 3 个案例另行运行 Skill。

## 输入

`source_ref1.txt` / `source_ref2.txt` —— 两篇文献的摘要式要点（模拟已提取的文本）；`case.txt` 是两者合并的示意稿：

```
Eutectic high-entropy alloys show promising strength-ductility synergy [1].
Micro-galvanic corrosion in sulfuric acid was reported for AlCoCrFeNi2.1 [2].
However, the effect of Nb micro-alloying on this corrosion mechanism remains unclear.
```

`plan.json` 已在同目录给出（9 条声明的简化版，每条带证据键）。

## 一条命令走完全流程

```bash
python scripts/case_runner.py --case examples/case.json --out output --work work
```

`case.json` 给出 `case_id`、材料与 `plan.json` 的位置、`output_contract`；`case_runner` 负责抽取、
分块、候选移动、成稿、事实性核对与结果落盘。

## 分步调用（在 Skill 根目录执行）

```bash
SK=.
mkdir -p work output
python $SK/scripts/doc_extract.py case.txt -o work/blocks.json
python $SK/scripts/chunk_text.py work/blocks.json -o work/chunks.json
python $SK/scripts/extract_moves.py work/chunks.json -o work/moves.json
# 由执行 Skill 的模型据 CARS 模型确认 plan.json（每条声明带引用键）
python $SK/scripts/build_outline.py examples/plan.json -o output/大纲.md --draft work/draft.md
python $SK/scripts/validate_draft.py work/draft.md --plan examples/plan.json \
  --keys examples/keys.json -o output/校验报告.md
```

封装结构化结果：

```bash
python $SK/scripts/make_result.py --skill intro-related-work-writing --input case.txt \
  --main work/main_result.json --evidence work/evidence.json \
  --uncertainty work/uncertainty.json --status success \
  --artifact output/大纲.md --artifact work/draft.md \
  --output output/result.json
```

## 示意输出（示例，非真实案例结果）

`main_result.json` 节选：

```json
{
  "outline": "3.1 研究背景 → 3.2 研究空白 → 3.3 本文做法",
  "draft": "共晶高熵合金兼具强度与塑性 [1]，但 AlCoCrFeNi2.1 在硫酸中的微电偶腐蚀机制仍不清楚 [2]。本文研究 Nb 微合金化对该机制的影响。",
  "claims": [{"claim": "Nb 微合金化对腐蚀机制的影响尚不清楚", "evidence_keys": ["ref2"]}],
  "validation": {"fail": 0, "warn": 0}
}
```

`evidence.json` 节选：

```json
[{"claim": "共晶高熵合金具强度—塑性协同", "locator": {"chunk": "c000", "field": "ref1"}}]
```

启发式抽取只给候选，最终论断由作者确认；无文献支撑的声明不得写进草稿，应列入 `uncertainty`。
