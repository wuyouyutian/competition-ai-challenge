# -*- coding: utf-8 -*-
"""
nanopub.py —— 把 note.md 里的「结论【pN】"引文"」逐条回原文核对，
通过的转成 nanopublication（TriG 四图 + JSON）；对不上的不生成。

用法:
    python nanopub.py note.md --pdf 论文.pdf -o out/
    python nanopub.py --pdf 论文.pdf -o out/                 # paper-only 兜底：自动抽原句
    python nanopub.py note.md --text-file pages.txt -o out/   # 测试/无 PDF 时

输出:
    nanopubs.json    每条（含 PASS/FAIL）、四图、URI
    nanopubs.trig    仅 PASS 条目的 TriG（可被 rdflib/GraphDB 读取）
    verification.txt 逐条核对结果
    report.txt       汇总
    auto_note.md     paper-only 模式自动抽出的原句（需人工审）
    result.json      平台统一结果信封

依赖: 仅标准库；PDF 需要 pymupdf。
"""
import sys, os, re, json, hashlib, argparse, datetime
from urllib.parse import quote as urlquote

try:
    import pymupdf
except ImportError:
    pymupdf = None

NOTE_RE = re.compile(r"^\s*-\s*(?P<claim>.+?)【p(?P<page>\d+)(?:-(?P<page2>\d+))?】\s*[“\"](?P<quote>.+?)[”\"]\s*$")
TRANS = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl",
         "\ufb01": "fi", "\ufb02": "fl", "\ufb00": "ff", "\ufb03": "ffi", "\ufb04": "ffl",
         "\uf0b4": "×", "\uf046": "φ", "\u00a0": " "}

PREFIXES = """@prefix np: <http://www.nanopub.org/nschema#> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix dcterms: <http://purl.org/dc/terms/> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix npx: <https://example.org/ns/nanopub-extension#> .
"""


def clean(s):
    for k, v in TRANS.items():
        s = s.replace(k, v)
    return re.sub(r"[ \t]+", " ", s).strip()


def compact(s):
    s = clean(s).lower()
    s = s.replace("–", "-").replace("—", "-").replace("−", "-")
    s = s.replace("“", "\"").replace("”", "\"").replace("‘", "'").replace("’", "'")
    return re.sub(r"\s+", "", s)


