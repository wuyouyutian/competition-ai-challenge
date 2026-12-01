# -*- coding: utf-8 -*-
"""
nb_quote.py —— 从 PDF 里抽出「可以直接当引文用」的句子。

它给两种人用：
  1. 给我（模型）用：写笔记时先跑它，从候选句里挑原话，
     而不是自己凭印象复述 —— 复述是幻觉的源头。
  2. 给 nb_verify.py 用：验证时它自己有独立的一套比对逻辑，不复用这里的抽取。

用法:
    python nb_quote.py 论文.pdf                 # 输出全文候选句（带页码）
    python nb_quote.py 论文.pdf --grep 关键词    # 只输出含该词的句子
    python nb_quote.py 论文.pdf --json          # 机器可读

输出每行: [p12] 原句
"""

import sys, os, re, json, argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nb_pdf

# 句末标点：中英文都要。
# 英文句子之间通常有空格，可以放心按「标点 + 空白」切；
# 中文句号后面一般**不带空格**（"……建模。这……"），只按空白切会把整页糊成一句。
SENT_END = re.compile(r"(?<=[.。!！?？;；])\s+")
SENT_END_CJK = re.compile(r"(?<=[。！？；])")
CJK_CH = re.compile(r"[\u4e00-\u9fff]")

# 出版方套话分两类处理，理由不同：
#
# (A) 「片段」：可以出现在任何位置，包括和正文粘在同一行。
#     期刊 PDF 的页脚常常被抽取器接在正文句尾（实测："The ratio of the primary peak
#     intensity to the secondary peak intensity 21983844, 2025, 40, Downloaded from
#     https://... by Zhengzhou University, Wiley Online Library"），按行删不掉。
#     这一类的判据是「句子唯一到不可能出现在正文里」—— 网址、DOI、版权声明、
#     "Downloaded from ... by ..." 水印。放心全局删。
#
# (B) 「整行」：页眉/页码/期刊引证行这类短行。必须锚定行首且限制行长，
#     否则正文里 "as reported in J. Appl. Phys. 2020, ..." 会被整行误删。
BOILER_SPAN_RE = re.compile(
    r"(?:"
    r"\d{4}\s*,\s*\d+\s*,\s*Downloaded\s+from\s+https?://\S+"          # 下载水印主体
    # 水印尾部 "... by ZZU, Wiley Online Library"。前面常单独留一段文章编号
    #   `21983844, ` —— 主体正则只吃 `2025, 40, Downloaded from …`，编号会剩下来，
    # 最后粘成「A lower adsorption energy … favor 21983844, by …」这种残句。
    r"|(?:\b\d{6,9}\s*,\s*)?\s*by\s+[\w\s,\.]{0,80}?,\s*Wiley\s+Online\s+Library"
    r"|on\s*\[\d{2}/\d{2}/\d{4}\]"                                      # 阅读器下载日期戳 "[01/11/2026]"
    r"|See\s+the\s+Terms\s+and\s+Conditions\s*\(?https?://[^\s\)]*\)?\s*on\s+Wiley\s+Online\s+Library\s+for\s+rules\s+of\s+use;?"
    r"|OA\s+articles\s+are\s+governed\s+by\s+the\s+applicable\s+Creative\s+Commons\s+License\.?"
    r"|©\s*\d{4}\s+The\s+Author\(s\)\.\s*Advanced\s+Science\s+published\s+by\s+Wiley-VCH\s+GmbH"
    r"|This\s+is\s+an\s+open\s+access\s+article\s+under\s+the\s+terms\s+of\s+the\s+Creative\s+Commons\s+Attribution\s+License,?\s*(?:which\s+permits\s+use,\s*distribution\s+and\s+reproduction\s+in\s+any\s+medium,?\s*provided\s+the\s+original\s+work\s+is\s+properly\s+cited\.?)?"
    r"|Supporting\s+Information\s+is\s+available\s+from\s+the\s+Wiley\s+Online\s+Library\s+or\s+from\s+the\s+author\.?"
    r"|www\.advancedsciencenews\.com"
    r"|www\.advancedscience\.com"
    r"|Adv\.\s*Sci\.\s*20\d\d\s*,\s*\d+\s*,\s*e\d+"
    r"|\b[A-Za-z]{0,4}\d{3,7}\s*\(\d+\s+of\s+\d+\)"                    # "e08531 (3 of 11)"
    r"|Available\s+online\s+\d{1,2}\s+\w+\s+\d{4}"                     # Elsevier 首页信息行
    r"|\d{4}-\d{3}[\dX]\s*/\s*©\s*\d{4}.*"                             # "0010-938X/© 2022 Elsevier Ltd." 与 "0264-1275/© 2019作者。"
    r"|©\s*\d{4}\s*作者\..*"                                            # 中文版版权行
    r"|内容列表可在.*?(?:ScienceDirect|期刊主页).*"
    r"|https?://(?:creativecommons\.org/licenses|doi\.org)/\S+"
    r"|\bAvailable\s+online\s+at\s+www\.\S+"
    # ---- 编辑元数据与声明段（每篇都有，和论文内容无关）----
    r"|Received:\s*\w+\.?\s*\d{1,2},?\s*\d{4}.*"                        # "Received: May 12, 2025 Revised: ... Published online: ..."
    r"|Revised:\s*\w+\.?\s*\d{1,2},?\s*\d{4}.*"
    r"|Accepted:\s*\w+\.?\s*\d{1,2},?\s*\d{4}.*"
    r"|Published\s+online:\s*\w+\.?\s*\d{1,2},?\s*\d{4}.*"
    r"|Conflict\s+of\s+Interest.*"
    r"|The\s+authors?\s+declare[sd]?\s+no\s+conflict\s+of\s+interest.*"
    r"|Data\s+Availability\s+Statement.*"
    r"|The\s+data\s+that\s+support\s+the\s+findings\s+of\s+this\s+study\s+are\s+available.*"
    r"|Author\s+Contributions?\b.*"
    r"|Supporting\s+Information\b.*"
    r")",
    re.I,
)

