# -*- coding: utf-8 -*-
"""
mp_parse.py —— 学术/技术 PDF 结构化解析器（文本层优先，扫描件回退 OCR）

用法:
    python mp_parse.py <pdf路径> [-o 输出目录] [--ocr] [--dpi 200] [--lang zh-Hans-CN]

输出:
    <输出目录>/<文件名>.md           结构化 Markdown（正文 + 图注 + 表格）
    <输出目录>/<文件名>.json         完整结构（含每个块的坐标、页码、类型）
    <输出目录>/figs/                  裁出来的图片区（PNG），按 Fig.N 命名
    <输出目录>/<文件名>.report.txt    解析质量报告（哪些页没文本层、哪些图没配到图注）

设计原则:
    1. 不猜。任何字段拿不到就留空并写进 report，不用幻觉填空。
    2. 页码可追溯。每个块都带 page（1-based，PDF 物理页）和 bbox。
    3. 图优先。SEM/TEM/XRD、形貌照片、谱图、流程框图等图区单独裁出，图注与正文互链。
"""

import sys, os, re, json, argparse, subprocess, tempfile, shutil, hashlib, time
import math
import statistics
import xml.etree.ElementTree as ET

# ---------- 依赖检查（缺库时给人话，不是 traceback） ----------

def _winocr_script():
    """Windows OCR 的 PowerShell 脚本路径（源码内嵌在 mp_winocr.py，运行时落临时文件）。"""
    try:
        import mp_winocr
        return mp_winocr.script_path()
    except Exception:
        return None

def _utf8_console():
    """Windows 控制台默认 GBK，中文诊断信息会变乱码。强制 UTF-8。"""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

_utf8_console()

LAST_ERROR = None


def _die(msg):
    """致命错误：写 stderr 后退出。错误文本同时存进 LAST_ERROR，
    供 case_runner 在 SystemExit 分支里写进 result.json（退出码 2 本身不带信息）。"""
    global LAST_ERROR
    LAST_ERROR = msg
    sys.stderr.write("\n[mp_parse] 错误: " + msg + "\n")
    sys.exit(2)

# 依赖不是硬闸：没有 pymupdf 时降级为 Poppler 文本/bbox 解析（见 parse_text_only），
# 而不是让 import 阶段直接 exit —— 否则调用方连一份失败结果都写不出来。
PYMUPDF_ERROR = None
pymupdf = None
try:
    import pymupdf
except ImportError:
    try:
        import fitz as pymupdf
    except ImportError as _exc:
        PYMUPDF_ERROR = _exc


# ---------- 图注识别 ----------

# 图号允许分级：1 / 1.2 / 2.3.1 / 1-2。中文硕论的「图 1.8」如果只抓第一个数字，
# 后面 8 张图全会被记成 number="1"，下游按号索引立刻撞车。
NUM_PAT = r"(\d+(?:[.\-–]\d+)*[a-zA-Z]?)"

# 第 1 组 = 编号，第 2 组 = 编号后的分隔标点（可能为空），第 3 组 = 图注正文
CAPTION_RE = re.compile(
    r"^\s*(?:fig(?:ure)?|FIG(?:URE)?)\.?\s*" + NUM_PAT + r"\s*([.:：|])?\s*(.*)$",
    re.IGNORECASE,
)
TABLE_CAPTION_RE = re.compile(
    r"^\s*(?:table|TABLE|Table)\.?\s*" + NUM_PAT + r"\s*([.:：|])?\s*(.*)$",
    re.IGNORECASE,
)
# 中文期刊常见写法
CAPTION_CN_RE = re.compile(
    r"^\s*图\s*" + NUM_PAT + r"\s*([.:：])?\s*(.*)$"
)

# 目录/图目录行：标题 + 点线引导符 + 页码。这类行和图注长得一模一样，
# 但它是目录条目，页码是「图注所在页」而不是「目录页」，必须排除。
TOC_DOT_LEADER_RE = re.compile(r"\.{3,}|\u2026{2,}|\u30fb{3,}")

# 图目录/插图清单的标题。中文硕论常单独排一页「图目录」，
# 这一页（以及紧接的续页）里每条「图 x.x …」都是目录条目，不能当图注。
TOC_HEAD_RE = re.compile(
    r"图\s*目\s*录|插\s*图\s*目\s*录|插\s*图\s*清\s*单|图\s*清\s*单"
    r"|list\s+of\s+figures|list\s+of\s+illustrations",
    re.IGNORECASE,
)

def _looks_like_body(sep, rest):
    """
    区分「图注」和「正文里提到图的句子」。
    正文引用形如 "Figure 4a illustrates the anisotropy…"：编号后没有标点，
    且紧跟一个小写开头的动词。真正的图注要么编号后有标点（Figure 4. / Fig. 4:），
    要么后面直接接大写或中文的名词短语（Figure 4 The initial…）。
    """
    if sep:
        return False
    if not rest:
        return False
    c = rest[0]
    if c.isascii() and c.islower():
        return True
    return False

CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def _strip_ctrl(s):
    """
    去掉不可见控制字符。PDF 排版层常把它们插在字符之间当分隔符，
    不剥掉会让「图7」变成「图\x017」，所有图注正则都失效。
    """
    return CTRL_RE.sub("", s)


def is_caption(text):
    """
    判断一个文本块是不是图注/表注。返回 (kind, number, rest) 或 None。
    rest 会跨行拼接：很多期刊把图注编号放第一行、正文放第二行
    （如 Annals of Reviews 的 "Figure1\nAsnapshot..."）。
    """
    text = _strip_ctrl(text)
    lines = [l.strip() for l in text.strip().split("\n") if l.strip()]
    if not lines:
        return None
    # 目录区的图目录条目长得和图注完全一样，区别只有点线引导符和行末页码。
    # 放进来会让 md 里出现一批「页码是目录页、正文却是图注」的假图注。
    if TOC_DOT_LEADER_RE.search(lines[0]):
        return None
    first = lines[0]
    tail = " ".join(lines[1:]).strip()

    for pat, kind in ((TABLE_CAPTION_RE, "table"), (CAPTION_RE, "figure"), (CAPTION_CN_RE, "figure")):
        m = pat.match(first)
        if not m:
            continue
        sep = m.group(2)
        rest = (m.group(3) or "").strip()
        if not rest:
            rest = tail          # 编号后本行无内容 -> 用后续行判断
        if _looks_like_body(sep, rest):
            continue
        return (kind, m.group(1), rest)
    return None


def split_caption_tail(text):
    """
    图注块里经常「藏」着紧跟其后的章标题：PDF 按版面把相邻行合成一个块，
    「图 1.8 论文的结构关系图 / Fig. 1.8 Structure diagram / 2 实验设备与实验方法」
    会整块落进来，结果章标题被当图注吃掉，md 里 `## 2 实验设备与实验方法` 直接消失。

    返回 (caption_text, heading_text)；没有可拆的返回 None。
    """
    lines = [l for l in text.split("\n") if l.strip()]
    if len(lines) < 2:
        return None
    head = lines[-1].strip()
    cap = "\n".join(lines[:-1])
    if not is_caption(cap):
        return None
    if is_caption(head):          # 中英双语图注的正常第二行，不是标题
        return None
    if not section_of(head, 0):   # 末行不像章节标题，别动它
        return None
    return cap, head


# ---------- 章节标题识别 ----------

