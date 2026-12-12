# PDF 表格抽取：两套实现对照

## 环境
- pdfplumber 0.11.11（优先路径）
- pypdf 6.10.2（兜底路径）
- 无 OCR

## 夹具 1：带边框表格（LibreOffice HTML → PDF）

| 引擎 | 表头 | 行数 | 结果 |
|---|---|---|---|
| pdfplumber | `['group','value','sd']` | 3 | `G1 0.684 0.050` / `G2 0.550 0.040` / `G3 0.610 0.030` |
| pypdf | 同上 | 3 | 同上 |

两套输出**逐行一致**，无阈值差异。

## 夹具 2：无边框、纯文本对齐（matplotlib PDF）

| 引擎 | 结果 |
|---|---|
| pdfplumber | `table_unavailable`：未检出表格边框/对齐 |
| pypdf | 3 行文本，切出 2 行数据 |
| auto | 降级 pypdf，`fallback_from=pdfplumber` |

差异不在行值，而在**覆盖范围**：pdfplumber 依赖边框/对齐，无边框时抽不出；pypdf 靠空白切列，能兜底但多栏论文可能切错。`auto` 路径先试 pdfplumber，失败自动降级，不整体失败。

## 记录
- 同一份带边框 PDF 两套实现结果一致；无需调阈值。
- 无边框 PDF 两套不一致（一套 unavailable、一套可读），已在 `ingest.py` 的 `engine`/`fallback_from` 字段记录，不静默混用。
