# 端到端确定性（两次独立进程，完整 SHA-256）

比较文件：panel_map.json、SVG、PNG、PDF；只声明跨进程，不声称跨机器。

| 材料 | 通过 | FAIL | 四文件哈希一致 | 缩放 |
|---|---|---|---|---|
| full | 28 | 0 | 是 | 1.0 |
| missing_conclusion | 28 | 0 | 是 | 1.0 |
| ambiguous_unit | 28 | 0 | 是 | 1.0 |
| mixed_unlabeled | 28 | 0 | 是 | 1.0 |

结论：**PASS**
