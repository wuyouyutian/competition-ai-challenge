---
name: pptx-template-adapt
description: 按真实 .pptx 模板的 master/layout/placeholder 继承关系生成或改造演示文稿：解析继承链、保留占位符结构、整册换版式、校验主题色与版式引用。当用户要求"套用指定模板/把旧 deck 换成新模板/检查模板继承"时调用。
---

# PPTX 模板套用

## 用途
读真实模板（master + layout + theme），按 layout 占位符实例化页面；支持从零生成，也支持把已有 deck 逐页改造成新模板，不只改前几页。

## 输入
- `.pptx` 模板（至少 1 master、1 layout）
- 可选起始 deck
- 页面内容（标题、正文）

## 输出
- `template_map.json`：layout→占位符表、slide→layout→master→theme 继承链
- 新 deck：所有页 `layout` 引用指向模板版式
- 校验报告：继承链、主题色、母版 sha、版式引用、占位符类型、整册一致、PDF 页数

## 规则
- 按 `.rels` 建部件图，不按 `slideLayoutN.xml` 的文件名顺序猜版式。
- 承载文字的形状必须有 `p:ph`；装饰形状可无 ph，标 `free`。
- 主题色走 `schemeClr`，页脚/页码/日期的显式 `srgbClr` 在白名单内。
- 占位符缺失按四层回退：同键→同 type→跨版式同 type→body→新建；新建允许但计入 `created_ratio`，超过 0.2 标 `template_incomplete`。
- 模板里存在的占位符类型（title/body/pic/tbl/chart 等）在成品每页必须保留，可为空但不可缺。
- 母版/版式/主题 sha 生成前后必须一致。

## 调用
```bash
python examples/make_template.py
python scripts/parse_template.py examples/template.pptx --out /tmp/tm.json
python tests/e2e.py
```

## 已知限制
- pic / tbl / chart 占位符只保留几何与类型，不填图片、表格或图表内容，空位记 `unused`；
- 只支持单 master，多 master 模板未覆盖；
- `created_ratio` 按 shape 统计，不是按页统计；
- 单 master 假设：多 master 模板只取第一个 master，其余 master 的 layout 不参与解析；
- L2 回退取"第一个含同 type 的版式"，不按 master 声明顺序取最近版式，重复版式名或 idx 冲突时可能选错。
