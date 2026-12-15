# SUBMISSION（v4）

## 好任务

在真实 `.pptx` 模板上生成或改造学术汇报，不是把文字换成一个“像模板”的默认 deck，而是同时满足三件可复核的事：

- 指定模板的 master/layout/theme 继承真实发生，页内标题、正文、图片、表格、图表落在模板版式和版心内；
- 模板的字体、字号层级、主题色、页脚/页码和标题/正文基线在导出的 PDF/PNG 上可见地保留；
- 内容回到论文主线，每页 claim、原文位置、图号/表号、数值和 notes 能逐页对账，最终 PPTX 与 PDF/PNG 可直接复核和复用。

真实难点是“模板结构可查”与“导出页面好看、内容对得上”同时成立；只在 XML 里增加对象数量，不等于评审的 PDF 页面变好。

## 好作品

唯一主入口是：

```bash
python scripts/run_case.py --input /input --output /app/output
```

`run_case.py` 从 `/input/case.json` 出发，自动发现 source、模板和素材，完成：

1. `probe_assets` 扫描图片/表格/图表数据；`plan_deck` 生成逐页主线、证据引用和 notes；
2. `build_v2` 按模板 layout 填充 title/body、真实图片、原生表格和 chart PNG；
3. `export_deck` 导出 PDF 与 300-dpi 逐页 PNG；
4. `audit_visible` 检查逐页可见蓝块、字体字号、内容/数值/证据/notes；
5. `verify_template` 检查继承链、母版/版式/主题 SHA、layout 引用、占位符类型与几何、Title/Body 不重叠和 PDF 页数；
6. 写出 `deck.pptx`、`render/`、`storyboard.json`、`build_meta.json`、`content_audit.json`、`font_audit.json`、`visual_audit.json`、`verify_*.json` 和 `result.json`。

v4 针对上一版可见问题做了四项修复：

- **空占位符蓝块**：空 `tbl/chart` 不再输出会被 LibreOffice 画成蓝色标记的空 `p:graphicFrame`；改用不可见的 `p:pic` 占位符保类型/几何，真实表格仍用原生 `<a:tbl>`，真实图片仍用带 blip 的 `<p:pic>`。
- **字号保真**：标题/正文优先使用模板 `font_pt`；只有容量估算判定放不下时才逐级降字号，`build_meta.fit` 记录 `template_font_pt`、`font_pt`、`degraded` 和 `overflow`。
- **fallback**：模板没有标准 title+body layout 时不直接失败；选择最佳可用 layout，缺失 title/body 逐个写入 free placeholder，并把 `layout_fallback` 与 `free_placeholders` 显式记录在 `build_meta.json`/`result.json`。
- **内容对账**：`audit_visible.content_audit` 逐页验证 claim 出现在 source、locator 行有效、`S/F/T` 引用存在、数值 token 在 source、notes 非空；不把内部 `12/12` 当作结果。

## 好效果（本地固定三案例，非官方评分）

本地三案例为 `lab-7min`（6 页）、`defense-12min`（9 页）、`review-5min`（5 页），合计 20 页；`v1` 使用同一 storyboard 的 title/body、同一模板，`v3`/`v4` 使用同一套资产和模板。组织方隐藏三案例不在本包内，以下不冒充官方得分。

| 指标 | v1 | v3 | v4 |
|---|---:|---:|---:|
| 空占位符蓝色像素（合计） | 14,637,000 | 137,598 | **0** |
| 蓝色像素页数（空占位符） | 17 | 17 | **0** |
| 字体字号违规（20 页） | 0 | 0 | **0** |
| 内容对账通过页（20 页） | — | — | **20/20** |
| 无标准 title+body layout fallback | — | 失败 | **PASS，显式记录** |

逐页 v3 → v4：`page-1` 为 0 像素变化；其余 17 个内容页每页恰好变化 8,094 像素，变化区域就是被移除的蓝色空表格标记，图标外无布局/文字/图像改动（见 `visual_audit.json` 与 `THREE_CASE_DIFF.md`）。v3 的空占位符蓝块总数为 `17 × 8,094 = 137,598`，v4 为 `0`。

字体逐页对照：第 1 页 title `32.0 pt`、body `24.0 pt`；内容页 title `32.0 pt`、body `20.0 pt`，与模板 `Title Slide`/`Content` placeholder 一致，20 页 0 违规。fallback 测试移除所有 layout 的 `body/subTitle/obj` 后仍产出 6 页有效 deck，记录 6 条 `free_placeholders`；同时移除 title 和 body 时仍能产出并记录 12 个 free placeholder（title+body 各 6）。`run_case.py --input ... --output ...` 三案例均返回 `status: PASS`，`placeholder_blue_pixels: 0`，内容 20/20 通过。

已知限制：本地三案例是回归材料，不是组织方固定案例；原生 chart XML 未做，chart 用 PNG 兜底；多 master 同名 layout 仍按首个 master 的可用结构匹配；字体只检查 PDF 嵌入，不保证目标机器安装字体。
