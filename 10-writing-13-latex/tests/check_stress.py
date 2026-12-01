#!/usr/bin/env python3
"""压力用例断言：换行公式、代码块、缺图占位、参考文献、编译状态。"""
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
d = json.loads((root / "out/result.json").read_text(encoding="utf-8"))
tex = (root / "work/main.tex").read_text(encoding="utf-8")

# 结构断言与引擎无关；状态只要求「不比环境更差」——无 TeX 时 partial 是正确结论
comp = d.get("main_result", {}).get("compile", {}).get("state")
state = d["run_status"]["state"]
if comp == "ENGINE_NOT_FOUND":
    assert state == "partial", f"无引擎却报 {state}"
else:
    assert state == "success", d["run_status"]
assert r"\[" in tex or r"\begin{equation}" in tex, "公式没有被正确保留"
assert r"\$\$" not in tex, "换行公式仍被转义"
assert r"\begin{verbatim}" in tex and r"\begin{lstlisting}" in tex, "两类代码块未分别保留"
assert r"\usepackage{listings}" in tex, "lstlisting 缺少 listings 宏包"
assert r"\footnote{脚注内容示例，含\textbf{加粗}与 50\% 数值。}" in tex, "脚注定义未与引用配对"
assert "[^1]" not in tex and r"\footnotemark{}" not in tex, "脚注仍停留在占位状态"
assert "缺图占位" in tex, "缺失图片没有生成占位框"
assert any(i.get("kind") == "missing_figure" for i in d["uncertainty"]["items"]), "缺图未进 uncertainty"
assert r"\cite{ref1}" in tex, "引用命令缺失"
assert r"\href{https://example.org/data?id=1&v=2}{原始\_data}" in tex, "链接标签未正确转义"
assert r"\begin{tabular}{lcrl}" in tex, "表格列对齐未按分隔行生成"
print("压力用例：公式/代码/缺图占位/引用/表格对齐全部通过，状态", state, "编译", comp)
