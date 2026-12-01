# 最小调用示例（示意，非平台正式案例）

`input/refs.txt`（6 条文献）与 `input/body.txt`（2 句正文，含 `[1-2]`、`[4]`、`[1]`、`[6]`）是**合成数据**，
只用于演示接口；`guo2025/`、`yanxu-thesis/` 是真实论文跑出的**示意输出**，同样不是平台正式测评答案。

```bash
# 文本入口
python scripts/ref_audit.py --refs-file examples/input/refs.txt \
  --body-file examples/input/body.txt --fix -o /tmp/example_out

# 案例入口（读 case.json）
python scripts/case_runner.py --case examples/case.json --out /tmp/example_case
```

示例会跑出：`audit.txt` 结论 WARN（[3] 与 [1] 重复、[5] 未被引用），`fix_plan.md` 给出编号映射
（[4]→[3]、[6]→[4]、[5]→[5]），`body_fixed.txt` 里 `[1-2]` 压缩为 `[1,2]`。
