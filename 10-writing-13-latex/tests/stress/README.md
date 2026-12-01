# 压力用例（合成数据）

覆盖多类容易把编译打挂的输入，全部是合成内容，不是真实稿件：

| 特征 | 为什么放进来 |
|---|---|
| 换行写的 `$$ … $$` 公式 | 逐行转义会得到 `\$\$`，编译报 "Missing $ inserted" |
| 原生 `\begin{equation}` 环境 | 同上，环境不该被转义 |
| 普通与带语言标记的围栏代码块 | 分别走 `verbatim` 与 `lstlisting`，后者必须自动加载 `listings` |
| 脚注引用与定义 | 应配成 `\footnote{}`，定义中的加粗与 `%` 也要正确转换 |
| 缺失的图片 `figs/sem.png` | 应输出占位框并记进 uncertainty，而不是让整篇编译失败 |
| 字典形式的 `refs.json` | 参考文献 JSON 有多种写法，都应能转成 .bib |

```bash
python scripts/case_runner.py --case tests/stress/case.json --out /tmp/stress_out --work /tmp/stress_work
```
