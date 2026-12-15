# v5 验收报告（本地实测，未提交）

日期：2026-12-15。对象：`skill-98e5a474-v5`。v4 目录保持未改动；本报告数字全部来自本机最终代码运行，未引用平台未提供字段。

## 1. 总结果

最终 `bash tests/run_test.sh` 退出码 0，输出 `UNIFIED CHECK PASS` / `TEST PASS`。

| 套件 | 断言数 | 结果 |
|---|---:|---|
| v4 语义/布局/负例/导出回归（`check_spec.py` 等 7 个脚本） | 45 + 43 + 7 + 2 + 13 + 28 + 14 = **152** | 全部 PASS |
| v5 P1 负例与正例（`tests/check_v5_negatives.py`） | **32** | 全部 PASS |
| v5 P2/P3（`tests/check_v5_hard.py`） | **67** | 全部 PASS |

`tests/check.py` 固定门禁列出每个材料必须出现的 check ID 集合，要求正例 `pass > 0`、`fail == 0`，图表正例 `overlap`/`text_overflow` 不得出现“跳过”，并静态检查 `scripts/*.py` 不存在 `or True` / `assert True` 恒真占位。

三份示例正例对比：v4 为 31 / 31 / 36 项通过，v5 为 45 / 45 / 54 项通过，均 0 WARN / 0 FAIL。v5 新增项覆盖渲染闭包、来源绑定、独立几何、真实图例、图表排版实测与 P2/P3 编辑契约。

## 2. 每个 P1 check ID 的前后数字

数字为三份示例（workorder / caption / chart）中 `通过/告警/失败/缺省` 的个数；“缺省”表示该材料类型不发出该检查（如机制图没有 `cell_quote_binding`，柱图示例没有热图 `colorbar_domain`）。

| check ID | v4（三示例） | v5（三示例） |
|---|---|---|
| entity_render | 0/0/0/3 | 3/0/0/0 |
| entity_label_render | 0/0/0/3 | 3/0/0/0 |
| entity_type_render | 0/0/0/3 | 2/0/0/1 |
| relation_render | 0/0/0/3 | 3/0/0/0 |
| group_render | 0/0/0/3 | 3/0/0/0 |
| legend_render | 0/0/0/3 | 3/0/0/0 |
| legend_label_render | 0/0/0/3 | 3/0/0/0 |
| semantic_attrs | 0/0/0/3 | 3/0/0/0 |
| legend_dual_claim | 0/0/0/3 | 3/0/0/0 |
| source_binding | 0/0/0/3 | 3/0/0/0 |
| relation_source_binding | 0/0/0/3 | 3/0/0/0 |
| group_source_binding | 0/0/0/3 | 3/0/0/0 |
| legend_source_binding | 0/0/0/3 | 3/0/0/0 |
| cell_quote_binding | 0/0/0/3 | 1/0/0/2 |
| value_source_binding | 0/0/0/3 | 1/0/0/2 |
| axis_source_binding | 0/0/0/3 | 3/0/0/0 |
| type_evidence | 3/0/0/0 | 3/0/0/0 |
| data_geometry | 1/0/0/2 | 1/0/0/2 |
| axis_ticks | 0/0/0/3 | 1/0/0/2 |
| x_axis_ticks | 0/0/0/3 | 1/0/0/2 |
| colorbar_domain | 0/0/0/3 | 0/0/0/3 |
| axis_render | 0/0/0/3 | 1/0/0/2 |
| legend_present | 3/0/0/0 | 3/0/0/0 |
| legend_unique_color | 3/0/0/0 | 3/0/0/0 |
| legend_data_mapping | 0/0/0/3 | 3/0/0/0 |
| legend_color_used | 3/0/0/0 | 3/0/0/0 |
| legend_marker_match | 0/0/0/3 | 3/0/0/0 |
| legend_category_match | 1/0/0/2 | 1/0/0/2 |
| canvas_forbidden | 0/0/0/3 | 3/0/0/0 |
| overlap | 3/0/0/0 | 3/0/0/0 |
| text_overflow | 3/0/0/0 | 3/0/0/0 |

补充：`colorbar_domain` 在 3 个随包示例中不适用，但在 v5 热图 fixture 正例中已实测通过（`tests/check_v5_negatives.py` 的“heat colorbar_domain pass”）。v4 的 `overlap`/`text_overflow` 在 chart 示例报告里写的是“跳过重叠检查 / 跳过框内溢出检查”；v5 同一 chart 示例报告为“21 个图表文字元素无重叠（SVG 实测） / 21 个图表文字 bbox 均在画布内”。