# 整行判据：只对短行生效，且必须行首锚定。
BOILER_LINE_RE = re.compile(
    r"^(?:"
    r"(?:www\.|https?://)\S*"
    r"|©.*"
    r"|[-—–]?\s*\d{1,4}\s*[-—–]?"
    r"|\d+\s*/\s*\d+"
    r"|Keywords\b.*"
    r"|.*\bE-mail\s*:\s*\S+@\S+.*"
    r")$",
    re.I,
)
BOILER_MAXLEN = 200

# 首页的作者单位/通讯信息：被切句后会变成
#   "Hu School of Materials Science and Engineering Zhengzhou University Zhengzhou 450001, China S.Gu..."
#   "Ltd Chengdu 610207, China M."
#   "Gao School of Computational Science and Electronics Hunan Institute of Engineering Xiangtan 411104, China P."
# 实测 Guo 2025 的 152 句候选里有 9 句是这一类（5.9%），选作引文就是废话。
#
# 判据要窄：只认「单位 + 邮编」「单位 + China」「School of …」「通讯作者/邮箱」这几种
# 论文里不会出现在正文论述中的组合。单纯出现 University / Institute 不算
# （正文里 "…was carried out at Zhengzhou University" 这种不该被杀）。
EDITORIAL_RE = re.compile(
    r"(?:"
    r"\d{5,6}\s*,?\s*China"                                    # "Zhengzhou 450001, China"
    r"|School\s+of\s+[A-Za-z&\s,]{3,70}(?:University|Institute|College)"
    r"|(?:University|Institute|College|Laboratory|Academy)\s*,?\s+"
    r"[A-Za-z\s&,\.]{0,50}\d{5,6}"                             # 机构名后跟邮编
    r"|Corresponding\s+Author|E-?mail\s*:"
    r"|Edited\s+by\s+|Associate\s+Editor"
    r"|A\s+R\s+T\s+I\s+C\s+L\s+E\s+I\s+N\s+F\s+O"              # "A R T I C L E I N F O"
    r"|\b(?:Materials|Technology|Technologies|Electronics|Chemical|Optoelectronic)"
    r"\s+CO\.\s*$"                                              # "CNBM (Chengdu) Optoelectronic Materials CO."
    r")",
    re.I,
)


def _line_key(s):
    """行指纹：抹掉数字与空白，用于跨页重复检测。"""
    return re.sub(r"\d+", "#", re.sub(r"\s+", "", s))


