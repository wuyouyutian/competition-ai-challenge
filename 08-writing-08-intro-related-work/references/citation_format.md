# 引用键与格式约定

## 引用键

- 统一使用 `[@key]` 形式，便于后续 Markdown → LaTeX 转换（由 `latex-writing-compilation` Skill 直接识别）。
- key 命名建议：`作者年份关键词`，如 `wei2022microgalvanic`、`wang2026mic`；小写字母、数字、连字符，不含空格。
- 每个 key 在参考文献表中必须有对应条目；定义但未使用的 key 会在校验报告中提示。

## 中英文格式

- 中文：引用置于句末标点前或后按期刊格式统一，例如「……耐蚀性显著降低 [@wei2022microgalvanic]。」。
- 英文：`... corrosion resistance [@wei2022microgalvanic].`
- 多文献：`[@wei2022microgalvanic; @wang2026mic]`（若目标模板不支持，可退化为两个独立 `[@...]`）。

## 证据对应

- 结果性动词（showed / demonstrated / revealed / 表明 / 发现）所在句必须至少带一个引用键，除非明确写成本文结果（此时用 M3/M5 标记并在 plan.json 中说明）。
- 「空白」声明（few studies / remains unclear）同样应有文献支撑，避免无依据断言。

## 事实性要求（写作时就要遵守）

1. 数字、材料牌号、实验条件只能来自所引文献的原文，不能从常识补全；
2. 每条带 `[@key]` 的句子都要能在该文献的原文分块里找到依据；写完用 `ground_check.py` 核一遍；
3. 同一句引用多篇时，数字必须能在其中至少一篇里找到——核对脚本按所引全部文献的并集判断；
4. 转述他人结论时保留其限定条件（体系、温度、介质），删掉限定条件会让声明失去支撑。