def _pdftotext_pages(path):
    import shutil, subprocess
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    try:
        proc = subprocess.run([exe, "-layout", path, "-"], capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
    except OSError:
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    pages = proc.stdout.split("\f")
    while pages and not pages[-1].strip():
        pages.pop()
    return pages


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_pages(pdf=None, text_file=None):
    if text_file:
        raw = open(text_file, encoding="utf-8-sig").read()
        return [p for p in raw.split("\f")]
    if pymupdf is None:
        # 没有 pymupdf 时用 pdftotext 取文本（图形信息用不上，核对只需要文字）
        pages = _pdftotext_pages(pdf)
        if pages:
            return [re.sub(r"-\s*\n\s*", "", t) for t in pages]
        raise RuntimeError("需要 pymupdf 或 pdftotext 才能读 PDF：pip install pymupdf，或安装 poppler-utils")
    doc = pymupdf.open(pdf)
    try:
        pages = []
        for i in range(doc.page_count):
            t = doc[i].get_text("text")
            t = re.sub(r"-\s*\n\s*", "", t)  # 去跨行连字符
            pages.append(t)
        return pages
    finally:
        doc.close()


DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'<>）)]+", re.I)
YEAR_RE = re.compile(r"(?<!\d)(19[5-9]\d|20[0-4]\d)(?!\d)")


def paper_meta(pages, pdf=None, case=None):
    """论文元数据：case.json > 首页文本。用于 source 字段与 paper URI。"""
    meta = {"title": "", "year": "", "doi": "", "authors": "", "venue": "", "sha256": "",
            "source": "unknown"}
    if case:
        for k in ("title", "year", "doi", "authors", "venue"):
            v = case.get(k) or (case.get("paper") or {}).get(k) if isinstance(case, dict) else None
            if v:
                meta[k] = str(v).strip()
                meta["source"] = "case.json"
    head = clean(pages[0]) if pages else ""
    if not meta["doi"]:
        m = DOI_RE.search(head)
        if m:
            meta["doi"] = m.group(0).rstrip(".,;")
            meta["source"] = "pdf-first-page" if meta["source"] == "unknown" else meta["source"]
    if not meta["year"]:
        years = YEAR_RE.findall(head) or YEAR_RE.findall(clean(pages[-1]) if pages else "")
        if years:
            meta["year"] = years[0]
    if not meta["title"] and head:
        lines = [l.strip() for l in head.splitlines() if len(l.strip()) > 15]
        if lines:
            meta["title"] = lines[0][:300]
    if pdf and pymupdf is not None:
        # PDF 内嵌元数据比首页正文更可靠：标题、作者、DOI（常在 Subject/Keywords 里）
        try:
            doc = pymupdf.open(pdf)
            md = doc.metadata or {}
            doc.close()
            blob = " ".join(str(md.get(k) or "") for k in ("title", "subject", "keywords", "author"))
            dm = DOI_RE.search(blob)
            if dm and not meta["doi"]:
                meta["doi"] = dm.group(0).rstrip(".,;")
            if not meta["title"] and (md.get("title") or "").strip():
                meta["title"] = md["title"].strip()[:300]
            if not meta["authors"] and (md.get("author") or "").strip():
                meta["authors"] = md["author"].strip()[:300]
        except Exception:
            pass
    if pdf and os.path.exists(pdf):
        meta["sha256"] = _sha256(pdf)
    return meta


def paper_uri_from(meta):
    """论文标识：有 DOI 用 DOI；没有就用内容哈希做 URN。绝不使用本机 file:// 路径。"""
    if meta.get("doi"):
        return "https://doi.org/" + meta["doi"], "doi"
    if meta.get("sha256"):
        return "urn:sha256:" + meta["sha256"], "sha256-urn"
    return "urn:nanopub-builder:unknown-paper", "placeholder"


RELATION_RULES = [
    ("decreases", r"(降低|下降|减少|减弱|抑制|decrease[sd]?|reduce[sd]?|lower(?:s|ed)?|inhibit(?:s|ed)?|suppress(?:es|ed)?)"),
    ("increases", r"(提高|升高|增加|提升|增强|改善|increase[sd]?|enhance[sd]?|improve[sd]?|raise[sd]?)"),
    ("causes", r"(导致|引起|造成|使得|cause[sd]?|lead\s+to|result(?:s|ed)?\s+in)"),
    ("correlates", r"(有关|相关|关联|对应|correlat\w*|associat\w*)"),
    ("claims", r"(表明|证明|说明|认为|提出|显示|show(?:s|ed)?|demonstrat\w*|suggest\w*|indicat\w*|reveal\w*|report\w*)"),
]
# 「A 与 B 有关/相关」这类并列结构单独处理：关系不是动作，主体客体在「与」两侧
CORR_RE = re.compile(r"^(?P<s>.+?)\s*与\s*(?P<o>.+?)\s*(?:之间)?\s*(?:存在)?\s*"
                     r"(?:正|负|显著)?(?:有关|相关|关联|对应)(?:性|关系)?$", re.I)
TRIM = " \t，,。.;；:：、的了对由是在"


def _trim(x):
    x = (x or "").strip(TRIM)
    while x.endswith("的"):
        x = x[:-1].strip(TRIM)
    return x


MAIN_CUT = re.compile(r"\s*[，,]\s*(?:因为|由于|从而|因此|所以|这使得|这是一步|which|because|since)")
REPORT_RE = re.compile(r"^(?P<rep>.{2,32}?)\s*(?:表明|显示|证明|指出|发现|认为|报道|报告|"
                       r"show(?:s|ed)?|demonstrat(?:es|ed)|reveal(?:s|ed)?|suggest(?:s|ed)?|"
                       r"indicat(?:es|ed)|report(?:s|ed)?)\s*(?:that|[，,:：])?\s*", re.I)
IMPERSONAL_REPORT_RE = re.compile(
    r"^(?:it|this)\s+(?:is|are|was|were|has\s+been|have\s+been)\s+"
    r"(?:reported|shown|demonstrated|revealed|suggested|indicated)\s+(?:that\s+)?", re.I)
NEGATION_RE = re.compile(r"(?:\b(?:not|no|never|neither|nor|without)\b|不|未|无|没有|并非)", re.I)
PASSIVE_RE = re.compile(
    r"(?:\b(?:is|are|was|were|be|been|being)\s+(?:\w+ly\s+)?"
    r"(?:increased|decreased|reduced|lowered|improved|enhanced|raised|caused|inhibited|suppressed)\b"
    r"|被|遭受)", re.I)
COMPARATIVE_RE = re.compile(
    r"(?:\bthan\b|\bcompared\s+(?:with|to)\b|比|相较于)", re.I)
CONDITIONAL_RE = re.compile(r"(?:\b(?:if|unless|when|whenever|provided\s+that|assuming)\b|如果|若|当.+?时)", re.I)
MODAL_RE = re.compile(r"\b(?:may|might|could|would|possibly|potentially)\b|可能|或许", re.I)
CLAUSE_JOIN_RE = re.compile(r"(?:\b(?:and|or|but|while|whereas)\b|并且|而且|同时|但是|；|;)", re.I)

# 被动句「X is increased by Y [during Z]」：只有 by 后是明确实体才反转，
# 数量（50%、2-fold）与方法（annealing、heat treatment）仍 fail-closed，避免重新引入主客体反转。
PASSIVE_VERB_REL = {
    "increased": "increases", "decreased": "decreases", "reduced": "decreases",
    "lowered": "decreases", "improved": "increases", "enhanced": "increases",
    "raised": "increases", "caused": "causes", "inhibited": "decreases",
    "suppressed": "decreases",
}
PASSIVE_FULL_RE = re.compile(
    r"^(?P<obj>.+?)\s+(?:is|are|was|were|be|been|being)\s+"
    r"(?:\w+ly\s+)?"
    r"(?P<verb>increased|decreased|reduced|lowered|improved|enhanced|raised|caused|inhibited|suppressed)"
    r"(?:\s+by\s+(?P<agent>.+?))?"
    r"(?:\s+(?:during|under|in)\s+(?P<cond>.+?))?$", re.I)
AMOUNT_RE = re.compile(r"\d|%|fold|times|factor|×", re.I)
METHOD_RE = re.compile(
    r"^(?:the\s+|a\s+|an\s+)?(?:annealing|heat\s+treatment|quenching|aging|ageing|tempering|"
    r"rolling|forging|sintering|casting|cooling|heating)\b", re.I)
# 复合被动（increased by A and decreased by B）会让 agent 混入第二个被动结构；用它识别并拒绝反转。
PASSIVE_VERB_TOKEN_RE = re.compile(
    r"\b(?:increased|decreased|reduced|lowered|improved|enhanced|raised|caused|inhibited|suppressed)\b",
    re.I)
CORR_EN_RE = re.compile(
    r"^(?P<s>.+?)\s+(?:(?:is|are|was|were)\s+)?(?:strongly\s+|significantly\s+)?"
    r"(?:correlated\s+with|associated\s+with|related\s+to|correlates\s+with)\s*(?P<o>.+)$", re.I)
CORR_BETWEEN_RE = re.compile(
    r"^(?:a\s+|an\s+|the\s+)?(?:correlation|association)\s+between\s+"
    r"(?P<s>.+?)\s+and\s+(?P<o>.+)$", re.I)


def _main_clause(claim):
    """切掉「，因为/由于/从而…」这类从属小句，只留主句判关系。"""
    m = MAIN_CUT.search(claim)
    if m and m.start() > 0:
        return claim[:m.start()].strip(), claim[m.start():].strip()
    return claim.strip(), ""


def _relation_matches(claim):
    return [(rel, mm) for rel, pat in RELATION_RULES for mm in re.finditer(pat, claim, re.I)]


def _reversed_passive(m):
    """把确定可反转的被动句转成主动三元组；不能安全反转返回 None。"""
    obj = _trim(m.group("obj"))
    verb = m.group("verb").lower()
    agent = _trim(m.group("agent") or "")
    cond = _trim(m.group("cond") or "")
    if not obj or not agent:
        return None
    if AMOUNT_RE.search(agent) or METHOD_RE.match(agent):
        return None
    rel = PASSIVE_VERB_REL.get(verb)
    if not rel:
        return None
    return (agent[:120], rel, obj[:160], cond)


def derive_spo(claim, quote):
    """保守拆解主体—关系—客体；歧义结构退回 claims，不猜方向。

    exact-substring 的 confidence 只描述证据字符串匹配。本函数的 reviewRequired /
    extractionWarnings 是独立的规则审计标记，不是语义概率，也不调用外部模型。
    否定、被动、比较、条件、情态及并列多谓词均 fail-closed，避免主客体反转。
    """
    original_claim = claim.strip()
    claim = original_claim
    reported_by = ""

    def out(subject, relation, obj, source, warnings=None):
        d = {"subject": subject, "relation": relation, "object": obj, "relationSource": source}
        # 「A 随 B 升高而下降」：把「随 B 升高」记成条件，不塞进主体
        mc = re.match(r"^(?P<s>.+?)\s*随(?P<c>.+?)而$", subject or "")
        if mc and _trim(mc.group("s")) and mc.group("c").strip():
            d["subject"] = _trim(mc.group("s"))[:120]
            d["condition"] = "随" + mc.group("c").strip()
        if reported_by:
            d["reportedBy"] = reported_by
        warnings = list(warnings or [])
        if source.startswith("fallback") and "fallback-review" not in warnings:
            warnings.append("fallback-review")
        if warnings:
            d["reviewRequired"] = True
            d["extractionWarnings"] = warnings
        else:
            d["reviewRequired"] = False
        return d

    def fallback(source, warning):
        # object 始终是完整原句；即使前面识别过报道动词，也不留下半个命题。
        return out("", "claims", original_claim, source, [warning])

    # 显式三元组由输入者负责，但仍保留原文证据核对，不在此处伪造语义判断。
    explicit = re.match(r"^\{(?P<s>[^|}]+)\|(?P<r>[^|}]+)\|(?P<o>[^|}]+)\}", claim)
    if explicit:
        return out(_trim(explicit.group("s")), _trim(explicit.group("r")),
                   _trim(explicit.group("o")), "explicit")

    # 高风险结构先拦截。顺序先于相关与关键词规则，避免 "not associated" 被当成正相关。
    # 否定最危险，最先拦截（否定 + 被动也不反转方向）。
    if NEGATION_RE.search(claim):
        return fallback("fallback-negated", "negation")
    # 被动：by + 实体才反转成主动三元组；无 by、数量、方法仍 fail-closed。
    if PASSIVE_RE.search(claim):
        pm = PASSIVE_FULL_RE.match(claim.strip())
        rev = _reversed_passive(pm) if pm else None
        if rev:
            sub, rel, obj, cond = rev
            # 复合被动（increased by A and decreased by B）会把 agent 混入第二个被动，拒绝反转。
            if PASSIVE_VERB_TOKEN_RE.search(sub):
                return fallback("fallback-compound", "multiple-coordinated-predicates")
            d = out(sub, rel, obj, "passive-reversed")
            if cond:
                d["condition"] = cond
            return d
        return fallback("fallback-passive", "passive-voice")
    # 比较/条件/情态继续 fail-closed。
    for pattern, source, warning in (
            (COMPARATIVE_RE, "fallback-comparative", "comparison"),
            (CONDITIONAL_RE, "fallback-conditional", "conditional"),
            (MODAL_RE, "fallback-modal", "modality")):
        if pattern.search(claim):
            return fallback(source, warning)

    # 「相场模拟表明 X 导致 Y」：真正的断言是 X 导致 Y，报道者另存。
    im = IMPERSONAL_REPORT_RE.match(claim)
    rm = REPORT_RE.match(claim)
    if im or rm:
        rest = claim[(im or rm).end():].strip()
        if rm:
            reported_by = _trim(rm.group("rep"))
        if len(rest) < 4:
            return fallback("fallback-report-only", "report-without-content")
        claim = rest

    main, _tail = _main_clause(claim)
    claim = main
    hits = _relation_matches(claim)
    directional_hits = [(rel, mm) for rel, mm in hits if rel not in ("claims", "correlates")]
    has_correlation = any(rel == "correlates" for rel, _ in hits) or "有关" in claim
    if CLAUSE_JOIN_RE.search(claim) and len(directional_hits) >= 2:
        return fallback("fallback-compound", "multiple-coordinated-predicates")
    if has_correlation and directional_hits and CLAUSE_JOIN_RE.search(claim):
        return fallback("fallback-mixed-relations", "correlation-and-causation-mixed")

    for pattern in (CORR_RE, CORR_EN_RE, CORR_BETWEEN_RE):
        m = pattern.match(claim.strip())
        if m:
            sub, obj = _trim(m.group("s")), _trim(m.group("o"))
            if sub and obj:
                return out(sub[:120], "correlates", obj[:160], "correlate")

    best = None      # (position_end, relation, match)
    for rel, mm in hits:
        if best is None or mm.end() > best[0]:
            best = (mm.end(), rel, mm)
    if best:
        _, rel, mm = best
        left, right = _trim(claim[:mm.start()]), _trim(claim[mm.end():])
        # 报道动词后的剩余文本若再没有命题谓词，不把报道者当作科学断言主体。
        if (im or rm) and rel == "claims":
            return fallback("fallback-report-content", "report-content-not-decomposed")
        if left and right:
            return out(left[:120], rel, right[:160], "keyword")
        if left and not right:
            return out(left[:120], rel, "", "keyword-intransitive")
    cop = re.match(r"^(?P<s>.+?)\s*(?:是|为|属于)\s*(?P<o>.+)$", claim.strip())
    if cop:
        sub, obj = _trim(cop.group("s")), _trim(cop.group("o"))
        if sub and obj:
            return out(sub[:120], "is", obj[:160], "copula")
    if im or rm:
        return fallback("fallback-report-content", "report-content-not-decomposed")
    return fallback("fallback", "no-safe-spo-pattern")


def parse_note(path):
    entries = []
    skipped = []
    for no, line in enumerate(open(path, encoding="utf-8-sig").read().splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        m = NOTE_RE.match(s)
        if not m:
            if s.startswith("-"):
                skipped.append({"line": no, "text": s[:120]})
            continue
        entries.append({"line": no, "claim": m.group("claim").strip(),
                        "page": int(m.group("page")),
                        "page2": int(m.group("page2")) if m.group("page2") else None,
                        "quote": m.group("quote").strip()})
    return entries, skipped


SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])(?:\s+|(?=[A-Z\u4e00-\u9fff]))")


