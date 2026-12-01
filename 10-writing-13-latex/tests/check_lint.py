# -*- coding: utf-8 -*-
"""静态检查的负例回归：确认新加的表格列数 / 公式编号 / 宏包顺序三项
在真有问题时报得出来，在正常文本上不误报。

    python tests/check_lint.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINT = ROOT / "scripts" / "lint_tex.py"

BAD = r"""\documentclass{article}
\usepackage{ctex}
\usepackage{inputenc}
\usepackage{hyperref}
\usepackage{xcolor}
\begin{document}
\begin{tabular}{lcr}
\toprule
A & B & C \\
1 & 2 \\
\bottomrule
\end{tabular}

\begin{equation}
E = mc^2
\end{equation}

\begin{tabularx}{\textwidth}{lX}
a & b \\
\end{tabularx}
\bibliographystyle{plain}
\bibliography{refs}
\end{document}
"""

GOOD = r"""\documentclass{article}
\usepackage{ctex}
\usepackage{booktabs}
\usepackage{tabularx}
\usepackage{xcolor}
\usepackage{hyperref}
\begin{document}
\begin{tabular}{lcr}
\toprule
A & B & C \\
1 & 2 & 3 \\
\bottomrule
\end{tabular}

\begin{equation}
\label{eq:energy}
E = mc^2
\end{equation}

\begin{tabularx}{\textwidth}{lX}
a & b \\
\end{tabularx}

\begin{tabular}{*{3}{c}}
1 & 2 & 3 \\
\end{tabular}
\bibliographystyle{plain}
\bibliography{refs}
\end{document}
"""


def run(tex_text: str, tmp: Path, name: str) -> dict:
    tex = tmp / f"{name}.tex"
    tex.write_text(tex_text, encoding="utf-8")
    out = tmp / f"{name}_lint.json"
    subprocess.run([sys.executable, str(LINT), str(tex), "-o", str(tmp / f"{name}.md"),
                    "--json", str(out)], check=True, capture_output=True)
    return json.loads(out.read_text(encoding="utf-8"))


def main() -> int:
    checks: list[tuple[str, bool, str]] = []
    tmp = Path(tempfile.mkdtemp(prefix="w13-lint-"))
    try:
        bad = run(BAD, tmp, "bad")
        cats = {(f["category"], f["severity"]) for f in bad["findings"]}
        msgs = " ".join(f["message"] for f in bad["findings"])
        checks.append(("表格列数不符报 FAIL", ("表格列数", "FAIL") in cats, str(cats)))
        checks.append(("公式缺 label 报 WARN", ("公式编号", "WARN") in cats, str(cats)))
        checks.append(("ctex+inputenc 冲突报 FAIL",
                       "ctex 与 inputenc" in msgs, msgs[:120]))
        checks.append(("hyperref 后又加载宏包报 WARN",
                       "hyperref 之后" in msgs, msgs[:120]))
        checks.append(("报告里给出具体行号", "第 7 行" in msgs and "第 14 行" in msgs,
                       msgs[:160]))

        good = run(GOOD, tmp, "good")
        checks.append(("正常文本 0 FAIL", good["fail"] == 0, str(good["findings"])))
        checks.append(("*{3}{c} 展开后不误报列数", good["warn"] == 0,
                       str([f["message"] for f in good["findings"]])))
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, p, _ in checks if p)
    for name, passed, detail in checks:
        print(("[PASS] " if passed else "[FAIL] ") + name + ("" if passed else f"  <- {detail}"))
    print(f"\n{ok}/{len(checks)} 项通过")
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
