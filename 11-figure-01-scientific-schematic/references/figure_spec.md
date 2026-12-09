# spec.json 与 result.json 字段定义

## 一、spec.json（中间表示）

`parse_material.py` 产出，`build_svg.py` 消费。所有数值与文字只存在于这一份，SVG 不硬编码。

```json
{
  "figure_type": "mechanism | relations | chart",
  "title": "图 1 表皮生长因子信号通路示意",
  "lang": "zh | en",
  "canvas": { "width_mm": 180, "dpi": 300 },
  "entities": [
    {
      "id": "e1",
      "label": "EGFR",
      "type": "protein | pathway | factor | cell | process | other",
      "canonical": "EGFR",
      "alternatives": ["EGFR 受体", "表皮生长因子受体"],
      "source": "L3"
    }
  ],
  "relations": [
    {
      "from": "e1",
      "to": "e2",
      "rel": "activates | inhibits | contains | parallel | unknown",
      "direction_basis": "L3「EGFR 激活下游的 PI3K」",
      "source": "L3"
    }
  ],
  "metrics": [
    { "name": "点蚀电位", "value": 0.28, "unit": "V", "source": "L5" }
  ],
  "categories": ["0 h", "6 h", "12 h", "24 h"],
  "series": [{ "name": "A", "values": [1.2, 2.8, 3.1, 2.4] }],
  "legend_by_category": { "0 h": "#4C78A8", "6 h": "#F58518" },
  "legend_by_series": { "A": "#4C78A8", "B": "#E45756" },
  "missing": ["受体的细胞定位未在材料中说明"],
  "notes": ["关系类型 K48 泛素化不在词表内，标为 unknown"]
}
```

### 字段规则

| 字段 | 规则 |
|---|---|
| `figure_type` | `chart` 仅当材料含数值列；含关系词优先 `mechanism`；无关系只有实体对为 `relations` |
| `entities[].source` | `L<n>` 指向材料第 n 行（按行号，1 起）；同一实体多处出现取首次 |
| `relations[].rel` | 只认词表内的关系；表外一律 `unknown` 并写进 `notes`，不推测 |
| `relations[].direction_basis` | 必填。写明哪一句支持这个方向，等价于「凭什么箭头朝这边」 |
| `metrics[].value` / `unit` | 从原文原样取；单位不换算、不改写 |
| `legend_*` | 类别/系列 → 颜色，颜色集合必须与 SVG 实际描边颜色一致 |
| `missing` | 材料里该有但没有的信息，逐条写清缺什么 |

## 二、result.json（提交结果）

```json
{
  "case_id": "case-1",
  "input": { "name": "workorder_relation.txt", "sha256": "…" },
  "figure_type": "mechanism",
  "artifacts": {
    "svg": "figure.svg",
    "png": "figure.png",
    "pdf": "figure.pdf",
    "report": "verify_report.md"
  },
  "export": {
    "png_px": [2126, 1417],
    "png_dpi": 300,
    "pdf_mode": "vector | raster",
    "renderer": "cairosvg | pil",
    "font": "Noto Sans CJK SC"
  },
  "counts": { "entities": 6, "relations": 5, "metrics": 3, "categories": 4 },
  "evidence": [
    { "claim": "EGFR 激活 PI3K", "locator": { "line": 3, "field": "relation" } }
  ],
  "checks": { "FAIL": 0, "WARN": 0 },
  "run_status": "success | partial | undetermined",
  "notes": ["..."],
  "missing": ["..."]
}
```

### 状态口径

| 状态 | 条件 |
|---|---|
| `success` | 图已生成、校验 0 FAIL、三件产物齐全 |
| `partial` | 有 WARN、或 PDF 退化为位图、或部分字段 missing 但不影响出图 |
| `undetermined` | 材料读不出、无可识别实体与数据、或校验有 FAIL 且无法自动修复 |

## 三、evidence 与 locator

`locator` 至少含一个定位：`line`（行号）、`offset`（字符偏移）、`table`+`row`（表格行）、
`page`（PDF 页码）。没有定位的证据不算证据。

## 四、目录约定

```
/input/case.json            案例入口（键名容错）
/input/<材料文件>            文本 / CSV / PDF
/app/output/figure.svg      分层源文件
/app/output/figure.png      ≥300 dpi
/app/output/figure.pdf      矢量优先
/app/output/verify_report.md
/app/output/result.json
/app/work/spec.json         中间表示（便于复核与重跑）
```
