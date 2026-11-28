# 最小调用示例（示意，非平台正式案例）

本目录是一组**示意输入与调用方式**，用于说明接口和完整流程；输出仅为示例，不是平台正式案例结果。平台会用固定的 3 个案例另行运行 Skill。

## 输入

`case.txt` —— 一段英文论文摘要（很短，便于人工核对每一步）：

```
The corrosion behavior of AlCoCrFeNi2.1 eutectic high-entropy alloy was investigated
in 0.5 M H2SO4 solution. Micro-galvanic corrosion between Cr-rich FCC and Al-rich
BCC phases accelerated localized dissolution [1,2]. The corrosion current density
decreased by 53% after Nb micro-alloying [3].
```

## 调用（在 Skill 根目录执行）

```bash
SK=.                                   # 已解压的 literature-translation 目录
mkdir -p work output
python $SK/scripts/doc_extract.py case.txt -o work/blocks.json
python $SK/scripts/chunk_text.py work/blocks.json -o work/chunks.json
python $SK/scripts/make_glossary.py work/chunks.json -o work/glossary.json
# 由执行 Skill 的模型逐段翻译，写出 work/translations.json（格式见 SKILL.md 第 4 步）
python $SK/scripts/build_bilingual.py --source work/chunks.json \
  --translations work/translations.json --glossary work/glossary.json \
  -o output/文献翻译.md --html output/文献翻译.html
python $SK/scripts/qa_translation.py --source work/chunks.json \
  --translations work/translations.json --glossary work/glossary.json \
  -o output/质检报告.md
```

最后由模型填写 `work/main_result.json`、`work/evidence.json`、`work/uncertainty.json`，封装结构化结果：

```bash
python $SK/scripts/make_result.py --skill literature-translation --input case.txt \
  --main work/main_result.json --evidence work/evidence.json \
  --uncertainty work/uncertainty.json --status success \
  --artifact output/文献翻译.md --artifact output/文献翻译.html \
  --artifact output/质检报告.md --output output/result.json
```

## 示意输出（示例，非真实案例结果）

`translations.json` 节选：

```json
[{"chunk_id":"c000","zh":"研究了 AlCoCrFeNi2.1 共晶高熵合金在 0.5 M H2SO4 溶液中的腐蚀行为。富 Cr FCC 相与富 Al BCC 相之间的微电偶腐蚀加速了局部溶解 [1,2]。Nb 微合金化后腐蚀电流密度降低 53% [3]。"}]
```

`result.json`（结构示意，字段含义见 `references/result_schema.md`）：

```json
{
  "schema_version": "1.0",
  "skill": "literature-translation",
  "input": {"identifier": "case.txt", "kind": "file", "bytes": 314, "sha256": "…"},
  "run_status": {"state": "success", "label": "成功", "reason": "", "human_takeover": []},
  "main_result": {"units": [{"chunk_id": "c000", "section": "摘要", "source": "…", "translation": "…"}], "checks": {"fail": 0, "warn": 0}},
  "evidence": {"count": 1, "items": [{"claim": "腐蚀电流密度降低 53% [3]", "locator": {"chunk": "c000", "field": "数值/引文"}}]},
  "uncertainty": {"items": [], "unreported": []},
  "artifacts": ["output/文献翻译.md", "output/文献翻译.html", "output/质检报告.md"]
}
```
