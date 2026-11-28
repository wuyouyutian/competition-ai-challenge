# -*- coding: utf-8 -*-
"""
nb_scaffold.py —— 生成「必须先填、填不实就会被查出来」的笔记骨架。

它不写内容，只写结构：按章节目录把笔记框架搭好，每个事实槽位都留成
  - <一句话结论>【pN】"<原文原话>"
的空模板，并附上「这一节该回答什么问题」。

为什么要有这一步：直接让模型「写一篇结构化笔记」，它会写得很顺，
但顺 ≠ 有据。骨架把所有结论都变成待填的格子，填的时候必须先找到原话，
这一步就把幻觉挡在写作之前。

用法:
    python nb_scaffold.py 论文.pdf -o notes.md
    python nb_scaffold.py 论文.pdf -o notes.md --slots 4
"""

import sys, os, re, argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nb_pdf

# 学术论文里值得单独成节的标题关键词（中英文）
SECTION_KEYS = [
    (r"abstract", "摘要"),
    (r"^1\.?\s*introduction|^introduction|^引言|^绪论", "引言：问题是什么"),
    (r"experimental|methods?|materials? and methods|实验", "方法：怎么做的"),
    (r"results?|结果", "结果：看到了什么"),
    (r"discussion|讨论", "讨论：为什么"),
    (r"conclusions?|结论", "结论：所以呢"),
]

# 章节编号前缀：`1.` `2.3.` `第二章` `第 3 节` `一、`
_SCAF_NUM_RE = re.compile(r"^\s*(?:\d{1,2}(?:\.\d{1,2}){0,2}\.?|第\s*[一二三四五六七八九十\d]+\s*[章节]|[一二三四五六七八九十]+、)\s*")

# 目录行的点线引导符：`1 绪论 ..................... 1`。
# 三个以上的连续点号在正文里不会出现，中文论文偶尔用 `……` 或 `···`。
TOC_LEADER_RE = re.compile(r"\.{3,}|\u2026{2,}|\u00b7{3,}")


def _looks_like_heading(line):
    """
    只认「短的、像标题的行」。
    早期实现只要行内含到 introduction/实验 这类词就当成章节，实测会把
      「1. 引言部分说明了这个问题。」「本实验采用真空电弧熔炼……」
    这类正文行也收进来，骨架就多出几个空槽位。标题的两个硬特征：
    短（中英文阈值不同）且不以句末/句中停顿标点结尾。
    """
    if not line or len(line) > 90:
        return False
    cjk = sum(1 for c in line if "\u4e00" <= c <= "\u9fff")
    max_len = 40 if cjk >= 2 else 60
    body = _SCAF_NUM_RE.sub("", line).strip()
    if not body or len(body) > max_len:
        return False
    if body.rstrip().endswith(("。", "．", ".", "；", ";", "，", ",", "：", ":")):
        return False
    return True


def guess_sections(pdf_path, page_offset=0, max_scan=None, with_pages=False):
    """
    猜这篇文章的章节骨架。

    为什么默认要扫全文而不是前 6 页：中文硕论的前 12 页全是封面、答辩页、
    中英文摘要、目录、图目录、表目录、符号表，真正的「1 绪论」在第 13 页，
    「结果与讨论」在 40 页之后；Wiley 论文把 Experimental Section 放在正文之后。
    只扫前 6 页会一个正文章节都找不到，骨架退化成四段空模板。
    文本提取是这个脚本最便宜的一步（35 篇全库 1 秒/篇的量级），不值得为它省。

    with_pages=True 时返回 [(section_label, 起始物理页), ...]，
    nb_quote --draft 用它把候选引文按真实章节分块，而不是按页数均分。

    猜不准不重要 —— 用户/模型可以改，骨架的作用是逼出「每节要回答什么」。
    """
    doc = nb_pdf.Doc(pdf_path, page_offset=page_offset)
    found = []
    try:
        last = doc.npages if not max_scan else min(doc.npages, max_scan)
        for physical in range(1, last + 1):
            text = doc.page_text(doc.display_page(physical))
            for raw in text.split("\n"):
                line = raw.strip()
                # 目录行：`1 绪论 .................... 1`。
                # 点线引导符是目录独有的，正文标题不会有；不排掉的话
                # 目录页会把所有章节名一次性喂进来，顺序全乱。
                if TOC_LEADER_RE.search(line):
                    continue
                if not _looks_like_heading(line):
                    continue
                # 去掉编号前缀再匹配：「1 绪论」要去掉 `1 ` 才会命中 `^绪论`；
                # 「2.3. Results and Discussion」去掉 `2.3. ` 才不会要求标题以数字开头。
                body = _SCAF_NUM_RE.sub("", line).strip().lower()
                # 带编号的行（`1. Introduction`、`第二章 实验方法`）才允许长标题；
                # 不带编号的行必须是**短标题**，否则会把正文行当章节。
                # 真实误判：Guo 2025 p10 的正文行
                #   `This multi-scale research method and the structure-function`
                # 59 个字符、不含句末标点、含 method → 被当成「方法」节，
                # 于是草稿里「方法」那节装的是 p10 的结论段。
                has_num = bool(_SCAF_NUM_RE.match(line))
                if not has_num and len(body) > 32:
                    continue
                for pat, label in SECTION_KEYS:
                    if re.search(pat, body) and label not in [f[1] for f in found]:
                        found.append((physical, label))
                        break
    finally:
        doc.close()
    # with_pages=True 时返回**文档顺序**（页序 + 同页内的行序），因为调用方
    # （nb_quote --draft）要靠它算章节的页码区间；同一页上常有 `3. Conclusion`
    # 和 `4. Experimental Section` 两个标题，谁在前面决定了句子归谁。
    # with_pages=False 时按写作逻辑顺序返回（摘要→引言→方法→结果→讨论→结论），
    # 拿来做笔记骨架；不按页排是因为 Wiley/Elsevier 把 Experimental 放在结论之后。
    seen, doc_order = set(), []
    for page, label in found:
        if label in seen:
            continue
        seen.add(label)
        doc_order.append((label, page))
    if with_pages:
        return doc_order
    order = [lab for _, lab in SECTION_KEYS]
    return [lab for lab in order if lab in seen]