SECTION_PAT = [
    # 阿拉伯编号 1. / 1.1 / 2.3.1（标题部分允许长，期刊常把长标题折行）
    # 标题正文允许只有 1 个字：「1. 引言」「2. 讨论」这类两字标题实测会被漏掉，
    # 因为原来要求编号后至少 3 个字。上限仍是 160，靠 section_of 的其它判据
    # （长度上限、句末标点、单字符行）挡住正文被误判。
    (re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+([A-Z\u4e00-\u9fff][^\n]{1,160})$"), "num"),
    # 罗马数字（仅全大写词开头，避免误伤参考文献里的 "C. T. Liu"）
    (re.compile(r"^\s*[IVX]{1,4}\.\s+([A-Z][A-Z\s]{3,60})$"), "roman"),
    # 中文教材/讲义/说明书常见：第二节 …、第三章 …（限长，避免把正文首句当标题）
    (re.compile(r"^\s*第\s*[一二三四五六七八九十百零〇0-9]{1,3}\s*[章节篇编部]\s*[^\n]{1,40}$"), "cn"),
]
# 常见固定章节名（英文 + 中文），用来兜底
SECTION_WORDS = {
    "abstract": "Abstract", "摘要": "摘要",
    "introduction": "Introduction", "引言": "引言", "前言": "引言",
    "experimental": "Experimental", "experimental section": "Experimental",
    "methods": "Methods", "materials and methods": "Methods", "method": "Methods",
    "实验": "Experimental", "实验方法": "Experimental", "实验部分": "Experimental",
    "results": "Results", "results and discussion": "Results and Discussion",
    "discussion": "Discussion", "结论": "Conclusion",
    "references": "References", "参考文献": "References",
    "acknowledgements": "Acknowledgements", "acknowledgments": "Acknowledgements",
    "致谢": "Acknowledgements",
    # 中文文献（尤其硕博论文、教材、讲义）常见两字/短标题，原文不长但确实是章节名。
    # 只收不会出现在正文句首的固定词，避免把「讨论这个问题之前…」这类句子误判成标题
    # （section_of 另有「行内有逗号句号就否决」的判据兜底）。
    "讨论": "Discussion", "分析与讨论": "Discussion",
    "方法": "Methods", "材料与方法": "Methods",
    "总结": "Conclusion", "小结": "Conclusion", "总结与展望": "Conclusion",
    "结果与分析": "Results", "实验结果": "Results",
    "综述": "Introduction", "概述": "Introduction",
}

def section_of(block_text, page):
    """粗略判断一块文本是不是章节标题。返回规范化标题或 None。"""
    lines = [l.strip() for l in block_text.strip().split("\n") if l.strip()]
    if not lines or len(lines) > 3:
        return None
    # 公式碎片（10^-2、上下标层）常被拆成单字符块，拼起来像「2 N P 接近熔炼室…」。
    # 真标题不会出现连续的单字符行。
    if any(len(l) <= 1 for l in lines[:-1]):
        return None
    # 多行标题合并成一行（期刊排版常把长标题折成两行）
    first = " ".join(lines)
    first = re.sub(r"\s{2,}", " ", first).strip()
    if len(first) > 120:
        return None
    # 纯编号（"2"、"3.4."）后面没有标题词，不是标题
    if re.fullmatch(r"[\d\s.\-]+", first):
        return None
    # 句子标点说明这是正文，不是标题：实测「20 世纪50 年代初，W. G. Pfann…」
    # 和「2.1 所示，后续的实验…」都会被数字开头的正则误判成标题
    if re.search(r"[，。；、]", first):
        return None
    # 问句不是章节标题。中文讲义/教材的「学习目标」页常写成
    #   「1. 大模型预训练的任务与全流程是什么？」
    # 这类行会被编号正则命中。判据取「行尾是问号」而不是「含问号」，
    # 避免误伤「Is X the same as Y? A study of…」这种正文里带问号的标题。
    if first.rstrip().endswith(("？", "?")):
        return None
    # 纯固定词命中
    key = first.lower().rstrip(":：. ")
    if key in SECTION_WORDS:
        return SECTION_WORDS[key]
    # 编号标题
    for pat, _kind in SECTION_PAT:
        m = pat.match(first)
        if m:
            # 排除「1.5 g」「3.5 mm」这类数值
            if re.match(r"^\s*\d+\.\d+\s*(?:g|mg|mm|nm|um|μm|mL|ml|°C|h|min|s|%|mol|M)\b", first, re.I):
                return None
            # 编号后面的「标题」带明显行文词，说明这是被数字开头的正文而非标题。
            # 放宽标题最短长度（允许「1. 引言」这类两字标题）之后，实测会误判
            # 「2. 讨论这个问题之前」「3. 结果与讨论表明」——这些是正文句首。
            title = first.split(None, 1)[1] if " " in first else ""
            if re.search(r"(这个|这些|这种|那样|表明|说明|之前|之后|上面|下面|如下|可见|所示)", title):
                return None
            return first
    return None


# ---------- 图区裁剪 ----------

def find_figure_regions(page, page_has_text=True):
    """
    返回本页所有位图图区 [(xref, bbox, w, h)]。
    过滤三类噪声：
      1. 页眉 logo、装饰线（太小/太扁）
      2. 整页扫描图（页面无文本层时，整页就是一张图，不是插图）
    """
    page_area = page.rect.width * page.rect.height
    out = []
    for info in page.get_image_info(xrefs=True):
        w, h = info.get("width", 0), info.get("height", 0)
        bbox = info.get("bbox")
        if not bbox:
            continue
        bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if bw < 60 or bh < 40:
            continue          # 页眉 logo / 装饰线
        if bh < 12:
            continue
        # 只占页面不到 0.6% 的图几乎必然是页眉 logo、ORCID 图标、
        # 出版社水印这类装饰件 —— 真正的插图不会这么小。
        if bw * bh < 0.006 * page_area:
            continue
        # 页眉区域里略大一点的图同样不会是正文插图（出版社 logo、期刊徽标），
        # 首页页眉尤其常见。
        if bbox[1] < 0.10 * page.rect.height and bw * bh < 0.02 * page_area:
            continue
        # 整页扫描：无文本层页 + 图区占页面 70% 以上 → 这是扫描底图，不是插图
        if (not page_has_text) and (bw * bh) > 0.70 * page_area:
            continue
        out.append((info.get("xref"), bbox, w, h))
    return out


def assign_caption_to_figure(figs, captions, page_h):
    """
    把图注配给图区。规则：同一页上，图注块在图的**下方**且垂直距离最近者配对；
    若图注在图上方（部分期刊），则取上方最近。返回 {fig_index: caption_text}。
    """
    if not figs or not captions:
        return {}
    pairs = []
    for fi, (_xref, bbox, _w, _h) in enumerate(figs):
        fig_bottom = bbox[3]
        fig_top = bbox[1]
        fig_left = bbox[0]
        fig_right = bbox[2]
        for ci, cap in enumerate(captions):
            cb = cap["bbox"]
            cap_top, cap_bottom = cb[1], cb[3]
            cap_right = cb[2]
            # 允许最多 12pt 的纵向重叠：中文硕论里图注常紧贴图底，
            # 图区 bbox 会把图注那一行也吃进去，严格比较就永远配不上。
            if cap_top >= fig_bottom - 12:     # 图注在下方（容许 12pt 重叠）
                # 纵向相邻的图注必须和图在同一栏，否则会把隔壁栏的图注配过来
                # （双页拼版、双栏排版都会这样）。判据用「图注中心是否落在图的
                # 横向范围内」，不能用宽度比例：PDF 常把一条图注拆成好几个块
                # （上标 ′ 单独成块），碎片块很窄，用比例会误杀正确配对。
                cap_cx = (cb[0] + cap_right) / 2.0
                tol = 0.35 * (fig_right - fig_left)
                if not ((fig_left - tol) <= cap_cx <= (fig_right + tol)):
                    continue
                d = max(0.0, cap_top - fig_bottom)
            elif cap_bottom <= fig_top:        # 图注在上方
                cap_cx = (cb[0] + cap_right) / 2.0
                tol = 0.35 * (fig_right - fig_left)
                if not ((fig_left - tol) <= cap_cx <= (fig_right + tol)):
                    continue
                d = fig_top - cap_bottom + 200  # 加惩罚，优先选下方
            elif cap_right <= fig_left:        # 图注在左侧栏（Elsevier 双栏常见）
                d = (fig_left - cap_right) + 60
            elif cb[0] >= fig_right:           # 图注在右侧栏
                d = (cb[0] - fig_right) + 60
            else:
                continue                        # 图注压在图上，不配
            pairs.append((d, fi, ci))
    pairs.sort()
    used_f, used_c, out = set(), set(), {}
    for d, fi, ci in pairs:
        if fi in used_f or ci in used_c:
            continue
        used_f.add(fi); used_c.add(ci)
        out[fi] = captions[ci]["text"]
    return out


# ---------- 文本清洗 ----------

LIGATURES = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
    "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st",
}

def clean_text(s):
    s = _strip_ctrl(s)
    for k, v in LIGATURES.items():
        s = s.replace(k, v)
    # 软连字符（排版断词）
    s = s.replace("\u00ad", "")
    # 行尾连字符断词: "experi-\nment" -> "experiment"
    s = re.sub(r"([A-Za-z])-\n([a-z])", r"\1\2", s)
    # OCR 常见问题：中文（含全角标点）之间被插入空格。
    # Windows.Media.Ocr 对中文逐字输出，必须去掉字间空格，否则全文不可检索。
    CJK = r"\u4e00-\u9fff\u3000-\u303f\uff00-\uffef"
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"(?<=[" + CJK + r"])[ \t]+(?=[" + CJK + r"])", "", s)
    # 合并中文之间的换行
    s = re.sub(r"(?<=[\u4e00-\u9fff])\n(?=[\u4e00-\u9fff])", "", s)
    # 多余空白
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


# ---------- OCR 回退（多后端，按可用性从好到差自动挑） ----------

WIN_PS_CANDIDATES = [
    # 必须是 Windows PowerShell 5.1（.NET Framework 版）——只有它自带
    # WinRT 投影，`[Windows.Media.Ocr.OcrEngine]` 这类类型才能被解析。
    # PowerShell 7（pwsh）跑同样的脚本会报 "Unable to find type"，
    # 结果是 OCR 一个字都不返回、且退出码仍是 0（静默失败）。
    # 所以这里按绝对路径优先，PATH 里的 powershell 只作兜底。
    r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
    r"C:\Windows\Sysnative\WindowsPowerShell\v1.0\powershell.exe",  # 32 位 Python 跑在 64 位系统上
]


