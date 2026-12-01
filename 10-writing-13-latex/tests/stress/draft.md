# 引言

共晶高熵合金兼具强度与塑性 [@ref1]，但 `AlCoCrFeNi2.1` 在 50% H2SO4 中的机制仍不清楚 [@ref2]。

## 方法

腐蚀电流密度按式 (1) 计算：

$$
i_{corr} = \frac{\beta_a \beta_c}{2.303 R_p (\beta_a + \beta_c)}
$$

另有经验式：

\begin{equation}
E_{pit} = E_{corr} + \Delta E
\end{equation}

测试条件：温度 25 °C，扫描速率 0.5 mV/s，介质含 Cl^- 与 SO4^2-（浓度 3.5 wt%）。

## 结果

| 样品 | Rp (kΩ·cm2) | icorr (μA/cm2) | 备注 |
|:---|:---:|---:|---|
| 未微合金化 | 12.4 | 2.10 | 基准 |
| Nb 微合金化 | 41.2 | 0.61 | 降低 71% |

![点蚀形貌](figs/sem.png)

代码片段：

```
for i in range(10):
    print(i)
```

带语言标记的代码块：

```python
def area(r):
    return 3.14159 * r ** 2
```

参考链接 [原始_data](https://example.org/data?id=1&v=2) 与脚注[^1]。

[^1]: 脚注内容示例，含**加粗**与 50% 数值。
