# -*- coding: utf-8 -*-
"""
methods_extract.py —— 从论文里定位"方法与实验"章节，抽参数、设备、表征手段，
生成一份逐句带页码的"方法草稿"和缺项清单。

用法:
    python methods_extract.py 论文.pdf -o out/
    python methods_extract.py 论文.pdf --section "实验设备与实验方法" -o out/
    python methods_extract.py --text-file section.txt -o out/   # 测试/粘贴用

输出:
    methods.json    结构化：章节、段落、参数行、设备、句子、缺项
    methods.csv     参数表（Excel 可直接打开）
    methods_draft.md  按小节组织的原文引文草稿 + 参数速查 + 缺项清单
    report.txt      一页纸摘要
"""
import sys, os, re, json, csv, argparse, datetime
from collections import OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import material_align  # 参数与配置/日志/代码的一致性核对 + 复现清单

try:
    import pymupdf
except ImportError:
    pymupdf = None

TRANS = {
    "ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl",
    "\ufb01": "fi", "\ufb02": "fl", "\ufb00": "ff", "\ufb03": "ffi", "\ufb04": "ffl",
    "\uf0b4": "×", "\uf046": "φ", "\uf02d": "−", "\uf0b7": "·", "\u00a0": " ",
    "\u2011": "-", "\u2013": "–", "\u2014": "—",
}

EN_MAIN = re.compile(r"^\s*(?:(\d{1,2})\.?\s*)?(Experimental(?:\s+(?:Section|Procedures?|Methods?|Setup|Details))?|Materials?\s+and\s+Methods?|Methods?|Methodology)\s*$", re.I)
CN_MAIN = re.compile(r"^\s*(\d{1,2})\s+(实验设备与实验方法|实验材料与实验方法|实验方法与设备|实验方法|材料与方法|研究方法|实验材料与设备)\s*$")
SUB_CN = re.compile(r"^\s*(\d{1,2}\.\d{1,2})\s+(\S.{0,40})\s*$")
SUB_EN = re.compile(r"^\s*([A-Z][A-Za-z0-9 /&\-\(\)]{2,110})\s*:\s*$")
END_RE = re.compile(r"^\s*(结论|结语|参考文献|致谢|附录|Supporting\s+Information|Acknowledg[e]?ments?|References|Conflict\s+of\s+Interest|Data\s+Availability|Keywords|Conclusion)\b", re.I)
TOP_CHAPTER = re.compile(r"^\s*(\d{1,2})\.?\s+([\u4e00-\u9fffA-Z]\S.{0,48})$")
PAGE_NO = re.compile(r"^\s*[0-9]{1,4}\s*$")
BOILER = re.compile(r"(Downloaded from|Terms and Conditions|Creative Commons|Wiley Online Library|www\.|©|e\d+\s*\(\d+\s*of\s*\d+\)|Adv\.\s*Sci\.|大连理工大学硕士学位论文|^[\w\s\.]*\(\d+\s*of\s*\d+\))", re.I)
CAPTION = re.compile(r"^\s*(图|表|Fig\.|Table|Tab\.)\s*[0-9]", re.I)
ITEM = re.compile(r"^\s*(（\d+）|\(\d+\)|\d+[\.、])")

# 按单位抽参数：先速率、再时间/质量，避免把 mm h−1、kg/h 拆成尺寸/质量
PARAM_PATTERNS = [
    ("速率", r"([0-9]+(?:\.[0-9]+)?(?:\s*[，,、]\s*[0-9]+(?:\.[0-9]+)?)*(?:\s*[~～\-–—]\s*[0-9]+(?:\.[0-9]+)?)?)\s*(mm\s*(?:h|min|s)\s*[−\-]\s*1|mm\s*/\s*(?:h|min|s)|cm\s*/\s*(?:h|min|s)|kg\s*/\s*h|kg\s*/\s*min|mL\s*/\s*min|L\s*/\s*h|m\s*/\s*s|(?:°C|℃)\s*(?:cm|mm)\s*[−\-]?\s*1)"),
    ("频率", r"([0-9]+(?:\.[0-9]+)?)\s*(kHz|MHz|Hz)"),
    ("功率", r"([0-9]+(?:\.[0-9]+)?)\s*(kW|MW)"),
    ("电压/电流", r"([0-9]+(?:\.[0-9]+)?(?:\s*[~～\-–—]\s*[0-9]+(?:\.[0-9]+)?)?)\s+(kV|mA|A)(?![A-Za-z])"),
    ("压力/真空", r"((?:10\s*[−\-]\s*[0-9]+(?:\s*[~～\-–—]\s*10\s*[−\-]\s*[0-9]+)?|[0-9]+(?:\.[0-9]+)?(?:\s*×\s*10\s*[−\-]?\s*[0-9]+)?))\s*(Pa|kPa|MPa|Torr|mbar|atm)"),
    ("温度", r"([0-9]+(?:\.[0-9]+)?(?:\s*[~～\-–—]\s*[0-9]+(?:\.[0-9]+)?)?)\s*(°C|℃|K)(?![A-Za-z])(?!\s*(?:cm|mm)\s*[−\-]?\s*1)"),
    ("时间", r"([0-9]+(?:\.[0-9]+)?(?:\s*[~～\-–—]\s*[0-9]+(?:\.[0-9]+)?)?)\s*(分钟|小时|秒|天|s|min|h|d)(?!\s*[−\-/])"),
    ("质量", r"([0-9]+(?:\.[0-9]+)?)\s*(kg|mg|g)(?![A-Za-z])(?!\s*[−\-/])"),
    ("尺寸", r"([0-9]+(?:\.[0-9]+)?(?:\s*×\s*[0-9]+(?:\.[0-9]+)?)*)\s*(mm|cm|μm|µm|nm|Å)(?![A-Za-z])(?!\s*(?:/\s*(?:h|min|s)|(?:h|min|s)\s*[−\-]))"),
    ("纯度", r"([0-9]+(?:\.[0-9]+)?)\s*(N)(?![A-Za-z])"),
]
ATM_RE = re.compile(r"(高纯氢|氢气|H2|H₂|氩气|Ar|氮气|N2|真空|hydrogen|argon|nitrogen)")
EQUIP_ACRONYM = re.compile(r"(?<![A-Za-z])(ICP-MS|ICP-OES|XRD|HRTEM|TEM|SEM|EBSD|GDMS|EPMA|DSC|TGA|FTIR|Raman|ONH5500|CS844)(?![A-Za-z])")
EQUIP_PHRASE = re.compile(r"(Bridgman\s+furnace|zone\s+refining\s+(?:setup|furnace|equipment)|optical\s+microscope|电子束熔炼(?:设备|炉)?|EBM(?![A-Za-z])|X射线衍射仪|扫描电镜|透射电镜|光学显微镜|金相显微镜|氧氮氢分析仪|碳硫仪|还原炉|烧结炉)", re.I)
REPEAT_RE = re.compile(r"(三次|3\s*次|triplicate|three\s+times|重复\s*3|repeat(?:ed)?\s+three|3\s*个样品|每组[^。；]{0,8}\d+\s*个)", re.I)


