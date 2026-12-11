# 论文转 PPT 端到端

- 页数 8，deck 24725 B
- 两次生成 SHA-256：`d0a5e72fb7c46e6e` / `d0a5e72fb7c46e6e`
- 预览：pdf

结论：pass 10 / fail 0

| 检查 | 分组 | 结果 | 说明 |
|---|---|---|---|
| zip_ok | 包 | PASS | 45 个 part，CRC 正常 |
| xml_parsable | 包 | PASS | 全部 XML 可解析 |
| slide_count | 结构 | PASS | 8 页 / 预期 8 页 |
| refs_exist | 引用 | PASS | 图/表编号均存在 |
| claim_verbatim | 引用 | PASS | 主张逐字可查 |
| font_min | 版式 | PASS | 正文最小字号 14.0 pt（下限 14） |
| colors_spec | 版式 | PASS | 标题/正文字色与 spec 一致 |
| notes_present | 备注 | PASS | 8 份备注 / 8 页 |
| notes_not_duplicate | 备注 | PASS | 备注未复述正文，Jaccard ≤0.6 |
| byte_identical | 确定性 | PASS | 两次生成字节一致 |

结论：**PASS**
