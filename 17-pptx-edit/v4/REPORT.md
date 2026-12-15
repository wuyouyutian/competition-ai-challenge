# v4 三受众验收报告

本地固定三案例 × 三受众 = 9 份 deck；命令：

```bash
python scripts/run_case.py --input examples --output ../v4-work/3x3 --dpi 300
```

## 主入口产物（9 份 deck）

| 案例 | 页数 | 受众目录 | deck | PDF | PNG |
|---|---:|---|---|---|---:|
| lab-7min | 6 | mentor | `lab-7min/mentor/deck.pptx` | `lab-7min/mentor/render/deck.pdf` | 6 |
| lab-7min | 6 | reviewer | `lab-7min/reviewer/deck.pptx` | `lab-7min/reviewer/render/deck.pdf` | 6 |
| lab-7min | 6 | peer | `lab-7min/peer/deck.pptx` | `lab-7min/peer/render/deck.pdf` | 6 |
| defense-12min | 9 | mentor | `defense-12min/mentor/deck.pptx` | `defense-12min/mentor/render/deck.pdf` | 9 |
| defense-12min | 9 | reviewer | `defense-12min/reviewer/deck.pptx` | `defense-12min/reviewer/render/deck.pdf` | 9 |
| defense-12min | 9 | peer | `defense-12min/peer/deck.pptx` | `defense-12min/peer/render/deck.pdf` | 9 |
| review-5min | 5 | mentor | `review-5min/mentor/deck.pptx` | `review-5min/mentor/render/deck.pdf` | 5 |
| review-5min | 5 | reviewer | `review-5min/reviewer/deck.pptx` | `review-5min/reviewer/render/deck.pdf` | 5 |
| review-5min | 5 | peer | `review-5min/peer/deck.pptx` | `review-5min/peer/render/deck.pdf` | 5 |

## 代表性页面主 claim 对照（lab-7min 第 3 页）

- **mentor**：方法可行性判断：流式结果显示，阻断组肿瘤内 CD11b+Gr-1+ 细胞比例由 28.4% 降至 17.1%，p=0.008；下一步先核对样本、对照与效应量，再决定是否进入下一轮实验。
- **reviewer**：结论强度判断：终点肿瘤重量在阻断组降低约 32%，p=0.021；结论是否成立取决于证据缺口、统计显著性与临床可行性。
- **peer**：机制与复现判断：第一批实验中，抗 IL-6R 组第 14 天肿瘤体积为 420±85 mm³，IgG 组为 680±120 mm³，p=0.012；机制解释需与通路、对照和重复实验相互验证。

全部 20 页三受众 claim 均在各自 `storyboard.json` 中；`visible_audit.json` 记录每页 `distinct=3`。

## 可见版式与字号

| 受众 | 标题字号 | 正文字号 | 实际字号（60 页） | 正文框 (EMU) | 图片占位 (EMU) | 字号降级 |
|---|---:|---:|---|---|---|---:|
| mentor | 28pt | 18pt | 18pt | 838200,1825625,10515600,3100000 | 6800000,5000000,4400000,1300000 | 0 |
| reviewer | 32pt | 20pt | 20pt | 838200,1825625,10515600,2700000 | 838200,4600000,5200000,1600000 | 0 |
| peer | 30pt | 19pt | 19pt | 838200,1825625,6800000,3300000 | 7700000,1900000,4200000,3600000 | 0 |

60/60 页全部无字号降级；三受众标题字号 28/32/30、正文字号 18/20/19，正文框和图片占位几何均不同。

## 三受众逐页 PNG/PDF diff

下表是每页三对受众的 PNG 变化像素数；所有 20 页、三对均为全页变化。PDF 每页文本也 20/20 不同，PDF 字节两两不同。

| 案例 | 页 | mentor-reviewer px | mentor-peer px | reviewer-peer px | PDF 文本变化页 |
|---|---:|---:|---:|---:|---|
| lab-7min | 1 | 612,441 | 591,108 | 577,060 | 6/6 |
| lab-7min | 2 | 667,107 | 543,853 | 611,862 | 6/6 |
| lab-7min | 3 | 1,010,157 | 1,183,403 | 1,256,710 | 6/6 |
| lab-7min | 4 | 594,844 | 598,496 | 628,498 | 6/6 |
| lab-7min | 5 | 577,000 | 538,393 | 619,736 | 6/6 |
| lab-7min | 6 | 632,497 | 502,584 | 630,457 | 6/6 |
| defense-12min | 1 | 686,444 | 619,986 | 677,087 | 9/9 |
| defense-12min | 2 | 574,267 | 580,836 | 618,836 | 9/9 |
| defense-12min | 3 | 574,267 | 580,836 | 618,836 | 9/9 |
| defense-12min | 4 | 1,103,484 | 1,216,581 | 1,263,980 | 9/9 |
| defense-12min | 5 | 688,171 | 641,527 | 636,625 | 9/9 |
| defense-12min | 6 | 688,171 | 641,527 | 636,625 | 9/9 |
| defense-12min | 7 | 688,171 | 641,527 | 636,625 | 9/9 |
| defense-12min | 8 | 605,456 | 555,550 | 654,240 | 9/9 |
| defense-12min | 9 | 688,700 | 639,291 | 694,375 | 9/9 |
| review-5min | 1 | 730,870 | 656,306 | 752,467 | 5/5 |
| review-5min | 2 | 540,377 | 573,089 | 558,425 | 5/5 |
| review-5min | 3 | 1,092,332 | 1,136,523 | 1,232,493 | 5/5 |
| review-5min | 4 | 586,193 | 513,433 | 577,940 | 5/5 |
| review-5min | 5 | 732,730 | 689,451 | 748,001 | 5/5 |

合计 PNG 变化像素：mentor-reviewer 14,073,679；mentor-peer 13,644,300；reviewer-peer 14,630,878。

## 页序、负控、跨进程

- 页序：`defense-12min` 为 `question → method → method → result ×4 → boundary → conclusion`，与 v2 一致，`page_order_audit=PASS`。
- 负控三条：`delete_support_source_sentence` = FAIL（捕获）；`three_audience_decks_identical` = FAIL（捕获）；`v2_page_order_mismatch` = FAIL（捕获）。三条均按预期 FAIL。
- 跨进程：两个干净目录独立运行完整 3×3，27 个 deck/PDF/PNG 检查全部字节一致。
- 语言/术语：`language=en` 三受众 `translated_source`；术语锁 PASS，删术语负控 FAIL。

完整机器可读结果在 `v4-work/3x3/*/visible_audit.json`、`page_order_audit.json`、各受众 `build_meta.json`、`tests/*_report.json`。