def _sentences(text):
    text = clean(text)
    out = []
    for s in SENT_SPLIT_RE.split(text):
        s = re.sub(r"\s+", " ", s).strip()
        if s:
            out.append(s)
    return out


def _body_after_heading(text, heads=r"abstract|摘\s*要|conclusions?|结\s*论"):
    m = re.search(r"(?im)^\s*(?:" + heads + r")\b", text)
    if m:
        return text[m.end():]
    return text


BAD_SENT = ("e-mail", "@", "university", "school of", "state center", "published by",
            "open access", "creative commons", "license", "received", "accepted",
            "keywords", "wiley", "elsevier", "springer", "correspondence", "department of",
            "author(s)", "all rights reserved", "doi:", "issn", "figure ", "table ",
            "references", "http", "www.", "cnbm", "co.,", "ltd", "gmbh", "inc.")


ATOMIC_BOUNDARY_RE = re.compile(
    r"\s*(?:;|；)\s*|\s*,\s*(?:and|but|while|whereas)\s+|"
    r"\s*，\s*(?:并且|同时|但是|但|而)\s*", re.I)
SUBORDINATE_START_RE = re.compile(
    r"^(?:(?:because|since|which|that|and|but|while|whereas|to|by|due\s+to)\b|"
    r"因为|由于|并且|而且|同时|而|但)", re.I)
