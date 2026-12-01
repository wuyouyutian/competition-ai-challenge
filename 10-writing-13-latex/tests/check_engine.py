# -*- coding: utf-8 -*-
"""在**没有 TeX 引擎**的机器上验证编译分支。

做法是造一个假引擎（Windows 用 .bat，类 Unix 用 sh），它只做两件事：
把预置的日志样本复制成 main.log、按剧本写或不写 main.pdf、返回指定退出码。
这样 `compile.py` 的成功 / 部分成功 / 失败三条路径都能被断言，不依赖 TeX Live。

    python tests/check_engine.py            # 只跑断言
    python tests/check_engine.py -v         # 同时打印各场景摘要
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "tests" / "logs"
SCRIPTS = ROOT / "scripts"


def make_fake_engine(bindir: Path, log_name: str, exit_code: int, write_pdf: bool,
                     log_dest: str = "main.log") -> None:
    """在 bindir 里生成一个名为 xelatex 的假引擎。"""
    bindir.mkdir(parents=True, exist_ok=True)
    src = LOGS / log_name
    shutil.copyfile(src, bindir / log_name)
    pdf_line = f'copy /Y "{bindir / "blank.pdf"}" main.pdf >nul' if write_pdf else "rem no pdf"
    (bindir / "blank.pdf").write_bytes(b"%PDF-1.4\n% fake\n")
    if os.name == "nt":
        bat = bindir / "xelatex.bat"
        bat.write_text(
            "@echo off\r\n"
            f'copy /Y "%~dp0{log_name}" {log_dest} >nul\r\n'
            f"{pdf_line}\r\n"
            f"exit /b {exit_code}\r\n",
            encoding="utf-8")
    else:
        sh = bindir / "xelatex"
        sh.write_text(
            "#!/bin/sh\n"
            f'cp "$(dirname "$0")/{log_name}" {log_dest}\n'
            + (f'cp "$(dirname "$0")/blank.pdf" main.pdf\n' if write_pdf else "")
            + f"exit {exit_code}\n",
            encoding="utf-8")
        sh.chmod(0o755)


def run_case(tmp: Path, log_name: str, exit_code: int, write_pdf: bool) -> dict:
    bindir = tmp / f"bin-{log_name.replace('.', '_')}"
    make_fake_engine(bindir, log_name, exit_code, write_pdf)
    work = tmp / "work"
    work.mkdir(parents=True, exist_ok=True)
    # 用包内自带的转换器生成一份最小 main.tex
    subprocess.run([sys.executable, str(SCRIPTS / "md_to_latex.py"),
                    str(ROOT / "tests" / "sample_draft.md"),
                    "-o", str(work / "main.tex")],
                   check=True, capture_output=True)
    env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ.get("PATH", ""))
    proc = subprocess.run([sys.executable, str(SCRIPTS / "compile.py"), str(work / "main.tex"),
                           "-o", str(work / "compile_report.md"),
                           "--json", str(work / "compile.json")],
                          capture_output=True, text=True, encoding="utf-8", env=env)
    if proc.returncode != 0:
        raise SystemExit("compile.py 异常退出：\n" + proc.stdout + proc.stderr)
    return {"summary": json.loads((work / "compile.json").read_text(encoding="utf-8")),
            "report": (work / "compile_report.md").read_text(encoding="utf-8"),
            "diagnose": (work / "diagnose.md").read_text(encoding="utf-8"),
            "reproduce": (work / "reproduce.md").read_text(encoding="utf-8")}


def main() -> int:
    verbose = "-v" in sys.argv
    tmp = Path(tempfile.mkdtemp(prefix="w13-engine-"))
    checks: list[tuple[str, bool, str]] = []
    try:
        # 1) 编译失败：日志里 6 条错误，应逐条列出并归并成根因
        bad = run_case(tmp, "broken_log.txt", 1, write_pdf=False)
        s = bad["summary"]
        checks.append(("失败场景 state=FAILED", s["state"] == "FAILED", s["state"]))
        checks.append(("失败场景统计到 5 条真错误", s["error_count"] == 5, str(s["error_count"])))
        real_groups = [c for c in s["causes"] if c["kind"] != "derived"]
        checks.append(("派生错误单独成组，不混进真根因",
                       len(real_groups) == s["error_count"]
                       and any(c["kind"] == "derived" for c in s["causes"]),
                       f"{len(real_groups)} groups / {len(s['causes'])} total"))
        checks.append(("诊断能定位到文件:行号",
                       "main.tex:42" in bad["diagnose"], "main.tex:42"))
        checks.append(("缺宏包能给出可照抄的修复",
                       "\\usepackage{booktabs}" in bad["diagnose"], "booktabs"))
        checks.append(("派生错误被单独标注",
                       "派生错误" in bad["diagnose"], "derived"))
        checks.append(("失败时不声称生成 PDF", s["pdf"] is None, str(s["pdf"])))

        # 2) 同一根因多次出现：应合并为一条，而不是逐条列
        fl = run_case(tmp, "filelineerror_log.txt", 1, write_pdf=False)
        g = fl["summary"]["causes"]
        booktabs = [c for c in g if c.get("package") == "booktabs"]
        # `==> Fatal error` 带提示符前缀，必须仍被判为派生，
        # 所以真错误是 5 条（不是 6 条），派生单独成组
        checks.append(("file-line-error 格式解析：5 条真错误 + 1 条派生",
                       fl["summary"]["error_count"] == 5
                       and any(c["kind"] == "derived" for c in fl["summary"]["causes"]),
                       f"{fl['summary']['error_count']} / {[c['kind'] for c in fl['summary']['causes']]}"))
        checks.append(("==> Fatal error 被识别为派生而非未识别",
                       "未识别" not in fl["diagnose"].split("## 逐条错误")[0],
                       "仍有未识别根因"))
        checks.append(("同根因合并：booktabs 三条并成一条",
                       len(booktabs) == 1 and booktabs[0]["count"] == 3,
                       str(booktabs[:1])))

        # 3) 编译成功：无错误 + 新 PDF + 引用已解析
        good = run_case(tmp, "clean_log.txt", 0, write_pdf=True)
        checks.append(("成功场景 state=SUCCESS", good["summary"]["state"] == "SUCCESS",
                       good["summary"]["state"]))
        checks.append(("成功场景记录 PDF", bool(good["summary"]["pdf"]), str(good["summary"]["pdf"])))
        checks.append(("复现记录含发行版与引擎版本",
                       "TeX Live 2023" in good["reproduce"] and "XeTeX" in good["reproduce"],
                       "versions"))

        # 4) 有 PDF 但引用未解析：不得记为成功
        part = run_case(tmp, "partial_log.txt", 0, write_pdf=True)
        checks.append(("有未解析引用 -> PARTIAL 而非 SUCCESS",
                       part["summary"]["state"] == "PARTIAL", part["summary"]["state"]))
        checks.append(("未解析引用键被列出",
                       "wang2026mic" in part["report"], "cite key"))

        if verbose:
            for name in ("bad", "fl", "good", "part"):
                pass
            print("失败场景根因表：")
            print(bad["diagnose"].split("## 逐条错误")[0][:900])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, p, _ in checks if p)
    for name, passed, detail in checks:
        print(("[PASS] " if passed else "[FAIL] ") + name + ("" if passed else f"  <- {detail}"))
    print(f"\n{ok}/{len(checks)} 项通过（无 TeX 引擎，用假引擎驱动三条分支）")
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
