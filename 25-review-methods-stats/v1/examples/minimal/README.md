# 最小示例（合成样例，非真实论文）

本目录中的 `manuscript.md` 是为回归测试编写的合成合规稿件，不是真实研究论文，也不代表真实数据。`case.json` 与 `task.md` 展示最小输入；`result.example.json` 是脚本对该示例的输出示例（路径字段已改为示例内相对路径，哈希对应本目录文件）。

运行方式（在 Skill 根目录）：

```bash
python3 scripts/review_audit.py examples/minimal/case.json examples/minimal/task.md /tmp/example-out
```

预期：`status=completed`、`findings=[]`、五个检查面与六个审查面均为 `checked_pass`。