AUX_PREDICATE_RE = re.compile(r"\b(?:is|are|was|were|has|have|had|be|been|being)\b", re.I)


def _independent_clause(text):
    """弱句法检查：两侧都自带谓词及谓词前文本才允许拆分。

    这不是名词性/语义判定；它只用于避免把 "and decreases Y" 这类共享主语
    片段伪装成独立断言。无法满足时由调用方保留完整原句。
    """
    s = text.strip(" \t,，;；")
    if len(s) < 16 or SUBORDINATE_START_RE.match(s):
        return False
    positions = [mm.start() for _rel, mm in _relation_matches(s)]
    aux = AUX_PREDICATE_RE.search(s)
    if aux:
        positions.append(aux.start())
    cop = re.search(r"(?:是|为|属于)", s)
    if cop:
        positions.append(cop.start())
    if not positions:
        return False
    prefix = s[:min(positions)].strip(" \t,，;；")
    # 谓词前必须实际有文本；仅作弱校验，不声称该文本一定是名词性实体。
    return len(prefix) >= 2 and bool(re.search(r"[A-Za-z\u4e00-\u9fff]", prefix))


# 共享主语复合谓词：「X verb1 obj1 and/并 verb2 obj2」→ 拆两条、补回共享主语。
SHARED_SUBJECT_JOIN_RE = re.compile(
    r"\band\b|\bor\b|\bwhile\b|\bwhereas\b|并且|而且|同时|并|且", re.I)
DIRECTIONAL_START_RE = re.compile(
    r"^(?:降低|下降|减少|减弱|抑制|提高|升高|增加|提升|增强|改善|导致|引起|造成|使得|"
    r"decrease\w*|reduce\w*|lower\w*|inhibit\w*|suppress\w*|increase\w*|enhance\w*|"
    r"improve\w*|raise\w*|cause\w*|lead\w*\s+to|result\w*\s+in)", re.I)


def _subject_prefix(text):
    """左侧第一个谓词之前的文本作为共享主语；没有则返回空（无法共享）。"""
    pos = [mm.start() for _rel, mm in _relation_matches(text)]
    if not pos:
        return ""
    return _trim(text[:min(pos)])


def _split_shared_subject(sentence):
    """X verb1 obj1 [and/or/并/且] verb2 obj2 → 两条共享主语断言；无法安全共享返回 None。

    补主语只发生在共享主语明确出现于原句左侧时，不凭空造主语。
    """
    for m in SHARED_SUBJECT_JOIN_RE.finditer(sentence):
        left = sentence[:m.start()].strip(" \t,，;；")
        right = sentence[m.end():].strip(" \t,，;；")
        if not left or not right:
            continue
        if not DIRECTIONAL_START_RE.match(right):
            continue
        sub = _subject_prefix(left)
        if not sub:
            continue
        return left, sub + " " + right
    return None


def _atomic_units(sentence):
    """按原文切分原子断言。

    split-clause：分号/逗号+连接词两侧各自独立 → 逐字拆；
    split-shared-subject：X verb1 obj1 并 verb2 obj2 且能确定共享主语 → 拆两条、补回主语；
    其余保留整句并标记复核。补主语只发生在共享主语明确出现于原句时。
    """
    parts = [p.strip() for p in ATOMIC_BOUNDARY_RE.split(sentence) if p.strip()]
    if len(parts) > 1 and all(_independent_clause(p) for p in parts):
        return [{"text": p,
                 "atomicity": {"status": "split-clause", "strategy": "independent-clause-boundary",
                               "reviewRequired": False}} for p in parts]
    shared = _split_shared_subject(sentence)
    if shared:
        left, right = shared
        return [{"text": t,
                 "atomicity": {"status": "split-shared-subject",
                               "strategy": "shared-subject-restoration",
                               "reviewRequired": False},
                 "quote_full_parent": True} for t in (left, right)]
    if len(parts) > 1:
        reason = "shared-subject-or-dependent-clause"
    elif len(sentence) > 160:
        reason = "long-sentence-no-safe-boundary"
    elif len(_relation_matches(sentence)) > 1:
        reason = "compound-predicate-no-safe-boundary"
    else:
        # 单一干净子句本来就是原子断言，不构成"该拆未拆"，无需复核。
        # 其 SPO 是否可拆、是否安全由 derive_spo 另行判定与标记。
        return [{"text": sentence,
                 "atomicity": {"status": "single-atomic", "strategy": "single-clause",
                               "reviewRequired": False}}]
    return [{"text": sentence,
             "atomicity": {"status": "unsplit", "strategy": "conservative-retain",
                           "reason": reason, "reviewRequired": True}}]


def derive_note(pages, outdir, max_entries=12):
    """paper-only：抽取原句，并仅在双侧独立时按原文子句细分。

    claim=quote=原文连续片段，绝不概括或补词；sourceSentence 保留完整父句。
    不能安全拆分时保留整句，并以 atomicity.reviewRequired 驱动信封中的人工复核提示。
    """
    priority_pages = set()
    for i, text in enumerate(pages):
        for line in text.splitlines()[:12]:
            s = line.strip().lower()
            if re.match(r"^(abstract|摘\s*要)\b", s) or re.match(r"^(conclusions?|结\s*论)\b", s):
                priority_pages.add(i)
            elif re.match(r"^(results?|结\s*果)\b", s):
                priority_pages.add(i)
    page_order = sorted(priority_pages) + [i for i in range(len(pages)) if i not in priority_pages]
    picked = []
    seen = set()

    def eligible(s, minimum):
        low = s.lower()
        return (minimum <= len(s) <= 300 and not any(k in low for k in BAD_SENT)
                and not any(q in s for q in ('"', "“", "”"))
                and not re.search(r"\b[A-Z]\.\s*$", s))

    def add_sentence(s, page):
        for unit in _atomic_units(s):
            text = unit["text"]
            key = compact(text)
            if key in seen:
                continue
            seen.add(key)
            # 共享主语拆分后的 claim 是补回主语的复原句，证据 quote 用完整父句（原文逐字）。
            quote = s if unit.get("quote_full_parent") else text
            picked.append({"line": len(picked) + 1, "claim": text,
                           "page": page, "page2": None, "quote": quote,
                           "sourceSentence": s, "atomicity": unit["atomicity"]})
            if len(picked) >= max_entries:
                return True
        return False

    for i in page_order:
        body = _body_after_heading(pages[i])
        for s in _sentences(body):
            if not eligible(s, 45):
                continue
            if add_sentence(s, i + 1):
                break
        if len(picked) >= max_entries:
            break
    if len(picked) < 3:
        for i in range(min(3, len(pages))):
            for s in _sentences(_body_after_heading(pages[i])):
                if eligible(s, 40) and add_sentence(s, i + 1):
                    break
            if len(picked) >= max_entries:
                break
    if not picked:
        raise RuntimeError("无法从论文抽取可核对的原句；请提供 note.md")
    note_path = os.path.join(outdir, "auto_note.md")
    with open(note_path, "w", encoding="utf-8") as f:
        f.write("# 自动抽取（claim 为原子断言，quote 为原文证据；仅字符串核对，语义需人工审）\n")
        f.write("# 分号/独立子句按原文拆分；共享主语复合谓词拆两条并补回主语；其余保留整句并标注。\n")
        for e in picked:
            atomicity = e.get("atomicity") or {}
            if atomicity.get("reviewRequired"):
                f.write("# L%d unsplit: %s\n" % (e["line"], atomicity.get("reason", "review")))
            f.write('- %s【p%d】"%s"\n' % (e["claim"], e["page"], e["quote"]))
    return picked, note_path


