# demo

> 由 material-paper-parser 解析：2 页，15 个文本块，1 个图区

[p1] A Minimal Demo Paper for Parser Testing


## [p1] 1. Introduction

[p1] This two-page document exists only so that the parser can be exercised end to end
without any external file. It contains section headings, several body paragraphs, one
embedded raster figure with a caption underneath it, and one bordered table whose cells
are laid out the way a journal typesets a composition table.


## [p1] 2. Results and Discussion

[p1] The demo figure on the next page is a synthetic greyscale image inserted as a raster
object. Figure captions in this document are placed under the figure, which is the
convention used by most journals. A parser that only extracts text will drop the image
entirely; a parser that pairs captions will attach the caption to the image above it.


**表格 [p1] Table 1. Synthetic composition of a two-phase alloy (wt%).**

[p1] Al
Co
Cr
Fe
Ni

[p1] EHEA
8.52
18.61
16.40
17.60
38.80

[p1] FCC
3.19
22.90
24.80
20.11
29.00

[p1] BCC
12.40
15.10
9.80
14.30
48.40


## [p2] 2.1. Embedded Figure


**[p2] Figure 1. Grayscale gradient used only as a synthetic
raster object for figure detection.**


## [p2] 4. Conclusion

[p2] This page verifies that a raster image is cut out at 300 dpi and that the caption below
it is attached to the right figure.


> **表格 [p1] 未展开**：小数点在 PDF 里是独立文本层，抽出来会与数字分离（可信度 0.25）。请回原文第 1 页看这张表，或用图表版 PDF 核对；本页正文里另有一份按列排列的原始数值可供参考。
