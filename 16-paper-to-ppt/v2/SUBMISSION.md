# SUBMISSION

## 好任务
把一篇论文材料转成可直接讲的学术汇报 deck：主线按贡献组织，不按段落顺序搬运；每一页能回溯到论文的图、表或章节；成品在给定模板与软件版本里能打开、播放、编辑，并能按记录复跑出同一版式。交付物是 Skill 本体，pptx 在运行时生成，不进提交包。

## 好作品
- `parse_paper.py`：抽章节、全部句子、贡献句、图/表编号与标题、带单位数值，全部带行号与逐字片段。
- `build_storyline.py`：按 problem / approach / method / result evidence / discussion / limitation / conclusion 抽取组件；证据页随结果图表数量自适应，页数 6–12；强限制单页、弱限制并入结论；每页 `evidence_refs` 按章节/caption/邻接支持生成。
- `template_profile.py`：读取真实模板的 layout、占位符、字号层级、theme 配色/字体、页脚。
- `build_from_template.py`：加载模板并按占位符填充；不生成默认版式；超长正文先缩字号，最小字号仍放不下则拆续页；记录模板 SHA、`python-pptx` 版本、占位符和降级动作。
- `verify_export.py`：PDF 页数、页面尺寸、字体嵌入、文字提取、bbox 是否在页内。
- `verify_pptx.py`：包/XML、6–12 页、引用存在、引用是否真正支持 claim、备注与模板占位符检查。

## 好效果（实测）
- A 模板/导出：示例 8 页；`examples/make_template.py` 生成的 demo 模板（SHA-256 `99bceb...`）读取 title/body/footer 占位符、44/32/12 pt 字号层级、theme 配色；8 页占位符填充；正常降级 0 条，长 claim 缩小 1 条，极端长 claim 拆 3 段续页。
- B 自适应：short 6 页、multi 11 页、limited 9 页；三个 fixture 页数不同；证据页分别 1/5/2 页；short 的限制并入结论，limited 的限制单独一页（3 条）。
- C 回溯：所有 fixture 的图/表/章节引用均通过支持检查；把第 3 页改成不存在图号 `F999` 时 `refs_exist` 和 `refs_support_claim` 两项 FAIL；把证据页引用换成存在但无关的 T2 时 `refs_support_claim` FAIL。
- 导出：PDF 字体 emb 全部为 yes、文字可提取、bbox 全在页内；跨进程重建 SHA-256 一致（当前示例为 `2bdd557d...`）。