def find_repeated_line_tails(pages, min_len=12, max_len=90, min_pages=3):
    """找出「在 >=3 页的行尾重复出现」的短片段 —— 页眉页脚最可靠的判据。

    为什么要按「行尾后缀」统计：很多 PDF（尤其中文讲义、期刊 PDF）把页眉页脚
    直接接在正文行尾，抽取出来是一整行长文本，永远匹配不上"整行等于页眉"。
    但它们始终在**行尾**且跨页重复，所以按行尾后缀统计才抓得到。

    ⚠ 安全性是第一位的。只按「跨页重复」判定会误杀正文里的高频词
    （实测：'orientation'、'interface' 这类 11 字符的词在 3 页以上的行尾出现，
    被当成页眉剥掉，直接损坏正文）。所以再加两条硬判据：

      1) 片段必须「像版式元素」：含数字 / 网址 / 版权符 / 中文 / 期刊名等。
         纯英文单词或纯英文短语一律不认。
      2) 剥完后该行至少保留 40% 的原文长度，否则说明剥多了，放弃剥离。
    """
    seen = {}
    for shown, text in pages:
        for line in text.split("\n"):
            s = line.strip()
            if len(s) < min_len:
                continue
            top = min(max_len, len(s))
            for L in range(min_len, top + 1):
                seen.setdefault(s[-L:], set()).add(shown)

    cands = [t for t, ps in seen.items() if len(ps) >= min_pages]
    # 剥掉开头的标点（页眉前一个字可能是句号，也可能直接粘正文）。
    cands = [t.lstrip(".。;；,，、 ") for t in cands]
    cands = [t for t in cands if len(t) >= min_len]

    # 硬判据 1：必须像版式元素
    def looks_like_boiler(t):
        if re.search(r"\d", t):                      # 页码、年份、卷期、编号
            return True
        if re.search(r"https?://|www\.|\.com|\.cn|doi|@", t, re.I):
            return True
        if "©" in t or "版权" in t:
            return True
        if re.search(r"[\u4e00-\u9fff]{6,}", t):     # 成串中文（中文讲义页眉）
            return True
        if re.search(r"\b(?:Wiley|Elsevier|Springer|Nature|Science|Advanced|"
                     r"published|Author|License|Journal)\b", t, re.I):
            return True
        return False

    cands = [t for t in cands if looks_like_boiler(t)]

    # 去重 + 只保留极大片段
    cands = sorted(set(cands), key=len, reverse=True)
    out = []
    for t in cands:
        if any(t != o and o.endswith(t) for o in out):
            continue
        out.append(t)
    return out


def strip_repeated_tails(text, tails, keep_ratio=0.40):
    """把行尾的页眉页脚片段剥掉。

    安全网：若剥离后该行剩余长度不足原来的 keep_ratio，说明被判为页眉的片段
    其实覆盖了正文，放弃剥离（宁可留一点页眉噪声，也不能弄坏正文）。
    """
    if not tails:
        return text
    pats = [re.compile(r"[\s.。;；,，、]*" + re.escape(t) + r"\s*$") for t in tails]
    keep = []
    for line in text.split("\n"):
        s = line.rstrip()
        for p in pats:
            m = p.search(s)
            if m:
                left = s[: m.start()].rstrip()
                if len(left) >= keep_ratio * len(s):
                    s = left
                break
        keep.append(s)
    return "\n".join(keep)


def strip_boilerplate_spans(text):
    """删掉出版方水印/版权片段（可出现在任意位置，包括和正文粘在一起）。"""
    s = BOILER_SPAN_RE.sub(" ", text)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s


def strip_boilerplate_lines(text, dynamic_keys=None):
    """按行删掉页眉页脚/页码/引证行。

    dynamic_keys：在整篇文档里跨多页重复出现的短行指纹集合（页眉页脚）。
    """
    keep = []
    for line in text.split("\n"):
        s = line.strip()
        if not s:
            continue
        if len(s) <= BOILER_MAXLEN:
            if BOILER_LINE_RE.match(s):
                continue
            if dynamic_keys and _line_key(s) in dynamic_keys:
                continue
        keep.append(s)
    return "\n".join(keep)


def _cjk_ratio(s):
    if not s:
        return 0.0
    return sum(1 for c in s if CJK_CH.match(c)) / float(len(s))


# 参考文献区的起始行。不同出版社的编号样式差别很大，实测遇到三种：
#   `[1] a) A. Arora, ...`      Wiley / Elsevier（方括号）
#   `@16# B. T. Murray, ...`     Phys. Rev. E 旧版（@N#）
#   `[19] J. Gunton, ...`        同方括号
# 注意必须锚定行首：正文里的引用是 `purity.[7] Additionally` 这种嵌在行中的，
# 不能按这个判据删。
REF_START_RE = re.compile(r"^\s*(?:\[\d{1,3}\]\s*[A-Za-z]|@\d{1,3}#\s*[A-Za-z])")
KEYWORDS_LINE_RE = re.compile(r"^\s*(?:keywords?|key\s*words?|关键词|关键字)\s*[:：]?\s*$", re.I)

