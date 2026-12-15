# SUBMISSION

## 基线

v4 基线对应已有仓库目录，2026-12-15 本地记录的质量分为 74/100（attempt `161977`，`harbor_score=74`、`harbor_reward=0.74`；不包含 GitHub 加分字段）。本包是 v5 实现，**尚未提交，也未上传 v5 目录到 GitHub**；不声称 v5 已达到任何平台分数。

## 当前实现（v5）

- 生成入口：`scripts/case_runner.py`：`parse_material.py` → `semantic_spec.py` → `layout_plan.py`/`scene.py`/`build_svg.py` → `export_assets.py` → `verify_figure.py`/`independent_verify.py`。
- 编辑入口：`scripts/edit_runner.py`：修改材料源文本，重建 spec span；标签编辑在既有 SVG DOM 上只改目标文本并同步语义 source 属性，数据编辑重算受影响图表；重导出 SVG/PNG/PDF 并跑同一独立 verifier。
- 独立 verifier：`scripts/independent_verify.py`，不导入生成器模块；新增语义渲染闭包、逐项来源绑定、独立轴刻度/几何、真实图例颜色/计数/标记、canvas 禁用、图表 `overlap`/`text_overflow`。
- 结果契约：`result.json` 含 `version="5.0"`、`change_records`、`manual_confirmation`、`artifact_hashes`；编辑结果另写 `edit_report.json`。
- 固定门禁：`tests/check.py` 内含固定 check ID 清单，要求正例 `pass > 0`、0 FAIL、图表 `overlap`/`text_overflow` 不得跳过，禁止 `or True`/`assert True` 占位，并运行全部旧/新套件。

## 验证结果

- 旧有回归：45 + 43 + 7 + 2 + 13 + 28 + 14 = **152 项全部通过**。
- v5 P1 负例：**32 项全部通过**（每项验证指定 FAIL ID；见 `tests/check_v5_negatives.py`）。
- v5 P2/P3：**67 项全部通过**（跨进程 hash、PDF 元数据规范化、标签/数据编辑元素与像素 diff、矩阵、结果字段；见 `tests/check_v5_hard.py`）。
- 统一入口：`bash tests/run_test.sh` 最终输出 `UNIFIED CHECK PASS` / `TEST PASS`。

## 明确限制

- v5 的 `GITHUB_URL.txt` 已指向仓库 `.../v5`，但 v5 目录尚未上传；匿名访问当前返回 404，需发布后复核（v4 目录匿名访问 200）。
- 仅做源文本保持式标签/数据编辑，不把 SVG 自由改形或任意重排作为已完成能力；数据编辑若改变 y 轴域，会按新 domain 重算轴与其余柱高。
- 不声称所有材料类型都已覆盖；图片材料仍只记 `image_material`，不做 OCR。
- 不做 EPS/TIFF 导出扩展。

## 复跑

```bash
cd skill-98e5a474-v5
bash tests/run_test.sh
```

单跑：

```bash
python tests/check.py
python tests/check_v5_negatives.py
python tests/check_v5_hard.py
```