def _find_windows_powershell():
    """找 Windows PowerShell 5.1 的可执行文件；找不到返回 None。

    刻意**不**回退到 pwsh：pwsh 7 没有 WinRT 投影，跑 _winocr.ps1 会静默返回空文本。
    宁可在报告里写明「没有可用的 Windows PowerShell」，也不要给出空结果。
    """
    for p in WIN_PS_CANDIDATES:
        if os.path.exists(p):
            return p
    found = shutil.which("powershell")
    if found and "windowspowershell" in found.lower().replace("/", "\\"):
        return found
    return None


def _ocr_backends():
    """
    当前环境能用的 OCR 后端，按优先级返回 [(名字, 中文人话说明), ...]。
    这里只做「能不能用」的判断，真正调用在 ocr_pages 里。
    """
    cands = []
    # 1) Windows 内置 Windows.Media.Ocr：本机原生，零依赖、不联网。
    #    只认 Windows PowerShell 5.1，理由见 _find_windows_powershell。
    win_ps = _find_windows_powershell() if sys.platform == "win32" else None
    script = _winocr_script()
    if sys.platform == "win32" and win_ps and os.path.exists(script):
        cands.append(("windows", "Windows.Media.Ocr"))
    # 2) pymupdf 自带 Tesseract 接口（需要系统里有 tesseract 二进制）
    if hasattr(pymupdf, "Page") and hasattr(pymupdf.Page, "get_textpage_ocr"):
        tess = shutil.which("tesseract")
        if tess:
            cands.append(("pymupdf_tesseract", "PyMuPDF 内置 Tesseract"))
    # 3) pytesseract 包（同样需要 tesseract 二进制）
    try:
        import pytesseract  # noqa: F401
        if shutil.which("tesseract"):
            cands.append(("pytesseract", "pytesseract"))
    except Exception:
        pass
    return cands


def _render_pages(pdf_path, pages, dpi):
    """把指定页渲染成 PNG，返回 (tmpdir, [(png路径, 页码1-based)], doc)。调用方负责 doc.close()。"""
    doc = pymupdf.open(pdf_path)
    tmpdir = tempfile.mkdtemp(prefix="mpocr_")
    items = []
    for pno in pages:
        pix = doc[pno].get_pixmap(dpi=dpi)
        fn = os.path.join(tmpdir, "p%04d.png" % (pno + 1))
        pix.save(fn)
        items.append((fn, pno + 1))
    return tmpdir, items, doc


def _ocr_windows(imglist, outdir, lang):
    script = _winocr_script()
    listfile = os.path.join(tempfile.mkdtemp(prefix="mpocr_list_"), "list.txt")
    with open(listfile, "w", encoding="utf-8") as f:
        f.write("\n".join(imglist))
    ps = _find_windows_powershell()
    if not ps:
        return {}
    proc = subprocess.run(
        [ps, "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-File", script, "-ListFile", listfile, "-OutDir", outdir, "-Lang", lang],
        check=False, capture_output=True, timeout=3600,
    )
    # 退出码 0 不等于成功：pwsh 7 跑 WinRT 脚本时类型解析失败但进程仍返回 0。
    # 这里额外查一下 stdout，把这种静默失败变成一个明确的空结果。
    try:
        psout = proc.stdout.decode("utf-8", "replace")
    except Exception:
        psout = ""
    if "DONE ok=0" in psout or "FAIL:" in psout:
        return {}
    out = {}
    for fn in imglist:
        base = os.path.splitext(os.path.basename(fn))[0]
        txtpath = os.path.join(outdir, base + ".txt")
        if os.path.exists(txtpath):
            with open(txtpath, "r", encoding="utf-8", errors="replace") as f:
                out[fn] = f.read()
    return out


def _ocr_pymupdf_tesseract(pdf_path, pages, lang):
    """用 pymupdf 的 get_textpage_ocr。lang 要从 zh-Hans-CN 换成 tesseract 的 chi_sim+eng 写法。"""
    tess_lang = lang
    if "zh" in lang.lower():
        tess_lang = "chi_sim+eng"
    out = {}
    doc = pymupdf.open(pdf_path)
    for pno in pages:
        try:
            tp = doc[pno].get_textpage_ocr(language=tess_lang, dpi=200, full=True)
            out[pno + 1] = doc[pno].get_text(textpage=tp)
        except Exception:
            continue
    doc.close()
    return out


def _ocr_pytesseract(imglist, lang):
    import pytesseract
    from PIL import Image
    tess_lang = "chi_sim+eng" if "zh" in lang.lower() else lang
    out = {}
    for fn, pageno in imglist:
        try:
            out[pageno] = pytesseract.image_to_string(Image.open(fn), lang=tess_lang)
        except Exception:
            continue
    return out


def ocr_pages(pdf_path, pages, outdir, dpi=200, lang="zh-Hans-CN", prefer=None, report=None):
    """
    对没有文本层的页做 OCR，自动挑当前环境可用的后端。
    prefer 可强制指定后端名（windows / pymupdf_tesseract / pytesseract）。
    返回 {页码(1-based): 文本}；一个后端都没成功就返回 {}，并把原因写进 report["ocr_backend"]。
    """
    backends = _ocr_backends()
    if prefer:
        backends = [b for b in backends if b[0] == prefer] or backends
    if report is not None:
        report["ocr_backend"] = backends[0][1] if backends else None
        report["ocr_backends_available"] = [b[0] for b in backends]
    if not backends:
        if report is not None:
            report["ocr_error"] = (
                "当前环境没有可用的 OCR 后端：Windows 内置 OCR 仅限 win32，"
                "Tesseract 需另装二进制（并配中文语言包 chi_sim）。"
                "无文本层的扫描件将无法解析，请改用有文本层的 PDF，"
                "或在 Windows 上运行，或外接 `bohr pdf parse` 之类的云端解析。"
            )
        return {}

    name = backends[0][0]
    got = {}
    try:
        if name == "windows":
            tmpdir, items, doc = _render_pages(pdf_path, pages, dpi)
            doc.close()
            raw = _ocr_windows([fn for fn, _ in items], outdir, lang)
            pageof = {fn: p for fn, p in items}
            got = {pageof[fn]: txt for fn, txt in raw.items()}
        elif name == "pymupdf_tesseract":
            got = _ocr_pymupdf_tesseract(pdf_path, pages, lang)
        elif name == "pytesseract":
            tmpdir, items, doc = _render_pages(pdf_path, pages, dpi)
            doc.close()
            got = _ocr_pytesseract(items, lang)
    except Exception as e:
        if report is not None:
            report["ocr_error"] = "OCR 后端 %s 调用失败: %s" % (name, e)
        return {}

    # 调用没抛异常但一条都没拿到 —— 这是最容易被当成「PDF 是空页」的失败模式，
    # 必须写进报告说清楚。
    if not got and report is not None and not report.get("ocr_error"):
        report["ocr_error"] = (
            "OCR 后端 %s 已被调用但没有返回任何文本。" % name
            + (" 最常见原因：脚本被 PowerShell 7（pwsh）执行了，"
               "而 pwsh 没有 WinRT 投影，`[Windows.Media.Ocr.OcrEngine]` 解析失败后静默返回空。"
               " 本工具只使用 Windows PowerShell 5.1；如果你改过 PATH，请确认 "
               "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe 存在。"
               if name == "windows" else
               " 请确认 tesseract 能独立运行且已装对应语言包（chi_sim）。")
        )
    return got


# ---------- 主流程 ----------

