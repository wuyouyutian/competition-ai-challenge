---
name: pptx-audience-edit-v4
description: 把论文材料按固定受众（导师/评审/同行）、时长和页数生成可编辑学术 deck：每个受众的主 claim、保留证据、语言/术语和可见版式（字号、正文框、图表占位）都真实不同，并按真实 PPTX 模板填充、导出 PDF/PNG、做三受众逐页可见 diff 与负控。
---

# 学术 PPT 编辑：受众、证据、版式与硬验证（v4）

## 用途

给定论文/研究材料、固定受众、时长、页数和真实 PPTX 模板，生成一版能打开、能编辑、能复核的学术 deck。v4 不是只换受众标签：同一页面向导师、评审、同行时，主 claim、保留证据、措辞详略、可见版式都不同；默认入口一次产出三个受众。

## 输入

- `case.json`：`audience.profile`（`lab`/`defense`/`review` 或 `mentor`/`reviewer`/`peer`）、`constraints.minutes`、`constraints.slide_limit`、`constraints.qna_minutes`、`constraints.language`（`zh`/`en`）、`source`
- 源材料 Markdown：论文正文、图注、表注；每句有行号。英文用例可放同名 `source_en.md`（行号与源文一致）；没有时回退源文并记录 `language_status=fallback_source_en_missing`
- 实际 `.pptx` 模板：`template` 字段、同目录 `template.pptx` 或 `starting_deck.pptx`；都没有时才生成最小回归模板并记录来源
- 可选 `terms`/`glossary` 列表；未提供时从源文自动抽取 IL-6、PD-1、CD8+、GPR81、TAM 等术语

## 主入口（默认 3 受众）

```bash
python scripts/run_case.py --input /input --output /app/output
```

- 单案例输入：产出 `mentor/`、`reviewer/`、`peer/` 三份 deck。
- 输入目录含多个 `case.json`（例如 `examples`）：产出 3 案例 × 3 受众 = 9 份 deck。
- 指定受众/语言：`--audiences mentor,reviewer,peer --language zh|en --dpi 300`
- 默认 `--dpi 300`；每个受众目录包含 `deck.pptx`、`render/deck.pdf`、`render/png/page-*.png`、`storyboard.json`、`build_meta.json`、`verify_export.json`。
- 根输出：`result.json`（全量路径与状态）、`run_summary.json`、每个案例的 `visible_audit.json` 与 `page_order_audit.json`。

本地三案例 3×3 示例：

```bash
python scripts/run_case.py --input examples --output /tmp/pptx-v4-3x3 --language zh
```

## 受众真不同（四维）

1. **主 claim**：由受众判断类型 + 源文证据句 + 受众结论构成，例如导师“方法可行性判断”、评审“结论强度判断”、同行“机制与复现判断”；不是只换证据或前缀。
2. **保留证据**：三个受众选择不同源句组合，第三条进入 notes 并保留 `line:N` 与删除原因；正文写入 claim 与两条证据。
3. **语言/术语**：`language=zh|en` 进入规划、build、notes 和 slide `lang`；`terms.py` 在 build 后按实际 deck 文本检查每个保留/删除源句中的术语，缺失即 `term_lock_failed`。
4. **可见版式**：`styles.py` 在填充前修改 layout 实际 XML 的 title/body 字号、正文框几何和 picture 占位几何；不是只在 JSON 存 style 字段。

| 受众 | 标题字号 | 正文字号 | 正文框 (EMU) | 图片占位 (EMU) | 密度 |
|---|---:|---:|---|---|---|
| 导师 | 28pt | 18pt | 838200,1825625,10515600,3100000 | 6800000,5000000,4400000,1300000 | dense-method |
| 评审 | 32pt | 20pt | 838200,1825625,10515600,2700000 | 838200,4600000,5200000,1600000 | balanced-evidence |
| 同行 | 30pt | 19pt | 838200,1825625,6800000,3300000 | 7700000,1900000,4200000,3600000 | mechanism-wide |

## 版式与回归约束

- 页序始终来自原案例的 `lab`/`defense`/`review` 基线，**受众不改变页序**；`defense-12min` 必须保持 v2 的 `question, method, method, result ×4, boundary, conclusion`。
- 模板缺 title/body 时明确失败；缺 picture 时记录 `picture_not_available`。
- 只写模板 placeholder，不新建文本框；每条保留/删除证据有 `source_locator`。
- 页数、预算秒数是硬约束；`build_meta.json` 记录 `style`、`fit`、`term_lock`、`source_binding`。

## 导出与硬验证

- `export_deck.py`：LibreOffice PDF + 300-dpi PNG；PDF 元数据固定化。
- `verify_export.py`：页数、字体嵌入、页尺寸、文字溢出、图片裁切、PNG DPI 六项。
- `audit_visible.py`：三受众逐页 PNG 像素 diff、PDF 每页文本 diff、PDF 字节不同、claim/证据 distinct、slide 文本 distinct、style distinct。
- `tests/e2e_v4.py`：3×3 主入口 e2e（9 deck、渲染、visible/page-order audit）。
- `tests/cross_process_v4.py`：两个干净目录、两个独立进程跑完整 3×3，比较 deck/PDF/每页 PNG 字节。
- `tests/negative_v4.py`：三条负控——删支撑源句、三受众 deck 无差异、v2 页序不一致，均必须 FAIL。
- `tests/language_terms_v4.py`：英文全链路 + 术语锁 + 删术语负控。

## 输出约定

每个 deck 目录：`deck.pptx`、`render/deck.pdf`、`render/png/page-*.png`、`export_manifest.json`、`storyboard.json`、`build_meta.json`、`verify_export.json`。`storyboard.json` 含每页 role、claim、selected/dropped points、source_locator、notes、语言、受众标签。

## 已知边界

- 本地三案例是合成示例，不是组织方隐藏案例；不声称官方分数。
- 没有 `source_en.md` 时英文回退为中文源句 + 英文页面框架，并记录 `fallback_source_en_missing`；不把中文伪装成完整翻译。
- 英文译文仅本地三案例提供；其他材料需提供译文资源或接受回退。
- 版式 preset 只修改模板 layout 的 title/body/pic 几何与字号，不重画 master、不新建文本框。
- 文字适配按容量估算，最终以 PDF 文字边界和视觉 diff 检查为准；不做人工审美评分。
