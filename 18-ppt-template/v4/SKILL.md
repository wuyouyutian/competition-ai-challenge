---
name: pptx-template-fit-export
description: 按真实 PPTX 模板的 master/layout/placeholder 继承关系生成或改造学术演示稿；每页保留主题字体/配色/页脚/标题正文基线，真实图片、原生表格、chart PNG、notes，并导出 PDF/300-dpi PNG 逐一核对可见页面。
---

# PPTX 模板适配、表格/图表与导出（v4）

## 用途

把论文材料写进组织方给定的真实模板：保留 master/layout/theme 与占位符继承，按版心做字号阶梯，生成真实图片和原生表格，chart 用 PNG 兜底并标注，生成 notes，导出 PDF/PNG 并核对**可见页面**；同时保留模板缺 title/body layout 时的显式 fallback，而不是直接失败。

## 输入（平台固定路径）

- `/input/case.json`：`case_id`、`source`、`audience`、`constraints.minutes/slide_limit/qna_minutes`
- `/input` 下的论文/研究材料：Markdown、TXT 或 PDF；PDF 按实际文本读取
- `/input` 下的真实 `.pptx` 模板：优先 `template.pptx`，其次 `official.pptx`，否则第一个 `.pptx`
- 同目录素材：PNG/JPEG（图片）、CSV/TSV/XLSX（表格或 chart 数据）

## 输出（平台固定路径）

`/app/output/` 下生成：

- `deck.pptx`：可编辑演示文件
- `render/deck.pdf`、`render/png/page-*.png`：PDF 与 300-dpi 逐页渲染
- `storyboard.json`、`build_meta.json`：页级主线、证据映射、模板/布局/占位符与 fallback 记录
- `content_audit.json`：逐页 claim、source_locator、图/表/章节引用、数值、notes 对账
- `font_audit.json`：逐页 title/body 实际字号 vs 模板字号
- `visual_audit.json`：逐页蓝块/空占位符伪影检查（`placeholder_blue_pixels`）
- `verify_template.json`、`verify_export.json`：模板继承与导出检查
- `result.json`：输入、输出、状态、页数和审计结果

## 主入口（唯一；不要用示例目录代替平台输入）

```bash
python scripts/run_case.py --input /input --output /app/output
# 若 case.json 没有指向模板，可显式指定：
python scripts/run_case.py --input /input --output /app/output --template /input/template.pptx
```

`run_case.py` 自动完成：读 case/source → 扫描素材 → 生成 storyboard → 构建 deck → PDF/PNG 导出 → 模板/导出一致性检查 → 内容/字号/可见页面审计。包内脚本不依赖当前工作目录，也不把合成示例当作平台输入。

## 规则

- `constraints.slide_limit` 是硬约束；页数不等于给定值即失败。
- **可见模板保真**：每页使用模板 layout；主题色、主题字体、页脚/页码（模板存在时）和 title/body 基线保留；标题/正文优先使用模板 `font_pt`，只有容量估算显示溢出时才逐级降字号，并在 `build_meta.fit` 与 `font_audit.json` 记录。
- **空占位符不可见**：空 `pic`/`tbl`/`chart` 保留类型和几何信息，但导出 PDF/PNG 不能出现 LibreOffice 的蓝色空表格占位符标记；`visual_audit.json` 的 `placeholder_blue_pixels` 必须为 0。
- **fallback**：模板没有标准 title+body layout 时不直接失败；选择最佳可用 layout，缺失的 title/body 用显式 free placeholder 补齐，写入 `build_meta.free_placeholders` 和 `result.json`。
- **内容对账**：每页 claim 必须能在 source 中找到对应位置；`S/F/T` 引用存在；数值 token 出现在 source；notes 非空；`content_audit.json` 逐页记录。
- 图片等比 fit 在模板容器内；真实表格用原生 `<a:tbl>`；chart 用 PNG 兜底并标注；notesSlides 每页非空。
- 母版/版式/主题 sha 生成前后不变；每页 layout 引用必须属于模板。
- 导出 PDF 用 LibreOffice，PNG 用 pdftoppm 300 dpi；`verify_template` 与 `verify_export` 通过才交付。

## 附录：本地示例（仅自检，不是平台主入口）

```bash
# 仅用于开发/回归；平台运行时仍用上面的 /input → /app/output 命令
python tests/e2e_v4.py
python tests/fallback_v4.py
```

`examples/` 里的 `lab_7min`、`defense_12min`、`review_5min` 是本地回归材料，用于对比 v1/v3/v4；不得把它们当作组织方固定案例或正式评分结果。
