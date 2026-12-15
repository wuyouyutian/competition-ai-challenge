# 实验装置与故障诊断 v3 说明

## v3 三块增量

1. **故障诊断层**：在 v2 的步骤/阶段/装置基础之上新增 `faults / symptoms / causes / checks / actions`。支持文本段与结构化字段；每条记录都有 line+完整 quote、`explicit/inferred`、`uncertainty`，并指向 `entity:port`；输出可编辑 `diagnosis.svg/pdf/png` 与 `result.json` 计数。
2. **严格 line+quote 闭环**：所有步骤边、阶段、实体、连接、故障记录必须满足 `1 <= line <= lines`、`quote in lines[line-1]`、`source_hash=sha256(quote)`；保留完整 `relation_quote`/阶段原文块。删除 `edge_inferred_visible` 与 `direction_visible` 的固定 `True`，分别检查实际 SVG 虚线和连接 `data-direction`/marker。
3. **复现硬闭环**：`tests/v3_hard_verify.py` 做两进程两目录哈希（规范化 PDF metadata）、改一个实体标签后的 SVG/PDF/PNG 同步变化、以及 7 条严格负控（错行号、quote 不在本行、悬空端点、不存在端口、缺失依赖、推断边不可见、方向错误）。

## 本机实测数字

| 项目 | 结果 |
|---|---|
| 故障诊断五类 | faults=1，symptoms=2，causes=2，checks=2，actions=2 |
| 端口定位 | 9/9 条全部定位到已声明实体端口 |
| 严格 line+quote | fault 14/14 + linear 9/9 + stages 3/3 = 26/26 |
| 改标签重导出 | SVG/PDF/PNG 3/3 同步变化（PNG 1,921,904 像素变化） |
| 跨进程哈希 | 9/9 文件一致（2 个案例，PDF 已固定 metadata） |
| 严格负控 | 7/7 捕获 |
| v2 导出实测 | `aplus_e2e.py` 7/7 案例通过，未退化 |

## 诚实边界

- 装置图仍是端口关系图，不做空间装配/端口几何对齐/局部放大；
- 故障诊断的材料格式只覆盖已写出的名称/现象/原因/检查/处理条目；未写出的条目不补造；
- 文本材料没有结构化诊断段时，返回 `detected=false`，不凭空生成故障链；
- v3 尚未提交。
