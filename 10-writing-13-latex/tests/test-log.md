# 第二轮实测记录

记录日期：2026-11-29。以下均为本机实际执行结果；示例输入是包内合成材料，不是平台正式案例。

## 回归与压力测试

```bash
python3 -m py_compile scripts/md_to_latex.py scripts/case_runner.py \
  tests/check_template.py tests/check_stress.py
bash tests/run_test.sh
```

实际输出要点：

- 基础转换与静态检查：`0 FAIL / 0 WARN`，编译 `SUCCESS`。
- 案例入口：`case_id=selftest-case`，状态 `success`，5 个契约字段均回填。
- 旧版 `make_result.py` 接口：按输入如实生成 `partial`，未编造 `case_id`。
- 同一工作目录连续运行两次：两次均 `success`，编译状态一致。
- 压力用例：跨行公式、原生公式环境、`verbatim`、`lstlisting`、缺图占位、引用、表格列对齐、链接标签转义及脚注配对全部通过，状态 `success`。
- 模板分支：`amsmath/hyperref/listings` 按需补全，脚注配对及 `main.warnings.json` 写出均通过。

## 真实 PDF 编译

```bash
python3 scripts/case_runner.py \
  --case examples/case.json --out /tmp/w13-r2-verify --work /tmp/w13-r2-work
```

本机引擎为 `XeTeX 3.141592653-2.6-0.999995 (TeX Live 2023/Debian)`。实际结果：

| 检查项 | 实测值 |
|---|---|
| `run_status.state` / 编译状态 | `success` / `SUCCESS` |
| 新生成 PDF | 1 页，44,136 字节 |
| PDF SHA-256 | `27cb0c25ceb26eb52d8c12712436bc3f9042227ed64b90246485ccc584097799` |
| `pdftotext` 提取文本中的 `?` | 0 个 |

PDF 的哈希只用于复核这一次运行；正文或引擎变化后哈希会变化。PDF 是运行时产物，不随 Skill 资源包提交。

## 仍有限制

- 复杂跨页表格、嵌套列表与自定义宏仍需人工调整。
- 缺图与缺脚注定义只生成明确占位，不代表原内容已经补齐。
- 静态检查与 PDF 文本检查不能替代版式目检。