# 「文末套话区」的起始标题行。出现这些标题后，本页剩下的全是基金号、致谢、声明，
# 没有一句能当引文，整段丢弃。
# 实测教训：只砍参考文献不够 —— Guo 2025 p10 的 Acknowledgements 段仍会产出
# "The authors are grateful for the financial support from the National Key Research..."
# 这种句子，它对 nb_verify 完全合法，但写进笔记就是一句废话。
BACKMATTER_LINE_RE = re.compile(
    r"^\s*(?:"
    r"acknowledg(?:e)?ments?"
    r"|author\s+contributions?"
    r"|conflict\s+of\s+interest"
    r"|data\s+availability(?:\s+statement)?"
    r"|supporting\s+information"
    r"|competing\s+interests?"
    r"|additional\s+information"
    r"|致\s*谢"
    r"|作者贡献"
    r"|数据可用性"
    r"|利益冲突"
    r")\s*[:：]?\s*$",
    re.I,
)


def strip_reference_lists(text):
    """砍掉参考文献区与关键词块 —— 它们会被切成「看似是句子」的碎片。

    真实问题：Guo 2025 第 11 页整个参考文献区，切句后产出
      `Wen, Tungsten 2021, 3, 72. [3] a) H.-J.` / `Bustos, Chromatographia 2020, 83, 145;`
    这类残片。它们不会被 nb_verify 判错（确实在这一页），但会污染引文候选，
    而被选作引文后写进笔记就是一句废话。

    做法：找到本页第一行「以 [N] + 字母」开头的行，从这里到页尾整段丢弃
    （参考文献永远在正文之后）。同样丢弃 `Keywords` 及其后续 1–3 行关键词正文。
    """
    lines = text.split("\n")
    n = len(lines)

    # (1a) 文末套话区：从 Acknowledgements / Author Contributions / Conflict of Interest /
    #      Data Availability / Supporting Information 这类标题处到页尾整段丢弃。
    #      它们后面全是基金号和人名，一句能当引文的话都没有。
    for i, line in enumerate(lines):
        if BACKMATTER_LINE_RE.match(line):
            lines = lines[:i]
            break
    n = len(lines)

    # (1b) 参考文献区：从本页第一行「以 [N] + 字母」开头处到页尾整段丢弃。
    #     两重保险，避免把正文里以 [1] 开头的行误判成参考文献区：
    #       ① 该行必须落在本页后半段（参考文献永远在正文之后）；
    #       ② 或者它之后还有 ≥2 行同样是 [N] 开头（成片的才叫文献表）。
    cut = n
    for i, line in enumerate(lines):
        if REF_START_RE.match(line):
            in_latter_half = i >= n * 0.5
            more = sum(1 for l in lines[i:] if REF_START_RE.match(l))
            if in_latter_half or more >= 2:
                cut = i
                break
    lines = lines[:cut]
    n = len(lines)

    # (2) 关键词块：`Keywords` 单独一行，后面跟 1–3 行纯列举（没有句号结尾）
    out = []
    i = 0
    while i < n:
        if KEYWORDS_LINE_RE.match(lines[i]):
            i += 1
            dropped = 0
            while i < n and dropped < 4 and lines[i].strip() and not lines[i].rstrip().endswith((".", "。", "!", "?", "！", "？")):
                i += 1
                dropped += 1
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def split_sentences(text, dynamic_keys=None, dynamic_tails=None):
    """
    按句末标点切句，但避开几种常见的误切：
      - "Fig. 3" / "et al." / "i.e." / "e.g." / "vs." 这类缩写
      - 小数点 3.5
      - 编号 2.1.
    中文段落（CJK 占比高）另外按「。！？；」直接切，不需要后面的空格。

    dynamic_keys: 跨页重复的短行指纹集合（整行就是页眉页脚的）
    dynamic_tails: 跨页重复的行尾片段（页眉页脚粘在正文行尾的）
    """
    # 顺序很重要：先砍参考文献区/关键词块，再按行去页眉。
    # 反过来的话，`Keywords` 那行会先被 BOILER_LINE_RE 删掉，
    # 它下面的关键词正文就失去锚点、留下来变成一句「cross-scale methodology, ...」。
    text = strip_reference_lists(text)
    text = strip_boilerplate_spans(text)
    text = strip_repeated_tails(text, dynamic_tails)
    text = strip_boilerplate_lines(text, dynamic_keys)
    text = text.replace("\n", " ")
    text = re.sub(r"\s{2,}", " ", text)
    is_cjk = _cjk_ratio(text) > 0.15
    parts = SENT_END_CJK.split(text) if is_cjk else SENT_END.split(text)
    out, buf = [], ""
    ABBR = re.compile(r"(?:\b(?:Fig|Figs|Eq|Eqs|Ref|Refs|Tab|No|vs|al|e\.g|i\.e|etc|approx|ca|cf|resp)\.)$", re.I)
    for p in parts:
        p = p.strip()
        if not p:
            continue
        cand = (buf + " " + p).strip() if buf else p
        if ABBR.search(cand) or re.search(r"\d\.$", cand):
            buf = cand
            continue
        out.append(cand)
        buf = ""
    if buf:
        out.append(buf)
    return out