## 3. P1 负例清单与结果

`tests/check_v5_negatives.py` 共 32 项，包括 3 个正例基线（required IDs、pass>0、0 FAIL、无跳过）与下列负例；要求每个负例至少命中指定 check ID，并验证正例 pass>0。

| 负例操作 | 实际拒绝的指定 check ID | 结果 |
|---|---|---|
| 删除实体 E1 | `entity_render` | PASS |
| 删除关系 R1 | `relation_render` | PASS |
| 删除柱（对照） | `data_geometry` | PASS |
| 将 bar 的 `data-source` 改为错误行 | `value_source_binding` | PASS |
| 将实体 `data-source` 伪装为 `canvas` | `canvas_forbidden` | PASS |
| 令 `cell.value` 与 `source.quote` 不一致 | `cell_quote_binding`（并触发 `cell_trace`/`value_trace`） | PASS |
| 篡改柱高 | `data_geometry` | PASS |
| 篡改折线点 `cy` | `data_geometry` | PASS |
| 篡改热图格 `fill` | `data_geometry` | PASS |
| 注入不一致的 `legend_by_*` 伪造双图例 | `legend_dual_claim` | PASS |
| 删除图例标记 | `legend_render` / `legend_color_used` | PASS |
| 令实体标签超长溢出 | `text_overflow` | PASS |
| 篡改类型证据 span | `type_evidence` / `source_binding` | PASS |
| 折线内联材料正例 | 0 FAIL；`legend_source_binding` pass | PASS |
| 热图内联材料正例 | 0 FAIL；`legend_source_binding`、`colorbar_domain` pass | PASS |

另有旧有 D2 负例继续通过：交换 from/to、交换图例颜色、9 字节假 PDF、列错位、删除 span、折线/热图数据变化改变几何。

## 4. 跨进程全哈希（同一案例，两独立进程/两干净目录）

`tests/check_v5_hard.py` 用两个子进程分别运行 `case_runner.py`，比较完整 SHA-256；PDF 先规范化 `CreationDate`/`ModDate`/`ID` 后计算。以下为最终运行的实测值（两进程逐项完全相同）：

| 材料 | 产物 | SHA-256 |
|---|---|---|
| workorder | spec.json | `cbcf80ac2e737314787a5434b8791b7c491424be0d9b656009b822c5e0d25423` |
| workorder | figure.svg | `59ba5231579432af7bf71d9d22f1b9908370b20564f2a538183d6f48a1ba7a3c` |
| workorder | figure.png | `a1daf3bbe14c4df82d1d9be01beb8be73f2ffa4dceb50c2bd4ba0c457a7cfc38` |
| workorder | figure.pdf（规范化） | `6a482f181a21bb3f4744debca4c0c3d72ac56bd8ffcc45ebb9f6ed0d29065c5a` |
| caption | spec.json | `c877b9380adf62807ccac3f7dd3631b3ad9ff4f0d0a3338208b5844ee1f6f847` |
| caption | figure.svg | `55d51dc8cb98233714a7502aa9f6a185d9c522016d220a0ded8b5cf875e352c4` |
| caption | figure.png | `5be63503da09b8ddde795d4ed3cdd39ddca676fc16a0b919c2c80bb120625b76` |
| caption | figure.pdf（规范化） | `f3cf3f99bf5854efefc30bdda164170bb5d24b3f1a32e5177cc3b774c7bade02` |
| chart | spec.json | `4533ec74ae5ae872b581149c407dc8faf934800b1a4059e9e07cd207ce87402b` |
| chart | figure.svg | `f63def97817e4d631fcfc1685a8e5465eca8bc74dbe745dfcd9c500db5a4a3aa` |
| chart | figure.png | `69a368cbd9e17da144a02c6476a2c071df07f6edbca35e37fd34a8c1b804d8c8` |
| chart | figure.pdf（规范化） | `29648a61f5dd35997cdc8cd4482f5cc854ac902ca8dbf1dd95d5f278290dbff0` |

## 5. 编辑重导出 diff

`edit_runner.py` 修改材料源文本、重建 spec span，再重导出；标签编辑只改目标文字并同步语义 source 属性，数据编辑重算图表。以下为最终运行结果（均 `run_status=success`、0 FAIL）：

