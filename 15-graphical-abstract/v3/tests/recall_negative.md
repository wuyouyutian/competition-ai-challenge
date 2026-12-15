# v3 漏抽召回负控

- 基线：pass 29 / fail 0
- 捕获：6/6

| 负控 | 捕获 | source_recall_complete FAIL | 说明 |
|---|---|---|---|
| drop_entity | 是 | 是 | 删除实体 肿瘤微环境 |
| drop_relation | 是 | 是 | 删除关系 relation-1 |
| drop_value | 是 | 是 | 删除数值 value-1 |
| inject_unbound_candidate | 是 | 是 | 注入未绑定候选实体 |
| relabel_entity | 是 | 是 | 实体标签改成不在来源中的文本 |
| drop_candidate_ledger | 是 | 是 | 删除 candidates 账本 |

结论：**PASS**
