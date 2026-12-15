# 图形摘要 v3 改动与验收摘要

## 改前（v2）→ 改后（v3）

| 判据 | v2 | v3 |
|---|---|---|
| 来源闭环 | 4 份材料 34 实体 / 11 关系 / 8 数值逐项 `line+quote`；固定领域后缀词表与固定中文角色词；无候选账本；无 `source_hash` | 通用中英文候选抽取；4 份材料 31 实体 / 11 关系 / 8 数值；`candidates` 账本记录未绑定候选并进入 `missing`；64/64 个 source/evidence 带正确的 `sha256(quote)`；6/6 漏抽召回负控被捕获 |
| 图稿结构 | 四栏文字卡片：实体是面板中的文字行，关系是底部文字标签，只有 P1→P4 面板箭头 | 实体节点（`data-entity-node`/`data-entity-id`/`data-source`）、有向关系箭头（`data-relation-arrow`/`data-relation-type`/`data-direction`/`data-source`）、数值编码条（`data-value`/`data-value-encoding`）与图例；保留六层 `<text>` 编辑源 |
| 稳定复现 | 4 份 × 2 进程 × 4 文件完整 SHA-256；7/7 旧负控；改标签重导出 | 保留全部旧闭环；4 份 × 2 进程 × 4 文件仍一致；7/7 旧负控不退化；改标签 PNG 变更 1089 像素，`pdf_mode=vector` |
| 校验 | 26 项 | 26 项旧校验 + `source_hash_valid` + `source_recall_complete` = 28 项；4 份均 28/28；旧 26 项 104/104 |

## 验收命令

```bash
python tests/autotest.py       # 3 份解析 truth
python tests/coverage.py       # 4 份解析覆盖，含中文实体/多分句/无标签
python tests/determinism.py    # 同进程 SVG 两次
python tests/e2e.py            # 跨进程 4 文件完整哈希
python tests/check.py          # 28 项检查与关键能力门
python tests/negative_ga.py    # 7 条旧负控必须 FAIL
python tests/edit_test.py      # 改标签重导出三件同步
python tests/recall_negative.py # 6 条漏抽召回负控必须 FAIL
python tests/v3_graph_bind.py  # 真图绑定与旧 26 项回归
```

## 原始结果

- `tests/check.md` / `tests/check_report.json`：4 份均 28 pass / 0 fail / 0 缺关键能力；旧 26 项合计 104/104。
- `tests/recall_negative.md` / `tests/recall_report.json`：6/6 被捕获，均失败于 `source_recall_complete`。
- `tests/graph_bind.md` / `tests/graph_bind_report.json`：节点 31/31、关系箭头 10/10、数值条 6/6、旧 26 项 104/104。
- `tests/e2e.md` / `tests/e2e_report.json`：4 份 `panel_map.json`、SVG、PNG、PDF 完整哈希一致。
- `tests/negative_ga.md` / `tests/negative_ga_report.json`：7/7 旧负控被捕获。
- `tests/edit_test.md` / `tests/edit_test_report.json`：SVG/PDF/PNG 均变化，PNG 变更 1089 像素，PDF 为 `vector`。
- `tests/coverage.md` / `tests/coverage_report.json`：4 份解析覆盖 PASS。

只声明跨进程，不声称跨机器；材料为自造回归 fixture，不代表组织方隐藏评测分数。
