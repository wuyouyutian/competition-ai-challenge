# SUBMISSION（S06 / v1）

## 好任务

科研图稿常在作图软件里预览正常，但导出后出现物理尺寸、分辨率、颜色模式、压缩、字体嵌入、透明度或线宽不符合要求的问题；更危险的是，AI 只根据配置写一份“全部通过”的报告，却没有读取实际生成的文件。

本题面向已有 `matplotlib` 作图脚本的科研图稿交付：读取技术要求 JSON，调用给定的 `make_figure()`，导出目标 TIFF/PDF/EPS，再对实际文件做读取、渲染和属性检查。适用对象是需要批量交付规范图稿的科研人员和协助他们的 Agent；不处理科学数据分析、图稿内容重新设计，也不声称未实际运行的软件兼容性。

## 好作品

### 入口与分工

- `SKILL.md`：说明调用方式、输入/输出、检查方法和能力边界。
- `scripts/export_artwork.py`：唯一运行时入口：

```text
export_artwork.py <requirements.json> <figure_script.py> <outdir>
```

- 脚本读取 `file_name`、格式、物理尺寸、分辨率、颜色模式、压缩、字体、透明度、线宽和文件大小限制；调用输入脚本的 `make_figure()` 返回 Figure；按配置应用尺寸/字体/线宽后导出。
- `preflight.json` 对每个指标写 `required`、`measured`、`pass`，并用 `all_pass` 与 `pass_all` 汇总。
- `result.json` 写入 `case_id`、`status`、`file`、`artifacts`、`preflight`、`sources`、`uncertainty`、`missing`，不包含虚构的测量值。

### 关键判断

- **TIFF**：Matplotlib 导出后由 Pillow 读取/写入；直接读取实际像素、`dpi`、颜色 mode 和压缩方式；支持 `RGB/RGBA/L/CMYK`，以及 `none/lzw/deflate/packbits/jpeg` 压缩。
- **PDF**：用 Matplotlib PDF 后端保持矢量；字体通过 `pdffonts` 检查，页尺寸通过 `pdfinfo` 检查，颜色操作通过解压内容流检测，线宽按 CTM 有效尺度计算；灰度/CMYK 需要时经 Ghostscript 转色。
- **EPS**：用 Matplotlib EPS 后端；灰度/CMYK 时直接改写 EPS 颜色操作符，保留矢量路径、字体和线宽，避免 Ghostscript 把描边展开成轮廓；实际可读性用 Ghostscript 渲染检查。
- 检查失败或无法测量时标记 `pass=false` 或 `applicable=false`，不把配置值当作实测值；缺失字体会在 `uncertainty` 记录，EPS 不支持标准 alpha 时明确标记。
- 纯矢量 PDF/EPS 的 DPI 不是原生属性，报告为不适用，同时记录导出时用于栅格元素的请求 DPI；不把修改 DPI 标签或插值放大说成恢复原生细节。

### 最小示例

`examples/minimal/figure_script.py` 和 `requirements_{tiff,pdf,eps}.json` 给出三格式最小输入；示例输出不随包提交。文档、命令和限制见 `SKILL.md`，测量方法见 `references/measurement_methods.md`。

## 好效果

以下为本地合成样例的自检结果，不是组织方评分。

本地用自备 `make_figure()` 样例实际运行三种格式：

| 样例 | 本地实测结果 |
|---|---|
| TIFF 3.5×2.5 in、150 dpi、RGB、LZW、0.8 pt 线宽 | `all_pass=true`，`preflight.json` 与 `result.json` 生成，文件可被 Pillow 读取 |
| PDF 3.5×2.5 in、300 dpi 请求、RGB、deflate、嵌入字体 | `all_pass=true`，`pdfinfo` 页尺寸 3.5×2.5 in，`pdffonts` 显示字体嵌入，可被 `pdftoppm` 渲染 |
| EPS 3.5×2.5 in、300 dpi 请求、RGB、无压缩、嵌入字体 | `all_pass=true`，BoundingBox 尺寸、字体和线宽检查通过，Ghostscript 可渲染 |
| 额外变化 | TIFF CMYK/L/RGBA 透明、PDF 灰度/CMYK/透明、EPS 灰度/CMYK 颜色改写均实际跑通；EPS 透明请求会明确失败而不是声称支持 |

以上是本地合成图稿与自备配置的验证，不是组织方固定案例，也不声称官方分数。没有在实际运行过的外部软件上声称兼容；检查范围以 `preflight.json` 中的 `measured` 和 `method` 为准。
