# 最小调用示例（示意，非平台正式案例）

本目录是一组**示意输入与调用方式**；输出仅为示例，不是平台正式案例结果。平台会用固定的 3 个案例另行运行 Skill。

## 输入

`source_ref1.txt` / `source_ref2.txt` —— 两篇文献的摘要式要点（模拟已提取的文本）；`case.txt` 是两者合并的示意稿：

```
Eutectic high-entropy alloys show promising strength-ductility synergy [1].
Micro-galvanic corrosion in sulfuric acid was reported for AlCoCrFeNi2.1 [2].
However, the effect of Nb micro-alloying on this corrosion mechanism remains unclear.
```

`plan.json` 已在同目录给出（5 条声明的简化版，每条带证据键，并示范 `group`/`compare`/`gap_from`/`contributions` 四个字段）。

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

## 成稿效果自查（分组 + 对照）

跑到上面第 3 步后，先看计划有没有可审计的问题，再量化成稿：

```bash
# 计划审计：分组 / 空白推导 / 贡献对齐 / 元数据
python $SK/scripts/plan_audit.py examples/plan.json --chunks work/chunks.json \
  -o output/计划审计.md --json work/plan_audit.json

# 对照：同一把尺子量「基线草稿」与「Skill 草稿」
python $SK/scripts/compare_draft.py --baseline examples/baseline_demo.md \
  --skill work/draft.md --plan examples/plan.json --chunks work/chunks.json \
  -o output/对照.md
```

`examples/baseline_demo.md` 是**格式示意用的弱草稿**（注释里已注明非平台对照结果），
只用来演示对照工具怎么读输入、怎么算四要素/引用密度/分组数；真实对照请用实际草稿对跑。

示意的分组草稿（Related Work 按技术路线分小标题，组内成段）：

```markdown
## Related Work

### 成分—相组成路线

已有工作报道了硫酸介质中的微电偶腐蚀，但未涉及 Nb 微合金化的影响 [@ref2]。

### 组织调控路线

共晶组织通过软硬相协同同时提高强度与塑性 [@ref1]。
```
