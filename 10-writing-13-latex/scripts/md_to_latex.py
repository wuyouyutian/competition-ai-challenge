#!/usr/bin/env python3
"""Convert a Markdown draft into a compilable LaTeX article.

Usage:
    python md_to_latex.py draft.md -o output/main.tex [--settings settings.json]
                        [--template journal_template.tex] [--documentclass article]

settings.json 支持的键：cjk / title / author / affiliation / email / keywords /
documentclass / class_options / bibliographystyle。

Handles headings, paragraphs, lists, bold/italic/code, inline/display math,
[@key] citations, simple tables and image placeholders. Chinese drafts use
ctex + xelatex when settings.cjk is true (default: auto-detected).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

SPECIALS = {
    "\\": r"\textbackslash{}",
    "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
    "_": r"\_", "{": r"\{", "}": r"\}",
    "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
}
PLACEHOLDER = re.compile(r"@@LTX([A-Z]+)(\d+)@@")


def protect(text: str, kind: str, store: dict[str, str]) -> str:
    idx = len(store)
    token = f"@@LTX{kind}{idx}@@"
    store[token] = text
    return token


def escape(text: str) -> str:
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            out.append("\\")
            out.append(text[i + 1])
            i += 2
            continue
        out.append(SPECIALS.get(ch, ch))
        i += 1
    return "".join(out)


def extract_footnotes(md: str) -> tuple[str, dict[str, str]]:
    """抽出 Markdown 脚注定义，正文只保留引用；支持缩进的续行。"""
    definitions: dict[str, str] = {}
    kept: list[str] = []
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        m = re.match(r"^\[\^([^\]]+)\]:\s*(.*)$", lines[i])
        if not m:
            kept.append(lines[i])
            i += 1
            continue
        label, parts = m.group(1).strip(), [m.group(2).strip()]
        i += 1
        while i < len(lines) and (lines[i].startswith(("    ", "\t")) or not lines[i].strip()):
            if lines[i].strip():
                parts.append(lines[i].strip())
            i += 1
        definitions[label] = " ".join(p for p in parts if p)
    return "\n".join(kept), definitions


def inline(text: str, store: dict[str, str], footnotes: dict[str, str] | None = None,
           warnings: list | None = None) -> str:
    footnotes = footnotes or {}
    warnings = warnings if warnings is not None else []
    # 行内链接 [文本](url) → \href；URL 里的 % # & 需要转义
    def link_repl(m: re.Match[str]) -> str:
        # URL 由 hyperref 处理；可见标签仍是普通 LaTeX 文本，必须递归转义。
        label = inline(m.group(1), store, footnotes, warnings)
        url = m.group(2).replace("%", r"\%").replace("#", r"\#")
        return protect("\\href{" + url + "}{" + label + "}", "LINK", store)
    text = re.sub(r"(?<!!)\[([^\]]+)\]\((https?://[^)\s]+)\)", link_repl, text)

    def footnote_repl(m: re.Match[str]) -> str:
        label = m.group(1).strip()
        if label in footnotes:
            # 在引用处直接生成自动编号的 \footnote，避免 mark/text 配对错位。
            note = inline(footnotes[label], store, footnotes={}, warnings=warnings)
        else:
            warnings.append({"kind": "missing_footnote", "path": label,
                             "detail": "脚注引用没有对应定义，已插入明确标注的待补脚注"})
            note = "脚注 " + escape(label) + " 的定义未提供，需人工补充。"
        return protect("\\footnote{" + note + "}", "FNREF", store)

    text = re.sub(r"\[\^([^\]]+)\]", footnote_repl, text)
    # math first
    text = re.sub(r"\$\$(.+?)\$\$", lambda m: protect(m.group(1), "DISPLAYMATH", store), text)
    text = re.sub(r"(?<!\$)\$([^$\n]+)\$(?!\$)", lambda m: protect(m.group(1), "MATH", store), text)
    # citations: [@key] and [@a; @b]
    def cite_repl(m: re.Match[str]) -> str:
        keys = [k.strip().lstrip("@") for k in m.group(1).split(";") if k.strip()]
        return protect("\\cite{" + ",".join(keys) + "}", "CITE", store)
    text = re.sub(r"\[@([^\]]+)\]", cite_repl, text)
    text = escape(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", text)
    text = re.sub(r"`([^`]+)`", r"\\texttt{\1}", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\\emph{\1}", text)
    for token, value in store.items():
        if token in text:
            if token.startswith("@@LTXDISPLAYMATH"):
                text = text.replace(token, "\\[" + value + "\\]")
            elif token.startswith("@@LTXMATH"):
                text = text.replace(token, "\\(" + value + "\\)")
            elif token.startswith("@@LTXRAWBLOCK"):
                text = text.replace(token, value)
            else:
                text = text.replace(token, value)
    return text.strip()


def markdown_table(lines: list[str], store: dict[str, str],
                   footnotes: dict[str, str] | None = None,
                   warnings: list | None = None) -> str:
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in lines]
    if len(rows) < 2:
        return ""
    header = rows[0]
    has_sep = bool(re.fullmatch(r"[:\-\s|]+", lines[1]))
    body = rows[2:] if has_sep else rows[1:]
    n = len(header)
    aligns = "l" * n
    if has_sep:
        cells = [c.strip() for c in lines[1].strip().strip("|").split("|")]
        spec = []
        for cell in (cells + ["---"] * n)[:n]:
            left, right = cell.startswith(":"), cell.endswith(":")
            spec.append("c" if left and right else ("r" if right else "l"))
        aligns = "".join(spec)
    out = [r"\begin{table}[htbp]", r"\centering", r"\begin{tabular}{" + aligns + "}", r"\toprule"]
    out.append(" & ".join(inline(c, store, footnotes, warnings) for c in header) + r" \\")
    out.append(r"\midrule")
    for row in body:
        row = (row + [""] * n)[:n]
        out.append(" & ".join(inline(c, store, footnotes, warnings) for c in row) + r" \\")
    out += [r"\bottomrule", r"\end{tabular}", r"\caption{由 Markdown 表格转换}", r"\end{table}", ""]
    return "\n".join(out)


FENCE_RE = re.compile(r"^```(\w*)\s*$")
DISPLAY_RE = re.compile(r"\$\$(.+?)\$\$", re.S)
ENV_RE = re.compile(r"\\begin\{(equation\*?|align\*?|eqnarray\*?|gather\*?|"
                    r"table\*?|tabular\*?|figure\*?|verbatim|lstlisting)\}"
                    r".*?\\end\{\1\}", re.S)


def preprocess(md: str, store: dict[str, str]) -> str:
    """把不该被转义的块先摘出来：围栏代码、跨行公式、原生 LaTeX 环境。

    不摘的话，按行处理的换行公式会被逐字符转义（美元符号、下划线、花括号），
    编译直接报 "Missing $ inserted"。
    """
    out, buf, lang = [], [], None
    for line in md.splitlines():
        m = FENCE_RE.match(line.strip())
        if m and lang is None:
            lang = m.group(1) or "text"
            buf = []
            continue
        if m and lang is not None:
            code = "\n".join(buf)
            env = "lstlisting" if lang not in ("text", "") else "verbatim"
            block = ("\\begin{%s}\n%s\n\\end{%s}" % (env, code, env))
            out.append(protect(block, "RAWBLOCK", store))
            lang = None
            buf = []
            continue
        if lang is not None:
            buf.append(line)
            continue
        out.append(line)
    if lang is not None:                      # 代码块没闭合：退化为普通段落
        out.extend(buf)

    text = "\n".join(out)
    # 跨行 $$...$$ → 独立公式环境
    text = DISPLAY_RE.sub(
        lambda m: "\n\n" + protect("\\[" + m.group(1).strip() + "\\]", "RAWBLOCK", store) + "\n\n",
        text)
    # 原生 LaTeX 环境原样保留（不再逐字符转义）
    text = ENV_RE.sub(lambda m: protect(m.group(0), "RAWBLOCK", store), text)
    return text


def convert_body(md: str, store: dict[str, str],
                 base_dir: Path | None = None,
                 warnings: list | None = None) -> str:
    md, footnotes = extract_footnotes(md)
    md = preprocess(md, store)
    base_dir = base_dir or Path(".")
    warnings = warnings if warnings is not None else []
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    list_mode = None
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()
        if not line:
            if list_mode:
                out.append(f"\\end{{{list_mode}}}")
                list_mode = None
            i += 1
            continue
        if line.startswith("|") and i + 1 < len(lines) and lines[i + 1].strip().startswith("|"):
            table_lines = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i].strip())
                i += 1
            out.append(markdown_table(table_lines, store, footnotes, warnings))
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", line)
        if m:
            level = len(m.group(1))
            cmd = {1: "section", 2: "subsection", 3: "subsubsection", 4: "paragraph"}[level]
            out.append(f"\\{cmd}{{{inline(m.group(2), store, footnotes, warnings)}}}")
            i += 1
            continue
        m = re.match(r"^!\[(.*?)\]\((.+?)\)$", line)
        if m:
            caption, path = m.group(1), m.group(2)
            target = Path(path) if Path(path).is_absolute() else (base_dir / path)
            if target.exists():
                out += [
                    r"\begin{figure}[htbp]", r"\centering",
                    f"\\includegraphics[width=0.8\\textwidth]{{{escape(path)}}}",
                    f"\\caption{{{inline(caption, store, footnotes, warnings)}}}", r"\end{figure}", "",
                ]
            else:
                # 图缺失不能让整篇编译失败：放占位框并记进 warnings，交由 change_report 说明
                warnings.append({"kind": "missing_figure", "path": path,
                                 "detail": "图片文件不存在，已用占位框代替，未伪造图像"})
                out += [
                    r"\begin{figure}[htbp]", r"\centering",
                    r"\fbox{\parbox{0.8\textwidth}{\centering\ttfamily 缺图占位：" +
                    escape(path) + "}}",
                    f"\\caption{{{inline(caption, store, footnotes, warnings)}}}", r"\end{figure}", "",
                ]
            i += 1
            continue
        m = re.match(r"^[-*]\s+(.*)$", line)
        if m:
            if list_mode != "itemize":
                if list_mode:
                    out.append(f"\\end{{{list_mode}}}")
                out.append(r"\begin{itemize}")
                list_mode = "itemize"
            out.append(f"  \\item {inline(m.group(1), store, footnotes, warnings)}")
            i += 1
            continue
        m = re.match(r"^\d+\.\s+(.*)$", line)
        if m:
            if list_mode != "enumerate":
                if list_mode:
                    out.append(f"\\end{{{list_mode}}}")
                out.append(r"\begin{enumerate}")
                list_mode = "enumerate"
            out.append(f"  \\item {inline(m.group(1), store, footnotes, warnings)}")
            i += 1
            continue
        if list_mode:
            out.append(f"\\end{{{list_mode}}}")
            list_mode = None
        out.append(inline(line, store, footnotes, warnings))
        i += 1
    if list_mode:
        out.append(f"\\end{{{list_mode}}}")
    return "\n\n".join(out)


def _author_block(settings: dict, store: dict) -> str:
    """作者 + 单位 + 邮箱，按 LaTeX 惯例用 \\\\ 换行。"""
    parts = []
    if settings.get("author"):
        parts.append(escape(str(settings["author"])))
    if settings.get("affiliation"):
        parts.append(escape(str(settings["affiliation"])))
    if settings.get("email"):
        parts.append(r"\texttt{" + escape(str(settings["email"])) + "}")
    return r" \\ ".join(parts)


def _bib_snippet(settings: dict) -> str:
    style = settings.get("bibliographystyle") or "plainnat"
    return "\n".join([f"\\bibliographystyle{{{style}}}", "\\bibliography{refs}"])


def _ensure_packages(head: str, body: str, cjk: bool) -> str:
    """模板导言区缺什么补什么；已有则不动，避免重复加载。"""
    need = []
    if cjk and "ctex" not in head:
        need.append(r"\usepackage[UTF8]{ctex}")
    if "\\includegraphics" in body and "graphicx" not in head:
        need.append(r"\usepackage{graphicx}")
    if "\\begin{tabular}" in body and "booktabs" not in head:
        need.append(r"\usepackage{booktabs}")
    if any(mark in body for mark in ("$", "\\(", "\\[", "\\begin{equation}",
                                     "\\begin{align", "\\begin{gather}")) and "amsmath" not in head:
        need.append(r"\usepackage{amsmath,amssymb}")
    if "\\cite{" in body and "natbib" not in head and "biblatex" not in head:
        need.append(r"\usepackage{natbib}")
    if "\\href{" in body and "hyperref" not in head:
        need.append(r"\usepackage{hyperref}")
    if "\\begin{lstlisting}" in body and "listings" not in head:
        need.append(r"\usepackage{listings}")
    if not need:
        return head
    m = re.search(r"^.*\\documentclass.*$", head, re.M)
    if not m:
        return head + "\n" + "\n".join(need)
    return head[:m.end()] + "\n" + "\n".join(need) + head[m.end():]


def apply_template(template: Path, body: str, settings: dict, store: dict,
                   cjk: bool, title: str) -> str:
    """把正文填进模板，保留模板自己的导言区与版式。"""
    text = template.read_text(encoding="utf-8")
    author = _author_block(settings, store)
    begin, end = "\\begin{document}", "\\end{document}"

    if "%%BODY%%" in text:
        text = text.replace("%%BODY%%", body)
    elif begin in text and end in text:
        head, _, rest = text.partition(begin)
        middle_old, _, tail = rest.partition(end)
        keep_maketitle = "\\maketitle" in middle_old
        middle = "\n\n" + ("" if keep_maketitle else "\\maketitle\n\n") + body + "\n"
        text = head + begin + middle + end + tail
    else:
        raise SystemExit("ERROR: 模板里既没有 %%BODY%% 占位符，也没有 "
                         "\\begin{document}…\\end{document}，无法填充正文")

    # 模板自己没有参考文献声明时补一段，否则 \\cite 会排成 [?]
    has_bib = any(k in text for k in ("\\bibliography{", "\\printbibliography",
                                      "\\begin{thebibliography}", "\\addbibresource"))
    if not has_bib and end in text:
        text = text.replace(end, "\n" + _bib_snippet(settings) + "\n" + end, 1)

    # 标题与作者：模板已有就替换，没有就补在 \\begin{document} 之前
    title_tex = "\\title{" + inline(title, store) + "}"
    author_tex = "\\author{" + author + "}"
    pat_t = r"\\title\{(?:[^{}]|\{[^{}]*\})*\}"
    pat_a = r"\\author\{(?:[^{}]|\{[^{}]*\})*\}"
    if re.search(pat_t, text) and re.search(pat_a, text):
        text = re.sub(pat_t, lambda m: title_tex, text, count=1)
        text = re.sub(pat_a, lambda m: author_tex, text, count=1)
    elif re.search(pat_t, text):
        text = re.sub(pat_t, lambda m: title_tex + "\n" + author_tex, text, count=1)
    else:
        text = text.replace(begin, title_tex + "\n" + author_tex + "\n" + begin, 1)
    return _ensure_packages(text, body, cjk)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--settings", type=Path)
    ap.add_argument("--template", type=Path, help="把正文填入给定的 .tex 模板，保留模板导言区")
    ap.add_argument("--documentclass", help="覆盖 \\documentclass（默认 article）")
    ap.add_argument("--base-dir", type=Path, default=None,
                    help="解析图片相对路径的根目录（默认输入文件所在目录）")
    args = ap.parse_args()

    md = args.input.read_text(encoding="utf-8")
    settings = json.loads(args.settings.read_text(encoding="utf-8")) if args.settings else {}
    cjk = settings.get("cjk")
    if cjk is None:
        cjk = bool(re.search(r"[\u4e00-\u9fff]", md))
    title = settings.get("title") or (
        re.search(r"^#\s+(.+)$", md, re.M).group(1)
        if re.search(r"^#\s+(.+)$", md, re.M) else "Manuscript")
    store: dict[str, str] = {}
    warnings: list = []
    base_dir = args.base_dir or args.input.parent
    body = convert_body(md, store, base_dir=base_dir, warnings=warnings)
    # H1 已经用作 \title，去掉重复的章节标题
    body = re.sub(r"\\section\{" + re.escape(inline(title, store)) + r"\}\s*", "", body, count=1)

    template = args.template or (Path(settings["template"]) if settings.get("template") else None)
    if template:
        doc = apply_template(template, body, settings, store, cjk, title)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(doc, encoding="utf-8")
        warn_path = args.output.with_suffix(".warnings.json")
        warn_path.write_text(json.dumps(warnings, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"LaTeX -> {args.output} ({len(doc)} chars, cjk={cjk}, template={template.name})"
              + (f"，{len(warnings)} 条告警" if warnings else ""))
        return

    documentclass = args.documentclass or settings.get("documentclass") or "article"
    class_options = settings.get("class_options") or ("11pt,a4paper" if documentclass == "article" else "")
    class_line = "\\documentclass" + (f"[{class_options}]" if class_options else "") + "{" + documentclass + "}"
    packages = [
        r"\usepackage{amsmath,amssymb}",
        r"\usepackage{graphicx}",
        r"\usepackage{booktabs}",
        r"\usepackage{natbib}",
        r"\usepackage{hyperref}",
    ]
    if "\\begin{lstlisting}" in body:
        packages.insert(-1, r"\usepackage{listings}")
    if cjk and "ctex" not in documentclass:
        packages.insert(0, r"\usepackage[UTF8]{ctex}")
    preamble = "\n".join([
        class_line,
        r"\usepackage[margin=2.5cm]{geometry}",
        *packages,
        f"\\title{{{inline(title, store)}}}",
        f"\\author{{{_author_block(settings, store)}}}",
    ])
    tail = [_bib_snippet(settings), ""] if "\\cite{" in body else []
    doc = "\n".join([
        preamble, r"\date{\today}", "", r"\begin{document}", "", r"\maketitle", "",
        *(["\\begin{keywords}" + escape(str(settings["keywords"])) + "\\end{keywords}", ""]
          if settings.get("keywords") else []),
        body, "", *tail, r"\end{document}", "",
    ])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(doc, encoding="utf-8")
    warn_path = args.output.with_suffix(".warnings.json")
    warn_path.write_text(json.dumps(warnings, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"LaTeX -> {args.output} ({len(doc)} chars, cjk={cjk})"
          + (f"，{len(warnings)} 条告警" if warnings else ""))


if __name__ == "__main__":
    main()
