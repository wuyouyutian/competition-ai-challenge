---
name: "graphics-s06-export-preflight-v1"
description: "按技术要求 JSON，从已有 matplotlib make_figure() 图稿导出 TIFF/PDF/EPS，并对实际生成文件用 PIL、pdfinfo、pdffonts、Ghostscript/PostScript 检查物理尺寸、分辨率、颜色模式、压缩、字体、透明度、线宽和文件大小，写出 preflight.json（required/measured/pass/all_pass）与 result.json；不改科研内容，不编造未做的检查。"
---

# S06 规范导出与文件检查

## 用途与边界

给定一份技术要求 JSON 和一个定义 `make_figure()` 的 Python 作图脚本，导出目标 TIFF/PDF/EPS 文件，并对**实际写出的文件**做预检。

只做导出与文件检查：

- 不新增科学数据分析，不重新设计科研内容或改写作图脚本的科学语义。
- 不把修改 DPI 标签、插值放大或改写文件头说成“恢复原生高分辨率细节”。
- 没有实际调用的外部软件不声称兼容或验证过。
- 每个 `preflight.json` 的 `measured` 都来自生成文件或明确的未测/不适用标记；失败、缺失和不确定项写入 `result.json` 的 `uncertainty` / `missing`，不会伪造通过。

## 平台运行时入口

平台按下面的接口调用：

```text
export_artwork.py <requirements.json> <figure_script.py> <outdir>
```

本包自带可执行脚本 `scripts/export_artwork.py`。在 Skill 被加载后，直接调用它：

```bash
python scripts/export_artwork.py requirements.json figure_script.py output_dir
```

如果输入目录或工作目录不同，用实际路径替换；脚本不依赖当前目录。

## 输入

`requirements.json` 是一个 JSON 对象，支持以下字段及常见别名：

| 字段 | 含义 |
|---|---|
| `file_name` | 目标文件名（含扩展名；无扩展名时按格式补 `.tiff/.pdf/.eps`） |
| `format` | `tiff`、`pdf` 或 `eps`；可由 `file_name` 扩展名推断 |
| `physical_size` / `figure_size` / `width_*` + `height_*` | 物理尺寸，如 `{"width": 3.5, "height": 2.5, "unit": "in"}`；支持 `in`、`cm`、`mm`、`pt` |
| `resolution` / `dpi` | 输出 DPI；TIFF 用于像素尺寸与分辨率元数据，PDF/EPS 用于栅格化元素的渲染参数 |
| `color_mode` / `color_space` | `RGB`、`RGBA`、`CMYK`、`L`/`GRAY` |
| `compression` | `none`、`lzw`、`deflate`、`packbits`、`jpeg` 及常见别名 |
| `font` / `font_family` / `embed_fonts` | 字体名及嵌入要求；字体族可用字符串或对象 |
| `transparent` / `transparency` | 背景透明要求 |
| `linewidth` / `line_width` / `min_linewidth` | 线宽要求（单位 pt；`min_*` 表示下限） |
| `max_file_size_bytes` / `max_file_size` / `max_size_mb` | 文件大小上限 |

作图脚本必须定义 `make_figure()`，返回 `matplotlib.figure.Figure`。脚本只提供图稿，导出、尺寸/字体/线宽应用和文件检查由本 Skill 的脚本完成。

## 输出

在 `<outdir>` 写出：

1. `file_name` 指定的 TIFF/PDF/EPS 文件；
2. `preflight.json`：

```json
{
  "file": "figure.tiff",
  "format": "tiff",
  "checks": [
    {"name": "physical_size", "required": {"width_in": 3.5},
     "measured": {"width_in": 3.5}, "pass": true, "applicable": true}
  ],
  "required": {"physical_size": {"width_in": 3.5}},
  "measured": {"physical_size": {"width_in": 3.5}},
  "pass": {"physical_size": true},
  "all_pass": true,
  "pass_all": true
}
```

`checks` 每项包含 `name`、`required`、`measured`、`pass`（以及 `applicable`）；顶层 `required`/`measured`/`pass` 是与 `checks` 同名的汇总映射。`all_pass` 与 `pass_all` 同值，表示所有适用检查是否全部通过。

3. `result.json`：包含 `case_id`、`status`（`ok`/`partial`/`failed`）、`format`、`file`、`artifacts`、`preflight`、`sources`、`uncertainty`、`missing` 和平台统一字段；文件路径、大小和 SHA-256 来自实际写出文件。

## 主要步骤与判断规则

