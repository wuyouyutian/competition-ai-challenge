# -*- coding: utf-8 -*-
"""
nb_pdf.py —— 供 nb_scaffold / nb_quote / nb_verify 共用的 PDF 文本层读取与归一化。

设计要点：
  1. 页码一律是 **PDF 物理页（1-based）**，因为引用时最不容易错。
     书页与物理页有偏移的（扫描书常见），用 --page-offset 统一换算，别在笔记里手工加减。
  2. 归一化分两级：light（保留可读性，用于展示）与 sig（只留字母数字与汉字，
     用于「这句话到底在不在这一页」的判定）。判定用 sig，展示用 light。
"""

import sys, os, re, unicodedata

try:
    import pymupdf
except ImportError:
    try:
        import fitz as pymupdf
    except ImportError:
        sys.stderr.write("\n[nb] 错误: 缺少 pymupdf。安装: pip install pymupdf\n")
        sys.exit(2)


def utf8_console():
    for name in ("stdout", "stderr"):
        s = getattr(sys, name, None)
        if s is None:
            continue
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def die(msg):
    sys.stderr.write("\n[nb] 错误: " + msg + "\n")
    sys.exit(2)


CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
# 会被 PDF 排版拆开的连字符：词尾的 "-" 后接换行
HYPHEN_BREAK_RE = re.compile(r"(\w)-\s*\n\s*(\w)")
CJK = r"\u3400-\u4dbf\u4e00-\u9fff"
CJK_SPACE_RE = re.compile(r"(?<=[" + CJK + r"])\s+(?=[" + CJK + r"])")
CJK_PUNCT_SPACE_RE = re.compile(r"\s+(?=[，。；：、？！（）《》【】])|(?<=[，。；：、？！（）《》【】])\s+")

# 很多期刊 PDF 用的是连字（ﬁ ﬂ ﬃ），关键词检索时必须先还原，
# 否则搜 "purification" 找不到 "puriﬁcation"，这是极易踩的坑。
LIGATURES = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
    "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st",
}


def unligature(s):
    for a, b in LIGATURES.items():
        if a in s:
            s = s.replace(a, b)
    return s


def strip_ctrl(s):
    return CTRL_RE.sub("", s or "")


def norm_light(s):
    """保留可读性的归一化：还原连字、去连字符断词、合并空白、清理中文之间的空格。"""
    s = strip_ctrl(s)
    s = unligature(s)
    s = HYPHEN_BREAK_RE.sub(r"\1\2", s)
    s = s.replace("\r", "\n")
    # 中文之间反复删空格（可能夹着换行，所以要循环）
    for _ in range(4):
        prev = s
        s = CJK_SPACE_RE.sub("", s)
        s = CJK_PUNCT_SPACE_RE.sub("", s)
        if s == prev:
            break
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


_QUOTE_MAP = {
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2212": "-", "\uff0d": "-",
    "\u3002": ".", "\uff0c": ",", "\uff1b": ";", "\uff1a": ":",
    "\uff08": "(", "\uff09": ")", "\u3001": ",",
    "\u00a0": " ", "\u3000": " ",
}


def norm_sig(s):
    """
    判重用的强归一化：只留「字母 + 数字 + 汉字」，其余全部丢掉。
    这样大小写、空格、全半角标点、连字符差异都不会影响判定，
    但换一句话（内容不同）仍然会不匹配 —— 这是抗幻觉的关键。
    """
    s = strip_ctrl(s)
    s = unligature(s)
    s = HYPHEN_BREAK_RE.sub(r"\1\2", s)
    s = unicodedata.normalize("NFKC", s)
    for a, b in _QUOTE_MAP.items():
        s = s.replace(a, b)
    out = []
    for ch in s:
        if ch.isalnum():
            out.append(ch.lower())
    return "".join(out)


class Doc(object):
    """一个 PDF 的文本层视图。pages 是 1-based 列表，pages[0] 对应第 1 页。"""

    def __init__(self, path, page_offset=0):
        if not os.path.exists(path):
            die("找不到文件: " + path)
        try:
            self._doc = pymupdf.open(path)
        except Exception as e:
            die("无法打开 PDF（损坏/加密/不是 PDF）: %s\n  原始错误: %s" % (path, e))
        if self._doc.page_count == 0:
            die("PDF 里没有页面: " + path)
        self.path = path
        self.page_offset = page_offset
        self.npages = self._doc.page_count
        self._light = None
        self._sig = None

    def close(self):
        try:
            self._doc.close()
        except Exception:
            pass

    def _load(self):
        if self._light is not None:
            return
        light, sig = [], []
        for i in range(self.npages):
            try:
                raw = self._doc[i].get_text()
            except Exception:
                raw = ""
            lt = norm_light(raw)
            light.append(lt)
            sig.append(norm_sig(lt))
        self._light = light
        self._sig = sig

    def page_text(self, page):
        """page 是笔记里写的页码（含 offset 语义：写书页，返回物理页文本）。"""
        self._load()
        idx = self._to_index(page)
        if idx is None:
            return ""
        return self._light[idx]

    def page_sig(self, page):
        self._load()
        idx = self._to_index(page)
        if idx is None:
            return ""
        return self._sig[idx]

    def _to_index(self, page):
        # 笔记里的页码 P（用户视角）→ 物理页下标
        physical = page + self.page_offset
        if physical < 1 or physical > self.npages:
            return None
        return physical - 1

    def all_sigs(self):
        self._load()
        return self._sig

    def empty_pages(self):
        self._load()
        return [i + 1 for i in range(self.npages) if len(self._sig[i]) < 20]

    def display_page(self, physical):
        """物理页号 → 展示用页码（考虑 offset）。"""
        return physical - self.page_offset


def find_pdf_in(dirpath):
    """目录里第一个 .pdf；文件名含弯引号等特殊字符时也不能出错。"""
    if os.path.isfile(dirpath) and dirpath.lower().endswith(".pdf"):
        return dirpath
    for f in sorted(os.listdir(dirpath)):
        if f.lower().endswith(".pdf"):
            return os.path.join(dirpath, f)
    return None