def clean(s):
    for k, v in TRANS.items():
        s = s.replace(k, v)
    s = re.sub(r"[ \t]+", " ", s).strip()
    return s


def read_pages(pdf):
    if pymupdf is None:
        import shutil, subprocess
        exe = shutil.which("pdftotext")
        if exe:
            proc = subprocess.run([exe, "-layout", pdf, "-"], capture_output=True,
                                  text=True, encoding="utf-8", errors="replace")
            if proc.returncode == 0 and proc.stdout.strip():
                pages = proc.stdout.split("\f")
                while pages and not pages[-1].strip():
                    pages.pop()
                return pages
        raise RuntimeError("需要 pymupdf 或 pdftotext 才能读 PDF：pip install pymupdf，或安装 poppler-utils")
    doc = pymupdf.open(pdf)
    try:
        return [doc[i].get_text("text") for i in range(doc.page_count)]
    finally:
        doc.close()


def line_freq(pages):
    f = {}
    for pi, t in enumerate(pages):
        for line in t.splitlines():
            k = clean(line)
            if k:
                f.setdefault(k, set()).add(pi)
    return f


def find_section(pages, hint=None):
    n = len(pages)
    lo = max(1, int(n * 0.12))
    hits = []
    for pi in range(n):
        for li, line in enumerate(pages[pi].splitlines()):
            s = clean(line)
            m = CN_MAIN.match(s) or EN_MAIN.match(s)
            if not m:
                continue
            if hint and hint.lower() not in s.lower():
                continue
            hits.append((pi, li, s, int(m.group(1)) if m.group(1) else 0))
    if hint:
        for h in hits:
            if hint.lower() in h[2].lower():
                return h
        raise RuntimeError("没有找到包含 %r 的章节标题" % hint)
    late = [h for h in hits if h[0] >= lo]
    if late:
        return late[0]
    if hits:
        return hits[-1]
    raise RuntimeError("没找到 Experimental Section / 实验方法与设备 之类的章节标题；可用 --section 指定")


def find_end(pages, start, freq):
    pi0, li0, title, num = start
    for pi in range(pi0, len(pages)):
        lines = pages[pi].splitlines()
        for li, raw in enumerate(lines):
            if pi == pi0 and li <= li0:
                continue
            s = clean(raw)
            if not s:
                continue
            if END_RE.match(s):
                return pi, li
            m = TOP_CHAPTER.match(s)
            if m and num and int(m.group(1)) > num:
                return pi, li
            if m and not num and int(m.group(1)) > 4 and len(s) < 60:
                # 无编号章节（如英文 4. Experimental Section）后面出现 5. ...
                return pi, li
    return len(pages), 0


def is_heading(s):
    m = SUB_CN.match(s)
    if m:
        title = m.group(2).strip()
        if (len(title) <= 28 and not title.startswith(".")
                and not re.search(r"[，。；、]", title)
                and not re.match(r"(所示|中|的|和|与|及|为|可|在|是|图|表|所|对|将|把|mm|cm|kg|Pa|kW|Hz|min|h|s)(?![A-Za-z])", title)):
            return True
    if SUB_EN.match(s):
        return True
    if CN_MAIN.match(s) or EN_MAIN.match(s):
        return True
    return False


def join_lines(lines):
    out = ""
    for nxt in lines:
        if not out:
            out = nxt
        elif out.endswith("-") and nxt[:1].islower():
            out = out[:-1] + nxt
        elif re.match(r"[\u4e00-\u9fff，。；：、）]", out[-1:]) or re.match(r"[\u4e00-\u9fff（]", nxt[:1]):
            out += nxt
        else:
            out += " " + nxt
    return clean(out)


