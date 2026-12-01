# 自动抽取（claim 为原子断言，quote 为原文证据；仅字符串核对，语义需人工审）
# 分号/独立子句按原文拆分；共享主语复合谓词拆两条并补回主语；其余保留整句并标注。
- Alloy alpha increases electrical conductivity【p1】"Alloy alpha increases electrical conductivity"
- Alloy beta decreases open porosity.【p1】"Alloy beta decreases open porosity."
- Alloy gamma increases hardness【p1】"Alloy gamma increases hardness and decreases ductility during rapid solidification."
- Alloy gamma decreases ductility during rapid solidification.【p1】"Alloy gamma increases hardness and decreases ductility during rapid solidification."
- Conductivity is increased by alloy delta during annealing.【p1】"Conductivity is increased by alloy delta during annealing."