| 案例 / 编辑 | 目标变化 | 未编辑元素 | PDF 文本层 | PNG 像素差异（基线→编辑） |
|---|---|---|---|---|
| workorder：E2 label `EGFR` → `EGFR1` | 目标 entity-label 文本变化 | 其他实体图元/标签一致（排除来源属性） | 含 `EGFR1` | 1559 px，bbox `(521,350)-(622,376)`，限定在目标标签区域 |
| caption：E3 label `PI3K` → `PI3K1` | 目标 entity-label 文本变化 | 其他实体图元/标签一致 | 含 `PI3K1` | 1350 px，bbox `(1265,350)-(1354,376)`，限定在目标标签区域 |
| chart：row 0 `相对表达量` `12.4` → `13.0` | 对照柱高/值标签变化 | 其余柱及值标签几何/文本一致 | 含 `13` | 2631 px，bbox `(343,874)-(472,925)`，限定在目标柱+值标签区域 |

编辑结果均写入 `version`（`5.0`）、`change_records`、`manual_confirmation`、`artifact_hashes`，并产出 `edit_report.json`。

## 6. 3 材料 × 生成/编辑/负例矩阵

`tests/check_v5_hard.py` 的小矩阵 9 个格子全部 PASS：workorder / caption / chart 各自 generation（0 FAIL 且 pass>0）、edit（目标变更且重导出通过）、negative（分别命中 `entity_render` / `relation_render` / `data_geometry`）。

## 7. 已删除/替换的假检查

- v4 `legend_dual` 仅判断 `legend_by_category` 与 `legend_by_series` 非空；v5 删除该检查，改为 `legend_dual_claim`：若双字段存在，必须逐项等于实际渲染 `legend`，分组柱图省略双字段；伪造或不一致直接 FAIL。
- v4 `legend_by_category_unique` / `legend_by_series_unique` 只查列表颜色重复；v5 取消仅列表检查，改为真实图例标记/标签渲染闭包 + 来源绑定 + 实际图元颜色/计数/标记逐项核对（`legend_render`、`legend_label_render`、`legend_source_binding`、`legend_data_mapping`、`legend_color_used`、`legend_marker_match`）。
- v4 图表 `overlap` / `text_overflow` 直接 `ok("...跳过...")`；v5 对图表全部 text 元素做真实 bbox 重叠与画布边界检测。
- v4 `check_data_geometry` 只核对 `data-value` 与表值数量、颜色等（其注释明确“不是重算坐标”）；v5 从 SVG 轴刻度独立拟合线性比例，重算柱 y/height、折线 cx/cy、热图格位置/颜色与色条端点/domain 标签，并新增 `axis_ticks`、`x_axis_ticks`、`colorbar_domain`、`axis_render`。
- v4 `check_annotations` 只检查 spec 字段/图注存在；v5 新增 `axis_render`、`caption_render`，实际核对 SVG 轴标题/单位/图注文本，并核对轴来源 span。
- v4 `data_source` 主要检查 `L<n>` 格式/越界；v5 增加 `canvas_forbidden`、逐对象精确 `data-source`+`data-span` 来源绑定（`source_binding`、`relation_source_binding`、`group_source_binding`、`legend_source_binding`、`cell_quote_binding`、`value_source_binding`、`type_evidence`）。
- v4 verifier 对缺失图例项在部分分支只产生非 FAIL 语义；v5 缺图例键/缺 marker 直接 FAIL，且旧 D2 交换图例颜色仍命中 `legend_color_used`。
- v4 的 152 项回归检查保留并通过；v5 未引入 `or True`、`assert True` 或新跳过占位。

## 8. P3 状态与当前阻塞

- 生成三份示例与编辑结果的 `result.json` 均含 `version="5.0"`、`change_records`、`manual_confirmation`、`artifact_hashes`；`manual_confirmation` 生成时默认 `required=false, confirmed=false`，编辑后 `required=true, confirmed=false`。
- `GITHUB_URL.txt` 已指向 `.../11-figure-01-scientific-schematic/v5`。
- **未完成的外部条件**：v5 目录尚未上传 GitHub；匿名请求 v4 `SKILL.md` 为 HTTP 200，而 v5 路径当前为 HTTP 404。按“不提交”的要求未进行任何发布/提交操作；需上传后复核匿名访问。
- 未生成 v5 提交包/zip，未执行提交。

## 9. 复跑命令

```bash
cd skill-98e5a474-v5
bash tests/run_test.sh
# 等价单跑：
python tests/check.py
python tests/check_v5_negatives.py
python tests/check_v5_hard.py
```
