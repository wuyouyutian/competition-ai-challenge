#!/usr/bin/env python3
"""Assemble notes.json into a structured Markdown note and an interactive offline HTML note.

Usage:
    python build_notes.py notes.json -o 结构化笔记.md --html 结构化笔记.html

Only the Python 3.9+ standard library is required.
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path


EMPTY = "（未抽取到：原文没有匹配的句子，需人工补写）"


def esc(s: str) -> str:
    return html.escape(str(s))


def as_text(value) -> str:
    """字段可能是字符串、列表（每项一句原文）或 None；统一成可读文本。"""
    if value is None or value == "" or value == []:
        return EMPTY
    if isinstance(value, (list, tuple)):
        return "\n".join(f"- {v}" for v in value)
    return str(value)


def md_link(loc: dict | None) -> str:
    if not loc:
        return "（定位缺失）"
    parts = []
    if "chunk" in loc:
        parts.append(f"块 {loc['chunk']}")
    if "paragraph" in loc:
        parts.append(f"段 {loc['paragraph']}")
    if "table" in loc:
        parts.append(f"表 {loc['table']}")
    if "figure" in loc:
        parts.append(f"图 {loc['figure']}")
    if "field" in loc:
        parts.append(str(loc["field"]))
    if "section" in loc:
        parts.append(str(loc["section"]))
    return " · ".join(parts) if parts else "（定位缺失）"


def render_md(d: dict) -> str:
    meta = d.get("meta", {})
    tldr = d.get("tldr", {})
    s = d.get("structured", {})
    rel = d.get("relations", [])
    unc = d.get("uncertainty", {})

    L = []
    L.append(f"# {meta.get('title', '（标题未知）')}")
    L.append("")
    L.append(f"- **作者**：{meta.get('authors', 'unknown')}")
    L.append(f"- **期刊/会议**：{meta.get('venue', 'unknown')}")
    L.append(f"- **年份**：{meta.get('year', 'unknown')}")
    if meta.get("doi"):
        L.append(f"- **DOI**：{meta['doi']}")
    if meta.get("domain"):
        L.append(f"- **领域**：{meta['domain']}")
    L.append("")
    L.append("## 速览（tldr）")
    L.append("")
    L.append(f"> {tldr.get('one_liner') or EMPTY}")
    L.append("")
    L.append("**关键结论**")
    L.append("")
    for i, kf in enumerate(tldr.get("key_findings", []), 1):
        L.append(f"{i}. {kf.get('claim', '')}  `[{md_link(kf.get('locator'))}]`")
    L.append("")
    L.append("## 研究问题")
    L.append("")
    L.append(as_text(s.get("research_question")))
    L.append("")
    L.append("## 方法")
    L.append("")
    L.append(as_text(s.get("method")))
    L.append("")
    L.append("## 关键发现")
    L.append("")
    if s.get("findings"):
        for i, f in enumerate(s["findings"], 1):
            L.append(f"### 发现 {i}")
            L.append("")
            L.append(f"- **结论**：{f.get('claim', '')}")
            if f.get("evidence"):
                L.append(f"- **证据**：{f['evidence']}")
            L.append(f"- **定位**：`{md_link(f.get('locator'))}`")
            L.append("")
    else:
        L.append("（未填写）")
        L.append("")
    L.append("## 数值指标")
    L.append("")
    if s.get("metrics"):
        L.append("| 指标 | 数值 | 单位 | 条件 | 定位 |")
        L.append("|---|---|---|---|---|")
        for mt in s["metrics"]:
            L.append(f"| {mt.get('name', '')} | {mt.get('value', '')} | {mt.get('unit', '')} | {mt.get('condition', '')} | {md_link(mt.get('locator'))} |")
        L.append("")
    else:
        L.append("（未填写）")
        L.append("")
    L.append("## 图表清单")
    L.append("")
    if s.get("figures_tables"):
        for ft in s["figures_tables"]:
            L.append(f"- **{ft.get('kind', '')} {ft.get('number', '')}**：{ft.get('caption', '')}  `[{md_link(ft.get('locator'))}]`")
        L.append("")
    else:
        L.append("（未填写）")
        L.append("")
    L.append("## 贡献")
    L.append("")
    L.append(as_text(s.get("contributions")))
    L.append("")
    L.append("## 局限与未来工作")
    L.append("")
    L.append(as_text(s.get("limitations")))
    L.append("")
    if s.get("open_questions"):
        L.append("## 开放问题")
        L.append("")
        for q in s["open_questions"]:
            L.append(f"- {q}")
        L.append("")
    if rel:
        L.append("## 关键关系")
        L.append("")
        L.append("| 主体 | 关系 | 客体 | 证据 |")
        L.append("|---|---|---|---|")
        for r in rel:
            L.append(f"| {r.get('subject', '')} | {r.get('predicate', '')} | {r.get('object', '')} | {r.get('evidence', '')[:60]} |")
        L.append("")
    if unc.get("items") or unc.get("unreported"):
        L.append("## 不确定项与未报告")
        L.append("")
        for it in unc.get("items", []):
            L.append(f"- {it.get('detail', '')}")
        for u in unc.get("unreported", []):
            L.append(f"- 未报告：{u}")
        L.append("")
    return "\n".join(L).strip() + "\n"


def render_html(d: dict) -> str:
    md = render_md(d)
    # Minimal, self-contained HTML with the Markdown as <pre>-styled body and a
    # collapsible structure is overkill; keep it simple but interactive enough:
    # render a styled document using the same content, escaping markdown as text.
    # For a richer view, we embed a tiny JS to toggle sections.
    return f"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(d.get('meta', {}).get('title', '结构化笔记'))}</title>
<style>
:root {{ --fg:#1f2937; --bg:#ffffff; --accent:#2563eb; --muted:#6b7280; --line:#e5e7eb; }}
@media (prefers-color-scheme: dark) {{ :root {{ --fg:#e5e7eb; --bg:#111827; --accent:#60a5fa; --muted:#9ca3af; --line:#374151; }} }}
* {{ box-sizing:border-box; }}
body {{ font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif; color:var(--fg); background:var(--bg); margin:0; line-height:1.6; }}
main {{ max-width:860px; margin:0 auto; padding:24px 20px 80px; }}
h1 {{ font-size:1.5rem; margin:0 0 12px; }}
h2 {{ font-size:1.15rem; border-bottom:1px solid var(--line); padding-bottom:6px; margin:28px 0 12px; cursor:pointer; user-select:none; }}
h2::before {{ content:'▾ '; color:var(--accent); }}
h2.collapsed::before {{ content:'▸ '; }}
h2.collapsed + * {{ display:none; }}
.meta {{ color:var(--muted); font-size:.9rem; }}
blockquote {{ border-left:3px solid var(--accent); margin:0; padding:4px 14px; color:var(--muted); }}
table {{ border-collapse:collapse; width:100%; font-size:.9rem; margin:8px 0; }}
th,td {{ border:1px solid var(--line); padding:6px 9px; text-align:left; vertical-align:top; }}
th {{ background:var(--line); }}
code, .loc {{ font-family:ui-monospace,'Cascadia Code',Consolas,monospace; font-size:.85em; background:var(--line); padding:1px 5px; border-radius:4px; }}
ul {{ margin:6px 0 6px 20px; }}
</style>
</head>
<body>
<main id="main">
<div class="meta">生成自 literature-structured-notes · 离线可用 · 点击章节标题折叠</div>
<div id="content"></div>
</main>
<script>
const DATA = {json.dumps(d, ensure_ascii=False).replace("</", "<\\/")};
const esc = s => String(s).replace(/[&<>"]/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));
const loc = l => l ? '块 '+l.chunk : '';
document.getElementById('content').innerHTML = '';
function addSection(title, html) {{
  const h = document.createElement('h2'); h.textContent = title;
  const div = document.createElement('div'); div.innerHTML = html;
  h.addEventListener('click', () => {{ h.classList.toggle('collapsed'); }});
  document.getElementById('content').append(h, div);
}}
const m = DATA.meta || {{}}, t = DATA.tldr || {{}}, s = DATA.structured || {{}};
document.getElementById('content').insertAdjacentHTML('beforeend',
  '<h1>'+esc(m.title||'（标题未知）')+'</h1>' +
  '<div class="meta">作者：'+esc(m.authors||'unknown')+' · '+esc(m.venue||'unknown')+' · '+esc(m.year||'unknown')+(m.doi?' · DOI:'+esc(m.doi):'')+'</div>');
addSection('速览（tldr）', '<blockquote>'+esc(t.one_liner||'')+'</blockquote><ul>'+(t.key_findings||[]).map(k=>'<li>'+esc(k.claim||'')+' <code class="loc">['+esc(loc(k.locator)||'')+']</code></li>').join('')+'</ul>');
addSection('研究问题', '<p>'+esc(Array.isArray(s.research_question)?s.research_question.join('；'):(s.research_question||'（未抽取到）'))+'</p>');
addSection('方法', '<p>'+esc(Array.isArray(s.method)?s.method.join('；'):(s.method||'（未抽取到）'))+'</p>');
addSection('关键发现', (s.findings||[]).map((f,i)=>'<h3>发现 '+(i+1)+'</h3><p><b>结论</b>：'+esc(f.claim||'')+'</p>'+(f.evidence?'<p><b>证据</b>：'+esc(f.evidence)+'</p>':'')+'<p><code class="loc">'+esc(loc(f.locator)||'')+'</code></p>').join('') || '<p>（未填写）</p>');
addSection('数值指标', (s.metrics||[]).length ? '<table><tr><th>指标</th><th>数值</th><th>单位</th><th>条件</th></tr>'+s.metrics.map(x=>'<tr><td>'+esc(x.name||'')+'</td><td>'+esc(x.value||'')+'</td><td>'+esc(x.unit||'')+'</td><td>'+esc(x.condition||'')+'</td></tr>').join('')+'</table>' : '<p>（未填写）</p>');
addSection('图表清单', (s.figures_tables||[]).map(x=>'<li>'+esc(x.kind||'')+' '+esc(x.number||'')+'：'+esc(x.caption||'')+'</li>').join('') || '<p>（未填写）</p>');
addSection('贡献', '<ul>'+((Array.isArray(s.contributions)?s.contributions:[s.contributions]).filter(Boolean).map(x=>'<li>'+esc(x)+'</li>').join('')||'<li>（未抽取到）</li>')+'</ul>');
addSection('局限与未来工作', '<ul>'+((Array.isArray(s.limitations)?s.limitations:[s.limitations]).filter(Boolean).map(x=>'<li>'+esc(x)+'</li>').join('')||'<li>（未抽取到）</li>')+'</ul>');
</script>
</body>
</html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("notes", type=Path, help="notes.json")
    ap.add_argument("-o", "--output", type=Path, required=True, help="Markdown output path")
    ap.add_argument("--html", dest="html_out", type=Path, help="HTML output path")
    args = ap.parse_args()

    d = json.loads(args.notes.read_text(encoding="utf-8"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_md(d), encoding="utf-8")
    if args.html_out:
        args.html_out.parent.mkdir(parents=True, exist_ok=True)
        args.html_out.write_text(render_html(d), encoding="utf-8")
    print(f"OK: {args.output}" + (f" + {args.html_out}" if args.html_out else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
