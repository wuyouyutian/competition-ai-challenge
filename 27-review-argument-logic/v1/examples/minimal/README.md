# 最小示例（合成样例，非真实论文/正式答案）

本目录的 `manuscript.md`、`case.json`、`task.md` 与 `result.example.json` 是为接口说明和回归自检编写的合成材料，不代表真实论文、真实引用或平台正式案例结果。

在 Skill 根目录运行：

```bash
python3 scripts/argument_audit.py examples/minimal/case.json examples/minimal/task.md /tmp/example-out
```

示例为干净对照稿：预期 `status=completed`、`findings=[]`、`claims` 含作者主张/引用观点/假设情形、`claim_evidence_matrix` 有逐条对齐、五方向覆盖均为 `checked_pass`。`result.example.json` 中的路径字段已压缩为示例相对路径，仅作示意。