def _sha256_of(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def build_case_result(pdf_path, npages, blocks, figure_records, report, md_path):
    """按比赛交付要求组装「每个案例一份结构化结果」。

    五个必填块（题目原文）：输入标识、主结果、证据/来源定位、运行状态、不确定性。
    设计上只做映射，不做新的判断 —— 所有值都能在 payload 里对上，
    避免出现「结果 JSON 说成功、实际解析有警告」这类自相矛盾。
    """
    matched = [f for f in figure_records if f.get("caption")]
    unmatched_cap = report.get("captions_unmatched") or []
    no_text = report.get("no_text_pages") or []
    ocr_pages = report.get("ocr_pages") or []
    warned = report.get("warnings") or []
    capabilities = report.get("capabilities") or {}
    figure_unreported = capabilities.get("figure_regions") == "unreported"
    table_unreported = capabilities.get("table_structure") == "unreported"

    # --- 运行状态 ---
    # success / partial / unreadable / refused，判定顺序从「最不可用」往「可用」走。
    unread = [p for p in no_text if p not in ocr_pages]
    if npages and len(unread) == npages:
        status = "unreadable"
        status_note = ("全部 %d 页都没有文本层，且 OCR 未能取出文字。"
                       "这份解析结果没有正文内容，不能当作已解析成功。" % npages)
    elif unread or warned or unmatched_cap or ocr_pages:
        status = "partial"
        bits = []
        if unread:
            bits.append("%d 页没有文本层且 OCR 未成功（内容缺失，不是空页）：第 %s 页"
                        % (len(unread), "、".join(str(p) for p in unread)))
        if ocr_pages:
            # OCR 出来的字一定有错字（实测「免」→「兔」、「州市」→「少卜」、1959→1 959），
            # 正文可用但关键数字必须人工核对，所以不能报 success。
            bits.append("%d 页的正文来自 OCR（第 %s 页），OCR 必有错字，"
                        "关键数字与专有名词需人工核对"
                        % (len(ocr_pages), "、".join(str(p) for p in ocr_pages)))
        if unmatched_cap:
            bits.append("%d 个图区没配到图注（图已裁出，图注需人工补）" % len(unmatched_cap))
        if warned:
            bits.append("%d 条解析警告（见 uncertainty.items）" % len(warned))
        status_note = "；".join(bits) + "。"
    elif not blocks:
        status = "partial"
        status_note = "PDF 能打开但没抽出任何文本块，请检查是不是纯图片页。"
    else:
        status = "success"
        status_note = "全部 %d 页解析完成，%d 个文本块、%d 个图区均已定位。" % (
            npages, len(blocks), len(figure_records))
        # 表格只给指针的情况下，正文成功也要把这条限制说出来，
        # 否则「状态 success」会掩盖「这张表的数值没抽出来」。
        _low = [t for t in (report.get("tables") or []) if not t.get("reliable")]
        if _low:
            status_note += ("另有 %d 张表因小数点在 PDF 里是独立文本层（或排版非标准表），"
                            "只输出了指针、未回写单元格，数值请回原文核对。" % len(_low))

    # 降级路径强制 partial；全页无文字时强制 unreadable，不冒充完整解析
    if report.get("forced_status"):
        status = report["forced_status"]
        status_note = report.get("forced_note") or status_note

    # --- 不确定性 ---
    items = []
    for p in unread:
        items.append({"kind": "missing_page", "page": p,
                      "detail": "该页无文本层且 OCR 未成功，内容缺失。"})
    for p in ocr_pages:
        # 有 OCR 但没文本层的页：正文能读，但字是认出来的，不是原文排版的字。
        if p not in unread:
            items.append({"kind": "ocr_text", "page": p,
                          "detail": "该页正文由 OCR 识别，存在错字风险（实测「免」→「兔」、"
                                    "「州市」→「少卜」、1959→1 959）；关键数字与专有名词须回原文核对。"})
    for f in unmatched_cap:
        items.append({"kind": "caption_unmatched", "page": f.get("page"),
                      "detail": f.get("note") or "同页无图注",
                      "bbox": f.get("bbox")})
    for t in (report.get("tables") or []):
        if not t.get("reliable"):
            items.append({"kind": "table_low_confidence", "page": t.get("page"),
                          "detail": "表格可信度 %.2f（小数点在 PDF 里是独立文本层，"
                                    "抽出后与数字分离；已改为只输出指针，不回写单元格）"
                                    % t.get("confidence", 0.0)})
    for capability, state in capabilities.items():
        if state == "unreported":
            items.append({
                "kind": "capability_unreported", "capability": capability,
                "detail": "当前降级引擎没有能力可靠报告 %s；这不是“原文没有”。" % capability,
            })
    for w in warned:
        items.append({"kind": "warning", "detail": w})
    if not items:
        items.append({"kind": "none", "detail": "本次运行未发现缺失或低置信项。"})

    # --- 主结果：给的是「能直接用」的东西，不是把 payload 全搬一遍 ---
    sections = []
    for b in blocks:
        if b["type"] == "section":
            sections.append({"title": b["text"].strip(), "page": b["page"]})
    figures = []
    for f in figure_records:
        figures.append({
            "page": f.get("page"),
            "number": f.get("number"),
            "file": f.get("file"),
            "caption": f.get("caption"),
            "bbox": f.get("bbox"),
        })
    caption_candidates = [
        {"page": b["page"], "bbox": b.get("bbox"),
         "kind": "table" if b["type"] == "table_caption" else "figure",
         "text": b["text"]}
        for b in blocks if b["type"] in ("figure_caption", "table_caption")
    ] if figure_unreported else []
    main = {
        "text_blocks": len(blocks),
        "section_count": len(sections),
        "sections": sections,
        # unreported 与 0 有本质区别：Poppler 不知道有没有图，不能报“0 张图”。
        "figure_count": None if figure_unreported else len(figure_records),
        "figure_caption_matched": None if figure_unreported else len(matched),
        "figures": None if figure_unreported else figures,
        "table_candidates": None if table_unreported else len(report.get("tables") or []),
        "caption_candidates": caption_candidates,
        "capabilities": capabilities,
        "ocr_pages": ocr_pages,
        "markdown": os.path.basename(md_path) if md_path else None,
    }

    # --- 证据与来源定位 ---
    evidence = []
    for s in sections:
        evidence.append({"kind": "section", "page": s["page"], "locator": "## [p%d]" % s["page"],
                         "text": s["title"]})
    for f in matched:
        evidence.append({"kind": "figure_caption", "page": f.get("page"),
                         "locator": "p%d bbox=%s" % (f.get("page"), f.get("bbox")),
                         "text": (f.get("caption") or "")[:200]})
    for cap in caption_candidates:
        evidence.append({
            "kind": "caption_candidate", "page": cap["page"],
            "locator": "p%d bbox=%s" % (cap["page"], cap["bbox"]),
            "text": cap["text"][:200],
        })
    evidence_note = ("页码为 PDF 物理页（1-based）。每段正文在 Markdown 里带 [pN] 前缀、"
                     "在 JSON 里带 page + bbox，可逐条回到原文核对。Poppler 降级路径的 "
                     "caption_candidate 仅是文本图注/表注候选，不代表已发现或裁切图区。")

    return {
        "input": {
            "path": pdf_path,
            "name": os.path.basename(pdf_path),
            "sha256": _sha256_of(pdf_path),
            "pages": npages,
        },
        "main_result": main,
        "evidence": {
            "note": evidence_note,
            "items": evidence,
        },
        "status": {
            "state": status,
            "note": status_note,
            # 只有真的调用了 OCR 才填后端名；否则填 null。
            # 否则会出现「报告说未使用、结果 JSON 却写 Windows.Media.Ocr」的自相矛盾。
            "ocr_backend": report.get("ocr_backend") if ocr_pages else None,
            "ocr_backends_available": report.get("ocr_backends_available") or [],
            "manual_takeover": ("需要人工接管的位置：" + status_note) if status != "success" else None,
        },
        "uncertainty": {
            "count": len([i for i in items if i["kind"] != "none"]),
            "items": items,
        },
        "generated_by": "material-paper-parser/mp_parse.py",
    }


INSTALL_ATTEMPT = None      # None=没试过 / True=装上了 / False=没装上


def ensure_pymupdf(timeout=90):
    """缺 pymupdf 时尝试装一次（有网就有网，没网几秒内失败），失败则返回 False。

    评测镜像是否预装 pymupdf 我们无从得知，所以两种可能都要能跑：
    装得上 → 走完整解析（图区裁切、表格、图注配对）；
    装不上 → 降级为 Poppler bbox/layout，状态 partial 并说明。
    """
    global pymupdf, PYMUPDF_ERROR, INSTALL_ATTEMPT
    if pymupdf is not None:
        return True
    if os.environ.get("MPP_NO_AUTOINSTALL") == "1":
        INSTALL_ATTEMPT = False
        return False
    import subprocess as _sub, importlib as _imp
    spec = os.environ.get("MPP_PYMUPDF_SPEC", "pymupdf==1.24.14")
    try:
        proc = _sub.run([sys.executable, "-m", "pip", "install", "--no-input",
                         "--disable-pip-version-check", "--quiet", spec],
                        capture_output=True, text=True, timeout=timeout)
    except Exception:
        INSTALL_ATTEMPT = False
        return False
    if proc.returncode != 0:
        INSTALL_ATTEMPT = False
        return False
    try:
        pymupdf = _imp.import_module("pymupdf")
        INSTALL_ATTEMPT = True
        PYMUPDF_ERROR = None
        return True
    except Exception:
        INSTALL_ATTEMPT = False
        return False


def _run_pdftotext(path, flags):
    """运行 pdftotext，返回 (stdout, error)；进程失败绝不伪装成空 PDF。"""
    exe = shutil.which("pdftotext")
    if not exe:
        return None, "系统 PATH 中没有 pdftotext（poppler-utils）"
    try:
        proc = subprocess.run(
            [exe] + list(flags) + [path, "-"], capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=180,
        )
    except subprocess.TimeoutExpired:
        return None, "pdftotext %s 超过 180 秒" % " ".join(flags)
    except OSError as exc:
        return None, "pdftotext %s 无法启动: %s" % (" ".join(flags), exc)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "无诊断输出").strip()
        return None, "pdftotext %s 退出码 %d: %s" % (
            " ".join(flags), proc.returncode, detail[:600])
    return proc.stdout, None


def _bbox_number(element, name):
    try:
        value = float(element.attrib[name])
        return value if math.isfinite(value) else None
    except (KeyError, TypeError, ValueError):
        return None


def _xml_name(tag):
    return tag.rsplit("}", 1)[-1]


def _poppler_word(element):
    vals = [_bbox_number(element, n) for n in ("xMin", "yMin", "xMax", "yMax")]
    text = clean_text("".join(element.itertext()))
    if any(v is None for v in vals) or not text:
        return None
    x0, y0, x1, y1 = vals
    if x1 < x0 or y1 < y0:
        return None
    return {"text": text, "bbox": [x0, y0, x1, y1]}