# 章标题与正文首句被排进同一个文本块，切句后会粘成一句：
#   `2.3. Atomic-Scale Relationship of Crystal Orientation and Impurity
#    Segregation In response to the mechanism proposed above, the adsorption…`
# 这样的句子拿去当引文，读者无法判断哪部分是标题、哪部分是原文。
# 判据：编号后面那一串词如果全是「首字母大写 / 连接词」，从第一个小写实词处切断，
# 并把紧挨着它的那个首字母大写词一起退回给正文（`... Segregation In response` 的 `In`）。
_HEAD_NUM_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,2})\.\s+(.+)$")
_HEAD_CONNECTORS = {
    "of", "and", "the", "in", "for", "on", "to", "with", "a", "an", "or",
    "vs", "versus", "at", "by", "from", "as", "into", "between", "under",
    "over", "via", "through", "using", "based",
}


def _strip_heading_prefix(sentence):
    """把粘在正文前面的章标题剥掉。剥不动就原样返回。"""
    m = _HEAD_NUM_RE.match(sentence)
    if not m:
        return sentence
    rest = m.group(2)
    words = rest.split(" ")
    if len(words) < 6:          # 太短，不像「标题 + 正文」
        return sentence
    cut = None
    for i, w in enumerate(words):
        core = re.sub(r"[,;:.]$", "", w)
        if not core:
            continue
        if core.lower() in _HEAD_CONNECTORS:
            continue
        first = core[0]
        if first.isupper() or (not first.isascii()):
            continue
        cut = i
        # 退回一个词，别把正文首词吃掉。但只有「Title Case 实词」才退：
        # 全大写缩写（XRD / EBSD / TEM）和带数字括号的词（(Fig. / 2.5）本身就是标题的一部分，
        # 退了会把标题尾巴留在正文里（`… XRD and EBSD XRD and EBSD results…`）。
        prev = re.sub(r"[,;:.]$", "", words[i - 1]) if i > 0 else ""
        if prev and (prev[0].isupper() and not prev.isupper() and prev.isalpha()) \
                or prev.lower() in _HEAD_CONNECTORS:
            cut = i - 1
        cut = max(1, cut)
        break
    if cut is None or cut >= len(words) - 4:
        return sentence
    head = " ".join(words[:cut])
    tail = " ".join(words[cut:])
    # 标题段不该有句号，剥完的正文不该太短
    if len(head) > 160 or len(tail) < 40 or head.rstrip().endswith("."):
        return sentence
    return tail


