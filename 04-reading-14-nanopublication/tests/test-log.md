# 自检与验证记录

记录本包在 **2026-11-30 UTC** 当前环境实际跑过的检查。所有数据均为合成素材，用于验证运行时行为，不代表真实论文或平台测评结果。

## 一、完整自检

实际命令：

```bash
python -m py_compile scripts/nanopub.py selftest.py
python selftest.py
```

结果：退出码 **0**，**35 / 35 项通过**。相较上一轮，除原有检查外，新增/调整的运行时行为检查包括：

- paper-only 无 `note.md` 时，分号连接的独立小句拆成两条 PASS 断言；
- **共享主语复合谓词**（`X verb1 obj1 and verb2 obj2`）拆成两条、补回共享主语，两条 SPO 方向均正确，不再整体退为 `claims`；
- **被动句反转**：`X is increased/reduced by Y`（Y 为实体）反转为 `Y increases/decreases X`，`relationSource=passive-reversed`；
- **被动仍 fail-closed 的边界**：`by 50%`、`by annealing` 等数量/方法不反转，仍 `fallback-passive`；
- 单一干净子句标记为 `single-atomic`、不再误标"需复核"；复合谓词拆不开时才保留整句并 `reviewRequired`；
- 否定、比较、条件、情态仍 `fallback-negated / fallback-comparative / fallback-conditional / fallback-modal`；
- `associated with` 只生成 `correlates`，否定相关不会误判为正相关；
- 报道句剥出 `reportedBy=The study`，再解析内层命题；
- 否定句 `confidence.score=1.0` 只表示证据匹配，SPO 独立标为 `claims/reviewRequired`；
- 规范化空白命中恢复真实偏移；仅句点、无有效证据段的引文运行时 FAIL，合并 TriG 为空。

自检还实际创建并运行了一个带 DOI 的 `case.json`：退出码 0，`case_id`、DOI、`trig` 与 `count` 契约回填均通过。

## 二、paper-only `case.json` 端到端

输入固定在 `tests/case-paper-only/case.json` 与 `tests/case-paper-only/pages.txt`，没有 `note.md`。实际命令：

```bash
python scripts/nanopub.py --case tests/case-paper-only/case.json -o /tmp/np-final
```

结果：退出码 **0**，**5 条**证据全部 PASS，输出 **5 个** nanopublication；状态 `success`，`review_count=0`，`human_takeover` 为空。

五条断言的实际拆解：

| # | 原子性 | 主体 | 关系 | 客体 |
|---|---|---|---|---|
| 1 | split-clause | Alloy alpha | increases | electrical conductivity |
| 2 | split-clause | Alloy beta | decreases | open porosity |
| 3 | split-shared-subject | Alloy gamma | increases | hardness |
| 4 | split-shared-subject | Alloy gamma | decreases | ductility |
| 5 | single-atomic（被动反转） | alloy delta | increases | Conductivity（condition=annealing） |

上一轮同输入为 4 条、其中复合谓词与被动句均退为 `claims`（空主体、`review_count=2`）；本轮二者分别拆成两条、反转为主动三元组，结构化产出不再流失。

## 三、异常与限制（本次实际观察）

1. 引文查无和页码越界仍判 FAIL，只给 PASS 条目生成 TriG。
2. 无有效连续证据段的引文判 FAIL，不会仅靠标点通过核对。
3. 当前环境 **没有 rdflib**，本次未做第三方 TriG 解析；只执行脚本内建四图检查与图数量/括号/字段断言，不能声称已通过 rdflib。
4. 本次没有运行真实 PDF，也未验证扫描件、双栏排版、公式或 OCR 噪声；paper-only 端到端使用分页文本输入。
5. SPO 与子句拆分仍是规则启发式，不是语义证明。被动反转仅在 `by + 实体` 时发生，`by + 数量/方法` 仍降级；`fallback*` 表示"不能安全给方向"，不表示原命题为假。
6. 未做 nanopub 签名或 trusty URI；输出仍是未签名草稿。