def build_blocks(pages, start, end, freq):
    pi0, li0, title, num = start
    blocks = []
    cur, cur_pages = [], []
    def flush():
        nonlocal cur, cur_pages
        if cur:
            blocks.append({"type": "para", "text": join_lines(cur),
                           "page": (cur_pages[0] + 1) if cur_pages[0] == cur_pages[-1] else (cur_pages[0] + 1, cur_pages[-1] + 1)})
        cur, cur_pages = [], []
    for pi in range(pi0, end[0] + 1):
        lines = pages[pi].splitlines()
        for li, raw in enumerate(lines):
            if pi == pi0 and li < li0:
                continue
            if pi == end[0] and li >= end[1]:
                break
            s = clean(raw)
            if not s:
                flush(); continue
            if BOILER.search(s) or PAGE_NO.match(s) or CAPTION.match(s):
                continue
            if len(freq.get(s, ())) >= 3 and len(s) <= 120:
                continue
            if is_heading(s):
                flush()
                blocks.append({"type": "heading", "text": s, "page": pi + 1})
                continue
            # 表格被 PDF 抽成一行一格：短行不并进段落，避免"表头+数值+正文"糊成一句
            if len(s) <= 20 and not re.search(r"[。；：:，,]$", s):
                flush()
                blocks.append({"type": "para", "text": s, "page": pi + 1})
                continue
            if ITEM.match(s) and cur:
                flush()
            cur.append(s); cur_pages.append(pi)
    flush()
    return blocks


def page_label(p):
    if isinstance(p, tuple):
        return "p%d-%d" % p if p[0] != p[1] else "p%d" % p[0]
    return "p%d" % p


def split_sentences(text):
    t = re.sub(r"(e\.g|i\.e|et al|Fig|vs|approx|No|Dr|Prof)\.", r"\1<DOT>", text, flags=re.I)
    parts = re.split(r"(?<=[。！？!?；;])\s*|(?<=\.)\s+(?=[A-Z0-9(])", t)
    out = []
    for p in parts:
        p = p.replace("<DOT>", ".").strip()
        if 4 <= len(p) <= 400:
            out.append(p)
    return out


def extract_params(sentence, pl):
    rows = []
    for cat, pat in PARAM_PATTERNS:
        for m in re.finditer(pat, sentence):
            val, unit = m.group(1).replace(" ", ""), m.group(2).strip()
            if cat == "纯度" and not re.search(r"(纯度|purity|N\s*级|5N|6N)", sentence, re.I):
                continue
            before = sentence[max(0, m.start() - 32):m.start()]
            label = ""
            lm = re.search(r"(温度|压力|真空度|功率|速率|频率|时间|质量|尺寸|纯度|电压|电流|烧结|熔炼|生长|anneal|growth|sinter)[^，。；,;]{0,10}$", before, re.I)
            if lm:
                label = lm.group(0).strip()
            rows.append({"category": cat, "value": val, "unit": unit,
                         "page": pl, "sentence": sentence, "label": label})
    for m in ATM_RE.finditer(sentence):
        v = m.group(0)
        if v == "真空" and not re.search(r"(真空下|真空条件|抽真空|vacuum)", sentence):
            continue  # "真空系统/真空度" 属于设备或压力，不算气氛
        rows.append({"category": "气氛", "value": v, "unit": "",
                     "page": pl, "sentence": sentence, "label": "气氛"})
    return rows


def extract_equipment(sentence, pl):
    rows = []
    for rx in (EQUIP_ACRONYM, EQUIP_PHRASE):
        for m in rx.finditer(sentence):
            kw = m.group(0)
            tail = sentence[m.end():m.end() + 60]
            pm = re.match(r"\s*(\([^)]{2,60}\))", tail)
            value = kw + (pm.group(1) if pm else "")
            rows.append({"category": "设备/表征", "value": value, "unit": "", "page": pl,
                         "sentence": sentence, "label": kw})
    return rows


def pick_sentences(blocks):
    out = []
    seen = set()
    for b in blocks:
        if b["type"] != "para":
            continue
        pl = page_label(b["page"])
        for s in split_sentences(b["text"]):
            if s in seen:
                continue
            if extract_params(s, pl) or extract_equipment(s, pl) or REPEAT_RE.search(s):
                out.append({"sentence": s, "page": pl})
                seen.add(s)
    return out


def build_rows(sentences):
    rows = []
    for s in sentences:
        rows.extend(extract_params(s["sentence"], s["page"]))
        rows.extend(extract_equipment(s["sentence"], s["page"]))
    dedup = OrderedDict()
    for r in rows:
        k = (r["category"], r["label"] if r["category"] == "设备/表征" else r["value"], r["unit"])
        if k in dedup:
            if r["category"] == "设备/表征" and len(r["value"]) > len(dedup[k]["value"]):
                dedup[k] = r
            continue
        dedup[k] = r
    return list(dedup.values())


def missing_items(blocks, rows):
    text = " ".join(b["text"] for b in blocks if b["type"] == "para")
    cats = {r["category"] for r in rows}
    checks = [
        ("温度", "温度/温度梯度", "温度"),
        ("时间", "保温/熔炼时间", "时间"),
        ("压力/真空", "真空度或压力", "压力/真空"),
        ("气氛", "气氛（真空/氢气/氩气等）", "气氛"),
        ("质量", "原料质量", "质量"),
        ("尺寸", "样品/坩埚尺寸", "尺寸"),
        ("速率", "进料/拉锭/生长速率", "速率"),
        ("设备/表征", "设备型号与表征手段", "设备/表征"),
    ]
    miss = []
    for cat, name, key in checks:
        if key not in cats:
            miss.append("未找到：%s" % name)
    if not REPEAT_RE.search(text):
        miss.append("未说明：重复次数/样本数（审稿人常问）")
    if not re.search(r"(纯度|purity|5N|6N|4N)", text, re.I):
        miss.append("未说明：原料纯度")
    return miss