def meaningful(sentence, min_len=25, max_len=400):
    # 中文一字信息量远高于英文一字母：25 个汉字的句子已经很长，
    # 用同一个阈值会把绝大多数中文句子判掉。按 CJK 占比缩放。
    ratio = _cjk_ratio(sentence)
    if ratio > 0.3:
        min_len = max(12, int(min_len * 0.5))
        max_len = max(max_len, 600)
    if len(sentence) < min_len or len(sentence) > max_len:
        return False
    # 从句子中间切出来的残片不要：句首是小写字母，说明前面还有半句被丢了。
    # 真实例子：`separation processes presents substantial scientific and technical
    # hurdles`（前面 "In-depth investigation of" 被章标题剥离时吃掉）、
    # `ferred orientations, as shown in Figure 8a,b.`（跨页连字符 preferred 被劈成
    # `pre-` / `ferred`）。这类残片当引文会让人以为原文就这么写的。
    head = sentence.lstrip()
    if head and head[0].islower():
        return False
    # 中文残片同理，但判据不同：中文没有大小写。
    #   ① 句首「单字 + 逗号」= 上一句的尾巴，例：`艺，PVD 的工艺温度远低于CVD…`
    #   ② 句末没有句末标点 = 被分栏/分页截断，例：`…熔炼金属的真`（原文是「真实…」）
    # 只对 CJK 占比高的句子用，否则英文标点习惯不同会误杀。
    if _cjk_ratio(sentence) > 0.3:
        if re.match(r"^.{1,2}[，、]", head):
            return False
        if not sentence.rstrip().endswith(("。", "！", "？", "；", "…", "”", "\"")):
            return False
    # 全是数字/符号的行（页眉页码、表格残片）不要
    letters = sum(1 for c in sentence if c.isalpha())
    if letters < min_len * 0.5:
        return False
    # 图注、参考文献条目不要（图注另有用途，参考文献没有引用价值）
    if re.match(r"^\s*(fig(?:ure)?|table|图|表)\s*\.?\s*\d", sentence, re.I):
        return False
    # 目录行不要：`30 3.4 O/N/C 在金属钨中的理论固溶度 ......... 30`
    # 点线引导符（三个以上点/省略号/间隔号）在正文里不会出现。
    if re.search(r"\.{3,}|\u2026{2,}|\u00b7{3,}", sentence):
        return False
    # 目录行的另一种形态：行首页码 + 章节号 + 标题，末尾又是页码
    if re.match(r"^\s*\d{1,3}\s+\d{1,2}(?:\.\d{1,2})*\s+\S", sentence) and \
            re.search(r"\d{1,3}\s*$", sentence):
        return False
    if re.match(r"^\s*\[\d+\]", sentence):
        return False
    # 基金号列表不要：`... [232301420001, 231111240500, 241111232100, ...]`
    # 这类行常常从上一页断过来（p11 开头就是 "ment of Henan Province [232301420001, ...]"），
    # 按行判不了，只能按「含两个以上 8 位长数字」识别。
    if len(re.findall(r"\d{8,}", sentence)) >= 2:
        return False
    # 投稿元数据不要（首页的作者单位、期刊登记信息被切句后的残片）
    if EDITORIAL_RE.search(sentence):
        return False
    # 标题块不要：期刊把「栏目名 + 大标题 + 作者列表 + 正文第一句」排成一个
    # 文本块，切句后整块变成一句。真实例子（Guo 2025 p1）：
    #   `RESEARCH ARTICLE Establishment of "Structure-Efficiency" Relationship …
    #    Shuai Guo, Xianglei Dong, Lin Zheng, Ming Gao, Guoqin Cao, Ping Peng,
    #    Jilin He, and Junhua Hu* As critical strategic materials, …`
    # 判据：**连续** ≥4 个「名 姓」式双词专名，中间只允许逗号/and 连接。
    # 注意不能用「句子里出现 ≥4 个双词大写组合」这种宽判据 ——
    # `In Figure 5 ... The Zone` 这类普通词组会被误判，实测会误杀 20% 的正文句子。
    if re.search(r"(?:[A-Z][a-z]{1,12}\s+[A-Z][a-z]{1,15}\s*,?\s*(?:and\s+)?){4,}", sentence):
        return False
    # 水印剥离后常留下孤零零的文章编号残片：`… a more favor 21983844, .`
    # 六位以上数字紧跟逗号再跟句号/结尾，正常正文里不会出现这种写法。
    if re.search(r"\b\d{6,9}\s*,\s*\.?\s*$", sentence):
        return False
    return True


def extract(pdf_path, page_offset=0, grep=None, min_len=25, max_len=400):
    doc = nb_pdf.Doc(pdf_path, page_offset=page_offset)
    rows = []
    try:
        # 第一遍：取出每页原始文本，供两件事用
        #   1) 统计「跨页重复出现的短行」= 页眉页脚，这是最可靠的判据；
        #   2) 再按行剔除后再切句。
        pages = []
        for physical in range(1, doc.npages + 1):
            shown = doc.display_page(physical)
            pages.append((shown, doc.page_text(shown) or ""))

        # 跨页重复短行 → 页眉页脚。
        # 注意阈值：>=3 页出现、长度 <120。这里要按「行」统计而不是按「句」，
        # 因为页眉往往没有句末标点，切开后会粘进正文首句，按句统计就永远发现不了。
        seen = {}
        for _shown, text in pages:
            for line in set(text.split("\n")):
                s = line.strip()
                if s and len(s) < 120:
                    seen.setdefault(_line_key(s), set()).add(_shown)
        dynamic_keys = set(k for k, ps in seen.items() if len(ps) >= 3)
        dynamic_tails = find_repeated_line_tails(pages)

        # 第二遍：逐页切句
        for shown, text in pages:
            if not text:
                continue
            for s in split_sentences(text, dynamic_keys, dynamic_tails):
                s = _strip_heading_prefix(s)
                if not meaningful(s, min_len, max_len):
                    continue
                rows.append({"page": shown, "text": s})
    finally:
        doc.close()

    if grep:
        g = grep.lower()
        rows = [r for r in rows if g in r["text"].lower()]
    return rows


