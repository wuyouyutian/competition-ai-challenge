# 测量方法说明

`preflight.json` 的 `measured` 不取 requirements 中的配置值，而由生成文件或明确的“未测/不适用”标记得到。下面记录采用的消费端和判断规则。

## TIFF

- 读取：Pillow `Image.open` 后 `load()`；实际读取失败则 `readable=false`。
- 像素与物理尺寸：`im.size` 与 `im.info["dpi"]`；物理尺寸按 `width_px / dpi_x`、`height_px / dpi_y` 计算（英寸）。DPI 缺失时物理尺寸为 `null`，不按配置补造。
- 颜色模式：Pillow `im.mode`，归一化为 `RGB`、`RGBA`、`L` 或 `CMYK`。
- 压缩：`im.info["compression"]`；Pillow 的 `raw` 归一化为 `none`，`tiff_lzw` 归一化为 `lzw`，`tiff_adobe_deflate` 归一化为 `deflate`。
- 透明度：存在 alpha 通道且最小 alpha 小于 255 时视为有透明像素；同时记录 `alpha_min`。
- 字体：TIFF 是栅格文件，不嵌入字体；只记录导出前解析/应用的字体族及 Matplotlib 缺字警告，不把光栅文件说成包含嵌入字体。
- 线宽：TIFF 是栅格文件，无法从像素可靠还原以 pt 为单位的线宽；`linewidth` 检查标记 `applicable=false`，并记录导出前应用的 pt 值。

## PDF

- 页数与页尺寸：`pdfinfo` 的 `Pages` 和 `Page size: W x H pts`；换算为英寸时除以 72。
- 可读性：`pdftoppm -f 1 -l 1 -singlefile -r 36 -png` 实际渲染第一页；失败则 `readable=false`。
- 字体：`pdffonts` 解析 name、type、encoding、emb；`embedded` 取该列是否为 `yes`。缺少 `pdffonts` 时回退 `pypdf` 读取 `/Font` 资源和 `/FontDescriptor`（仅作为字体存在性/嵌入标记，不冒充 `pdffonts`）。
- 颜色模式：用 `pypdf` 解压页面内容流，检测 `DeviceRGB`/`DeviceGray`/`DeviceCMYK` 或实际 `rg/RG/g/G/k/K` 操作；不使用压缩二进制中的随机字节匹配。结果记录实际检测到的模式列表。
- 压缩：读取 PDF 原始字节中的 `/FlateDecode` 等流过滤器；Matplotlib 常规 PDF 为 `deflate`。
- 线宽：解析页面内容流中的 `w` 操作，并跟踪 `q`/`Q` 与 `cm` 的 CTM 尺度，得到按 pt 计的有效线宽；忽略零宽度状态重置。检查允许 0.02 pt 误差。
- 透明度：优先用 Ghostscript `pngalpha` 在 36 dpi 渲染第一页，读取左上角像素 alpha；角落 alpha<255 视为透明背景。没有 Ghostscript 时才回退到内容流/资源标记，并在 `method` 中说明。

## EPS

- 边界与物理尺寸：读取 EPS 的 `%%HiResBoundingBox`（没有时读 `%%BoundingBox`），按点换算英寸；这描述 EPS 声明的页面边界，不代表重采样。
- 可读性：Ghostscript `png16m` 实际渲染；同时保留 EPS header 检查作为回退。
- 字体：用 Ghostscript 将 EPS 转成临时 PDF 后调用 `pdffonts`；没有 Ghostscript 时才从 PostScript `findfont` 名字列表记录，并明确不是嵌入检查。
- 颜色模式：把 EPS 转成临时 PDF 后用 PDF 内容流方法检测实际颜色操作；无法转换时才扫描 `%%EndProlog` 之后的页面体，避免把 Ghostscript prolog 中定义但未使用的操作符算进去。
- 线宽：读取 EPS 页面体中的 `setlinewidth` 数值；Ghostscript 的 `eps2write` 会把描边展开为轮廓，因此本技能对灰度/CMYK 采用直接改写 EPS 颜色操作符的方式，避免丢失线宽和字体。
- 透明度：EPS 没有标准 alpha 通道；`transparent=true` 不会被报告为通过，而是明确记录限制并失败。

## Result 与失败语义

- 所有适用检查的 `pass` 都为真时 `all_pass=true`、`result.status="ok"`；存在适用检查失败时 `status="partial"`；没有生成文件/运行时异常时 `status="failed"`。
- `uncertainty` 记录字体回退、渲染失败、转换失败、缺字警告、EPS 透明限制等；`missing` 记录缺失的运行时或测量项。
- `result.json` 的 `sources` 记录 requirements 与 figure script 的路径和 SHA-256；`file` 记录实际文件的大小和 SHA-256。