def _compact_with_offsets(raw):
    """与 compact 使用同样的字符规则，同时保留规范化字符到原文的偏移映射。"""
    chars, spans = [], []
    punctuation = {"–": "-", "—": "-", "−": "-", "“": '"', "”": '"', "‘": "'", "’": "'"}
    for i, ch in enumerate(raw):
        value = TRANS.get(ch, ch)
        value = "".join(punctuation.get(c, c) for c in value).lower()
        for c in value:
            if not c.isspace():
                chars.append(c)
                spans.append((i, i + 1))
    return "".join(chars), spans


def _locate_segment(raw, segment):
    """返回原抽取文本的 [start,end)；空白/连字符规范化命中也有真实偏移。"""
    literal = segment.strip()
    pos = raw.find(literal)
    if pos >= 0:
        return pos, pos + len(literal)
    haystack, spans = _compact_with_offsets(raw)
    needle = compact(literal)
    if not needle:
        return None, None
    pos = haystack.find(needle)
    if pos < 0 or not spans:
        return None, None
    end_pos = pos + len(needle) - 1
    if end_pos >= len(spans):
        return None, None
    return spans[pos][0], spans[end_pos][1]


def verify(entry, pages):
    """逐条核对引文；score 仅是证据匹配结果，不是语义正确概率。"""
    p1 = entry["page"]
    p2 = entry["page2"] or p1
    if not (1 <= p1 <= len(pages)) or not (1 <= p2 <= len(pages)):
        return "FAIL", "页码越界：p%d（全文 %d 页）" % (p1, len(pages)), {
            "method": "page-bounds", "score": 0.0, "detail": "页码越界"}
    if len(entry["quote"]) < 8:
        return "FAIL", "引文过短（<8 字符），无法确认", {
            "method": "min-length", "score": 0.0, "detail": "引文过短"}
    raw_text = "\n".join(pages[p1 - 1:p2])
    text = compact(raw_text)
    segs = [x for x in re.split(r"…|\.{3,}", entry["quote"]) if x.strip()]
    substantive = [seg for seg in segs if len(compact(seg)) >= 4]
    if not substantive:
        return "FAIL", "引文没有至少 4 个有效字符的连续证据段", {
            "method": "min-length", "score": 0.0, "detail": "无有效证据段"}
    for index, seg in enumerate(segs, 1):
        c = compact(seg)
        if len(c) >= 4 and c not in text:
            return "FAIL", "引文在 p%d 查无：%s" % (p1, seg[:60]), {
                "method": "exact-substring", "score": 0.0,
                "detail": "第 %d 段未在该页文本中找到；0 分仅表示证据未匹配" % index,
                "charStart": None, "charEnd": None}
    first = substantive[0]
    start, end = _locate_segment(raw_text, first)
    if start is None:
        # 理论上与上面的 compact 核对同时成立时不应发生；若发生则不发布。
        return "FAIL", "引文虽通过规范化比较但无法恢复原字符偏移", {
            "method": "offset-recovery", "score": 0.0, "detail": "无法恢复偏移",
            "charStart": None, "charEnd": None}
    conf = {"method": "exact-substring", "score": 1.0,
            "detail": "证据引文 %d 段逐段命中；1 分仅表示字符串匹配，不表示语义正确概率" % len(segs),
            "charStart": start, "charEnd": end}
    if entry.get("sourceSentence"):
        ss, se = _locate_segment(raw_text, entry["sourceSentence"])
        conf["sourceCharStart"], conf["sourceCharEnd"] = ss, se
    return "PASS", "p%d 命中（%d 段）" % (p1, len(segs)), conf


def esc(s):
    return (s or "").replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "")


