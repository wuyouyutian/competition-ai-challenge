# 版本校验：pass 14 / fail 0

| 判据 | 结果 | 证据 |
|---|---|---|
| declared_only | PASS | 变更页 [3]；声明页 [3]；未声明变更 无 |
| master_intact | PASS | 母版/版式/主题 sha 对比：ppt/slideLayouts/slideLayout1.xml: 91cab05910→91cab05910；ppt/slideMasters/slideMaster1.xml: 1e1c1c317c→1e1c1c317c；ppt/theme/theme1.xml: 558a5e78a2→558a5e78a2 |
| terms:compress | PASS | 术语表 6 项，缺失 ['阿霉素']（not_applicable） |
| declared:compress | PASS | 声明页 [3]，实际变更见上 |
| declared_only | PASS | 变更页 [3]；声明页 [3]；未声明变更 无 |
| master_intact | PASS | 母版/版式/主题 sha 对比：ppt/slideLayouts/slideLayout1.xml: 91cab05910→91cab05910；ppt/slideMasters/slideMaster1.xml: 1e1c1c317c→1e1c1c317c；ppt/theme/theme1.xml: 558a5e78a2→558a5e78a2 |
| terms:split | PASS | 术语表 6 项，缺失 无（not_applicable） |
| declared:split | PASS | 声明页 [3]，实际变更见上 |
| declared_only | PASS | 变更页 [1]；声明页 [1]；未声明变更 无 |
| master_intact | PASS | 母版/版式/主题 sha 对比：ppt/slideLayouts/slideLayout1.xml: 91cab05910→91cab05910；ppt/slideMasters/slideMaster1.xml: 1e1c1c317c→1e1c1c317c；ppt/theme/theme1.xml: 558a5e78a2→558a5e78a2 |
| terms:audience | PASS | 术语表 6 项，缺失 无（required） |
| declared:audience | PASS | 声明页 [1]，实际变更见上 |
| rollback_sha | PASS | v1 期望 sha d0a5e72fb7c46e6e…，实际 d0a5e72fb7c46e6e… |
| delivery_unique | PASS | manifest.delivery=1；标记为交付版的版本 [1] |