def make_draft(meta, blocks, rows, sentences, miss):
    L = ["# 方法与实验章节 · 引文草稿", "",
         "> 来源：`%s`　章节：**%s**（%s）" % (meta["source"], meta["section"], meta["range"]),
         "> 规则：下面每条都是原文句子，`【pN】` 是页码，可回原文核对；改写时保留页码，不要加入原文没有的参数。", ""]
    cur_head = None
    for b in blocks:
        if b["type"] == "heading":
            cur_head = b
            L.append("## %s（p%d）" % (b["text"], b["page"]))
            L.append("")
        else:
            pl = page_label(b["page"])
            sents = [s for s in sentences if s["page"] == pl and s["sentence"] in b["text"]]
            # 跨页段落：按段落文本再切一次
            if not sents:
                sents = [{"sentence": s, "page": pl} for s in split_sentences(b["text"])]
            chosen = [s for s in sents if extract_params(s["sentence"], pl) or extract_equipment(s["sentence"], pl)]
            for s in chosen[:8]:
                L.append("- %s【%s】" % (s["sentence"], s["page"]))
            if chosen:
                L.append("")
    L.append("## 参数速查（共 %d 项，去重后）" % len(rows))
    L.append("")
    L.append("| 类别 | 参数 | 值 | 单位 | 页码 |")
    L.append("|---|---|---|---|---|")
    for r in rows:
        L.append("| %s | %s | %s | %s | %s |" % (r["category"], r["label"] or r["category"], r["value"], r["unit"], r["page"]))
    L.append("")
    L.append("## 缺项清单")
    L.append("")
    for m in miss:
        L.append("- [ ] %s" % m)
    L.append("")
    L.append("> 缺项不是让你编，是提醒你回原文/问作者；找不到就写“未说明”。")
    return "\n".join(L) + "\n"


def looks_like_review(pages):
    head = " ".join(pages[:2])
    return bool(re.search(r"\bReview\b|\bREVIEW\b|综述|研究进展|Progress\s+in\s+Materials", head, re.I))


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


STATE_LABEL = {"success": "成功", "partial": "部分完成",
               "undetermined": "无法判断", "refused": "拒答"}
STATE_MAP = {"success": "success", "partial": "partial",
             "unavailable": "undetermined", "refused": "refused", "error": "undetermined"}

# 赛题要求的六类要素：关键词命中即视为有线索，仍由人确认语义
ELEMENT_RULES = [
    ("步骤", r"(首先|然后|随后|接着|最后|采用[^。；]{0,20}(?:工艺|流程|步骤)|步骤|流程|procedure|process|first|then|followed by|step)"),
    ("实验设置", r"(设备|装置|仪器|炉|系统|型号|furnace|equipment|apparatus|instrument|setup|model)"),
    ("参数", r"([0-9]+(?:\.[0-9]+)?\s*(?:°C|℃|K|Pa|MPa|kPa|h|min|s|kW|kV|mA|Hz|kHz|MHz|mm|cm|μm|nm|g|kg|mg|N|Torr|mbar|atm))"),
    ("数据集/样品", r"(数据集|样品|试样|原料|批次|粉末|铸锭|薄膜|specimen|sample|dataset|batch|feedstock|ingot|powder)"),
    ("对照/重复", r"(对照|空白|基准|平行样|三组|重复|triplicate|triplicate|three\s+times|duplicate|control|blank|baseline|repeat|n\s*=\s*\d)"),
    ("复现与限制", r"(软件|版本|随机种子|统计|标准偏差|误差|不确定度|局限|条件限制|software|version|seed|statistic|standard deviation|uncertainty|limitation|reproduc)"),
]


def _identity(source):
    if not source:
        return {}
    path = os.path.abspath(source)
    info = {"identifier": os.path.basename(path), "basename": os.path.basename(path),
            "type": "pdf" if path.lower().endswith(".pdf") else "text"}
    try:
        info["bytes"] = os.path.getsize(path)
        import hashlib
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        info["sha256"] = h.hexdigest()
    except OSError:
        pass
    return info


def coverage_check(blocks, rows, equipment=None):
    """六类要素覆盖表：有线索、只有零星线索、或完全没有，都给出页码依据。"""
    paras = [b for b in blocks if b.get("type") == "para"]
    text = " ".join(b["text"] for b in paras)
    equipment = equipment or []
    out = []
    for name, pattern in ELEMENT_RULES:
        hits, pages = [], []
        for b in paras:
            m = re.search(pattern, b["text"], re.I)
            if m:
                hits.append(m.group(0)[:40])
                pages.append(b.get("page"))
        if name == "实验设置" and equipment:
            status = "covered"
            names = [e.get("label") or e.get("value") or "" for e in equipment[:6]]
            detail = "设备/表征 %d 项：%s" % (len(equipment), "、".join(n for n in names if n))
            pages = sorted({e.get("page") for e in equipment if e.get("page")})
        elif name == "参数" and rows:
            pages = sorted({r.get("page") for r in rows if r.get("page")})
            status = "covered" if len(rows) >= 5 else "partial"
            detail = "参数行 %d 条，覆盖 %d 类" % (len(rows), len({r["category"] for r in rows}))
        elif name == "步骤" and len(paras) >= 3:
            status = "covered"
            detail = "章节 %d 段，步骤按原文顺序排列" % len(paras)
        elif len(hits) >= 2:
            status = "covered"
            detail = "命中 %d 处：%s" % (len(hits), "、".join(dict.fromkeys(hits)))
        elif len(hits) == 1:
            status = "partial"
            detail = "仅 1 处线索：%s" % hits[0]
        else:
            status = "missing"
            detail = "章节正文里没有找到相关表述"
        out.append({"element": name, "status": status, "detail": detail,
                    "pages": sorted({p for p in pages if p})})
    return out