def make_np(entry, status, reason, paper_uri, base, license_uri, agent_uri, now,
            meta=None, confidence=None):
    """生成一个 nanopublication 的四图 TriG。

    assertion 图里既有可控词表的 subject/relation/object，也保留原文 label/value；
    pubInfo 图里带来源元数据（标题/DOI/年份/哈希）与置信度依据，方便他人回溯。
    """
    meta = meta or {}
    conf = confidence or {}
    raw = "%s|%s|%s|%s|%s" % (base, entry["claim"], entry["quote"], entry["page"], paper_uri)
    nid = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    uri = base.rstrip("/") + "/np/" + nid
    page_uri = "%s#page=%d" % (paper_uri, entry["page"])
    np_id = "<%s>" % uri
    spo = entry.get("spo") or derive_spo(entry["claim"], entry["quote"])
    trig = []
    trig.append(PREFIXES)
    trig.append("%s {\n  %s a np:Nanopublication ;\n    np:hasAssertion <%s#assertion> ;\n"
                "    np:hasProvenance <%s#provenance> ;\n    np:hasPublicationInfo <%s#pubInfo> .\n}\n"
                % (np_id, np_id, uri, uri, uri))
    obj = esc(spo.get("object", ""))
    obj_line = ("    npx:object \"%s\" ;\n" % obj) if obj else \
               "    npx:relationNote \"object-not-stated\" ;\n"
    if spo.get("condition"):
        obj_line += "    npx:condition \"%s\" ;\n" % esc(spo["condition"])
    if spo.get("reportedBy"):
        obj_line += "    npx:reportedBy \"%s\" ;\n" % esc(spo["reportedBy"])
    if spo.get("reviewRequired"):
        obj_line += "    npx:reviewRequired \"true\"^^xsd:boolean ;\n"
    for warning in spo.get("extractionWarnings") or []:
        obj_line += "    npx:extractionWarning \"%s\" ;\n" % esc(warning)
    if entry.get("sourceSentence"):
        obj_line += "    npx:sourceSentence \"%s\" ;\n" % esc(entry["sourceSentence"])
    atomicity = entry.get("atomicity") or {}
    if atomicity:
        obj_line += "    npx:atomicity \"%s\" ;\n" % esc(atomicity.get("status", "unknown"))
        if atomicity.get("reviewRequired"):
            obj_line += "    npx:atomicityReview \"true\"^^xsd:boolean ;\n"
            obj_line += "    npx:atomicityReason \"%s\" ;\n" % esc(atomicity.get("reason", "review"))
    trig.append("<%s#assertion> {\n  <%s#assertion> a np:Assertion ;\n"
                "    npx:subject \"%s\" ;\n    npx:relation npx:%s ;\n"
                "%s"
                "    npx:relationSource \"%s\" ;\n"
                "    rdfs:label \"%s\" ;\n    prov:value \"%s\" ;\n"
                "    dcterms:source <%s> ;\n    npx:page \"%d\"^^xsd:integer .\n}\n"
                % (uri, uri, esc(spo.get("subject", "")), esc(spo.get("relation", "claims")),
                   obj_line, esc(spo.get("relationSource", "fallback")),
                   esc(entry["claim"]), esc(entry["quote"]), page_uri, entry["page"]))
    trig.append("<%s#provenance> {\n  <%s#assertion> prov:wasDerivedFrom <%s> ;\n"
                "    prov:wasGeneratedBy <%s#activity> .\n"
                "  <%s#activity> a prov:Activity ;\n    prov:used <%s> ;\n"
                "    prov:endedAtTime \"%s\"^^xsd:dateTime .\n}\n"
                % (uri, uri, page_uri, uri, uri, paper_uri, now))
    src_bits = []
    if meta.get("title"):
        src_bits.append("    dcterms:title \"%s\" ;" % esc(meta["title"]))
    if meta.get("doi"):
        src_bits.append("    dcterms:identifier \"https://doi.org/%s\" ;" % esc(meta["doi"]))
    if meta.get("sha256"):
        src_bits.append("    npx:paperSha256 \"%s\" ;" % meta["sha256"])
    if meta.get("year"):
        src_bits.append("    dcterms:issued \"%s\"^^xsd:gYear ;" % meta["year"])
    src_block = ("\n".join(src_bits) + "\n") if src_bits else ""
    offset_block = ""
    if conf.get("charStart") is not None and conf.get("charEnd") is not None:
        offset_block += "    npx:evidenceCharStart \"%d\"^^xsd:integer ;\n" % conf["charStart"]
        offset_block += "    npx:evidenceCharEnd \"%d\"^^xsd:integer ;\n" % conf["charEnd"]
    if conf.get("sourceCharStart") is not None and conf.get("sourceCharEnd") is not None:
        offset_block += "    npx:sourceCharStart \"%d\"^^xsd:integer ;\n" % conf["sourceCharStart"]
        offset_block += "    npx:sourceCharEnd \"%d\"^^xsd:integer ;\n" % conf["sourceCharEnd"]
    trig.append("<%s#pubInfo> {\n%s  %s prov:generatedAtTime \"%s\"^^xsd:dateTime ;\n"
                "    prov:wasAttributedTo <%s> ;\n    dcterms:license <%s> ;\n"
                "    npx:verifiedAgainst <%s> ;\n"
                "    npx:verification \"%s\" ;\n"
                "    npx:confidence \"%.2f\"^^xsd:decimal ;\n"
                "    npx:confidenceMethod \"%s\" ;\n"
                "%s"
                "    npx:evidenceQuote \"%s\" .\n}\n"
                % (uri, src_block, np_id, now, agent_uri, license_uri, page_uri, status,
                   float(conf.get("score", 0.0)), esc(conf.get("method", "")),
                   offset_block, esc(entry["quote"])))
    return {"id": nid, "uri": uri, "trig": "\n".join(trig), "status": status,
            "reason": reason, "spo": spo, "confidence": conf}


def check_trig(t, uri):
    issues = []
    for g in ("<%s> {" % uri, "<%s#assertion> {" % uri,
              "<%s#provenance> {" % uri, "<%s#pubInfo> {" % uri):
        if g not in t:
            issues.append("缺图: " + g)
    if t.count("{") != t.count("}"):
        issues.append("花括号不配对")
    for k in ("np:hasAssertion", "np:hasProvenance", "np:hasPublicationInfo", "a np:Assertion"):
        if k not in t:
            issues.append("缺三元组: " + k)
    return issues


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


STATE_LABEL = {"success": "成功", "partial": "部分完成",
               "undetermined": "无法判断", "refused": "拒答"}
STATE_MAP = {"success": "success", "partial": "partial",
             "unavailable": "undetermined", "refused": "refused", "error": "undetermined"}


ABS_PATH_RE = re.compile(r"(?:[A-Za-z]:[\\/]|/)[^\s\"']*[\\/]([^\s\"'\\/]+)")


def _sanitize_paths(text):
    """把错误信息里的绝对路径缩成文件名，避免把本机目录写进结果。"""
    return ABS_PATH_RE.sub(lambda m: m.group(1), str(text)) if text else text