1. 读取 `requirements.json`，归一化格式、尺寸、DPI、颜色、压缩、字体、透明、线宽和大小上限。
2. 用 `Agg` 后端导入作图脚本并调用 `make_figure()`；若没有该函数、返回值不是 Figure 或导出失败，写 `failed` 的 `result.json` 和带失败原因的 `preflight.json`。
3. 按配置设置 Figure 物理尺寸、字体族、线宽和透明背景；不改变坐标数据或图形内容。若检测到可见文字对象超出 Figure 边界，会在不改变画布尺寸的前提下尝试 `tight_layout()`，并在 `uncertainty` 记录。
4. 导出：
   - **TIFF**：Matplotlib → Pillow；按配置转换 `RGB/RGBA/L/CMYK`，按配置写 `none/lzw/deflate/packbits/jpeg` 压缩和 DPI。
   - **PDF**：Matplotlib PDF 后端；需要灰度/CMYK 时用 Ghostscript 转色并保留矢量；读取页尺寸、字体、颜色操作和线宽。
   - **EPS**：Matplotlib EPS 后端；需要灰度/CMYK 时直接在 EPS 中改写颜色操作符（保留矢量、字体和线宽，避免转成轮廓路径）。
5. 对实际文件做独立读取/渲染检查：TIFF 用 Pillow；PDF 用 `pdfinfo`、`pdffonts`、`pdftoppm`；EPS 用 `gs` 渲染及 `pdffonts` 探测字体；透明背景用 alpha 渲染后取角落 alpha。
6. 写出 `preflight.json` 和 `result.json`；`all_pass=false` 时状态为 `partial`，并把未测/不适用/失败原因写清楚。

## 字段测量方法

| 检查 | 实测来源 | 备注 |
|---|---|---|
| `file_exists` / `readable` | 文件存在性与真实读取/渲染 | TIFF Pillow；PDF `pdftoppm`；EPS Ghostscript |
| `format` / `file_name` | 实际扩展名、Pillow/PDF header/PS header 与文件路径 | 不按配置假定 |
| `physical_size` | TIFF 像素/DPI；PDF `pdfinfo` 页尺寸；EPS BoundingBox | 容差 0.02 in |
| `resolution` | TIFF `dpi`；PDF/EPS 为纯矢量页时标记不适用，记录请求 DPI 用于栅格元素 | 不把 PDF 的 DPI 当作原生属性 |
| `color_mode` | TIFF Pillow mode；PDF 解压内容流和颜色操作；EPS 转临时 PDF 探测 / PostScript 操作 | 记录检测到的模式列表 |
| `compression` | TIFF Pillow `info["compression"]`；PDF 流过滤器；EPS 无压缩标记 | 记录原始值和归一化值 |
| `font` | `pdffonts`（PDF 及 EPS 转临时 PDF）；TIFF 记录渲染字体和缺字警告 | 字体缺失/缺字不伪造通过 |
| `transparency` | TIFF alpha 通道；PDF Ghostscript `pngalpha` 角落 alpha；EPS 明确标记不支持标准 alpha | 不声称 EPS 有透明通道 |
| `linewidth` | PDF 解压内容流按 CTM 尺度计算有效线宽；EPS `setlinewidth`；TIFF 标记为栅格化不适用 | 容差 0.02 pt |
| `file_size` | 实际文件字节数 | 字节单位 |

## 异常与限制

- `make_figure()` 返回的不是 Figure、缺少函数、字体不可用、文件未生成、无法读取或渲染时：返回非零状态时仍尽量写出 `preflight.json`/`result.json`，用 `uncertainty`/`missing` 和 `checks` 说明。
- 请求的字体不在环境时，导出可能由 Matplotlib 回退；`font` 检查会失败并记录，不会声称字体已嵌入。
- EPS 没有标准 alpha 通道；`transparent=true` 的 EPS 会失败并记录限制。
- TIFF 是栅格格式，线宽在像素层测量不可直接映射为 pt；报告 `applicable=false` 并记录导出前应用的线宽。
- PDF/EPS 的 DPI 不是纯矢量页的原生属性；报告标记不适用，并记录实际请求 DPI。
- 不声称经过 PDF/EPS 阅读器之外的外部软件验证；实际读取/渲染命令和结果写入检查详情。

## 最小示例

`examples/minimal/` 提供一个 `figure_script.py` 和三份 TIFF/PDF/EPS 要求：

```bash
python scripts/export_artwork.py \
  examples/minimal/requirements_tiff.json \
  examples/minimal/figure_script.py \
  /tmp/s06-minimal-tiff
```

将 `requirements_tiff.json` 换成 `requirements_pdf.json` 或 `requirements_eps.json` 可检查另外两种格式。示例输出不随提交包提交，运行时由平台生成。

本地自检：

```bash
python tests/self_check.py
```

它会在临时目录运行三种格式并检查 `preflight.json` 的 `all_pass`、`result.json` 和实际文件是否存在。