def _line_from_words(words):
    if not words:
        return None
    words = sorted(words, key=lambda w: (w["bbox"][0], w["bbox"][1]))
    boxes = [w["bbox"] for w in words]
    return {
        "text": clean_text(" ".join(w["text"] for w in words)),
        "bbox": [min(b[0] for b in boxes), min(b[1] for b in boxes),
                 max(b[2] for b in boxes), max(b[3] for b in boxes)],
    }


def _words_to_lines(words):
    """-bbox 只有 word；按基线聚成 visual line，并在大的栏间空隙处断开。"""
    if not words:
        return []
    words = sorted(words, key=lambda w: (
        (w["bbox"][1] + w["bbox"][3]) / 2.0, w["bbox"][0]))
    rows = []
    for word in words:
        b = word["bbox"]
        cy = (b[1] + b[3]) / 2.0
        if rows:
            row = rows[-1]
            rb = row[0]["bbox"]
            rcy = (rb[1] + rb[3]) / 2.0
            overlap = max(0.0, min(b[3], rb[3]) - max(b[1], rb[1]))
            shorter = max(0.01, min(b[3] - b[1], rb[3] - rb[1]))
            tolerance = max(2.0, 0.65 * max(b[3] - b[1], rb[3] - rb[1]))
            if abs(cy - rcy) <= tolerance or overlap / shorter >= 0.45:
                row.append(word)
                continue
        rows.append([word])

    lines = []
    for row in rows:
        row.sort(key=lambda w: w["bbox"][0])
        height = statistics.median(w["bbox"][3] - w["bbox"][1] for w in row)
        # 普通词距通常只有几 pt；栏间距明显更大。宁可拆成两个可定位行，
        # 也不把同一水平线上的左右栏拼成一句。
        split_gap = max(18.0, 2.2 * height)
        part = [row[0]]
        for word in row[1:]:
            gap = word["bbox"][0] - part[-1]["bbox"][2]
            if gap > split_gap:
                line = _line_from_words(part)
                if line:
                    lines.append(line)
                part = [word]
            else:
                part.append(word)
        line = _line_from_words(part)
        if line:
            lines.append(line)
    return lines


def _parse_poppler_bbox(xml_text):
    """标准库解析 Poppler XHTML，保留 page/word 坐标与 line 边界。"""
    try:
        root = ET.fromstring(xml_text)
    except (ET.ParseError, ValueError, TypeError) as exc:
        raise ValueError("Poppler bbox XML 解析失败: %s" % exc)
    pages = []
    for page_el in (e for e in root.iter() if _xml_name(e.tag) == "page"):
        width = _bbox_number(page_el, "width")
        height = _bbox_number(page_el, "height")
        lines = []
        line_elements = [e for e in page_el.iter() if _xml_name(e.tag) == "line"]
        if line_elements:
            for line_el in line_elements:
                words = [_poppler_word(w) for w in line_el
                         if _xml_name(w.tag) == "word"]
                line = _line_from_words([w for w in words if w])
                if line:
                    lines.append(line)
        else:
            # 旧版/精简版 -bbox 没有 flow/block/line，只能由 word 重建行。
            words = [_poppler_word(w) for w in page_el.iter()
                     if _xml_name(w.tag) == "word"]
            lines = _words_to_lines([w for w in words if w])
        pages.append({"width": width, "height": height, "lines": lines})
    if not pages:
        raise ValueError("Poppler bbox XML 中没有 page 元素")
    return pages


def _pdftotext_bbox_pages(path, mode="-bbox-layout"):
    """优先 -bbox-layout，失败后调用方可再试 -bbox 与 -layout。"""
    if mode not in ("-bbox-layout", "-bbox"):
        raise ValueError("未知 Poppler bbox 模式: %s" % mode)
    stdout, error = _run_pdftotext(path, [mode])
    if error:
        return None, error
    if not stdout or not stdout.strip():
        return None, "pdftotext %s 返回了空 XML" % mode
    try:
        return _parse_poppler_bbox(stdout), None
    except ValueError as exc:
        return None, "pdftotext %s 输出无效: %s" % (mode, exc)


def _order_poppler_lines(lines, page_width):
    """返回 [(line, column)]；跨栏行作水平分界，其余按栏从上到下阅读。

    栏由稳定的行左边界簇推断，不依赖字体或第三方库。单栏、栏数无法可靠
    判断时退回 y/x 排序；跨栏标题不会被塞进左栏末尾。这是启发式阅读顺序，
    不是精确版面重建。
    """
    if not lines:
        return []
    width = float(page_width or 0)
    if width <= 0:
        width = max(l["bbox"][2] for l in lines) or 1.0
    natural = sorted(lines, key=lambda l: (l["bbox"][1], l["bbox"][0]))
    candidates = [l for l in lines
                  if 0.05 * width < l["bbox"][2] - l["bbox"][0] < 0.68 * width
                  and len(l["text"]) >= 2]
    groups = []
    for line in sorted(candidates, key=lambda l: l["bbox"][0]):
        if groups and line["bbox"][0] - groups[-1][-1]["bbox"][0] <= max(28.0, 0.10 * width):
            groups[-1].append(line)
        else:
            groups.append([line])
    min_support = max(2, int(math.ceil(0.06 * len(lines))))
    groups = [g for g in groups if len(g) >= min_support]
    # 只接受明显分离的栏；普通段落缩进不会形成 18% 页宽的间隔。
    centers = [statistics.median(l["bbox"][0] for l in g) for g in groups]
    keep = [0] if groups else []
    for i in range(1, len(groups)):
        if centers[i] - centers[keep[-1]] >= 0.18 * width:
            keep.append(i)
    groups = [groups[i] for i in keep[:4]]
    if len(groups) < 2:
        return [(l, 1) for l in natural]

    centers = [statistics.median(l["bbox"][0] for l in g) for g in groups]
    boundaries = []
    for left, right in zip(groups, groups[1:]):
        left_right = statistics.median(l["bbox"][2] for l in left)
        right_left = statistics.median(l["bbox"][0] for l in right)
        boundary = (left_right + right_left) / 2.0
        if not (centers[len(boundaries)] < boundary < centers[len(boundaries) + 1]):
            boundary = (centers[len(boundaries)] + centers[len(boundaries) + 1]) / 2.0
        boundaries.append(boundary)

    def column_of(line):
        x0 = line["bbox"][0]
        return min(range(len(centers)), key=lambda i: abs(x0 - centers[i])) + 1

    def spanning(line):
        x0, _y0, x1, _y1 = line["bbox"]
        if x1 - x0 > 0.72 * width:
            return True
        margin = 0.025 * width
        return any(x0 < b - margin and x1 > b + margin for b in boundaries)

    out = []
    segment = []

    def flush():
        if segment:
            out.extend((l, column_of(l)) for l in sorted(
                segment, key=lambda l: (column_of(l), l["bbox"][1], l["bbox"][0])))
            del segment[:]

    for line in natural:
        if spanning(line):
            flush()
            out.append((line, 0))
        else:
            segment.append(line)
    flush()
    return out


def _pdftotext_pages(path):
    """仅用 -layout 的最后兜底；保留 form feed 表示的空页。"""
    stdout, error = _run_pdftotext(path, ["-layout"])
    if error:
        return None, error
    if stdout is None or (not stdout.strip() and "\f" not in stdout):
        return None, "pdftotext -layout 退出码为 0 但没有文本或分页符"
    pages = stdout.split("\f")
    # Poppler 通常在最后一页后再写一个 form feed；只去掉这个哨兵，
    # 不能像旧代码那样循环 strip，否则末尾真实空页会被吞掉。
    if len(pages) > 1 and not pages[-1].strip():
        pages.pop()
    return pages, None


def _fallback_block(text, page, bbox, source, order, column=None):
    text = clean_text(text)
    sec = section_of(text, page)
    cap = is_caption(text)
    if cap:
        kind = "table_caption" if cap[0] == "table" else "figure_caption"
    elif sec:
        kind = "section"
    else:
        kind = "text"
    block = {
        "page": page,
        "bbox": [round(v, 3) for v in bbox] if bbox is not None else None,
        "type": kind,
        "section": sec,
        "text": text,
        "source": source,
        "reading_order": order,
    }
    if column is not None:
        block["column"] = column  # 0=跨栏；1..N=从左到右
    return block