def write_case_result(outdir, input_id, note, pdf, payload=None, error=None, auto_note_path=None,
                      case_id=None, contract=None, contract_values=None, artifacts_extra=None):
    """平台结果信封：case_id / output_contract / run_status（四态）/ main_result / evidence / uncertainty / artifacts。"""
    os.makedirs(outdir, exist_ok=True)
    ident = {"note": os.path.basename(note) if note else None,
             "paper": os.path.basename(pdf) if pdf else None}
    if pdf and os.path.exists(pdf):
        try:
            ident["paper_sha256"] = _sha256(pdf)
            ident["paper_bytes"] = os.path.getsize(pdf)
        except OSError:
            pass
    review_count = 0
    if error is not None:
        legacy, reason = "unavailable", _sanitize_paths(error)
        main, items, ev_items = None, [{"kind": "run_error", "detail": reason}], []
        unreported = []
    else:
        results = payload.get("results", [])
        passed = payload.get("passed", 0)
        failed = payload.get("failed", 0)
        skipped = payload.get("skipped", [])
        if not results:
            legacy, reason = "unavailable", "note 里没有可解析的断言行。"
        elif failed:
            legacy = "partial"
            reason = "%d 条核对失败，未生成对应 TriG；失败原因见 verification.txt。" % failed
        else:
            legacy = "success"
            reason = "全部 %d 条断言核对通过并生成 TriG。" % len(results)
        review_count = sum(1 for r in results
                           if (r.get("spo") or {}).get("reviewRequired")
                           or (r.get("atomicity") or {}).get("reviewRequired"))
        main = {
            "entry_count": len(results), "pass_count": passed, "fail_count": failed,
            "trig_count": passed, "skipped_count": len(skipped), "review_count": review_count,
            "paper_uri": payload.get("paper_uri"),
            "paper_uri_kind": payload.get("paper_uri_kind"),
            "paper_meta": payload.get("paper_meta"),
            "assertions_json": "nanopubs.json", "trig": payload.get("trig_name") or "nanopubs.trig.txt",
            "verification": "verification.txt", "report": "report.txt",
        }
        items = [{"kind": "failed_assertion",
                  "detail": "L%s %s：%s" % (r.get("line"), (r.get("claim") or "")[:60], r.get("reason", ""))}
                 for r in results if r.get("status") == "FAIL"]
        for r in results:
            spo = r.get("spo") or {}
            if spo.get("reviewRequired"):
                items.append({"kind": "spo_review", "line": r.get("line"),
                              "detail": "SPO 已保守降级或需复核：%s；relationSource=%s" %
                                        (",".join(spo.get("extractionWarnings") or ["review"]),
                                         spo.get("relationSource", "unknown"))})
            atomicity = r.get("atomicity") or {}
            if atomicity.get("reviewRequired"):
                items.append({"kind": "atomicity_review", "line": r.get("line"),
                              "detail": "未安全拆分，保留完整原句：%s" % atomicity.get("reason", "review")})
        if skipped:
            items.append({"kind": "skipped_line", "detail": "跳过 %d 条非标准 note 行" % len(skipped)})
        items.append({"kind": "string_level_check",
                      "detail": "核对是字符串级：确认引文出现在该页，不判断语义蕴含是否成立；confidence 不是语义概率"})
        unreported = []
        if payload.get("auto_note_path"):
            unreported.append("note 缺失，断言行由脚本从摘要/结论自动抽取，需人工审")
        ev_items = [{"claim": r.get("claim") or "",
                     "locator": {"page": r.get("page"),
                                 "charStart": (r.get("confidence") or {}).get("charStart"),
                                 "charEnd": (r.get("confidence") or {}).get("charEnd"),
                                 "sourceCharStart": (r.get("confidence") or {}).get("sourceCharStart"),
                                 "sourceCharEnd": (r.get("confidence") or {}).get("sourceCharEnd"),
                                 "line": r.get("line")},
                     "quote": r.get("quote") or "",
                     "sourceSentence": r.get("sourceSentence"),
                     "atomicity": r.get("atomicity"),
                     "status": r.get("status"),
                     "spo": r.get("spo")} for r in results[:30]]

    state = STATE_MAP.get(legacy, "undetermined")
    takeover = []
    if state != "success":
        takeover.append("按 verification.txt 修正 FAIL 条目的页码或引文")
    if review_count:
        takeover.append("人工复核 result.json 中 spo_review / atomicity_review 标记；不要把证据匹配分当作语义概率")
    envelope = {
        "schema_version": "1.0", "generated_at": now_utc(), "skill": "nanopub-builder",
        "case_id": case_id, "output_contract": contract or {}, "input": ident,
        "run_status": {"state": state, "label": STATE_LABEL[state], "reason": reason,
                       "human_takeover": takeover, "legacy_status": legacy},
        "main_result": main,
        "evidence": {"count": len(ev_items), "items": ev_items,
                     "note": "locator.page 是 PDF 物理页；charStart/charEnd 是所标页范围拼接文本的偏移；sourceChar* 对应完整父句"},
        "uncertainty": {"items": items or [{"kind": "none", "detail": "未发现失败或低置信项。"}],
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


def run(note, pdf=None, text_file=None, outdir=None, base="https://example.org/nanopub/",
        license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
        agent_uri="https://example.org/agent/doubao", input_id=None,
        case_meta=None, case_id=None, contract=None, contract_values=None):
    pages = load_pages(pdf=pdf, text_file=text_file)
    outdir = outdir or os.path.join("nanopub_out",
                                    os.path.splitext(os.path.basename(note or pdf or text_file or "paper"))[0])
    os.makedirs(outdir, exist_ok=True)
    auto_note_path = None
    if note:
        entries, skipped = parse_note(note)
    else:
        entries, auto_note_path = derive_note(pages, outdir)
        note = auto_note_path
        skipped = []
    if not entries:
        raise RuntimeError("note 里没有匹配 `- 结论【pN】\"引文\"` 的行")
    paper_path = os.path.abspath(pdf or text_file)
    meta = paper_meta(pages, pdf=pdf, case=case_meta)
    if not meta.get("sha256") and text_file and os.path.exists(text_file):
        meta["sha256"] = _sha256(text_file)
        meta.setdefault("source", "text-file")
    paper_uri, uri_kind = paper_uri_from(meta)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    results = []
    trigs = []
    for e in entries:
        status, reason, conf = verify(e, pages)
        e["spo"] = derive_spo(e["claim"], e["quote"])
        np = make_np(e, status, reason, paper_uri, base, license_uri, agent_uri, now,
                     meta=meta, confidence=conf)
        if status == "PASS":
            issues = check_trig(np["trig"], np["uri"])
            if issues:
                np["status"] = "FAIL"
                np["reason"] = "TriG 结构校验失败：" + "；".join(issues)
            else:
                trigs.append(np["trig"])
        results.append({**e, **np})

    outdir = outdir or os.path.join("nanopub_out", os.path.splitext(os.path.basename(note))[0])
    with open(os.path.join(outdir, "nanopubs.json"), "w", encoding="utf-8") as f:
        json.dump({"note": os.path.basename(note), "paper": os.path.basename(paper_path),
                   "paper_uri": paper_uri, "paper_uri_kind": uri_kind, "paper_meta": meta,
                   "base": base, "license": license_uri, "generated_at": now,
                   "results": results, "skipped": skipped}, f, ensure_ascii=False, indent=2)
    # 后缀用 .trig.txt：内容是文本 TriG，但平台资源白名单不认裸 .trig
    trig_name = "nanopubs.trig.txt"
    with open(os.path.join(outdir, trig_name), "w", encoding="utf-8") as f:
        f.write("\n".join(trigs))
    lines = ["=== 逐条核对 ==="]
    for r in results:
        lines.append("[%s] L%d p%d  %s" % (r["status"], r["line"], r["page"], r["claim"][:70]))
        lines.append("      %s" % r["reason"])
    if skipped:
        lines.append("")
        lines.append("跳过（不是标准 note 行）: %d 条" % len(skipped))
        for s in skipped[:10]:
            lines.append("  L%d %s" % (s["line"], s["text"]))
    with open(os.path.join(outdir, "verification.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    passed = sum(1 for r in results if r["status"] == "PASS")
    with open(os.path.join(outdir, "report.txt"), "w", encoding="utf-8") as f:
        f.write("=== Nanopublication 生成 ===\n")
        f.write("note: %s\npaper: %s\n" % (os.path.basename(note or ""),
                                             os.path.basename(paper_path)))
        f.write("paper_uri: %s (%s)\n" % (paper_uri, uri_kind))
        f.write("条目: %d　PASS: %d　FAIL: %d　跳过: %d\n" % (len(results), passed, len(results) - passed, len(skipped)))
        f.write("输出 TriG: %d 个 nanopublication\n" % len(trigs))

    res = {"results": results, "passed": passed, "failed": len(results) - passed,
           "skipped": skipped, "outdir": outdir, "paper_uri": paper_uri,
           "paper_uri_kind": uri_kind, "paper_meta": meta, "trig_name": trig_name,
           "auto_note_path": auto_note_path}
    input_id = input_id or os.path.splitext(os.path.basename(note))[0]
    contract_values = dict(contract_values or {})
    for field in (contract or {}):
        low = field.lower()
        if "trig" in low or "rdf" in low:
            contract_values[field] = trig_name
        elif "json" in low or "断言" in field:
            contract_values[field] = "nanopubs.json"
        elif "verif" in low or "核对" in field:
            contract_values[field] = "verification.txt"
        elif "count" in low or "数量" in field:
            contract_values[field] = passed
        elif "uri" in low or "标识" in field:
            contract_values[field] = paper_uri
    write_case_result(outdir, input_id, note, pdf or text_file, payload=res,
                      auto_note_path=auto_note_path, case_id=case_id, contract=contract,
                      contract_values=contract_values,
                      artifacts_extra=["nanopubs.json", trig_name, "verification.txt",
                                       "report.txt"] + (["auto_note.md"] if auto_note_path else []))

    print("[nanopub] 条目 %d，PASS %d，FAIL %d，输出 TriG %d 个" % (len(results), passed, len(results) - passed, len(trigs)))
    print("[nanopub] 输出目录: %s" % outdir)
    for p in ("nanopubs.json", trig_name, "verification.txt", "report.txt", "result.json"):
        print("  %-16s %s" % (p, os.path.join(outdir, p)))
    return res


def load_case(case_path):
    """读 /input/case.json：case_id、output_contract、笔记与论文路径、论文元数据。"""
    with open(case_path, encoding="utf-8-sig") as f:
        case = json.load(f)
    base_dir = os.path.dirname(os.path.abspath(case_path))
    found = {"note": None, "pdf": None, "text_file": None,
             "out": os.environ.get("SKILL_OUT_DIR", "/app/output")}

    def resolve(v):
        if not isinstance(v, str) or not v:
            return None
        p = v if os.path.isabs(v) else os.path.join(base_dir, v)
        return p if os.path.exists(p) else None

    def walk(node, hint=""):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, k.lower())
        elif isinstance(node, list):
            for x in node:
                walk(x, hint)
        elif isinstance(node, str):
            path = resolve(node)
            if not path:
                return
            low = path.lower()
            if low.endswith(".pdf"):
                if not found["pdf"]:
                    found["pdf"] = path
            elif low.endswith(".md"):
                if hint in ("note", "notes", "claims", "input") or not found["note"]:
                    if not found["note"]:
                        found["note"] = path
            elif low.endswith(".txt"):
                if not found["text_file"]:
                    found["text_file"] = path
            if hint in ("out", "output_dir"):
                found["out"] = path

    walk(case)
    meta = {k: case.get(k) for k in ("title", "year", "doi", "authors", "venue") if isinstance(case.get(k), str)}
    if isinstance(case.get("paper"), dict):
        meta.update({k: case["paper"][k] for k in ("title", "year", "doi", "authors", "venue")
                     if isinstance(case["paper"].get(k), str)})
    return (case.get("case_id") or case.get("id"), case.get("output_contract") or {},
            meta, found)


def main():
    ap = argparse.ArgumentParser(description="note.md → 可校验的 nanopublication；省略 note 时从 PDF 保守抽原句")
    ap.add_argument("note", nargs="?", default=None, help="可省略；省略时从 PDF 摘要/结论抽原句作为断言")
    ap.add_argument("--pdf")
    ap.add_argument("--text-file")
    ap.add_argument("--input-id", default=None, help="平台案例标识；默认用 note/PDF 文件名")
    ap.add_argument("-o", "--out")
    ap.add_argument("--base", default="https://example.org/nanopub/")
    ap.add_argument("--license", default="https://creativecommons.org/publicdomain/zero/1.0/")
    ap.add_argument("--agent", default="https://example.org/agent/doubao")
    ap.add_argument("--case", default=None, help="平台 case.json：读 case_id / output_contract / 材料路径")
    args = ap.parse_args()

    case_id, contract, case_meta, found = None, {}, {}, {}
    if args.case:
        try:
            case_id, contract, case_meta, found = load_case(args.case)
        except Exception as exc:
            outdir = args.out or os.environ.get("SKILL_OUT_DIR", "nanopub_out")
            print("[nanopub] case.json 读取失败: %s" % exc, file=sys.stderr)
            write_case_result(outdir, "input", None, None,
                              error="读不了 case.json：%s" % _sanitize_paths(exc),
                              case_id=None, contract={})
            return 2
        args.note = args.note or found.get("note")
        args.pdf = args.pdf or found.get("pdf")
        args.text_file = args.text_file or found.get("text_file")
        args.out = args.out or found.get("out")

    if not args.pdf and not args.text_file:
        outdir = args.out or os.environ.get("SKILL_OUT_DIR", "nanopub_out")
        write_case_result(outdir, case_id or "input", args.note, None,
                          error="case.json 与命令行都没有给出 PDF 或文本材料",
                          case_id=case_id, contract=contract)
        print("[nanopub] 状态 = undetermined　没有可用材料")
        return 2
    stem = os.path.splitext(os.path.basename(args.note or args.pdf or args.text_file))[0]
    outdir = args.out or os.path.join("nanopub_out", stem)
    try:
        res = run(args.note, pdf=args.pdf, text_file=args.text_file, outdir=outdir,
                  base=args.base, license_uri=args.license, agent_uri=args.agent,
                  input_id=args.input_id, case_meta=case_meta, case_id=case_id,
                  contract=contract)
    except Exception as e:
        print("[nanopub] 错误: %s" % e, file=sys.stderr)
        write_case_result(outdir, args.input_id or stem,
                          args.note, args.pdf or args.text_file, error=e,
                          case_id=case_id, contract=contract)
        return 2
    return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
