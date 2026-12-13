# 版本与 diff 判据

## manifest 结构
```json
{"versions":[{"version":1,"sha":"…","slides":{"ppt/slides/slide1.xml":"…"},
  "masters":{"ppt/theme/theme1.xml":"…"},"operation":"压缩第 3 页",
  "intent":"控制信息密度","declared_pages":[3],"is_delivery":true}],
 "latest":1,"delivery":1}
```

## 四条判据
| 判据 | 通过条件 | 证据 |
|---|---|---|
| declared_only | 实际变更页 == 声明页 | 变更页列表、未声明变更列表 |
| master_intact | 母版/版式/主题 sha 前后一致 | 每个 part 的前后 sha 前 10 位 |
| rollback_sha | 回退整体 sha == manifest 记录 | 期望 sha 与实际 sha |
| delivery_unique | 仅一个版本 is_delivery | delivery 版本号与标记列表 |
