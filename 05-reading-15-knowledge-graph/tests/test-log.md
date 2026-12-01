# 实测记录

记录日期：2026-12-01。输入为包内合成语料，非平台正式案例。

## 本轮改了什么

之前这条链路要求执行模型先手写 `work/graph_input.json` 才能往下走，没有模型介入时脚本只能停在候选阶段；也没有 `case.json` 入口与 `environment/resources.yaml`，平台上跑一次拿不到完整产物。

| 位置 | 改动 | 为什么 |
|---|---|---|
| `scripts/auto_graph.py`（新增） | 候选 → `graph_input`：谓词映射到 14 类关系、形态规则判实体类型、主宾清洗、缩写↔全称别名配对、丢弃记录 | 让「没有模型也能出图」，且每条边可回原文核对 |
| `scripts/run_case.py`（新增） | 读 `case.json` 一条命令跑七步并写 `result.json`（含 `case_id` 与契约回填） | 平台按固定案例跑，需要确定的入口与产物位置 |
| `scripts/validate_graph.py` | 加 `--json` | 结果信封要引用 fail/warn 计数，原来只能从 Markdown 里抠 |
| `scripts/make_result.py` | 加 `--case` / `--contract-values` | 平台要求 `case_id` 与 `output_contract` 原样出现、契约字段逐个回填 |
| `environment/resources.yaml`（新增） | 登记入口、bundled 清单、产物与限制 | 题面明确要求该文件作为资源入口 |
| `examples/case.json`（新增） | 示意案例清单 | 没有 manifest 就无法走一键入口 |
| `tests/check_graph.py`、`tests/run_test.sh`（新增） | 红线测试 + 全链路自检 | 这一题原来没有任何测试脚本 |

## 实测结果

```bash
bash tests/run_test.sh
```

| 环节 | 结果 |
|---|---|
| 分步链路 | 节点 6 / 边 2 / 校验 **0 FAIL** / 查询命中 2/3 |
| 一键入口 | `case_id=example-kg-01`、契约 6 项全填、证据 8 条、状态 `partial` |
| `check_graph.py` | **17/17** |
| 重复运行 | 两次节点/边/状态一致（6 / 2 / partial） |

## 修掉的四处问题（都是跑出来才发现的）

| # | 现象 | 根因 | 修法 |
|---|---|---|---|
| 1 | 查询命中 0/3 | 判定用了 `results` 字段，脚本实际用 `found` | 改判定 |
| 2 | 查 `LDED` 查不到名为 `laser directed energy deposition` 的节点 | 没有别名 | 从原文抽「全称 (缩写)」，双向建映射写进 `aliases` |
| 3 | 别名一个都没抽到 | 正则要求全称首字母大写，而原文是 "via laser directed energy deposition (LDED)"；放松后又把 "was fabricated via" 一起吃进去 | 不卡大小写 + 逐词剥掉谓语/介词 |
| 4 | `VED` 被判成「材料」、`AlCoCrFeNi2.1` 被判成「概念」 | 化学式判定只看形态，没校验元素；小数计量不匹配 | 校验元素表、把 `Ni2.1` 折成 `Ni2` 再判；全大写缩写落「概念」不硬猜 |

## 已知限制

- 谓词映射只覆盖 schema 的 14 类与常见英文/中文说法；断言句里的隐含因果抽不出来，会进 `dropped`。
- 实体类型按形态与词表判，判不准落「概念」，需人工或模型修正。
- 查询是名称精确匹配（含 aliases），不做模糊与跨语言：示例第 3 条查询（`LDED → 腐蚀电流密度`）因图里存的是英文实体名而未命中，如实记 `query_miss`。
- 跨篇同名术语不自动合并，需模型给 `merged_from` + `merge_basis`。
- 示例语料只有 5 段，规模小；真实两篇论文会产出更多候选，`dropped` 也会更多，需人工过一遍。