NUM_RE = re.compile(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)")
PAGE_MARK_RE = re.compile(r"【p\d+】")


def ground_numbers(draft_text, source_text):
    """草稿正文里出现的数字必须能在原文找到：防止为段落顺畅补数值。

    只核正文与参数速查表：去掉 Markdown 标题、引用块、页码标记与章节编号，
    这些是导航用的脚手架，不是数据。
    """
    body_lines = []
    for line in draft_text.splitlines():
        if line.startswith("#") or line.startswith(">"):
            continue
        body_lines.append(PAGE_MARK_RE.sub("", line))
    body = "\n".join(body_lines)
    src = set(NUM_RE.findall(source_text))
    bad = []
    for num in dict.fromkeys(NUM_RE.findall(body)):
        if num not in src:
            bad.append(num)
    return {"draft_numbers": len(set(NUM_RE.findall(body))),
            "unmatched": bad, "ok": not bad}


def write_change_report(outdir, meta, rows, coverage, miss, ground):
    L = ["# 修改记录（方法与实验章节）", "",
         "- 材料：`%s`" % os.path.basename(meta["source"]),
         "- 定位章节：%s（%s）" % (meta["section"], meta["range"]), "",
         "## 1. 产出了什么", "",
         "| 项 | 数量 |", "|---|---|",
         "| 参数行 | %d |" % len(rows),
         "| 参数类别 | %d |" % len({r["category"] for r in rows}),
         "| 缺项提示 | %d |" % len(miss), "",
         "## 2. 六要素覆盖", "",
         "| 要素 | 状态 | 依据 | 页码 |", "|---|---|---|---|"]
    zh = {"covered": "有", "partial": "部分", "missing": "缺"}
    for c in coverage:
        pages_txt = "、".join(str(p) if str(p).startswith("p") else "p%s" % p
                             for p in c["pages"])
        L.append("| %s | %s | %s | %s |" % (c["element"], zh.get(c["status"], c["status"]),
                                            c["detail"].replace("|", "/"), pages_txt or "—"))
    L += ["", "## 3. 数字可追溯性", "",
          "- 草稿中出现的不同数字：%d 个；原文中找不到的：%s" % (
              ground["draft_numbers"],
              "、".join(ground["unmatched"]) if ground["unmatched"] else "无"),
          "- 说明：草稿正文为原文引文，参数速查表逐行带页码；数字核对用于确认没有为通顺而补出的数值。", "",
          "## 4. 人工确认项", ""]
    manual = ["[缺项] %s" % m for m in miss]
    for c in coverage:
        if c["status"] == "missing":
            manual.append("[要素缺失] %s：%s" % (c["element"], c["detail"]))
        elif c["status"] == "partial":
            manual.append("[要素不全] %s：%s" % (c["element"], c["detail"]))
    if ground["unmatched"]:
        manual.append("[数字存疑] 原文找不到：%s" % "、".join(ground["unmatched"]))
    L += [("- " + m) for m in manual] or ["- 无（六要素均有线索，参数均可回查）"]
    L.append("")
    path = os.path.join(outdir, "change_report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    return os.path.basename(path)


def load_case(case_path):
    """读 /input/case.json：case_id、output_contract、材料路径与输出目录。"""
    with open(case_path, encoding="utf-8-sig") as f:
        case = json.load(f)
    case_id = case.get("case_id") or case.get("id")
    contract = case.get("output_contract") or {}
    base = os.path.dirname(os.path.abspath(case_path))
    disc = {"out": os.environ.get("SKILL_OUT_DIR", "/app/output")}

    def resolve(value):
        if not value or not isinstance(value, str):
            return None
        cand = value if os.path.isabs(value) else os.path.join(base, value)
        return cand if os.path.exists(cand) else None

    def walk(node, key_hint=""):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, k.lower())
        elif isinstance(node, list):
            for item in node:
                walk(item, key_hint)
        elif isinstance(node, str):
            path = resolve(node)
            if not path:
                return
            low = path.lower()
            if low.endswith(".pdf"):
                disc.setdefault("pdf", path)
            elif key_hint in ("text", "text_file", "section_text", "manuscript", "draft"):
                disc.setdefault("text_file", path)
            elif low.endswith((".txt", ".md", ".tex")):
                # run_log.txt 这类是材料（日志），不是待抽取的章节正文
                if (key_hint in ("log_file", "log", "run_log", "train_log", "stdout")
                        or material_align.kind_of(path) == "log"):
                    disc.setdefault("materials", []).append(path)
                else:
                    disc.setdefault("text_file", path)
            elif low.endswith(".json"):
                disc.setdefault("config", path)
                disc.setdefault("materials", []).append(path)
            elif material_align.kind_of(path):
                disc.setdefault("materials", []).append(path)
            if key_hint in ("out", "output_dir"):
                disc["out"] = path

    walk(case)
    for key in ("pdf", "paper", "manuscript", "text_file", "section", "out", "output_dir"):
        value = case.get(key)
        path = resolve(value) if isinstance(value, str) else None
        if not path:
            continue
        if key in ("out", "output_dir"):
            disc["out"] = path
        elif path.lower().endswith(".pdf"):
            disc.setdefault("pdf", path)
        elif key in ("text_file", "manuscript"):
            disc.setdefault("text_file", path)
    # 案例目录里没被 manifest 列出的配置/日志/代码/数据，一并纳入材料核对
    seen = {os.path.abspath(p) for p in disc.get("materials", [])}
    seen.add(os.path.abspath(case_path))
    for base in (base, "/input"):
        if not base or not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base))[:60]:
            cand = os.path.join(base, name)
            if (os.path.isfile(cand) and os.path.abspath(cand) not in seen
                    and material_align.kind_of(cand)):
                disc.setdefault("materials", []).append(cand)
                seen.add(os.path.abspath(cand))
    return case_id, contract, {}, disc


