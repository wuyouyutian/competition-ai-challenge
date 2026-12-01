# 文献知识图谱 Schema

## 1. 节点类型（node type）

| 类型 | 含义 | 示例 |
|---|---|---|
| `研究者` | 论文作者、课题组、研究机构人员 | Di et al.、K.U. Leuven 课题组 |
| `材料` | 合金、化合物、相、粉末、样品 | AlCoCrFeNi2.1、FCC 相、Cr 富集钝化膜 |
| `方法` | 制备、表征、计算、处理工艺 | LDED、XPS、相场模拟、Mott-Schottky |
| `任务` | 论文要解决的研究问题/目标 | 提高耐腐蚀性、探究微电偶腐蚀机理 |
| `指标` | 可数值化的参数 | 腐蚀电流密度、残余应力、体积能量密度 |
| `现象` | 物理/化学过程或机制 | 点蚀、晶粒细化、元素偏析、微电偶腐蚀 |
| `性能` | 可度量的性质 | 耐腐蚀性、硬度、点蚀抗力 |
| `结论` | 论文给出的判定/发现 | 「Nb 微合金化显著降低腐蚀电流密度」 |
| `概念` | 理论/模型术语 | 高熵效应、弥散界面、序参量 |
| `文献` | 被引文献或本文 | Di et al. 2026、Moelans et al. 2008 |
| `机构` | 大学/研究院所 | 哈尔滨工业大学、K.U. Leuven |
| `其他` | 无法归类时暂用 | — |

## 2. 关系类型（edge type）

| 类型 | 语义 | 例句模式 |
|---|---|---|
| `使用` | 方法/材料被用于研究或制备 | X was fabricated via Y |
| `表征` | 用某方法观测某对象 | X was characterized using Y |
| `导致` | 因果促进或抑制 | X led to / suppressed Y |
| `提升` | 改善性能/指标 | X enhanced / improved Y |
| `降低` | 削弱或恶化 | X reduced / deteriorated Y |
| `优于` | 一方在比较中胜出 | X outperformed Y |
| `支持` | 证据/结果支持某结论 | X supports Y |
| `矛盾` | 证据/结论相互冲突 | X contradicts Y |
| `关联` | 相关但非因果 | X is associated with Y |
| `组成` | 部分-整体、相组成 | X consists of Y |
| `测量` | 指标被方法测得 | X was evaluated by Y |
| `提出` | 研究者提出概念/方法/结论 | X proposed Y |
| `比较` | 对照关系 | compared with |
| `适用于` | 方法适用范围 | X applied to Y |

方向与语义必须一致：`A 提升 B` 表示 A → B；被动句「B was improved by A」仍写 A → B。

## 3. `graph_input.json` 格式

```json
{
  "title": "图谱标题（可含两篇）",
  "source": "corpus",
  "entities": [
    {
      "name": "激光定向能量沉积",
      "type": "方法",
      "aliases": ["LDED", "laser directed energy deposition"],
      "description": "用于制备 AlCoCrFeNi2.1 的增材制造工艺",
      "source_id": "doc1",
      "paragraph_id": "p0003",
      "quote": "原文短引：……",
      "merged_from": ["LDED", "laser directed energy deposition"],
      "merge_basis": "同一工艺的缩写与全称",
      "conflicts": []
    }
  ],
  "relations": [
    {
      "source": "激光定向能量沉积",
      "target": "显微组织细化",
      "type": "导致",
      "confidence": 0.9,
      "evidence": "LDED process significantly refined the eutectic lamellae",
      "source_id": "doc1",
      "paragraph_id": "p0003",
      "quote": "LDED process significantly refined the eutectic lamellae"
    }
  ]
}
```

## 4. 证据与来源定位（必填，位置是 JATS 段落 ID）

- **`source_id`**：该实体/关系来自哪一篇论文（与 `corpus-manifest.json` 一致）。
- **`paragraph_id`**：组织方 JATS 段落 ID。
- **`quote`**：支撑该节点/边的原文短引。

**注意：本包没有 PDF 页码，不得把自建「第 1 页」当作原 PDF 页码。** locator 一律用 `source_id` + `paragraph_id`，不是 `page`。

## 5. 跨篇合并与冲突（对得齐）

- **合并只凭证据，不凭猜测**：两个节点要合并成一个，必须有明确依据（同一缩写与全称、同一 DOI/样品、原文显式指代同一对象），并把依据写入 `merge_basis`，把被合并的原表述写入 `merged_from`。
- **同名不自动合并**：相同通用术语（如 "FCC phase"、"corrosion resistance"）在两篇论文中出现，**不代表同一物理样品、模型实例、数据集或实验条件**。没有依据就保持两个节点。
- **不得把不同论文的条件/样本/数值合成一个结论**：数值型指标节点必须按 `source_id` 分开，除非原文显式指向同一实例。
- **同篇的多种文件格式不算跨篇证据**：同一篇的 JSON 与 Markdown 只算一个来源。
- **必须合并的冲突/不同对象**：用 `conflicts` 列表记录「为何不能合并」，保留双方节点。

## 6. 质量要求

- 每条关系必须有原文依据，禁止凭常识补全；无原文证据的关系置信度不超过 0.5。
- 同概念不同写法合并为一个节点，用 `aliases` 记录，并在 `merge_basis` 说明依据。
- 优先保留「工艺参数 → 组织/应力 → 钝化膜 → 腐蚀性能」这类有向因果链，避免只堆孤立实体。
- 数值型指标节点在 `description` 中保留原文数值与单位，并按 `source_id` 区分。
