#!/usr/bin/env python3
"""模板分支也必须补宏包、保留脚注并写出转换告警。"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1])
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    template = work / "template.tex"
    template.write_text(
        "\\documentclass{article}\n\\title{模板}\n\\author{}\n"
        "\\begin{document}\n%%BODY%%\n\\end{document}\n", encoding="utf-8")
    draft = work / "draft.md"
    draft.write_text(
        "# 标题\n\n公式 $x_i$ 与[链接](https://example.org/a?x=1&y=2)。\n\n"
        "![缺图](missing.png)\n\n```python\nprint('x_i')\n```\n\n脚注[^a]。\n\n"
        "[^a]: 模板脚注 50%。\n", encoding="utf-8")
    tex = work / "main.tex"
    subprocess.run([sys.executable, str(root / "scripts/md_to_latex.py"), str(draft),
                    "-o", str(tex), "--template", str(template)], check=True,
                   capture_output=True, text=True)
    text = tex.read_text(encoding="utf-8")
    for package in ("amsmath", "hyperref", "listings"):
        assert "\\usepackage" in text and package in text, f"模板未补宏包：{package}"
    assert r"\footnote{模板脚注 50\%。}" in text, "模板分支脚注未配对"
    warnings = json.loads(tex.with_suffix(".warnings.json").read_text(encoding="utf-8"))
    assert any(w.get("kind") == "missing_figure" for w in warnings), "模板分支未写缺图告警"
print("模板分支：amsmath/hyperref/listings、脚注与 warnings.json 均通过")