def write_case_result(outdir, input_id, source, payload=None, error=None,
                      case_id=None, contract=None, contract_values=None, artifacts_extra=None):
    """平台标准结果信封：case_id / output_contract / run_status（四态）/ main_result / evidence / uncertainty / artifacts。"""
    os.makedirs(outdir, exist_ok=True)
    ident = _identity(source)
    if source and not ident.get("identifier"):
        ident["identifier"] = input_id

    if error is not None:
        legacy, reason = "unavailable", str(error)
        main, items, unreported = None, [{"kind": "run_error", "detail": reason}], []
        ev_items, pages, coverage_summary = [], [], None
    else:
        rows = payload.get("params", [])
        miss = payload.get("missing", [])
        blocks = payload.get("blocks", [])
        coverage = payload.get("coverage") or []
        ground = payload.get("grounding") or {}
        alignment = payload.get("alignment") or {}
        a_counts = alignment.get("counts") or {}
        repro = payload.get("repro") or []
        repro_missing = [r["item"] for r in repro if r.get("status") == "missing"]
        pages = sorted({r.get("page") for r in rows if r.get("page")})
        coverage_summary = {c["element"]: c["status"] for c in coverage}
        lacking = [c["element"] for c in coverage if c["status"] != "covered"]
        if not rows:
            legacy = "partial"
            reason = "章节已定位，但没有抽到参数行。"
        elif a_counts.get("conflict"):
            legacy = "partial"
            reason = ("材料里有 %d 个参数值与正文对不上（见 param_alignment.md），"
                      "正文数值必须改回材料值或说明理由。" % a_counts["conflict"])
        elif miss or lacking or not ground.get("ok", True):
            legacy = "partial"
            reason = "参数表已生成，但有 %d 项缺项、%d 类要素不全，需人工确认。" % (len(miss), len(lacking))
        else:
            legacy = "success"
            reason = "章节定位、参数抽取与数字回溯均完成。"
            if alignment.get("available"):
                reason += "；已与 %d 个材料文件核对参数" % len(alignment.get("materials") or [])
        main = {
            "section": payload.get("section"),
            "range": payload.get("range"),
            "para_count": sum(1 for b in blocks if b.get("type") == "para"),
            "param_count": len(rows),
            "param_categories": sorted({r["category"] for r in rows}),
            "missing": miss,
            "coverage": coverage_summary,
            "grounding": {"draft_numbers": ground.get("draft_numbers", 0),
                          "unmatched": ground.get("unmatched", [])},
            "materials": payload.get("materials") or [],
            "param_alignment": {"available": bool(alignment.get("available")),
                                "consistent": a_counts.get("consistent", 0),
                                "conflict": a_counts.get("conflict", 0),
                                "text_missing": a_counts.get("text_missing", 0)},
            "repro": {"items": len(repro), "missing": repro_missing},
            "methods_json": "methods.json", "methods_csv": "methods.csv",
            "draft": "methods_draft.md", "report": "report.txt",
            "change_report": "change_report.md",
            "param_alignment_report": "param_alignment.md",
            "repro_checklist": "repro_checklist.md",
        }
        items = [{"kind": "missing_field", "detail": m} for m in miss]
        items += [{"kind": "coverage_gap", "detail": "%s：%s" % (c["element"], c["detail"])}
                  for c in coverage if c["status"] != "covered"]
        items += [{"kind": "param_conflict",
                   "detail": "%s：%s（来源 %s）" % (i["key"], i["detail"], i["source"])}
                  for i in (alignment.get("items") or []) if i.get("status") == "conflict"]
        if repro_missing:
            items.append({"kind": "repro_gap",
                          "detail": "复现清单缺项：%s" % "、".join(repro_missing)})
        if ground.get("unmatched"):
            items.append({"kind": "ungrounded_number",
                          "detail": "草稿中原文找不到的数字：%s" % "、".join(ground["unmatched"])})
        unreported = ["要素语义：覆盖表按关键词判定，是否真的写清仍需人工读一遍"]
        ev_items = [{"claim": "%s %s %s（原文：%s）" % (r.get("category"), r.get("label") or "",
                                                       (r.get("value") or "") + (r.get("unit") or ""),
                                                       (r.get("sentence") or "")[:60]),
                     "locator": {"page": r.get("page"), "category": r.get("category")}}
                    for r in rows[:30]]

    state = STATE_MAP.get(legacy, "undetermined")
    envelope = {
        "schema_version": "1.0", "generated_at": now_utc(), "skill": "methods-extractor",
        "case_id": case_id, "output_contract": contract or {}, "input": ident,
        "run_status": {"state": state, "label": STATE_LABEL[state], "reason": reason,
                       "human_takeover": [reason] if state != "success" else [], "legacy_status": legacy},
        "main_result": main,
        "evidence": {"count": len(ev_items), "items": ev_items, "param_pages": pages},
        "uncertainty": {"items": items or [{"kind": "none", "detail": "未发现缺项或低置信项。"}],
                        "unreported": unreported},
        "artifacts": sorted({"result.json"} | set(artifacts_extra or [])),
        "run": {"status": legacy, "reason": reason, "exit_code": 0 if error is None else 2},
        "result": main,
    }
    for key, value in (contract_values or {}).items():
        envelope[key] = value
    with open(os.path.join(outdir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(envelope, f, ensure_ascii=False, indent=2)
    return envelope


def run(pdf=None, text_file=None, section=None, outdir=None, input_id=None,
        case_id=None, contract=None, contract_values=None, materials=None):
    if pdf:
        pages = read_pages(pdf)
        freq = line_freq(pages)
        start = find_section(pages, section)
        if looks_like_review(pages) and not re.search(r"experimental|实验", start[2], re.I):
            raise RuntimeError("这是综述文章，没有实验章节可抽；如确需某个方法小节，请用 --section 指定")
        end = find_end(pages, start, freq)
        blocks = build_blocks(pages, start, end, freq)
        total_pages = len(pages)
        src = pdf
    else:
        text = open(text_file, encoding="utf-8-sig").read()
        pages = [text]
        freq = line_freq(pages)
        start = (0, 0, "Experimental Section", 0)
        blocks = []
        cur = []
        for raw in text.splitlines():
            s = clean(raw)
            if not s:
                if cur:
                    blocks.append({"type": "para", "text": join_lines(cur), "page": 1})
                    cur = []
                continue
            if is_heading(s):
                if cur:
                    blocks.append({"type": "para", "text": join_lines(cur), "page": 1})
                    cur = []
                blocks.append({"type": "heading", "text": s, "page": 1})
            else:
                cur.append(s)
        if cur:
            blocks.append({"type": "para", "text": join_lines(cur), "page": 1})
        section_title = "Experimental Section"
        for b in blocks:
            if b["type"] == "heading" and (CN_MAIN.match(b["text"]) or EN_MAIN.match(b["text"])):
                section_title = b["text"]
                break
        start = (0, 0, section_title, 0)
        end = (0, 0)
        total_pages = 1
        src = text_file

    sentences = pick_sentences(blocks)
    rows = build_rows(sentences)
    miss = missing_items(blocks, rows)
    coverage = coverage_check(blocks, rows,
                              [r for r in rows if r.get("category") == "设备/表征"])
    source_text = " ".join(b["text"] for b in blocks if b.get("type") == "para")
    meta = {"source": os.path.abspath(src), "section": start[2],
            "range": ("p%d-p%d" % (start[0] + 1, max(start[0] + 1, end[0]))) if pdf else "文本",
            "pages": total_pages}
    n_para = sum(1 for b in blocks if b["type"] == "para")

    outdir = outdir or os.path.join("methods_out", os.path.splitext(os.path.basename(src))[0])
    os.makedirs(outdir, exist_ok=True)
    draft_text = make_draft(meta, blocks, rows, sentences, miss)
    ground = ground_numbers(draft_text, source_text)
    # 材料一致性：正文参数 vs 配置文件/日志/代码；案例没给材料时只记不可用
    material_items = material_align.collect_materials(materials or [])
    alignment = material_align.align(rows, material_items, full_text=source_text)
    repro = material_align.repro_checklist(material_items, rows)
    # 重复次数可能写成「three times / 三次」，不是数字参数，用正文表述补判
    repeat_hit = next((b["text"] for b in blocks if b.get("type") == "para"
                       and REPEAT_RE.search(b.get("text") or "")), None)
    for item in repro:
        if item["item"] == "重复次数" and repeat_hit:
            item.update(status="found", value=REPEAT_RE.search(repeat_hit).group(0), source="正文")
    payload = {"file": os.path.basename(meta["source"]), "section": meta["section"],
               "range": meta["range"], "pages": meta["pages"], "blocks": blocks,
               "params": rows, "sentences": sentences, "missing": miss,
               "coverage": coverage, "grounding": ground,
               "materials": alignment.get("materials") or [],
               "alignment": alignment, "repro": repro}
    with open(os.path.join(outdir, "methods.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    with open(os.path.join(outdir, "methods.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["类别", "参数", "值", "单位", "页码", "原文片段"])
        for r in rows:
            w.writerow([r["category"], r["label"] or r["category"], r["value"], r["unit"], r["page"], r["sentence"]])
    with open(os.path.join(outdir, "methods_draft.md"), "w", encoding="utf-8") as f:
        f.write(draft_text)
    with open(os.path.join(outdir, "report.txt"), "w", encoding="utf-8") as f:
        f.write("=== 方法与实验章节提取 ===\n")
        f.write("章节: %s（%s）\n" % (meta["section"], meta["range"]))
        f.write("段落: %d　参数句: %d　参数行: %d\n" % (n_para, len(sentences), len(rows)))
        cats = {}
        for r in rows:
            cats[r["category"]] = cats.get(r["category"], 0) + 1
        f.write("类别覆盖: " + "，".join("%s×%d" % (k, v) for k, v in cats.items()) + "\n")
        f.write("缺项: " + ("；".join(miss) if miss else "无") + "\n")

    change = write_change_report(outdir, meta, rows, coverage, miss, ground)
    with open(os.path.join(outdir, "param_alignment.md"), "w", encoding="utf-8") as f:
        f.write(material_align.render_alignment(alignment))
    with open(os.path.join(outdir, "repro_checklist.md"), "w", encoding="utf-8") as f:
        f.write(material_align.render_checklist(repro))

    # 契约字段回填：条数/要素/章节这类值审计完成后再填
    contract_values = dict(contract_values or {})
    for field in (contract or {}):
        low = field.lower()
        if "param" in low or "参数" in field:
            contract_values[field] = len(rows)
        elif "section" in low or "章节" in field:
            contract_values[field] = meta["section"]
        elif "draft" in low or "草稿" in field or "成稿" in field:
            contract_values[field] = "methods_draft.md"
        elif "csv" in low or "表" in field:
            contract_values[field] = "methods.csv"
        elif "coverage" in low or "要素" in field:
            contract_values[field] = {c["element"]: c["status"] for c in coverage}
        elif "change" in low or "修改" in field:
            contract_values[field] = change

    input_id = input_id or os.path.splitext(os.path.basename(src))[0]
    write_case_result(outdir, input_id, src, payload=payload, case_id=case_id,
                      contract=contract, contract_values=contract_values,
                      artifacts_extra=["methods.json", "methods.csv", "methods_draft.md",
                                       "report.txt", "param_alignment.md", "repro_checklist.md",
                                       change])

    print("[methods] %s（%s）段落 %d，参数行 %d，缺项 %d，要素不全 %d" %
          (meta["section"], meta["range"], n_para, len(rows), len(miss),
           sum(1 for c in coverage if c["status"] != "covered")))
    if alignment.get("available"):
        c = alignment["counts"]
        print("[methods] 材料对齐: 一致 %d，冲突 %d，正文漏写 %d（材料 %d 个文件）" %
              (c.get("consistent", 0), c.get("conflict", 0), c.get("text_missing", 0),
               len(material_items)))
    else:
        print("[methods] 材料对齐: 案例未提供配置文件/日志/代码")
    n_miss = sum(1 for r in repro if r["status"] == "missing")
    print("[methods] 复现清单: %d 项，缺 %d 项" % (len(repro), n_miss))
    print("[methods] 数字回溯: 草稿 %d 个数字，原文找不到 %d 个" %
          (ground["draft_numbers"], len(ground["unmatched"])))
    print("[methods] 输出目录: %s" % outdir)
    for p in ("methods.json", "methods.csv", "methods_draft.md", "report.txt",
              "param_alignment.md", "repro_checklist.md", change, "result.json"):
        print("  %-20s %s" % (p, os.path.join(outdir, p)))
    return payload, outdir


def main():
    ap = argparse.ArgumentParser(description="方法与实验章节参数提取 + 引文草稿")
    ap.add_argument("pdf", nargs="?")
    ap.add_argument("--text-file", help="纯文本章节（测试/粘贴用）")
    ap.add_argument("--section", default=None, help="章节标题关键词，如 '实验设备与实验方法'")
    ap.add_argument("--input-id", default=None, help="平台案例标识；默认用文件名")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--case", default=None, help="平台 case.json；给出后读 case_id 与 output_contract")
    ap.add_argument("--material", action="append", default=[],
                    help="配置文件/日志/代码/数据（可多次传入），用于参数一致性与复现核对")
    args = ap.parse_args()
    case_id, contract, contract_values, disc = None, {}, {}, {}
    mat_paths = list(args.material or [])
    if args.case:
        try:
            case_id, contract, contract_values, disc = load_case(args.case)
        except Exception as exc:
            outdir = args.out or os.environ.get("SKILL_OUT_DIR", "methods_out")
            print("[methods] case.json 读取失败: %s" % exc, file=sys.stderr)
            write_case_result(outdir, "input", None, error="读不了 case.json：%s" % exc,
                              case_id=None, contract={})
            return 2
        args.pdf = args.pdf or disc.get("pdf")
        args.text_file = args.text_file or disc.get("text_file")
        args.out = args.out or disc.get("out")
        mat_paths += [p for p in (disc.get("materials") or []) if p not in mat_paths]
    if not args.pdf and not args.text_file:
        ap.error("需要 PDF 或 --text-file")
    source = args.pdf or args.text_file
    if not source:
        outdir = args.out or os.environ.get("SKILL_OUT_DIR", "methods_out")
        write_case_result(outdir, case_id or "input", None,
                          error="case.json 与 /input 里都没有可读的稿件（PDF）或章节文本",
                          case_id=case_id, contract=contract)
        print("[methods] 状态 = undetermined　没有可用材料")
        return 2
    outdir = args.out or os.path.join("methods_out", os.path.splitext(os.path.basename(source))[0])
    try:
        run(pdf=args.pdf, text_file=args.text_file, section=args.section,
            outdir=outdir, input_id=args.input_id, case_id=case_id,
            contract=contract, contract_values=contract_values, materials=mat_paths)
    except Exception as e:
        print("[methods] 错误: %s" % e, file=sys.stderr)
        write_case_result(outdir, args.input_id or os.path.splitext(os.path.basename(source))[0],
                          source, error=e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
