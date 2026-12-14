# SUBMISSION

## 门 4：明确选 B

本作品**不回填** 71.33 那版。

- v3 基线：提交包 `submit-v3-98e5a474`，对应仓库 `6584c0e` 下的 `v3/` 内容；这是可复现的基线。
- 71.33 版本：本地快照 `submit-98e5a474`，没有可对应的准确 Git commit；其脚本尺寸与 `fe375b5`/`6584c0e` 都不一致，`SKILL.md` 哈希又与 v3 相同。它是混合快照，无法在不伪造 commit 的情况下复现 71.33。
- 因此本作品以 v3 为基线继续修改；不声称当前工作复现 71.33，也不把 `submit-98e5a474` 的评分回填到任何 Git 链接。

## 当前实现

- 生成：`parse_material.py` → `layout_plan.py` + `scene.py` → `export_assets.py`。
- 验证：`independent_verify.py`，不导入生成器模块；`verify_figure.py` 只是兼容入口。
- 自适应画布：机制图按标题/图例/图注与实体栈高度计算 `viewBox` 高度；chart 保持能填满的 1200×800。
- 证据与测试：`tests/run_test.sh` 覆盖正例、独立 verifier 负例、门 1 bbox、折线/热图几何与真实 PDF/PNG 导出检查。

## 不声称

- 不声称当前包已达到任何平台分数。
- 不声称 71.33 可复现；它已被明确放弃。
- 不声称所有材料类型都已覆盖；图片材料仍只记 `image_material`，不做 OCR。

## 复跑

```bash
cd skill-98e5a474-v4
bash tests/run_test.sh
python tests/check_layout.py
python tests/check_d_negatives.py
python tests/check_d3_export.py
```

当前完整测试：`TEST PASS`。
