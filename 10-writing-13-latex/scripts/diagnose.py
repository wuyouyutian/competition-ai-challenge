#!/usr/bin/env python3
"""Read a TeX .log and say what actually went wrong — every error, with file, line
and root cause, instead of the first one the engine happened to stop on.

Usage:
    python diagnose.py main.log -o output/diagnose.md [--json diagnose.json] [--tex main.tex]
    python diagnose.py --log-dir . -o output/diagnose.md      # 自动找 *.log

Why this exists:
  A compile report that quotes ``out[-2500:]`` tells the author nothing: the first
  ``!`` line is usually a *symptom*, and the errors after ``Emergency stop`` are
  noise. This module
    1. collects **all** ``!``-errors (needs ``-interaction=nonstopmode``),
    2. attaches **file:line** from ``-file-line-error`` or the ``l.NN`` lines,
    3. groups them by **root cause** (a missing package explains 30 errors),
    4. marks downstream noise as **derived** so it is not mistaken for the cause,
    5. suggests the concrete fix (usually one ``\\usepackage``).

Nothing is inferred beyond the log: an error whose cause is not recognised is
reported as unrecognised, not guessed.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

# ---------------------------------------------------------------- log patterns

# -file-line-error 打开后的形式： ./main.tex:42: Undefined control sequence.
FILE_LINE = re.compile(r"^(?P<file>.+?):(?P<line>\d+):\s*(?P<msg>.+)$")
BANG = re.compile(r"^!\s*(?P<msg>.+)$")
# file-line-error 模式下不一定带 "! "，用错误特征词判定这一行是不是错误
ERROR_HINT = re.compile(r"(Error|Undefined control sequence|Missing \$|Runaway argument|"
                        r"Emergency stop|Fatal error|Extra \}|File .* not found|"
                        r"TeX capacity exceeded)", re.I)
L_LINE = re.compile(r"^l\.(?P<line>\d+)\s*(?P<rest>.*)$")
# 包/类自己抛的错误： ! Package babel Error: ...
PKG_ERR = re.compile(r"(?:Package|Class)\s+(?P<pkg>[\w@.-]+)\s+Error:\s*(?P<msg>.+)")

# 判定「派生噪声」：这些错误几乎总是别的原因的结果
DERIVED = re.compile(r"^(Emergency stop|Fatal error occurred|"
                     r"TeX capacity exceeded|Too many errors)", re.I)
# 这些错误类型在 nonstopmode 下会被连带触发，归属到上一条真错误
NOISE_AFTER = re.compile(r"^(Missing \$ inserted|Extra \}|Missing \} inserted|"
                         r"Runaway argument|Paragraph ended before|"
                         r"Misplaced alignment tab|You can't use)", re.I)

UNDEF_CMD = re.compile(r"\\([A-Za-z@]+|.)")
UNDEF_CITE = re.compile(r"Citation [`'\"]([^'\"`]+)['\"`](?:\s+on page\s+\d+)?\s+undefined")
UNDEF_REF = re.compile(r"Reference [`'\"]([^'\"`]+)['\"`](?:\s+on page\s+\d+)?\s+undefined")
MISSING_FILE = re.compile(r"(?:File|file)\s+[`'\"]([^'\"`]+)['\"`]\s+not found")
MISSING_FONT = re.compile(r"(?:The font|Font)\s+[`'\"]([^'\"`]+)['\"`]")
OVERFULL = re.compile(r"^Overfull \\[hv]box \(([\d.]+)pt too (?:wide|high)\)")
PKG_LOAD = re.compile(r"^\(([\w./\\-]+\.(?:sty|cls|def|cfg))")
PKG_VER = re.compile(r"^Package:\s+([\w@.-]+)\s+(\d{4}[/-]\d{2}[/-]\d{2})?\s*(v?[\w.+-]+)?")
DISTRO = re.compile(r"(TeX Live \d{4}|MiKTeX[\w\s.-]*|tectonic[\w\s.-]*|Web2C[\w\s.-]*)")
LOG_VERSION = re.compile(r"^This is (?:XeTeX|pdfTeX|LuaHBTeX|LuaTeX|TeX),?\s*(.+)$", re.M)

# 命令 -> 提供它的宏包。只收「一旦缺了就必然报 Undefined control sequence」的常用项。
COMMAND_PACKAGES = {
    "toprule": "booktabs", "midrule": "booktabs", "bottomrule": "booktabs",
    "cmidrule": "booktabs", "addlinespace": "booktabs",
    "multirow": "multirow", "multirowcell": "makecell", "makecell": "makecell",
    "thead": "makecell", "Xhline": "makecell",
    "SI": "siunitx", "si": "siunitx", "num": "siunitx", "qty": "siunitx",
    "ang": "siunitx", "SIrange": "siunitx", "sisetup": "siunitx",
    "textcolor": "xcolor", "colorbox": "xcolor", "definecolor": "xcolor",
    "color": "xcolor", "fcolorbox": "xcolor",
    "ce": "mhchem", "chemfig": "chemfig",
    "bm": "bm", "boldsymbol": "amsmath",
    "mathbb": "amssymb", "mathcal": "amsfonts", "mathfrak": "amsfonts",
    "checkmark": "amssymb", "square": "amssymb", "blacksquare": "amssymb",
    "includegraphics": "graphicx", "rotatebox": "graphicx", "resizebox": "graphicx",
    "href": "hyperref", "url": "hyperref", "hypersetup": "hyperref",
    "lstinline": "listings", "lstinputlisting": "listings", "lstset": "listings",
    "captionsetup": "caption", "captionof": "caption",
    "subfloat": "subfig", "subcaptionbox": "subcaption",
    "FloatBarrier": "placeins",
    "degree": "gensymb", "celsius": "gensymb", "perthousand": "gensymb",
    "textmu": "textcomp", "textcelsius": "textcomp",
    "boxed": "amsmath", "tag": "amsmath", "intertext": "amsmath",
    "eqref": "amsmath", "dfrac": "amsmath", "tfrac": "amsmath", "aligned": "amsmath",
    "setCJKmainfont": "xeCJK", "setCJKfamilyfont": "xeCJK", "CJKfamily": "xeCJK",
    "kaishu": "ctex", "heiti": "ctex", "songti": "ctex", "fangsong": "ctex",
    "zihao": "ctex", "CTEXsetup": "ctex",
    "uline": "ulem", "uwave": "ulem", "sout": "ulem",
    "textsc": "",                      # 内置，缺的是字体而非宏包
    "todo": "todonotes", "missingfigure": "todonotes",
    "linenumbers": "lineno", "linenumber": "lineno",
    "ac": "acronym", "acs": "acronym", "acl": "acronym",
    "gls": "glossaries", "Gls": "glossaries", "printglossaries": "glossaries",
    "cref": "cleveref", "Cref": "cleveref",
    "abs": "amsmath", "norm": "amsmath",
    "argmax": "amsmath", "argmin": "amsmath",
    "DeclareMathOperator": "amsmath",
}

# 环境 -> 宏包
ENV_PACKAGES = {
    "align": "amsmath", "align*": "amsmath", "gather": "amsmath",
    "gather*": "amsmath", "split": "amsmath", "multline": "amsmath",
    "equation*": "amsmath", "cases": "amsmath", "matrix": "amsmath",
    "pmatrix": "amsmath", "bmatrix": "amsmath", "vmatrix": "amsmath",
    "tabularx": "tabularx", "longtable": "longtable", "tabular*": "",
    "figure*": "", "table*": "", "subfigure": "subfigure",
    "lstlisting": "listings", "verbatim": "", "tikzpicture": "tikz",
    "algorithm": "algorithm", "algorithmic": "algpseudocode",
    "algorithm2e": "algorithm2e", "theorem": "amsthm", "proof": "amsthm",
    "abstract": "", "keywords": "", "appendices": "appendix",
}

# 错误类型 -> (根因描述, 修复建议)
KINDS = {
    "undefined-control-sequence": (
        "用了未定义的命令（多为缺宏包，或命令拼写/大小写有误）",
        "在导言区 `\\usepackage{...}` 引入「根因」列出的宏包；该列为空说明命令不在内置表里，先核对拼写与大小写。",
    ),
    "environment-undefined": (
        "环境未定义（宏包没加载，或环境名拼错）",
        "加入对应宏包；表格/公式类环境多数来自 amsmath、tabularx、longtable。",
    ),
    "missing-file": (
        "引用的文件找不到（.sty / .cls / 图片 / .bib）",
        "确认文件与主文件同目录或位于 TEXINPUTS；图片路径区分大小写，扩展名要与实际一致。",
    ),
    "missing-font": (
        "字体找不到（XeLaTeX/LuaLaTeX 下常见：系统没装该字体）",
        "换用发行版自带字体（如 FandolSong / Noto Serif CJK SC），或安装字体后刷新缓存；"
        "只用 pdfLaTeX 时改用 ctex 的 fontset=ubuntu/windows 选项。",
    ),
    "math-mode": (
        "数学模式错位：正文里出现只允许在数学模式的符号，或数学环境里漏了 $ / \\( \\)",
        "给符号补 `$...$`，或在数学环境内补全定界符；下标 `_`、上标 `^` 在正文必须转义。",
    ),
    "brace-mismatch": (
        "花括号/参数不配对，或表格列数与 & 数量不符",
        "按报错行号检查该行及上一行的 `{}` 与 `&`；长表格建议先注释掉后半段定位。",
    ),
    "package-error": (
        "宏包自身报错（选项冲突、用法不当、依赖缺失）",
        "读该包消息里的具体项；选项冲突常见于 ctex+inputenc、hyperref 加载顺序。",
    ),
    "encoding": (
        "字符无法编码（pdfLaTeX 遇到非 ASCII，或字体缺该字形）",
        "中文改用 xelatex + ctex；个别符号换等价命令或加 `\\usepackage{newunicodechar}` 映射。",
    ),
    "derived": (
        "派生错误：由前面的真错误连带产生，修好前一条通常一起消失",
        "先修根因，不要逐条改这些。",
    ),
    "unrecognised": (
        "未识别的错误类型",
        "按原始消息与行号人工判断；本工具不做猜测。",
    ),
}


def classify(msg: str, context: str) -> tuple[str, dict]:
    """Return (kind, extra) for one error message. `extra` may carry package/env hints."""
    # -file-line-error 模式下引擎会把致命错误写成
    # `./main.tex:96:  ==> Fatal error occurred, no output PDF file produced!`
    # 这里的 `==>` 是提示符不是内容，先剥掉再判断，否则「派生」判定会漏。
    msg = re.sub(r"^==>\s*", "", msg.strip())
    low = msg.lower()
    extra: dict = {}
    if DERIVED.match(msg):
        return "derived", extra
    m = re.search(r"Environment\s+[`'\"]?(\w+\*?)[`'\"]?\s+undefined", msg, re.I)
    if m:
        extra["env"] = m.group(1)
        extra["package"] = ENV_PACKAGES.get(m.group(1), "")
        return "environment-undefined", extra
    if "undefined control sequence" in low:
        cmd = _command_at_error(context)
        if cmd:
            extra["command"] = cmd
            extra["package"] = COMMAND_PACKAGES.get(cmd, "")
        return "undefined-control-sequence", extra
    # `LaTeX Error: \multirow undefined.` —— 同一种病，换了个说法
    m = re.search(r"\\([A-Za-z@]+)\s+undefined", msg)
    if m:
        cmd = m.group(1)
        extra["command"] = cmd
        extra["package"] = COMMAND_PACKAGES.get(cmd, "")
        return "undefined-control-sequence", extra
    if MISSING_FILE.search(msg):
        extra["file"] = MISSING_FILE.search(msg).group(1)
        return "missing-file", extra
    if MISSING_FONT.search(msg) or "font" in low and ("not loadable" in low or "cannot be found" in low):
        hit = MISSING_FONT.search(msg)
        if hit:
            extra["font"] = hit.group(1)
        return "missing-font", extra
    if PKG_ERR.search(msg):
        extra["package"] = PKG_ERR.search(msg).group("pkg")
        return "package-error", extra
    if re.search(r"missing \$ inserted|math ?mode|display math should end", low):
        return "math-mode", extra
    if re.search(r"missing [{}] inserted|extra \}|runaway argument|"
                 r"paragraph ended before|misplaced alignment tab|"
                 r"use of .* doesn't match|there's no line here to end", low):
        return "brace-mismatch", extra
    if re.search(r"unicode character|not set up for use with|invalid character", low):
        return "encoding", extra
    return "unrecognised", extra


def _command_at_error(context: str) -> str:
    """在报错上下文里找那条没用成的命令名（`l.42 \\toprule`）。"""
    for line in context.splitlines():
        m = re.search(r"(?<!\\)\\([A-Za-z@]+)", line)
        if m:
            return m.group(1)
    m = re.search(r"(?<!\\)\\([A-Za-z@]+)", context)
    return m.group(1) if m else ""


def parse_log(text: str, fallback_file: str = "") -> dict:
    """逐行扫完整个日志，收集全部错误、警告、宏包与版本信息。"""
    lines = text.splitlines()
    errors: list[dict] = []
    warnings: list[dict] = []
    packages: dict[str, str] = {}
    overfull: list[tuple[float, str]] = []
    # TeX 日志用括号表示文件嵌套；`(./main.tex` 进栈，`)` 出栈。
    # 没有 -file-line-error 时，行号前的文件名只能这样还原。
    stack: list[str] = []
    cur_file = fallback_file

    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()

        for tok in re.findall(r"\(([^\s()]*\.(?:tex|ltx))|\)", raw):
            if tok:
                stack.append(Path(tok).name)
            elif stack:
                stack.pop()
        if stack:
            cur_file = stack[-1]

        fm = FILE_LINE.match(stripped)
        # file-line-error 模式下，错误行形如 ./main.tex:42: Undefined control sequence.
        # 注意不一定带 "! "，也不是所有错误都写 Error，所以用特征词判定。
        if fm and (fm.group("msg").startswith("!") or ERROR_HINT.search(fm.group("msg"))):
            cur_file = Path(fm.group("file")).name
            msg = fm.group("msg").lstrip("! ").strip()
            ctx = "\n".join(lines[i + 1:i + 8])
            kind, extra = classify(msg, ctx + "\n" + raw)
            errors.append({"file": cur_file, "line": int(fm.group("line")),
                           "message": msg, "kind": kind, **extra, "derived": kind == "derived"})
            i += 1
            continue

        bm = BANG.match(stripped)
        if bm:
            msg = bm.group("msg").strip()
            # 向后找行号与上下文
            ctx_lines, line_no, j = [], None, i + 1
            while j < len(lines) and j <= i + 12:
                lm = L_LINE.match(lines[j])
                if lm:
                    line_no = int(lm.group("line"))
                    ctx_lines.append(lm.group("rest"))
                    break
                if BANG.match(lines[j].strip()) or FILE_LINE.match(lines[j].strip() or "x"):
                    break
                ctx_lines.append(lines[j])
                j += 1
            kind, extra = classify(msg, "\n".join(ctx_lines))
            errors.append({"file": cur_file, "line": line_no, "message": msg,
                           "kind": kind, **extra, "derived": kind == "derived"})
            i = j + 1 if line_no else i + 1
            continue

        cm = UNDEF_CITE.search(stripped)
        if cm:
            warnings.append({"kind": "citation-undefined", "key": cm.group(1), "raw": stripped})
        rm = UNDEF_REF.search(stripped)
        if rm:
            warnings.append({"kind": "reference-undefined", "key": rm.group(1), "raw": stripped})
        om = OVERFULL.match(stripped)
        if om:
            where = lines[i + 1].strip() if i + 1 < len(lines) else ""
            overfull.append((float(om.group(1)), where))
        pm = PKG_LOAD.match(stripped)
        if pm:
            packages.setdefault(Path(pm.group(1)).stem, "")
        vm = PKG_VER.match(stripped)
        if vm:
            name = vm.group(1)
            ver = " ".join(x for x in (vm.group(2), vm.group(3)) if x).strip()
            packages[name] = ver
        i += 1

    return {"errors": _dedupe(errors), "warnings": warnings, "packages": packages,
            "overfull": overfull,
            "engine_line": (LOG_VERSION.search(text).group(0).strip()
                            if LOG_VERSION.search(text) else ""),
            "distro": (DISTRO.search(text).group(1) if DISTRO.search(text) else "")}


def _dedupe(errors: list[dict]) -> list[dict]:
    """file-line-error 与 `!` 会报同一条；按 (kind, line, 消息前 40 字) 去重。"""
    seen, out = set(), []
    for e in errors:
        key = (e["kind"], e.get("line"), e["message"][:40])
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out


def group_causes(errors: list[dict]) -> list[dict]:
    """把错误按根因归并：缺一个宏包解释的 30 条错误只算一个根因。

    有宏包归属的按宏包合并（`\\toprule`/`\\midrule`/`\\bottomrule` 都是缺 booktabs，
    算一条）；没有宏包归属的才退回按命令/环境/文件分开。
    """
    real = [e for e in errors if not e.get("derived")]
    derived = [e for e in errors if e.get("derived")]
    buckets: dict[tuple, dict] = {}
    for e in real:
        if e.get("package"):
            key = (e["kind"], e["package"], "", "")
        else:
            key = (e["kind"], "", e.get("command") or e.get("env") or "", e.get("file") or "")
        b = buckets.setdefault(key, {"kind": e["kind"], "package": e.get("package") or "",
                                     "count": 0, "lines": [], "commands": [], "envs": [],
                                     "message": e["message"]})
        b["count"] += 1
        if e.get("command") and e["command"] not in b["commands"]:
            b["commands"].append(e["command"])
        if e.get("env") and e["env"] not in b["envs"]:
            b["envs"].append(e["env"])
        if e.get("line"):
            b["lines"].append(f"{Path(e['file'] or '').name}:{e['line']}")
    # 次数多的先列；同次数时，能定位到行号的先列
    groups = sorted(buckets.values(), key=lambda b: (-b["count"], not b["lines"], b["lines"][:1]))
    if derived:
        groups.append({"kind": "derived", "package": "", "command": "", "env": "",
                       "count": len(derived), "lines": [], "commands": [], "envs": [],
                       "message": "派生错误"})
    return groups


def _fix_hint(g: dict) -> str:
    """给一句能直接照抄的修复，而不是泛泛的「检查一下」。"""
    pkg = g.get("package") or ""
    if pkg and g["kind"] in ("undefined-control-sequence", "environment-undefined"):
        if g["kind"] == "environment-undefined" and pkg in ENV_PACKAGES:
            return f"导言区加 `\\usepackage{{{pkg}}}`"
        return f"导言区加 `\\usepackage{{{pkg}}}`；若已经加载过，检查是否被选项冲突挡掉"
    return KINDS.get(g["kind"], KINDS["unrecognised"])[1]


def _group_label(g: dict) -> str:
    """一句话说清「修这一处能消掉几条」。"""
    base = KINDS.get(g["kind"], KINDS["unrecognised"])[0]
    cmds = g.get("commands") or []
    envs = g.get("envs") or []
    pkg = g.get("package") or ""
    if pkg and g["kind"] in ("undefined-control-sequence", "environment-undefined"):
        parts = [f"`\\{c}`" for c in cmds[:4]] + [f"环境 `{e}`" for e in envs[:3]]
        tail = f"：{'、'.join(parts)}" if parts else ""
        return f"缺少宏包 `{pkg}`{tail}"
    if cmds:
        return f"{base}：`\\{cmds[0]}`" + ("（内置表未收录，核对拼写）" if not pkg else "")
    if envs:
        return f"{base}：环境 `{envs[0]}`"
    if pkg and g["kind"] == "package-error":
        return f"{base}：`{pkg}`"
    return base


def render(log_result: dict, groups: list[dict], tex_name: str = "") -> str:
    errors = log_result["errors"]
    real = [e for e in errors if not e.get("derived")]
    out = ["# 编译诊断", ""]
    if not errors:
        out += ["日志里没有 `!` 错误。", ""]
    else:
        out += [f"共 **{len(errors)}** 条错误，其中真错误 **{len(real)}** 条、"
                f"派生噪声 {len(errors) - len(real)} 条；归并为 **{len(groups)}** 个根因。", ""]

    if groups:
        out += ["## 根因（先修这里）", "",
                "| # | 根因 | 条数 | 位置 | 修复 |", "|---:|---|---:|---|---|"]
        for i, g in enumerate(groups, 1):
            fix = _fix_hint(g)
            locs = "、".join(g["lines"][:4]) or "—"
            if len(g["lines"]) > 4:
                locs += f" 等 {len(g['lines'])} 处"
            out.append(f"| {i} | {_group_label(g)} | {g['count']} | {locs} | {fix} |")
        out.append("")
        saved = sum(g["count"] for g in groups if g.get("package"))
        if saved:
            out += [f"其中 {saved} 条错误可由「补上对应宏包」一次性消除，"
                    f"不需要逐条改代码。", ""]

        out += ["## 逐条错误", "", "| # | 文件:行 | 类型 | 原始消息 |", "|---:|---|---|---|"]
        for i, e in enumerate(errors, 1):
            loc = f"{Path(e['file'] or '').name}:{e['line']}" if e.get("line") else "—"
            msg = e["message"].replace("|", "\\|")[:160]
            out.append(f"| {i} | {loc} | {e['kind']} | {msg} |")
        out.append("")

    warns = log_result["warnings"]
    cites = sorted({w["key"] for w in warns if w["kind"] == "citation-undefined"})
    refs = sorted({w["key"] for w in warns if w["kind"] == "reference-undefined"})
    if cites or refs:
        out += ["## 未解析的引用", ""]
        if cites:
            out.append(f"- 引用键未定义：{cites}")
        if refs:
            out.append(f"- 交叉引用未定义：{refs}")
        out += ["", "对应的 `.bib` 条目或 `\\label` 补齐后重编；PDF 现在这些位置印的是 `[?]`/`??`。", ""]

    if log_result["overfull"]:
        worst = sorted(log_result["overfull"], reverse=True)[:5]
        out += ["## 版式溢出（不影响编译，影响观感）", "",
                f"共 {len(log_result['overfull'])} 处 overfull box，最严重 5 处：", ""]
        for w, where in worst:
            out.append(f"- {w:.1f}pt — {where[:110] or '（日志未给位置）'}")
        out.append("")

    pkgs = log_result["packages"]
    if pkgs:
        named = sorted(pkgs.items())
        out += ["## 本次加载的宏包（复现用）", "",
                "、".join(f"`{k}`" + (f" {v}" if v else "") for k, v in named[:60]), ""]
        if len(named) > 60:
            out.append(f"（共 {len(named)} 个，其余略）")
            out.append("")

    out += ["## 判读口径", "",
            "- 只有 `!` 开头或带 `file:line:` 前缀的行算错误；其余是说明文字。",
            "- `Emergency stop`、`TeX capacity exceeded`、`Too many errors` 标为派生："
            "它们几乎总是前一条错误的结果，先修根因。",
            "- 同一条错误在 `!` 与 `file:line:` 两种格式下各出现一次时合并计数。",
            "- 宏包建议只覆盖常用命令；不在表内的命令名会提示核对拼写，不做猜测。"]
    return "\n".join(out)


def repro_info(log_result: dict, tex_path: Path | None, engine: str = "",
               cmd: str = "", passes: int = 0, bibtool: str = "") -> dict:
    """复现所需的最小记录：谁、什么版本、什么命令、跑了几遍、输入是什么。"""
    import hashlib

    info = {
        "engine": engine,
        "engine_version": log_result.get("engine_line", ""),
        "distribution": log_result.get("distro", ""),
        "command": cmd,
        "passes": passes,
        "bib_tool": bibtool,
        "package_count": len(log_result.get("packages") or {}),
        "packages": dict(sorted((log_result.get("packages") or {}).items())[:80]),
        "inputs": {},
    }
    if tex_path and tex_path.exists():
        data = tex_path.read_bytes()
        info["inputs"][tex_path.name] = hashlib.sha256(data).hexdigest()
        # .bib 未必与主文件同名（常见 refs.bib），按源码里的声明去找
        text = data.decode("utf-8", "replace")
        declared = []
        for pat in (r"\\bibliography\s*\{([^}]*)\}", r"\\addbibresource\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}"):
            for hit in re.findall(pat, text):
                declared += [Path(n.strip()).name for n in hit.split(",") if n.strip()]
        for name in declared:
            cand = tex_path.parent / (name if name.endswith(".bib") else name + ".bib")
            if cand.exists():
                info["inputs"][cand.name] = hashlib.sha256(cand.read_bytes()).hexdigest()
    return info


def render_repro(info: dict) -> str:
    out = ["# 复现记录", "",
           "照下表在同一发行版上重跑，应得到同一产物；版本不同则排版可能有细微差异。", "",
           "| 项目 | 值 |", "|---|---|",
           f"| 引擎 | {info.get('engine') or '未检测到'} |",
           f"| 引擎版本 | {info.get('engine_version') or '—'} |",
           f"| 发行版 | {info.get('distribution') or '—'} |",
           f"| 编译命令 | `{info.get('command') or '—'}` |",
           f"| 引擎遍数 | {info.get('passes') or 0} |",
           f"| 参考文献工具 | {info.get('bib_tool') or '未使用'} |",
           f"| 加载宏包数 | {info.get('package_count') or 0} |", ""]
    inputs = info.get("inputs") or {}
    if inputs:
        out += ["## 输入文件校验", "", "| 文件 | SHA-256 |", "|---|---|"]
        for name, digest in inputs.items():
            out.append(f"| `{name}` | `{digest[:32]}…` |")
        out.append("")
    pkgs = info.get("packages") or {}
    if pkgs:
        out += ["## 宏包版本（取自本次日志）", "", "| 宏包 | 版本 |", "|---|---|"]
        for name, ver in list(pkgs.items())[:40]:
            out.append(f"| `{name}` | {ver or '—'} |")
        out.append("")
    out += ["## 说明", "",
            "- 版本行取自 `\\listfiles` 之前的日志头与 `Package:` 行；日志没给版本时记 `—`，不补推测值。",
            "- 字体只记录实际加载成功的族名；缺字体会在诊断报告里单独列出。"]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("log", nargs="?", type=Path, help="TeX 生成的 .log")
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--tex", type=Path, help="主文件（用于记录输入校验与复现）")
    ap.add_argument("--engine", default="")
    ap.add_argument("--command", default="")
    ap.add_argument("--passes", type=int, default=0)
    ap.add_argument("--bibtool", default="")
    args = ap.parse_args()

    text = ""
    if args.log and args.log.exists():
        text = args.log.read_text(encoding="utf-8", errors="replace")
    fallback = args.tex.name if args.tex else ""
    result = parse_log(text, fallback) if text else {"errors": [], "warnings": [], "packages": {},
                                           "overfull": [], "engine_line": "", "distro": ""}
    groups = group_causes(result["errors"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(result, groups, args.tex.name if args.tex else ""),
                           encoding="utf-8")
    if args.json:
        info = repro_info(result, args.tex, args.engine, args.command, args.passes, args.bibtool)
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({"errors": result["errors"], "groups": groups,
                                         "warnings": result["warnings"],
                                         "repro": info}, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    print(f"Diagnose -> {args.output} ({len(result['errors'])} errors / {len(groups)} causes)")


if __name__ == "__main__":
    main()