def parse_text_only(pdf_path, outdir, verbose=True):
    """无 PyMuPDF 的 Poppler 路径：文本 + 页码，尽可能补坐标和阅读顺序。

    -bbox-layout / -bbox 可用时每个行块都有 bbox；两者不可用时仍可用
    -layout 出文本，但 bbox=None。图区检测、裁图、图区—图注配对与表格结构
    均明确记为 unreported；识别出的图注只是 caption candidate，不声称有图区。
    """
    log = (lambda *a: print(*a) if verbose else (lambda *a: None))
    if not os.path.exists(pdf_path):
        _die("找不到文件: " + pdf_path)
    os.makedirs(outdir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(pdf_path))[0]

    blocks = []
    page_sizes = []
    errors = []
    pages = None
    engine = None
    for mode in ("-bbox-layout", "-bbox"):
        candidate, error = _pdftotext_bbox_pages(pdf_path, mode)
        if candidate is not None:
            pages = candidate
            engine = "pdftotext" + mode
            break
        errors.append(error)
    if pages is not None:
        for pno, page in enumerate(pages, 1):
            page_sizes.append({"page": pno, "width": page["width"], "height": page["height"]})
            ordered = _order_poppler_lines(page["lines"], page["width"])
            for line, column in ordered:
                blocks.append(_fallback_block(
                    line["text"], pno, line["bbox"], engine,
                    len(blocks) + 1, column))
    else:
        # 最后保留旧版纯文本路径。它不是空结果：每一页仍由 form feed 定界，
        # 但没有坐标，不能声称完成版面恢复。
        layout_pages, error = _pdftotext_pages(pdf_path)
        if layout_pages is None:
            errors.append(error)
            _die("缺少 pymupdf，Poppler 所有降级方式都失败：\n  - "
                 + "\n  - ".join(e for e in errors if e)
                 + "\n请安装 pymupdf，或修复 poppler-utils（pdftotext）。")
        engine = "pdftotext-layout"
        page_sizes = [{"page": i + 1, "width": None, "height": None}
                      for i in range(len(layout_pages))]
        for pno, text in enumerate(layout_pages, 1):
            for raw_line in text.splitlines():
                if not raw_line.strip():
                    continue
                blocks.append(_fallback_block(
                    raw_line.strip(), pno, None, engine, len(blocks) + 1))

    npages = len(page_sizes)
    no_text_pages = [p for p in range(1, npages + 1)
                     if not any(b["page"] == p for b in blocks)]
    dependency_note = ("（本机已尝试自动安装但失败，多为无网络）"
                       if INSTALL_ATTEMPT is False else "")
    common_note = ("图区位置与裁切、图区—图注配对、表格结构和 OCR 均为 unreported；"
                   "图注/表注块仅是文本候选，不证明对应图区或表格存在。")
    forced_status = "unreadable" if npages and not blocks else "partial"
    if forced_status == "unreadable":
        forced_note = ("缺少 pymupdf%s；Poppler 打开了 %d 页但没有取得文字。"
                       "扫描页没有在本路径做 OCR，不能把空正文当作解析成功。"
                       % (dependency_note, npages))
    elif engine == "pdftotext-layout":
        forced_note = ("缺少 pymupdf%s，已降级为 pdftotext -layout：保留正文与 [pN] 页码，"
                       "bbox 和多栏重排不可用。%s" % (dependency_note, common_note))
    else:
        forced_note = ("缺少 pymupdf%s，已用 Poppler bbox 保留正文、[pN] 页码、行级坐标和"
                       "启发式多栏阅读顺序。%s" % (dependency_note, common_note))
    report = {
        "file": pdf_path, "pages": npages, "no_text_pages": no_text_pages,
        "ocr_pages": [], "figures": [], "captions_unmatched": [], "tables": [],
        "warnings": [
            "pymupdf 缺失：Poppler 路径不检测或裁切图区；figure_regions/figure_cropping/caption_matching 均为 unreported",
            "表格结构未恢复；table_structure=unreported。表格/图注标题仅作为文本候选保留",
        ] + ["Poppler bbox 降级记录：" + e for e in errors if e],
        "engine": engine,
        "coordinate_space": ("PDF user space, top-left origin, points (Poppler bbox)"
                             if engine != "pdftotext-layout" else None),
        "capabilities": {
            "text": "ok" if blocks else "unreadable",
            "page_numbers": "ok",
            "bbox": "ok" if engine != "pdftotext-layout" else "unreported",
            "reading_order": "heuristic" if engine != "pdftotext-layout" else "layout_only",
            "caption_candidates": "ok",
            "figure_regions": "unreported",
            "figure_cropping": "unreported",
            "caption_matching": "unreported",
            "table_structure": "unreported",
            "ocr": "unreported",
        },
        "install_attempted": INSTALL_ATTEMPT is not None,
        "forced_status": forced_status,
        "forced_note": forced_note,
    }
    md_path = os.path.join(outdir, stem + ".md")
    md = ["# %s\n" % stem,
          "> Poppler 降级解析：页码为 PDF 物理页；图区裁切与图区—图注配对 unreported。\n"]
    for b in blocks:
        if b["type"] == "section":
            md.append("\n## [p%d] %s\n" % (b["page"], b["text"]))
        elif b["type"] == "figure_caption":
            md.append("\n**[p%d] %s**（图注候选；图区未报告）\n" % (b["page"], b["text"]))
        elif b["type"] == "table_caption":
            md.append("\n**表格 [p%d] %s**（表注候选；结构未报告）\n" % (b["page"], b["text"]))
        else:
            md.append("[p%d] %s\n" % (b["page"], b["text"]))
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md))

    json_path = os.path.join(outdir, stem + ".json")
    payload = {
        "input": {"path": pdf_path, "name": os.path.basename(pdf_path),
                  "sha256": _sha256_of(pdf_path), "pages": npages},
        "blocks": blocks, "report": report, "figures": [], "pages": npages,
        "page_sizes": page_sizes, "md_path": md_path, "json_path": json_path,
        "engine": engine,
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    case = build_case_result(pdf_path, npages, blocks, [], report, md_path)
    case_path = os.path.join(outdir, stem + ".result.json")
    with open(case_path, "w", encoding="utf-8") as f:
        json.dump(case, f, ensure_ascii=False, indent=2)
    payload["result_path"] = case_path

    rep_path = os.path.join(outdir, stem + ".report.txt")
    with open(rep_path, "w", encoding="utf-8") as f:
        f.write("=== Poppler 降级解析 ===\n")
        f.write("文件: %s\n页数: %d\n文本块: %d\n引擎: %s\n" %
                (pdf_path, npages, len(blocks), engine))
        f.write("无文本层页: %s\n" %
                (",".join(str(p) for p in no_text_pages) if no_text_pages else "无"))
        f.write("坐标: %s\n" % ("行级 bbox（PDF points，左上角原点）"
                                  if engine != "pdftotext-layout" else "unreported（仅 -layout）"))
        f.write("图区检测/裁切/图注配对: unreported（不使用 pdftoppm 猜图区）\n")
        f.write("表格结构: unreported；OCR: unreported\n")
        f.write("状态: %s\n%s\n" % (forced_status, forced_note))
        if errors:
            f.write("bbox 尝试记录:\n  - " + "\n  - ".join(e for e in errors if e) + "\n")
        f.write("补救: 安装 pymupdf 后重跑，才能启用图区裁切、配对与表格检测。\n")
    payload["rep_path"] = rep_path
    log("[mp_parse] Poppler 降级模式：%s，%d 页 / %d 行块，状态 %s" %
        (engine, npages, len(blocks), forced_status))
    return payload


def parse(pdf_path, outdir, force_ocr=False, dpi=200, lang="zh-Hans-CN", verbose=True,
          prefer_ocr=None):
    log = (lambda *a: print(*a) if verbose else (lambda *a: None))
    if not os.path.exists(pdf_path):
        _die("找不到文件: " + pdf_path)
    # 可复现测试/诊断开关：即使机器装有 PyMuPDF，也强制验证 Poppler 路径。
    if os.environ.get("MPP_FORCE_POPPLER") == "1":
        return parse_text_only(pdf_path, outdir, verbose=verbose)
    if pymupdf is None:
        ensure_pymupdf()
    if pymupdf is None:
        return parse_text_only(pdf_path, outdir, verbose=verbose)
    os.makedirs(outdir, exist_ok=True)
    fig_dir = os.path.join(outdir, "figs")
    os.makedirs(fig_dir, exist_ok=True)
    # 清掉上一次运行的图，避免 Fig2_2.png 这类残留干扰判断
    for f in os.listdir(fig_dir):
        if f.lower().endswith(".png"):
            try:
                os.remove(os.path.join(fig_dir, f))
            except OSError:
                pass

    try:
        doc = pymupdf.open(pdf_path)
    except Exception as e:
        _die("无法打开 PDF（文件损坏、加密或不是 PDF 格式）: %s\n  原始错误: %s" % (pdf_path, e))
    if doc.page_count == 0:
        _die("PDF 里没有页面: " + pdf_path)
    npages = doc.page_count
    stem = os.path.splitext(os.path.basename(pdf_path))[0]

    report = {
        "file": pdf_path,
        "pages": npages,
        "no_text_pages": [],
        "ocr_pages": [],
        "figures": [],
        "captions_unmatched": [],
        "tables": [],
        "warnings": [],
    }
    # 先把当前环境的 OCR 能力探明写进报告，这样即使没有扫描页，
    # 用户也能知道「这台机器能不能处理扫描件」，而不是看到一片空白。
    _probe = _ocr_backends()
    report["ocr_backends_available"] = [b[0] for b in _probe]
    report["ocr_backend"] = _probe[0][1] if _probe else None
    if not _probe:
        report["ocr_error"] = (
            "当前环境没有可用的 OCR 后端：Windows 内置 OCR 仅限 win32，"
            "Tesseract 需另装二进制（并配中文语言包 chi_sim）。"
            "遇到无文本层的扫描件将无法解析，请改用有文本层的 PDF，"
            "或在 Windows 上运行，或外接 `bohr pdf parse` 之类的云端解析。"
        )

    # 判断哪些页没文本层（native = 原生文本层，OCR 结果不回写这里）
    page_texts = []
    native_texts = []
    for pno in range(npages):
        t = doc[pno].get_text()
        page_texts.append(t)
        native_texts.append(t)
        if len(t.strip()) < 20:
            report["no_text_pages"].append(pno + 1)

    ocr_map = {}
    need_ocr = report["no_text_pages"] if not force_ocr else list(range(1, npages + 1))
    if need_ocr:
        log("[mp_parse] %d 页无文本层，尝试 OCR ..." % len(need_ocr))
        ocr_map = ocr_pages(pdf_path, [p - 1 for p in need_ocr], os.path.join(outdir, "_ocr"),
                            dpi, lang, prefer=prefer_ocr, report=report)
        if ocr_map:
            report["ocr_pages"] = sorted(ocr_map.keys())
            for p, txt in ocr_map.items():
                page_texts[p - 1] = txt
            log("[mp_parse] OCR 完成 %d 页（后端: %s）" % (len(ocr_map), report.get("ocr_backend")))
        else:
            reason = report.get("ocr_error") or "OCR 后端未返回任何内容"
            report["warnings"].append(
                "有 %d 页没有文本层且 OCR 未成功，这些页的内容缺失（不是空页）：%s。原因：%s"
                % (len(need_ocr), report["no_text_pages"], reason)
            )
            log("[mp_parse] 警告: OCR 不可用 —— %s" % reason)

    # 逐页抽取块
    blocks = []
    figure_records = []
    fig_counter = 0
    # 跨页图注：图在本页底部、图注在下一页顶部（中文硕论常见）。
    # 页内配不上的先记下来，全部页处理完再补一遍。
    unmatched_figs = {}
    unused_caps = {}
    # 图目录页（整页「图 x.x …」却没图）会延续到下一页，用这个开关带着走
    toc_carry = False
    toc_head_pages = {i + 1 for i, t in enumerate(native_texts) if TOC_HEAD_RE.search(t)}

    for pno in range(npages):
        page = doc[pno]
        ph = page.rect.height
        raw = page.get_text("blocks")  # (x0,y0,x1,y1,text,block_no,block_type)
        text_blocks = []
        for b in raw:
            if len(b) >= 7 and b[6] != 0:
                continue  # 非文本块
            bt = clean_text(b[4])
            if not bt:
                continue
            parts = split_caption_tail(bt)
            if not parts:
                text_blocks.append({"bbox": b[:4], "text": bt})
                continue
            # 图注块尾巴上粘着章标题：按行数比例把 bbox 切成上下两段，
            # 免得图注带着标题一起去和图区配对
            cap_txt, head_txt = parts
            n_lines = len([l for l in bt.split("\n") if l.strip()]) or 1
            n_head = len([l for l in head_txt.split("\n") if l.strip()]) or 1
            y0, y1 = b[1], b[3]
            y_split = y1 - (y1 - y0) * float(n_head) / n_lines
            text_blocks.append({"bbox": (b[0], y0, b[2], y_split), "text": cap_txt})
            text_blocks.append({"bbox": (b[0], y_split, b[2], y1), "text": head_txt})
        text_blocks.sort(key=lambda x: (round(x["bbox"][1], 1), x["bbox"][0]))

        # 无文本层页：用 OCR 结果合成块（无精确坐标，bbox 置 None，来源标记 ocr）
        if not text_blocks and (pno + 1) in ocr_map:
            ocr_txt = ocr_map[pno + 1]
            paras = [clean_text(p) for p in re.split(r"\n{2,}", ocr_txt) if p.strip()]
            for i, ptxt in enumerate(paras):
                if not ptxt:
                    continue
                text_blocks.append({
                    "bbox": (0.0, float(i), float(page.rect.width), float(i + 1)),
                    "text": ptxt,
                    "ocr": True,
                })

        # 找图注
        caption_blocks = []
        for tb in text_blocks:
            cap = is_caption(tb["text"])
            if cap:
                caption_blocks.append({"bbox": tb["bbox"], "text": tb["text"], "kind": cap[0], "num": cap[1]})

        # 找图区并裁图
        page_has_text = len(native_texts[pno].strip()) >= 20
        figs = find_figure_regions(page, page_has_text)
        # 图目录页（「图目录」/List of Figures）整页都是「图 x.x …」，却一张图都没有。
        # 判据按优先级：本页有图 → 正常页；本页或上一页是图目录页 → 目录页；
        # 否则 3 条以上图注却零图区，也按目录页处理。
        # 目录条目的页码是目录页本身，当成图注写进 md 就是「页码对、内容错」的假图注。
        if figs:
            toc_page = False
        elif (pno + 1) in toc_head_pages:
            toc_page = True
        elif (toc_carry and len(caption_blocks) >= 2) or len(caption_blocks) >= 3:
            toc_page = True
        else:
            toc_page = False
        toc_carry = toc_page and bool(caption_blocks)
        captions = [] if toc_page else caption_blocks
        cap_map = assign_caption_to_figure(figs, captions, ph)
        _used = set(cap_map.values())
        _left = [c for c in captions if c["text"] not in _used]
        if _left:
            unused_caps.setdefault(pno + 1, []).extend(_left)
        for fi, (xref, bbox, iw, ih) in enumerate(figs):
            fig_counter += 1
            cap_text = cap_map.get(fi, "")
            num = None
            if cap_text:
                m = is_caption(cap_text)
                if m:
                    num = m[1]
            # 图号现在可能是分级的（1.8 / 2.3.1），文件名里把点换成下划线，
            # 免得出现 "Fig1.8.png" 这种带点的怪名字
            base = ("Fig" + re.sub(r"[.\-–]", "_", num)) if num else ("Fig_unnum%02d" % fig_counter)
            outname = base + ".png"
            k = 2
            while os.path.exists(os.path.join(fig_dir, outname)):
                outname = "%s_%d.png" % (base, k); k += 1
            try:
                clip = pymupdf.Rect(bbox)
                pix = page.get_pixmap(dpi=300, clip=clip)
                pix.save(os.path.join(fig_dir, outname))
                saved = outname
            except Exception as e:
                report["warnings"].append("第 %d 页图 %s 裁剪失败: %s" % (pno + 1, base, e))
                saved = None
            rec = {
                "page": pno + 1, "bbox": [round(v, 1) for v in bbox],
                "src_px": [iw, ih], "caption": cap_text, "file": saved,
                "number": num,
            }
            figure_records.append(rec)
            if not cap_text:
                unmatched_figs.setdefault(pno + 1, []).append(len(figure_records) - 1)
                # 区分两种情况：真·漏配，还是「整版插图页，图注在前一页」
                page_area = page.rect.width * page.rect.height
                area_ratio = ((bbox[2] - bbox[0]) * (bbox[3] - bbox[1])) / page_area if page_area else 0
                plain = re.sub(r"\s+", "", page_texts[pno])
                is_plate = area_ratio > 0.25 and len(plain) < 250
                report["captions_unmatched"].append({
                    "page": pno + 1, "file": saved, "bbox": rec["bbox"],
                    "plate": bool(is_plate),
                    "note": ("整版插图页（图注可能在前一页）" if is_plate
                             else ("可能是首页图形摘要（Graphical Abstract），原文通常无图注"
                                   if (pno == 0 and not captions) else "同页无图注")),
                })

        # 组装有序内容流
        for tb in text_blocks:
            sec = section_of(tb["text"], pno + 1)
            cap = None if toc_page else is_caption(tb["text"])
            if cap:
                typ = "table_caption" if cap[0] == "table" else "figure_caption"
            elif sec:
                typ = "section"
            else:
                typ = "text"
            blocks.append({
                "page": pno + 1,
                "bbox": [round(v, 1) for v in tb["bbox"]],
                "type": typ,
                "section": sec,
                "text": tb["text"],
            })

    # 表格：pymupdf 的 find_tables。
    # 注意：对无表格框线、多栏排版的论文（PRE/双栏）抽出来大多是碎片，
    # 所以这里额外算一个「可信度」，低于阈值的表照样保留但标明不可直接引用。
    try:
        for pno in range(npages):
            page = doc[pno]
            tabs = page.find_tables()
            for t in tabs.tables:
                data = t.extract()
                if not data or len(data) < 2:
                    continue
                # 单元格里常有 PDF 的换行（同一格内多行数值），先压成空格再判断，
                # 否则 "01360\n." 这种会在 Markdown 里看起来像碎片行。
                rows = [[("" if c is None else re.sub(r"\s*\n\s*", " ", str(c)).strip())
                         for c in row] for row in data]
                ncol = max(len(r) for r in rows)
                # 可信度两个维度：
                #   fill×uniq —— 有没有大量空/重复单元格（内容质量）
                #   ragged    —— 行宽和表头差多少（结构质量）。无框线的双栏排版抽出来
                #                行宽通常参差不齐，这个指标比内容指标更能抓住碎片表。
                cells = [c for r in rows for c in r]
                nonempty = [c for c in cells if c]
                fill = len(nonempty) / float(len(cells)) if cells else 0.0
                uniq = len(set(nonempty)) / float(len(nonempty)) if nonempty else 0.0
                shape = fill * uniq
                off = sum(1 for r in rows if len([c for c in r if c]) != ncol)
                ragged = off / float(len(rows))
                # 数值表专属问题：小数点在 PDF 里被排成单独一层，抽出后变成 "01360 ."，
                # 数字本身没错但小数点位置丢了。这类单元格计入 decimal_risk。
                dec_bad = sum(1 for c in nonempty if re.fullmatch(r"[.\-+]", c)
                              or re.search(r"\d\s+[.](?:$| )", c))
                dec_risk = dec_bad / float(len(nonempty)) if nonempty else 0.0
                conf = round(shape * (1.0 - ragged) * (1.0 - min(dec_risk, 1.0)), 2)
                report["tables"].append({
                    "page": pno + 1, "rows": len(rows), "cols": ncol,
                    "confidence": conf,
                    "ragged_rows": off,
                    "decimal_risk": round(dec_risk, 2),
                    "reliable": conf >= 0.5,
                })
                blocks.append({
                    "page": pno + 1, "bbox": [round(v, 1) for v in t.bbox],
                    "type": "table_body", "section": None,
                    "confidence": conf,
                    "decimal_risk": round(dec_risk, 2),
                    "text": "\n".join(" | ".join(r) for r in rows),
                })
    except Exception as e:
        report["warnings"].append("表格抽取跳过: %s" % e)

    doc.close()

    # 输出 Markdown
    md = []
    md.append("# %s\n" % stem)
    md.append("> 由 material-paper-parser 解析：%d 页，%d 个文本块，%d 个图区\n" %
              (npages, len(blocks), len(figure_records)))
    cur_sec = None
    for b in blocks:
        if b["type"] == "section":
            md.append("\n## [p%d] %s\n" % (b["page"], b["text"].strip()))
            cur_sec = b["text"].strip()
        elif b["type"] == "figure_caption":
            md.append("\n**[p%d] %s**\n" % (b["page"], b["text"].strip()))
        elif b["type"] == "table_caption":
            md.append("\n**表格 [p%d] %s**\n" % (b["page"], b["text"].strip()))
        elif b["type"] == "table_body":
            conf = b.get("confidence")
            risk = b.get("decimal_risk", 0.0)
            # 可信度不过关的表**不输出单元格内容**，只留一行指针。
            #
            # 为什么不是「输出但加警告」：实测 find_tables() 出来的版本比正文更差。
            # Wei&Qin 2022 的 Table 1，正文文本块里是一列一列的正确数值
            #   EHEA / 8.52 / 18.61 / 16.40 / 17.60 / 38.80
            # 而 find_tables() 的结果是
            #   EHEA | 852 . | 1861 . | 1640 . | 1760 . | 3880 .
            # 小数点被排成独立文本层，抽出后与数字分离，量级全错。更糟的是
            # 表格常常只剩表头、数据行整体丢失（Table 2 的 29 行只剩 5 行），
            # 而残缺表格看上去像完整表格，比明说「请回原文」更容易误导。
            # 正文里的竖排数据已经是对的，留着它比留一个错表格有用。
            if (conf is not None and conf >= 0.5
                    and (risk is None or risk < 0.3)):
                md.append("\n[p%d] 表格\n```\n%s\n```\n" % (b["page"], b["text"]))
            else:
                reason = ("小数点在 PDF 里是独立文本层，抽出来会与数字分离"
                          if (risk is not None and risk >= 0.3)
                          else "原文排版不是标准表格，按行列抽取会错位或丢行")
                md.append("\n> **表格 [p%d] 未展开**：%s（可信度 %s）。"
                          "请回原文第 %d 页看这张表，或用图表版 PDF 核对；"
                          "本页正文里另有一份按列排列的原始数值可供参考。\n"
                          % (b["page"], reason,
                             "—" if conf is None else "%.2f" % conf, b["page"]))
        else:
            # 正文段落同样带页码：否则「这句话在第几页」只能靠 json，
            # 光有 md 的人回查不到（OCR 整页段落尤其需要这一条）。
            md.append("[p%d] %s\n" % (b["page"], b["text"]))

    md_text = "\n".join(md)
    md_path = os.path.join(outdir, stem + ".md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_text)

    # 输出 JSON
    payload = {
        "file": pdf_path,
        "pages": npages,
        "blocks": blocks,
        "figures": figure_records,
        "report": report,
    }
    json_path = os.path.join(outdir, stem + ".json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)

    # 案例结构化结果（交付要求：输入标识 / 主结果 / 证据定位 / 运行状态 / 不确定性）
    case = build_case_result(pdf_path, npages, blocks, figure_records, report, md_path)
    case_path = os.path.join(outdir, stem + ".result.json")
    with open(case_path, "w", encoding="utf-8") as f:
        json.dump(case, f, ensure_ascii=False, indent=1)

    # 质量报告
    rep = []
    rep.append("文件: %s" % pdf_path)
    rep.append("页数: %d" % npages)
    rep.append("文本块: %d    图区: %d    表格: %d" % (len(blocks), len(figure_records), len(report["tables"])))
    rep.append("")
    if report["no_text_pages"]:
        rep.append("无文本层页: %s" % ",".join(str(p) for p in report["no_text_pages"]))
    else:
        rep.append("无文本层页: 无（全书有文本层）")
    rep.append("OCR 成功页: %s" % (",".join(str(p) for p in report["ocr_pages"]) or "无"))
    _bk = report.get("ocr_backend")
    _av = report.get("ocr_backends_available") or []
    if not report["no_text_pages"]:
        rep.append("OCR 后端: 未使用（本文件全部页面有文本层）")
    elif _bk:
        rep.append("OCR 后端: %s（可用: %s）" % (_bk, ", ".join(_av)))
    else:
        rep.append("OCR 后端: 无可用后端（见下方警告）")
    if report.get("ocr_error") and report["no_text_pages"]:
        rep.append("OCR 说明: " + report["ocr_error"])
    rep.append("")
    if report["tables"]:
        rep.append("表格: " + "，".join(
            "p%d %dx%d%s" % (t["page"], t["rows"], t["cols"],
                             "" if t.get("reliable") else "(低可信)")
            for t in report["tables"]))
    rep.append("图区清单:")
    def _one(s, n=70):
        s = re.sub(r"\s+", " ", s or "").strip()
        return (s[:n] + "...") if len(s) > n else (s or "(无)")
    for fr in figure_records:
        rep.append("  p%-3d %-16s %-6s %s" % (
            fr["page"], fr["file"] or "(未裁出)",
            ("Fig." + fr["number"]) if fr["number"] else "(无编号)",
            _one(fr["caption"]),
        ))
    if report["captions_unmatched"]:
        rep.append("")
        rep.append("未配到图注的图区:")
        for u in report["captions_unmatched"]:
            rep.append("  p%d  %s  bbox=%s  %s" % (
                u["page"], u["file"], u["bbox"], u.get("note", "")))
    if report["warnings"]:
        rep.append("")
        rep.append("警告:")
        for w in report["warnings"]:
            rep.append("  - " + w)
    rep_path = os.path.join(outdir, stem + ".report.txt")
    with open(rep_path, "w", encoding="utf-8") as f:
        f.write("\n".join(rep))

    log("[mp_parse] 完成")
    log("  Markdown: " + md_path)
    log("  JSON    : " + json_path)
    log("  报告    : " + rep_path)
    log("  图区    : " + fig_dir + " (%d 个)" % len(figure_records))
    return payload


def main():
    ap = argparse.ArgumentParser(description="学术/技术 PDF 结构化解析器")
    ap.add_argument("pdf", help="PDF 文件路径")
    ap.add_argument("-o", "--out", default=None, help="输出目录（默认 ./mp_out/<文件名>）")
    ap.add_argument("--ocr", action="store_true", help="强制对全部页做 OCR（默认只在无文本层时回退）")
    ap.add_argument("--dpi", type=int, default=200, help="OCR 渲染 dpi（默认 200）")
    ap.add_argument("--lang", default="zh-Hans-CN", help="OCR 语言（默认 zh-Hans-CN）")
    ap.add_argument("--ocr-backend", default=None,
                    help="强制指定 OCR 后端：windows / pymupdf_tesseract / pytesseract（默认自动挑）")
    args = ap.parse_args()

    outdir = args.out
    if not outdir:
        stem = os.path.splitext(os.path.basename(args.pdf))[0]
        outdir = os.path.join(os.getcwd(), "mp_out", stem)
    parse(args.pdf, outdir, force_ocr=args.ocr, dpi=args.dpi, lang=args.lang,
          prefer_ocr=args.ocr_backend)


if __name__ == "__main__":
    main()
