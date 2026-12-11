# 模板材料自测

| 材料 | pass | fail | fallback | 其他 |
|---|---|---|---|---|
| A 新建六页 | 8 | 0 | 0 | unused 15 |
| A 负控（挪框 10000 EMU） | - | FAIL | - | x/y/cx 偏差 [(2, 6, 'x', 838200, 848200)]；cy 偏差记录 无（允许） |
| B 缺占位符 | 8 | 0 | 6 | unused 0 |
| C 旧 deck 改造 | 8 | 0 | 0 | unused 21；旧模板残留 0 |

结论：**PASS**

# 模板套用校验：pass 8 / fail 0

| 检查 | 结果 | 证据 |
|---|---|---|
| inheritance_chain | PASS | 27 个形状均有 ph；无 ph 文字形状 无 |
| theme_colors | PASS | 硬编码 srgbClr 白名单外 无（页脚/页码/日期已豁免） |
| master_intact | PASS | 母版/版式/主题变动 无；theme1.xml:d4053d6c=d4053d6c |
| layout_refs | PASS | 全部 6 页指向模板版式；旧模板残留页 0 |
| placeholder_types | PASS | 模板占位符类型全部保留；缺失 无 |
| placeholder_geometry | PASS | x/y/cx 偏差 无；cy 偏差记录 无（允许） |
| book_consistency | PASS | 标题 y 集合 [1825625]；页脚/页码 y 集合 [] |
| pdf_pages | PASS | PDF 6 页 / deck 6 页 |

# 模板套用校验：pass 8 / fail 0

| 检查 | 结果 | 证据 |
|---|---|---|
| inheritance_chain | PASS | 6 个形状均有 ph；无 ph 文字形状 无 |
| theme_colors | PASS | 硬编码 srgbClr 白名单外 无（页脚/页码/日期已豁免） |
| master_intact | PASS | 母版/版式/主题变动 无；theme1.xml:d4053d6c=d4053d6c |
| layout_refs | PASS | 全部 6 页指向模板版式；旧模板残留页 0 |
| placeholder_types | PASS | 模板占位符类型全部保留；缺失 无 |
| placeholder_geometry | PASS | x/y/cx 偏差 无；cy 偏差记录 无（允许） |
| book_consistency | PASS | 标题 y 集合 [1825625]；页脚/页码 y 集合 [] |
| pdf_pages | PASS | PDF 6 页 / deck 6 页 |

# 模板套用校验：pass 8 / fail 0

| 检查 | 结果 | 证据 |
|---|---|---|
| inheritance_chain | PASS | 37 个形状均有 ph；无 ph 文字形状 无 |
| theme_colors | PASS | 硬编码 srgbClr 白名单外 无（页脚/页码/日期已豁免） |
| master_intact | PASS | 母版/版式/主题变动 无；theme1.xml:d4053d6c=d4053d6c |
| layout_refs | PASS | 全部 8 页指向模板版式；旧模板残留页 0 |
| placeholder_types | PASS | 模板占位符类型全部保留；缺失 无 |
| placeholder_geometry | PASS | x/y/cx 偏差 无；cy 偏差记录 无（允许） |
| book_consistency | PASS | 标题 y 集合 [1825625]；页脚/页码 y 集合 [] |
| pdf_pages | PASS | PDF 8 页 / deck 8 页 |