def build_draft(pdf_path, out_path, page_offset=0, per_section=3, sections=None):
    """
    直接产出一份「引文已经填好、只差把结论写成话」的笔记草稿。

    为什么要有这个模式：nb_scaffold.py 给的是空槽位，用户还得自己去原文里翻
    哪一句能当引文 —— 这一步是门槛最高的一步，很多人到这儿就放弃了。
    这里把候选引文按章节预先排好，用户只需要把每条引文「说明了什么」写成
    一句话，剩下的校验交给 nb_verify.py。

    章节切分复用 nb_scaffold 的猜章节；没猜到时按页码四等分。
    """
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import nb_scaffold

    doc = nb_pdf.Doc(pdf_path, page_offset=page_offset)
    try:
        npages = doc.npages
    finally:
        doc.close()

    rows = extract(pdf_path, page_offset=page_offset)
    if not rows:
        return None, 0

    if sections is None:
        # 用真实章节起始页切块。原来按页数均分，会把图注（在 p3）算进「方法」节，
        # 于是草稿里冒出「b) Impurity removal rate.」「a,b) Metallographic images…」
        # 这种根本不是句子的图注残片。真实页码来自 nb_scaffold 的 with_pages。
        sections = nb_scaffold.guess_sections(pdf_path, page_offset=page_offset,
                                             with_pages=True)

    if sections and isinstance(sections[0], tuple):
        # [(label, start_page), ...]，按文档顺序（页序 + 同页内的标题先后）。
        #
        # 分配规则（踩过两次坑才定下来）：
        #   1) 某一节独占的页：起始页之后、下一个不同起始页之前的所有页都归它。
        #      不能简单取「下一节起始页 - 1」当上界，因为同页起两节时上界会 < 下界。
        #   2) 同一页上起了多节（期刊常把 `3. Conclusion` 和 `4. Experimental
        #      Section` 排在一起）：这一页的句子按节序均分。否则两节拿到同一个
        #      句子池，「方法」那节装的全是结论段。
        #   3) 起点页之后仍属于本节的页，一律归本节，避免后面的节把它吞掉。
        starts = [int(s) for _, s in sections]
        distinct = sorted(set(starts))
        # 每节拿到的「独立页」
        own_pages = {}
        for i, st in enumerate(starts):
            nxt = min([d for d in distinct if d > st], default=npages + 1)
            own_pages[i] = list(range(st + 1, nxt)) if nxt > st else []
            if not own_pages[i] and nxt == npages + 1 and st < npages:
                own_pages[i] = list(range(st + 1, npages + 1))
        # 同页多节时的均分序号
        peer_rank = {}
        for st in distinct:
            peers = [i for i, s in enumerate(starts) if s == st]
            for r, i in enumerate(peers):
                peer_rank[i] = (r, len(peers))
        bounds = []
        for i, (nm, st) in enumerate(sections):
            bounds.append((nm, int(st), own_pages[i], peer_rank[i]))
    elif sections:
        # 传进来的是纯标签列表（用户自己给的），按页数均分
        bounds = []
        for i, name in enumerate(sections):
            lo = 1 + int(npages * i / len(sections))
            hi = int(npages * (i + 1) / len(sections))
            bounds.append((name, lo, max(hi, lo)))
    else:
        sections = ["读完后填：这篇论文要解决的问题", "读完后填：用了什么方法",
                    "读完后填：得到什么结果", "读完后填：结论与局限"]
        bounds = []
        for i, name in enumerate(sections):
            lo = 1 + int(npages * i / len(sections))
            hi = int(npages * (i + 1) / len(sections))
            bounds.append((name, lo, max(hi, lo)))

    # 页码区间按文档顺序算完了，但写进笔记时要按**阅读顺序**排：
    # 摘要→引言→方法→结果→讨论→结论。期刊常把 Experimental Section 排在
    # Conclusion 之后，照文档顺序写出来，「方法」会掉到「结论」后面。
    _LOGI = ["摘要", "引言：问题是什么", "方法：怎么做的", "结果：看到了什么",
             "讨论：为什么", "结论：所以呢"]
    bounds.sort(key=lambda b: _LOGI.index(b[0]) if b[0] in _LOGI else 99)

    L = []
    L.append("# %s —— 结构化笔记（草稿）" % os.path.splitext(os.path.basename(pdf_path))[0])
    L.append("")
    L.append("> 原文: `%s`  " % os.path.basename(pdf_path))
    L.append("> 共 %d 页，候选引文 %d 句  " % (npages, len(rows)))
    L.append("> 这份草稿里**引文已经按原文抄好了**，你只需要把每条的「结论」写出来。")
    L.append("> 结论写完用 `python scripts/nb_verify.py 本文件.md 原文.pdf` 校验。")
    L.append("> 章节是按章节标题的页码粗分的。同一页里有多个章节标题时（期刊常把")
    L.append("> Conclusion 和 Experimental Section 排在相邻位置），引文可能落错节；")
    L.append("> 引文本身和页码都是对的，直接把那几条挪到合适的节里即可。")
    L.append("")
    L.append("## 一句话结论")
    L.append("")
    # 这一行是给用户看的提示，不能写成 bullet —— 写成 `- ...【pN】"..."` 会被
    # nb_verify 当成一条待校验结论，草稿一生成就 FAIL（实测通过率 88.9%），
    # 用户会以为工具有问题。用引用块（`>`）写，解析器不把它当结论条目。
    L.append("> 这篇论文最想说的一句话是：______（写你自己的话即可，主观判断不需要页码）")
    L.append("")

    used = set()
    total = 0
    # bounds 的元素是 (name, start_page, own_pages, (peer_index, peer_count))。
    #   own_pages   = 本节独占的、起点页之后的页（可以很多页）
    #   peer_count>1 = 起点页上还有别的节，这一页的句子要在几节之间均分，
    #                  peer_index 决定拿第几段。
    # 两件事都必须做，少一个就会出现「方法」节里装着 p10 结论段这种错位。
    for name, start, own_pages, peer in bounds:
        pool = [r for r in rows if r["text"] not in used]
        in_start = [r for r in pool if r["page"] == start]
        in_own = [r for r in pool if r["page"] in own_pages]
        p_i, p_n = peer
        if p_n > 1 and in_start:
            step = max(1, len(in_start) // p_n)
            if p_i < p_n - 1:
                mine = in_start[p_i * step: (p_i + 1) * step]
            else:
                mine = in_start[p_i * step:]
        else:
            mine = in_start
        # 选句策略：这一节如果跨了好几页（own_pages 多），正文主体在那几页里，
        # 只用起点页的头几句会拿到「上一节末尾」或背景铺垫这类不典型的句子。
        # 真实症状：Guo 2025「结果」节拿到 p2 的三句背景（都是在讲表征手段的局限），
        # 而真正的结果在 p2–p9。所以跨多页时按等距抽样铺开取。
        if in_own and len(own_pages) >= 2:
            step = max(1, len(in_own) // per_section)
            pool = in_own[::step][:per_section]
            # 起点页的句子只在等距抽样不足时补位
            if len(pool) < per_section:
                pool = pool + mine
        else:
            pool = mine + in_own
        if not pool:
            # 这一节在页码区间里没有句子（比如结论被排到附录），退化成全篇末尾几句
            pool = [r for r in rows if r["text"] not in used][-per_section:]
        picked = pool[:per_section]
        L.append("## %s" % name)
        L.append("")
        if not picked:
            L.append("- <结论>【pN】\"<原话>\"")
        for r in picked:
            used.add(r["text"])
            total += 1
            # 结论部分留成提示，引文照抄原文，页码已经对好
            L.append("- <这句说明了什么>【p%d】\"%s\"" % (r["page"], r["text"]))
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
    L.append("- 「我的判断」这一节是主观内容，不需要页码，也不参与校验")

    parent = os.path.dirname(os.path.abspath(out_path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return out_path, total


def main():
    nb_pdf.utf8_console()
    ap = argparse.ArgumentParser(description="从 PDF 抽取可当引文用的原句（带页码）")
    ap.add_argument("pdf")
    ap.add_argument("--page-offset", type=int, default=0,
                    help="展示页码 = 物理页 - offset（扫描书有书页偏移时用）")
    ap.add_argument("--grep", default=None, help="只看含此关键词的句子")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--min-len", type=int, default=25)
    ap.add_argument("--max-len", type=int, default=400)
    ap.add_argument("--draft", default=None, metavar="OUT.md",
                    help="直接产出「引文已填好、只差写结论」的笔记草稿")
    ap.add_argument("--per-section", type=int, default=3,
                    help="--draft 时每节放几条候选引文（默认 3）")
    args = ap.parse_args()

    if args.draft:
        path, n = build_draft(args.pdf, args.draft, args.page_offset, args.per_section)
        if path is None:
            sys.stderr.write("[nb_quote] 这份 PDF 抽不出可用的句子（可能是纯扫描件或表单类文档）\n")
            sys.exit(1)
        print("[nb_quote] 已生成草稿: %s（%d 条候选引文）" % (path, n))
        print("[nb_quote] 下一步：把每条的「<这句说明了什么>」写出来，再跑 nb_verify.py 校验")
        return

    rows = extract(args.pdf, args.page_offset, args.grep, args.min_len, args.max_len)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        for r in rows:
            print("[p%d] %s" % (r["page"], r["text"]))
    sys.stderr.write("[nb_quote] 共 %d 句\n" % len(rows))


if __name__ == "__main__":
    main()
