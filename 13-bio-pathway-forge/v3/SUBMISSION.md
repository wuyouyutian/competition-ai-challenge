# SUBMISSION（v3）

## 好任务

生物机制图与通路图不是装饰性插图，而是一份可以被逐条质疑的机制陈述。v3 继续 v2 的诚实闭环路线，但不再让“文件存在”“自报 bbox”“count-only 自测”或同进程单次运行冒充可追溯、可复现和可编辑。每条来源必须落到行号与该行逐字 quote；尺寸编码必须真的改变节点和图例；硬验证必须能抓住故意造错的输入。

## 好作品

调用入口不变：

```bash
python scripts/run_case.py --case examples/case_pathway.json --out /app/output
```

保留的 v2 真修复：

- `parse_case.py`：同名实体区室更新、`compartment_history`/`compartment_source`、跨膜受体膜外/胞内冲突、Tarjan SCC、四类来源（实体/边/数值/编码）。
- `render_svg.py`：六层 SVG，实体/边/图例语义化 `data-*`，图例每项一行并输出 bbox。
- `verify.py`：真实 PNG 像素/DPI、`pdfinfo`/`pdffonts`/`pdftotext`，无环 SCC 记 `skipped`，partial/missing 诚实状态。
- `run_case.py`/`load_case.py`：四类来源写入 result，支持 txt/md/带文本层 PDF。

v3 新增/收紧：

1. `_source_ok()` 同时校验 `line` 和该行内 `quote`；SVG 实体/边/图例 `data-source` 必须与 spec 行号一致。
2. 缺失 `data-compartment`、边 `data-rel-type`/`stroke`/`stroke-width`/`data-evidence` 直接 FAIL；图例实际 `fill`/`stroke`/`stroke-width`/`data-node-scale` 逐项比对。
3. 图例 bbox 由 SVG 实际几何独立重算；`data-legend-bbox` 只作自报值，自报不得小于实际几何。
4. 实现 `size=表达量`：`parse_case.py` 输出 `encodings.size.map`，`render_svg.py` 按值缩放实体框（无测量值用中性 0.89），图例增加三档尺寸样本，`verify.py` 检查实体缩放与图例尺寸一致。
5. `tests/check.py` 要求 `pass > 0` 且五项能力均触发；skipped 不计入 pass。
6. 硬验证：`tests/hard_verify.py` 两个独立进程、两个干净目录构建四份材料；规范化 PDF metadata 后比较 SVG/PDF/PNG 哈希；`tests/strict_negative_cases.py` 六条严格负控。

## 好效果（本地校准，不是官方分数）

### 严格闭环数字

| 案例 | pass | fail | skipped | 状态 |
|---|---:|---:|---:|---|
| pathway | 30 | 0 | 0 | partial（mTOR 类型未定） |
| naming | 30 | 0 | 0 | success |
| encoded | 28 | 0 | 2 | success（无环，SCC/反馈边不适用） |
| full | 28 | 0 | 2 | partial（XYZ1 类型未定） |

`tests/check.py` 四例均 0 FAIL，五项能力全部触发；`verify.py` 每例 28–30 项通过。

### 六条严格负控

`python tests/strict_negative_cases.py` 退出 0，六条全部按预期 FAIL：

1. 错行号：`source_verbatim` FAIL（并连带 `svg_source_match`）
2. quote 不在本行但在全文别处：`source_verbatim` FAIL
3. 缺属性（删一个 `data-compartment` 和一个边 `stroke-width`）：`compartment_render_match`、`edge_style_match` FAIL
4. 图例自报 bbox：实际几何重算 `legend_in_canvas` FAIL，自报值检查 `legend_bbox_match` FAIL
5. 编码数值不一致：改 color map 不重渲染，`encoding_color_match` FAIL
6. 导出失败：缺 PNG/PDF，PNG/PDF 六项导出检查 FAIL

输出见 `tests/strict_negative_report.json`；旧 `tests/negative_cases.py` 四条也保持 4/4 捕获。

### 两进程两目录哈希

`python tests/hard_verify.py`：四份材料 × 两个独立进程/两个干净目录，共 **12/12** 个 SVG/PDF（规范化 metadata）/PNG 哈希一致，`cross_process.mismatches=[]`。这里只声称跨进程干净目录，不声称跨机器。

### 改标签后同步变化

同一案例 `pathway` 中把实体标签 `EGF` 改为 `EGF_X`，重写 SVG 后经 `export_assets.py` 重新导出：

- SVG：`svg_contains_new=true`、`svg_changed=true`
- PDF：`pdf_text_contains_new=true`、`pdf_text_changed=true`
- PNG：`png_pixel_changed=true`，阈值 20 的局部变化 bbox 见 `tests/hard_verify_report.json`（标签区域）

### size=表达量

采用**实现并校验**，不是标未支持：

- `spec.encodings.size.map` 与 `color.map` 同源归一化；
- SVG 每个实体写 `data-node-scale`，节点框按 scale 缩放（0.78–1.00；无测量值用 0.89）；
- 图例增加 `size:low/mid/high` 三档尺寸样本；
- `verify.py` 的 `encoding_size_match` 与 `legend_color_width_match` 检查实际缩放/图例尺寸；
- `encoded` 实测出现 `0.780 / 0.890 / 0.922 / 1.000`，尺寸图例 3 项。

完整报告：`tests/hard_verify_report.json`、`tests/strict_negative_report.json`。

## 边界

- 只支持简单主动句关系抽取；被动句、否定句、跨句并列多实体未覆盖。
- 区室只按显式“膜外/膜上/胞内/核内”词更新；无区室词时继承上一行并写 `compartment_source`，可能继承错误。
- 不支持多级膜系统/细胞器连续梯度；扫描图或无文本层 PDF 需外部 OCR。
- 图例每项一行，未做多栏压缩；极多图例会使画布变高。
- 未导出 draw.io/GraphML；PDF 依赖系统 CJK 字体。
- 硬验证为同机两进程、两干净目录；未做真实跨机器实验，不声称跨机器一致。
- 示例与测试是自造校准材料，不是平台正式案例；不报未经验证的平台分数。
