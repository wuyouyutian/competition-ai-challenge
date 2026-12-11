# SUBMISSION

## 好任务
在真实 `.pptx` 模板上生成或改造演示文稿，要求模板被真实套用：每个形状能指到 layout 占位符、再指到 master、再指到 theme；旧 deck 要整册换版式，不能只修前几页。

## 好作品
- `parse_template.py`：按 rels 建 `slide → layout → master → theme` 继承链；layout 表含 idx/type/name/几何/字号/主题色；四层 fallback 与 `created_ratio`。
- `fill_template.py`：按 layout 占位符实例化；title/body 填内容，pic/tbl/chart 保留原几何、标 `unused` 并注明 `reason=chart placeholder content supplied upstream`；`adapt_deck()` 读旧 deck 逐页改造。本 Skill 负责模板套用与版式继承，图表内容由上游提供图片或数据；我们保证占位符几何与类型完整、不拉伸、不引用失效源。
- `verify_template.py`：七项检查——继承链、主题色白名单、母版 sha、版式引用（旧模板残留）、占位符类型齐全、整册 y 坐标一致、PDF 页数。

## 好效果（实测）
- 三份材料各 **7/7 通过、0 失败**：新建六页、缺占位符（6 条 fallback 记录）、旧 deck 改造。
- 旧 deck 改造：**8 页全部指向新模板版式，旧模板残留 0 页**；标题 y 单值 `1825625`。
- 母版三件套 sha 前后一致（`theme1.xml d4053d6c=d4053d6c`）。
- 占位符类型检查通过；新建六页保留 15 个 pic/tbl/chart 空位，改造八页保留 21 个。
- 空位几何：x/y/cx 与模板完全一致（容差 0），cy 偏差单独记录；负控测试把 pic 横移 10000 EMU 后 `placeholder_geometry` 判 FAIL。
- 三份 deck 经 LibreOffice 转 PDF，页数与 deck 一致（6/6、6/6、8/8）。