def build(pdf_path, out_path, page_offset=0, slots=3, sections=None):
    doc = nb_pdf.Doc(pdf_path, page_offset=page_offset)
    try:
        npages = doc.npages
        empty = doc.empty_pages()
    finally:
        doc.close()
    if sections is None:
        sections = guess_sections(pdf_path, page_offset)
    if not sections:
        sections = ["读完后填：这篇论文要解决的问题", "读完后填：用了什么方法",
                    "读完后填：得到什么结果", "读完后填：结论与局限"]

    L = []
    L.append("# %s —— 结构化笔记" % os.path.splitext(os.path.basename(pdf_path))[0])
    L.append("")
    L.append("> 原文: `%s`  " % os.path.basename(pdf_path))
    L.append("> 共 %d 页%s  " % (npages, ("，其中 %d 页无文本层" % len(empty)) if empty else ""))
    L.append("> 本文件由 nb_scaffold.py 生成骨架，**每条结论都必须带页码和原话**，")
    L.append("> 写完用 `python scripts/nb_verify.py 本文件.md 原文.pdf` 校验。")
    L.append("")
    L.append("## 一句话结论")
    L.append("")
    L.append("- 这篇论文最想说的一句话是：<填>【pN】\"<原话>\"")
    L.append("")
    for sec in sections:
        L.append("## %s" % sec)
        L.append("")
        for i in range(slots):
            L.append("- <结论 %d>【pN】\"<原话 %d>\"" % (i + 1, i + 1))
        L.append("")
    L.append("## 我的判断（主观，不需要页码）")
    L.append("")
    L.append("- 这篇最有价值的地方：")
    L.append("- 可疑或没讲清的地方：")
    L.append("- 跟我们课题的关系：")
    L.append("")
    L.append("---")
    L.append("")
    L.append("### 引用格式说明")
    L.append("")
    L.append("每条结论写成：`结论文字【p12】\"原文里的原话\"`")
    L.append("")
    L.append("- 页码是 **PDF 物理页**（扫描书有书页偏移时，用 `--page-offset` 统一换算）")
    L.append("- 引文必须是**原文里连续的一段**，可以用 `...` 表示省略中间部分")
    L.append("- 不要翻译完再当引文 —— 中文笔记引中文原文，英文原文引英文原句")
    L.append("- 「我的判断」这一节是主观内容，不需要页码，也不参与校验")

    text = "\n".join(L) + "\n"
    # 输出目录可能不存在，自动建（否则 FileNotFoundError 很难看）
    parent = os.path.dirname(os.path.abspath(out_path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)
    return out_path, sections


def main():
    nb_pdf.utf8_console()
    ap = argparse.ArgumentParser(description="生成结构化笔记骨架（带溯源槽位）")
    ap.add_argument("pdf")
    ap.add_argument("-o", "--out", default=None, help="输出 md 路径（默认 <PDF名>.notes.md）")
    ap.add_argument("--page-offset", type=int, default=0)
    ap.add_argument("--slots", type=int, default=3, help="每节留几个结论槽位（默认 3）")
    args = ap.parse_args()

    out = args.out or (os.path.splitext(args.pdf)[0] + ".notes.md")
    path, secs = build(args.pdf, out, args.page_offset, args.slots)
    print("[nb_scaffold] 已生成骨架: %s" % path)
    print("[nb_scaffold] 章节: " + " / ".join(secs))


if __name__ == "__main__":
    main()
