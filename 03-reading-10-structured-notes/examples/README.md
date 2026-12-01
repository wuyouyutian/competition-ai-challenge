# 最小调用示例（示意，非平台正式案例）

本目录是一组**示意输入与调用方式**，用于说明接口和完整流程；输出仅为示例，不是平台正式案例结果。平台会用固定的 3 个案例另行运行 Skill。

## 输入

`case.txt` —— 一段短论文摘要（便于人工核对每一步）：

```
This study investigated 0.25 wt% niobium (Nb) microalloying enhancing the
microbiologically influenced corrosion (MIC) resistance of S32205 duplex
stainless steel. The addition of Nb promoted the formation of Nb-rich Z-phase
precipitates that encapsulate inclusions, suppressing pit initiation. The
corrosion current density decreased by 53% after Nb microalloying.
```

## 调用（在 Skill 根目录执行）

```bash
SK=.
mkdir -p work output
python $SK/scripts/doc_extract.py case.txt -o work/blocks.json
python $SK/scripts/chunk_text.py work/blocks.json -o work/chunks.json
python $SK/scripts/extract_summary.py work/chunks.json -o work/candidates.json
# 由执行 Skill 的模型按 references/schema.md 确认候选，写出 work/notes.json
python $SK/scripts/build_notes.py work/notes.json -o output/结构化笔记.md --html output/结构化笔记.html
python $SK/scripts/validate_notes.py work/notes.json -o output/笔记校验报告.md --strict
```

封装结构化结果（片段由模型填写）：

```bash
python $SK/scripts/make_result.py --skill literature-structured-notes --input case.txt \
  --main work/main_result.json --evidence work/evidence.json \
  --uncertainty work/uncertainty.json --status success \
  --artifact output/结构化笔记.md --artifact output/结构化笔记.html \
  --output output/result.json
```

## 示意输出（示例，非真实案例结果）

`notes.json` 节选：

```json
{
  "meta": {"title": "…S32205 duplex stainless steel", "year": 2026},
  "tldr": {"one_liner": "0.25 wt% Nb 微合金化通过 Z 相核壳结构抑制点蚀，提升 MIC 抗力。",
           "key_findings": [{"claim": "Nb 促进 Z 相析出并包覆夹杂物", "locator": {"chunk": "c001"}}]},
  "structured": {"findings": [{"claim": "…", "evidence": "The addition of Nb promoted…", "locator": {"chunk": "c001"}}],
                 "metrics": [{"name": "腐蚀电流密度", "value": "-53%", "locator": {"chunk": "c001"}}]}
}
```

`result.json` 顶层结构见 `references/result_schema.md`：输入标识（basename+sha256）、主结果（meta/tldr/structured/relations/validation）、带 locator 的证据、运行状态、uncertainty/unreported。

## 两个可跑的示意案例

| 目录/文件 | 内容 | 用途 |
|---|---|---|
| `case.txt` + `case.json` | 单段摘要 | 演示极简输入；覆盖表会如实标出缺哪些章节 |
| `paper_full.txt` + `case_full.json` | 合成论文，含摘要/引言/方法/结果/讨论/结论/参考文献 | 演示章节对齐、页码回填与覆盖表 |

```bash
python scripts/run_case.py --case examples/case_full.json --out out/demo --work work/demo
```

跑完看 `out/demo/result.json` 的 `main_result.sections`（含 `page`）与 `main_result.coverage`（要素—章节对应）。两个示例都是**合成素材**，不是真实论文，也不是平台案例答案。
