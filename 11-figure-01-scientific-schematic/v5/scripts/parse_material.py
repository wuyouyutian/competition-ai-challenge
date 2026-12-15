#!/usr/bin/env python3
"""材料 -> spec.json。

只做抽取，不做生成：实体、关系、数值全部来自材料字面，抽不到就写 missing。
支持三类材料：关系描述工作单、文献图注/正文、数据表 CSV/TSV。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
from typing import Any

import semantic_spec
from source_document import SourceDocument

# ---------------------------------------------------------------- 词表

ACT_CN = ["促进", "激活", "上调", "诱导", "增强", "活化", "加速", "提高"]
INH_CN = ["抑制", "下调", "阻断", "降低", "减弱", "减少", "削弱"]
CON_CN = ["包含", "包括", "属于", "组成", "构成"]
SEQ_CN = ["随后", "然后", "接着", "之后", "进而"]
PAR_CN = ["并列", "并行", "同时发生", "协同"]

ACT_EN = ["activates", "activate", "activated", "promotes", "promote", "promoted",
          "induces", "induce", "induced", "upregulates", "upregulate", "upregulated",
          "enhances", "enhance", "enhanced", "stimulates", "stimulate", "stimulated"]
INH_EN = ["inhibits", "inhibit", "inhibited", "suppresses", "suppress", "suppressed",
          "represses", "repress", "repressed", "downregulates", "downregulate",
          "downregulated", "blocks", "block", "blocked", "attenuates", "attenuate"]
CON_EN = ["contains", "contain", "includes", "include", "comprises", "comprise",
          "consists of", "is part of", "belongs to"]
SEQ_EN = ["followed by", "then", "subsequently", "after that"]
PAR_EN = ["in parallel", "parallel with", "alongside"]

VERB_TYPE = {}
for _v in ACT_CN + ACT_EN:
    VERB_TYPE[_v.lower()] = "activation"
for _v in INH_CN + INH_EN:
    VERB_TYPE[_v.lower()] = "inhibition"
for _v in CON_CN + CON_EN:
    VERB_TYPE[_v.lower()] = "containment"
for _v in SEQ_CN + SEQ_EN:
    VERB_TYPE[_v.lower()] = "sequence"
for _v in PAR_CN + PAR_EN:
    VERB_TYPE[_v.lower()] = "membership"

ARROW_TYPE = {"activation": "normal", "inhibition": "inhibition",
              "containment": "none", "sequence": "normal", "membership": "none",
              "unknown": "normal"}

TYPE_COLOR = {"activation": "#2F6DB3", "inhibition": "#4B5563", "containment": "#6B7280",
              "sequence": "#8E44AD", "membership": "#D68910", "unknown": "#7F8C8D"}

COLORS = ["#2F6DB3", "#C0392B", "#2E8B57", "#8E44AD",
          "#D68910", "#16788C", "#7F8C8D", "#B03A6D"]

TYPE_LABEL = {"activation": "促进/激活", "inhibition": "抑制", "containment": "包含",
              "sequence": "时序", "membership": "并列", "unknown": "未定"}

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
GREEK = "Α-Ωα-ωβγδμ"
LATIN_RE = re.compile(rf"\b[A-Za-z{GREEK}][A-Za-z0-9{GREEK}]*(?:[-–/][A-Za-z0-9{GREEK}]+)*\b")
CN_ENTITY_RE = re.compile(
    r"[\u4e00-\u9fff]{2,12}?(?:蛋白|基因|酶|受体|因子|通路|细胞|组织|器官|分子|"
    r"化合物|药物|抗体|配体|底物|产物|复合物|代谢物|激酶|磷酸酶|转录因子|"
    r"信号通路|膜蛋白|通道)")

TITLE_RE = re.compile(r"^(?:图|图\s*\d|Figure|Fig\.?)\s*\d")
ALIAS_RE = re.compile(r"([\u4e00-\u9fff]{2,12})\s*[（(]\s*([A-Za-z0-9\-βγδ]+)\s*[）)]")
COMPOUND_RE = re.compile(r"[A-Za-z0-9\-]{2,}\s*(?:信号通路|通路|蛋白|基因|受体|因子|复合物|激酶)")
COMPOUND_EN_RE = re.compile(r"\b[A-Za-z0-9\-]{2,}\s+(?:pathway|protein|gene|receptor|factor|complex|kinase)\b")
GENERIC_TERMS = {"信号通路", "通路", "细胞", "组织", "蛋白", "基因", "分子", "因子", "受体"}

STOP = {
    "the", "a", "an", "and", "or", "but", "with", "without", "from", "into", "via",
    "using", "use", "used", "shows", "show", "shown", "were", "was", "are", "is",
    "this", "that", "these", "those", "than", "then", "after", "before", "during",
    "under", "between", "among", "each", "both", "all", "not", "for", "of", "in",
    "on", "to", "by", "as", "at", "we", "our", "their", "its", "it", "be", "been",
    "figure", "fig", "table", "abstract", "introduction", "methods", "results",
    "discussion", "supplementary", "panel", "scale", "bar", "error", "mean", "sd",
    "sem", "ns", "vs", "et", "al", "e", "g", "i", "ii", "iii",
    "pathway", "membrane", "plasma", "cell", "cells", "protein", "proteins",
    "gene", "genes", "receptor", "factor", "complex", "kinase", "signalling",
    "signaling", "proliferation", "tumour", "tumor", "tumours", "tumors",
    "data", "level", "levels", "group", "groups", "control", "controls",
    "sample", "samples", "panel", "axis", "value", "values", "series",
}
UNIT_TOKENS = {"ml", "mg", "kg", "ug", "µg", "ng", "pg", "min", "sec", "s", "h",
               "hr", "d", "day", "days", "mm", "cm", "nm", "um", "µm", "µm",
               "dpi", "kb", "bp", "kda", "ph", "au", "a.u.", "rpm", "v", "mv",
               "mm", "μm", "°c", "℃", "mol", "mm", "μm"}

MATERIAL_KINDS = ("workorder_relation", "manuscript_caption", "data_table")


# ---------------------------------------------------------------- 工具

def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def clean_phrase(s: str) -> str:
    s = s.strip().strip("。；;，,：:、（）()[]【】\"'“”‘’.!?！？ ")
    s = re.sub(r"^(?:在|当|若|如果|并且|以及|而|则|其|该)\s*", "", s)
    s = re.sub(r"\s*(?:中|时|后|之前|之后)$", "", s)
    return s.strip()


def norm_label(s: str) -> str:
    return re.sub(r"[\s\-–_/]+", "", s).lower()


def is_latin_token(tok: str) -> bool:
    low = tok.lower().strip(".,;:()")
    if low in STOP or low in UNIT_TOKENS:
        return False
    if len(low) < 2 or len(low) > 24:
        return False
    if CJK_RE.search(tok):
        return False
    if re.fullmatch(r"[0-9.]+", tok):
        return False
    return True


def entity_type(label: str) -> str:
    """仅按标签后缀给候选类型；最终类型由 semantic_spec 用来源行证据确认。

    不再把任意大写字母数字串判为 gene：没有类型词的符号应为 unknown，
    图上不贴“基因/蛋白”标签。
    """
    low = label.lower()
    if re.search(r"(基因|gene)$", low):
        return "gene"
    if re.search(r"(蛋白|protein|酶|kinase|receptor|因子|factor)$", low):
        return "protein"
    if re.search(r"(细胞|cell)$", low):
        return "cell"
    if re.search(r"(化合物|药物|compound|drug|inhibitor)$", low):
        return "compound"
    if re.search(r"(通路|pathway|process|过程|反应|处理|分离|检测|分析|制备|提取|纯化|培养|测序)$", low):
        return "process"
    return "unknown"


# ---------------------------------------------------------------- 材料读取

def read_material(path: str) -> tuple[str, str]:
    if path.lower().endswith(".pdf"):
        return read_pdf(path), "pdf"
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise ValueError(f"无法解码材料: {path}")


def read_pdf(path: str) -> str:
    """PDF 只取文字层；扫描件没有文字层时返回空串，由上层标记 undetermined，不做 OCR 臆造。"""
    import shutil
    import subprocess
    if shutil.which("pdftotext"):
        try:
            out = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"],
                                 capture_output=True, timeout=120)
            if out.returncode == 0:
                return out.stdout.decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            pass
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception:  # noqa: BLE001
        try:
            from PyPDF2 import PdfReader  # type: ignore
        except Exception:  # noqa: BLE001
            return ""
    try:
        reader = PdfReader(path)
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception:  # noqa: BLE001
        return ""


def sniff_kind(path: str, text: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".tsv"):
        return "data_table"
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return "workorder_relation"
    sample = "\n".join(lines[:6])
    # 表格：至少两行、分隔符稳定、存在数值列
    for delim in ("\t", ",", ";", "|"):
        rows = [ln for ln in lines if ln.count(delim) >= 1]
        if len(rows) >= 2 and len(rows) >= 0.6 * len(lines):
            cells = [r.split(delim) for r in rows[:8]]
            width = max(set(len(c) for c in cells), key=[len(c) for c in cells].count)
            numeric_cols = 0
            if width >= 2:
                for ci in range(width):
                    vals = [c[ci].strip() for c in cells if len(c) > ci]
                    nums = [v for v in vals[1:] if re.fullmatch(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", v)]
                    if len(nums) >= max(2, len(vals) // 2):
                        numeric_cols += 1
            if numeric_cols >= 1:
                return "data_table"
    if re.search(r"→|->|—>|=>", sample):
        return "workorder_relation"
    if re.search(r"(促进|抑制|激活|包含|上调|下调)", sample) and \
            sum(1 for ln in lines if re.search(r"(促进|抑制|激活|包含|上调|下调)", ln)) >= 2:
        return "workorder_relation"
    if re.search(r"(?i)\b(figure|fig\.?|table)\s*\d|图\s*\d", sample):
        return "manuscript_caption"
    if re.search(r"(促进|抑制|激活|包含|上调|下调)", sample):
        return "workorder_relation"
    if re.search(r"(?i)(activates|inhibits|promotes|suppresses|upregulates|downregulates)", sample):
        return "manuscript_caption" if re.search(r"(?i)\b(figure|fig)\b", sample) else "workorder_relation"
    # 至少两个实体 + 一个关系词才算工作单
    ents = extract_entities(text)
    if len(ents) >= 2:
        return "workorder_relation"
    return "manuscript_caption"


def split_sentences(line: str) -> list[str]:
    parts = re.split(r"(?<=[。！？；;.!?])\s*", line)
    return [p for p in (x.strip() for x in parts) if p]


# ---------------------------------------------------------------- 实体抽取

def extract_entities(text: str) -> list[dict]:
    """实体抽取：优先「中文名（缩写）」合并与「Wnt 信号通路」式复合名；标题行不计。"""
    found: dict[str, dict] = {}
    alias_to_key: dict[str, str] = {}
    lines = text.splitlines()
    first_content = next((i for i, ln in enumerate(lines) if ln.strip()), None)

    def add(label: str, line_no: int, quote: str, alias: str | None = None) -> None:
        label = clean_phrase(label)
        if not label or norm_label(label) in GENERIC_TERMS:
            return
        key = norm_label(label)
        if key in found:
            if alias:
                found[key].setdefault("alias", [])
                if alias not in found[key]["alias"]:
                    found[key]["alias"].append(alias)
                alias_to_key[norm_label(alias)] = key
            return
        ent = {"label": label, "type": entity_type(label), "source": {"line": line_no, "quote": quote}}
        if alias:
            ent["alias"] = [alias]
            alias_to_key[norm_label(alias)] = key
        found[key] = ent

    for idx, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        if idx - 1 == first_content and TITLE_RE.match(line.strip()) and len(lines) > 2:
            continue
        used: list[tuple[int, int]] = []
        # 1) 中文名（ABBR）
        for m in ALIAS_RE.finditer(line):
            add(m.group(1), idx, line.strip(), alias=m.group(2))
            used.append(m.span())
        # 2) Wnt 信号通路 / EGFR 通路
        for m in COMPOUND_RE.finditer(line):
            if any(a <= m.start() < b for a, b in used):
                continue
            add(m.group(0), idx, line.strip())
            used.append(m.span())
        # 2b) EGFR pathway / PI3K complex
        for m in COMPOUND_EN_RE.finditer(line):
            if any(a <= m.start() < b for a, b in used):
                continue
            add(m.group(0), idx, line.strip())
            used.append(m.span())
        # 3) 纯中文实体
        for m in CN_ENTITY_RE.finditer(line):
            if any(a <= m.start() < b for a, b in used):
                continue
            add(m.group(0), idx, line.strip())
        # 3b) 工作单兜底：箭头/关系动词两侧的短语（仅当没有后缀实体可抽时）
        if re.search(r"→|->|—>|=>", line) or VERB_RE.search(line):
            segs = re.split(r"→|->|—>|=>", line)
            if len(segs) > 1 or VERB_RE.search(line):
                for seg in segs:
                    for part in re.split(r"[：:，,；;。]|" + VERB_ALT, seg):
                        part = clean_phrase(part)
                        part = re.sub(r"^(?:图|Figure|Fig\.?)\s*\d+\s*", "", part).strip()
                        npn = norm_label(part)
                        if any(norm_label(v["label"]) in npn for v in found.values()):
                            continue
                        short_ok = bool(re.fullmatch(r"[A-Za-z]\d?", part))
                        if (2 <= len(part) <= 24 or short_ok) and npn not in GENERIC_TERMS \
                                and not re.fullmatch(r"[\d.\s%]+", part) \
                                and part.count("（") == part.count("）"):
                            add(part, idx, line.strip())
        # 4) 拉丁实体（跳过已作为缩写的）
        for m in LATIN_RE.finditer(line):
            if any(a <= m.start() < b for a, b in used):
                continue
            tok = clean_phrase(m.group(0))
            if not is_latin_token(tok):
                continue
            if norm_label(tok) in alias_to_key:
                continue
            if tok.lower() in VERB_TYPE or tok.lower() in STOP:
                continue
            if tok.isalpha() and tok.islower():
                continue
            add(tok, idx, line.strip())

    out = []
    for i, (_k, v) in enumerate(found.items(), start=1):
        item = {
            "id": f"E{i}",
            "label": v["label"],
            "type": v["type"],
            "group": "L0",
            "level": 0,
            "source": v["source"],
        }
        if v.get("alias"):
            item["alias"] = v["alias"]
        out.append(item)
    return out


def match_entity(phrase: str, entities: list[dict]) -> str | None:
    """把关系两侧的短语对到已有实体；对不上返回 None（宁缺勿造）。"""
    p = clean_phrase(phrase)
    if not p:
        return None
    np = norm_label(p)
    best = None
    for e in entities:
        for al in e.get("alias", []):
            if np == norm_label(al):
                return e["id"]
        ne = norm_label(e["label"])
        if np == ne:
            return e["id"]
        if ne and (ne in np or np in ne):
            if best is None or len(ne) > len(norm_label(entities[int(best[1:]) - 1]["label"])):
                best = e["id"]
    return best


# ---------------------------------------------------------------- 关系抽取

def _verb_regex() -> re.Pattern:
    verbs = sorted(VERB_TYPE, key=len, reverse=True)
    esc = "|".join(re.escape(v) for v in verbs)
    return re.compile(rf"(?i)(?P<verb>{esc})")


VERB_RE = _verb_regex()
VERB_ALT = VERB_RE.pattern.replace("(?i)", "").replace("(?P<verb>", "(?:")


def classify_verb(verb: str) -> str:
    return VERB_TYPE.get(verb.lower(), "unknown")


def extract_relations(text: str, entities: list[dict]) -> list[dict]:
    rels: list[dict] = []
    seen: set[tuple] = set()

    def add(frm: str | None, to: str | None, verb: str, line_no: int, quote: str,
            force_type: str | None = None) -> None:
        if not frm or not to or frm == to:
            return
        rtype = force_type or classify_verb(verb)
        if rtype == "unknown" and not force_type:
            return
        key = (frm, to, rtype)
        if key in seen:
            return
        seen.add(key)
        rels.append({
            "id": f"R{len(rels) + 1}",
            "from": frm,
            "to": to,
            "type": rtype,
            "verb": verb,
            "arrow": ARROW_TYPE[rtype],
            "source": {"line": line_no, "quote": quote.strip()},
        })

    for line_no, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        for sent in split_sentences(line):
            # 0) 多级箭头链：A → B → C
            chain = [clean_phrase(x) for x in re.split(r"→|->|—>|=>", sent)]
            if len(chain) >= 3:
                ids = [match_entity(x, entities) for x in chain]
                for a, b in zip(ids, ids[1:]):
                    if a and b:
                        add(a, b, "→", line_no, sent, force_type="unknown")
            # 1) A -> B [: 促进]
            for m in re.finditer(r"(.{1,60}?)\s*(?:→|->|—>|=>)\s*(.{1,60}?)(?:[:：,，;；]\s*(?P<verb>[\w\u4e00-\u9fff]+))?$", sent):
                left, right = m.group(1), m.group(2)
                verb = m.group("verb") or ""
                vm = VERB_RE.search(verb)
                if not vm:
                    vm = VERB_RE.search(right) or VERB_RE.search(left)
                v = vm.group("verb") if vm else "→"
                right_clean = right
                if vm:
                    right_clean = right[: vm.start()] + right[vm.end():]
                add(match_entity(left, entities), match_entity(right_clean, entities), v, line_no, sent,
                    force_type=None if vm else "unknown")
            # 1b) 英文被动：B is inhibited by A
            for m in re.finditer(r"([\w\-\u4e00-\u9fff]{2,30})\s+(?:is|are|was|were)\s+(?P<verb>[A-Za-z]+)\s+by\s+([\w\-\u4e00-\u9fff]{2,30})", sent):
                vm = VERB_RE.search(m.group("verb"))
                if vm:
                    add(match_entity(m.group(3), entities), match_entity(m.group(1), entities),
                        vm.group("verb"), line_no, sent)
            # 2) 被动：B 被 A 抑制
            for m in re.finditer(r"(.{1,40}?)\s*被\s*(.{1,40}?)\s*(?P<verb>[\w\u4e00-\u9fff]+)", sent):
                vm = VERB_RE.search(m.group("verb"))
                if vm:
                    add(match_entity(m.group(2), entities), match_entity(m.group(1), entities),
                        vm.group("verb"), line_no, sent)
            # 3) 主动：A 促进 B / A activates B
            for vm in VERB_RE.finditer(sent):
                left = sent[: vm.start()]
                right = sent[vm.end():]
                left = re.split(r"[，,；;。]|(?<!\b)且|并且", left)[-1]
                right = re.split(r"[，,；;。]|从而|并且|以及", right)[0]
                if right.lstrip().lower().startswith("by "):
                    continue
                targets = [t for t in (match_entity(part, entities)
                                       for part in re.split(r"[与和、,，及]|\s+and\s+", right) if part.strip()) if t]
                if len(targets) > 1 and classify_verb(vm.group("verb")) in ("containment", "membership"):
                    for tgt in targets:
                        add(match_entity(left, entities), tgt, vm.group("verb"), line_no, sent)
                else:
                    add(match_entity(left, entities), match_entity(right, entities),
                        vm.group("verb"), line_no, sent)
    return rels


# ---------------------------------------------------------------- 数据表

NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?$")


def parse_unit(header: str) -> tuple[str, str]:
    m = re.match(r"^(.*?)\s*[（(]\s*([^）)]+)\s*[）)]\s*$", header)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return header.strip(), ""


def read_table(path: str) -> dict:
    text, _enc = read_material(path)
    delim = "\t" if path.lower().endswith(".tsv") else ","
    if delim == "," and text.count("\t") > text.count(","):
        delim = "\t"
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return {"columns": [], "rows": [], "units": {}, "line_map": [], "delimiter": delim}
    physical = [(i + 1, ln) for i, ln in enumerate(text.splitlines()) if ln.strip()]
    header_line = physical[0][0] if physical else 1
    header = [h.strip() for h in rows[0]]
    columns, units = [], {}
    for h in header:
        name, unit = parse_unit(h)
        columns.append(name or h)
        units[name or h] = unit
    data_rows, line_map = [], []
    for i, r in enumerate(rows[1:], start=2):
        vals = [c.strip() for c in r]
        if len(vals) < len(columns):
            vals += [""] * (len(columns) - len(vals))
        data_rows.append(vals[: len(columns)])
        # 行号用原始物理行；有空白行时不能再从 2 递增
        line_map.append(physical[i - 1][0] if i - 1 < len(physical) else i)
    return {"columns": columns, "rows": data_rows, "units": units,
            "line_map": line_map, "delimiter": delim, "header_line": header_line}


def numeric_columns(table: dict) -> list[str]:
    out = []
    for ci, col in enumerate(table["columns"]):
        vals = [r[ci] for r in table["rows"] if ci < len(r) and r[ci] != ""]
        nums = [v for v in vals if NUM_RE.match(v)]
        if vals and len(nums) >= max(2, int(0.8 * len(vals))):
            out.append(col)
    return out


def choose_chart(table: dict, hint: str | None = None) -> dict:
    nums = numeric_columns(table)
    cats = [c for c in table["columns"] if c not in nums]
    if hint in ("bar", "line", "heatmap"):
        ctype = hint
    elif len(nums) == 1 and len(cats) >= 2 and len(table["rows"]) >= 4:
        xi, si = table["columns"].index(cats[0]), table["columns"].index(cats[1])
        xs = [r[xi] for r in table["rows"]]
        if len(set(xs)) < len(xs) and len(set(r[si] for r in table["rows"])) >= 2:
            ctype = "bar"          # 分组柱：x 重复、series 分组
    elif len(nums) >= 2 and len(cats) >= 2 and len(table["rows"]) >= 6:
        ctype = "heatmap"
    elif cats and len(table["rows"]) >= 5 and all(
            NUM_RE.match(r[table["columns"].index(cats[0])]) for r in table["rows"]
    ) and len(nums) == 1:
        ctype = "line"
    else:
        ctype = "bar"
    x = cats[0] if cats else table["columns"][0]
    y = nums[0] if nums else (table["columns"][1] if len(table["columns"]) > 1 else "")
    series = cats[1] if len(cats) > 1 else ""
    if ctype == "heatmap":
        # 热图的 x 也可以是数值型坐标；按前两列作为 x/series，剩余数值列取 y。
        if len(table.get("columns") or []) >= 3:
            cols_all = table["columns"]
            x, series = cols_all[0], cols_all[1]
            y_candidates = [c for c in cols_all[2:] if c in nums]
            y = y_candidates[0] if y_candidates else (nums[-1] if nums else cols_all[2])
        elif len(cats) >= 2 and len(nums) >= 1:
            x, series, y = cats[0], cats[1], nums[0]
    elif ctype == "line":
        # 折线的 x 也可以是数值型（如 0,1,2,...）；y 必须选 x 之外的数值列。
        cols_all = table["columns"]
        if len(cols_all) >= 2:
            x = cols_all[0]
            y_candidates = [c for c in cols_all[1:] if c in nums]
            y = y_candidates[0] if y_candidates else (nums[-1] if nums else cols_all[1])
        # 折线要求 x 为数值序列，否则退回柱状
        xi = table["columns"].index(x)
        seq = [r[xi] for r in table["rows"]]
        if not all(NUM_RE.match(v) for v in seq):
            ctype = "bar"
    legend_keys = None
    if ctype == "bar" and cats and len(cats) >= 2:
        xi, si = table["columns"].index(x), table["columns"].index(series)
        xs = [r[xi] for r in table["rows"]]
        if len(set(xs)) < len(xs) and len(set(r[si] for r in table["rows"])) >= 2:
            legend_keys = []
            for r in table["rows"]:
                if r[si] not in legend_keys:
                    legend_keys.append(r[si])
    categories = []
    if ctype == "heatmap":
        xi = table["columns"].index(x)
        si = table["columns"].index(series)
        for r in table["rows"]:
            for key in (r[xi], r[si]):
                if key not in categories:
                    categories.append(key)
    else:
        xi = table["columns"].index(x)
        for r in table["rows"]:
            if r[xi] not in categories:
                categories.append(r[xi])
    out = {"type": ctype, "x": x, "y": y, "series": series, "categories": categories}
    if legend_keys:
        out["legend_keys"] = legend_keys
    return out


# ---------------------------------------------------------------- 主流程

def load_case(case_path: str) -> dict:
    with open(case_path, encoding="utf-8") as fh:
        return json.load(fh)


def resolve_material(case: dict, case_dir: str) -> tuple[str | None, str]:
    """返回 (路径, 内联文本)。路径优先。"""
    for key in ("material_path", "material_file", "input_path"):
        if isinstance(case.get(key), str) and case[key].strip():
            p = case[key]
            return (p if os.path.isabs(p) else os.path.join(case_dir, p)), ""
    for key in ("material_text", "material", "input_text", "text"):
        v = case.get(key)
        if isinstance(v, str) and v.strip():
            return None, v
    nested = _deep_find_material(case, case_dir, depth=0)
    if nested != (None, ""):
        return nested
    for key in ("files", "inputs"):
        items = case.get(key)
        if isinstance(items, list):
            for it in items:
                if isinstance(it, dict):
                    if it.get("text"):
                        return None, it["text"]
                    if it.get("path"):
                        p = it["path"]
                        return (p if os.path.isabs(p) else os.path.join(case_dir, p)), ""
                elif isinstance(it, str):
                    return (it if os.path.isabs(it) else os.path.join(case_dir, it)), ""
    return None, ""


def _deep_find_material(node, case_dir: str, depth: int) -> tuple[str | None, str]:
    """在 case.json 的嵌套结构里找第一个可用材料：路径优先，其次长文本。"""
    if depth > 3:
        return None, ""
    if isinstance(node, dict):
        for key in ("material_path", "path", "file", "filename"):
            v = node.get(key)
            if isinstance(v, str) and v.strip():
                p = v if os.path.isabs(v) else os.path.join(case_dir, v)
                if os.path.exists(p):
                    return p, ""
        for key in ("material_text", "text", "content", "caption"):
            v = node.get(key)
            if isinstance(v, str) and len(v.strip()) >= 20:
                return None, v
        for v in node.values():
            got = _deep_find_material(v, case_dir, depth + 1)
            if got != (None, ""):
                return got
    elif isinstance(node, list):
        for v in node:
            got = _deep_find_material(v, case_dir, depth + 1)
            if got != (None, ""):
                return got
    return None, ""


def build_spec(case: dict, case_path: str, inline_text: str = "") -> dict:
    case_dir = os.path.dirname(os.path.abspath(case_path))
    path, text = resolve_material(case, case_dir)
    if inline_text and not text:
        text = inline_text
    if path and not text:
        text = read_material(path)[0]
    doc = SourceDocument.from_text(text, path or "(inline)")
    case_id = case.get("case_id") or case.get("id")
    if not text:
        return {
            "case_id": case_id or "",
            "material_type": "unknown",
            "material": {"path": path or "", "kind": "unknown", "sha256": sha256_text(""), "lines": 0},
            "source_document": doc.to_dict(),
            "semantic_schema": "2.0",
            "version": "5.0",
            "change_records": [],
            "manual_confirmation": {"required": False, "confirmed": False,
                                    "by": None, "note": "未提供人工确认记录；投稿前需作者确认"},
            "parser_warnings": [],
            "semantic_warnings": [],
            "figure": {"kind": "mechanism", "title": "", "canvas": {"width": 1200, "height": 800},
                       "viewBox": "0 0 1200 800", "dpi": 300},
            "entities": [], "relations": [], "groups": [], "legend": [], "data": {},
            "layout": {}, "missing": [{"field": "material", "reason": "材料为空或路径不可读"}],
        }
    if not case_id:
        case_id = "case-" + sha256_text(text)[:12]

    kind = sniff_kind(path or "", text)
    spec: dict[str, Any] = {
        "case_id": case_id,
        "material_type": kind,
        "material": {
            "path": path or "",
            "kind": kind,
            "sha256": sha256_text(text),
            "lines": len(text.splitlines()),
        },
        "source_document": doc.to_dict(),
        "semantic_schema": "2.0",
        "version": "5.0",
        "change_records": [],
        "manual_confirmation": {"required": False, "confirmed": False,
                                "by": None, "note": "未提供人工确认记录；投稿前需作者确认"},
        "parser_warnings": [],
        "semantic_warnings": [],
        "figure": {
            "kind": "chart" if kind == "data_table" else ("mechanism" if "caption" in kind else "relationship"),
            "title": "",
            "canvas": {"width": 1200, "height": 800},
            "viewBox": "0 0 1200 800",
            "dpi": int(case.get("dpi") or 300),
            "physical_width_mm": float(case.get("physical_width_mm") or case.get("width_mm") or 180.0),
        },
        "entities": [],
        "relations": [],
        "groups": [],
        "legend": [],
        "data": {},
        "layout": {},
        "missing": [],
    }

    title = case.get("title") or case.get("figure_title")
    if title:
        spec["figure"]["title"] = str(title)

    if kind == "data_table":
        table = read_table(path) if path else parse_table_text(text)
        spec["data"]["table"] = table
        nums = numeric_columns(table)
        if not table["columns"]:
            spec["missing"].append({"field": "table", "reason": "表头为空或无法解析分隔符"})
        elif not nums:
            spec["missing"].append({"field": "numeric_column", "reason": "没有任何列可解析为数值"})
        else:
            spec["data"]["chart"] = choose_chart(table, case.get("chart_hint"))
            spec["data"]["chart"]["domain"] = chart_domain(table, spec["data"]["chart"])
            # v5: legend key 必须对应真实图元。柱图按分类/系列；折线为单 y 系列；
            # 热图为色阶两端。分组柱图的 category/series 键不同，不再生成未渲染的
            # 双图例声明；其余场景 dual 字段仅作单一实际 legend 的别名保留。
            ch = spec["data"]["chart"]
            ctype = ch["type"]
            if ctype == "line":
                first_line = (table.get("line_map") or [2])[0]
                spec["legend"] = [{
                    "key": str(ch["y"]), "label": str(ch["y"]), "color": COLORS[0],
                    "marker": "swatch", "count": len(table.get("rows") or []),
                    "line": first_line, "source": dict(table.get("header_source") or {}),
                }]
            elif ctype == "heatmap":
                lo, hi = ch["domain"]["y_min"], ch["domain"]["y_max"]
                first_line = (table.get("line_map") or [2])[0]
                spec["legend"] = [
                    {"key": "low", "label": f"{lo:g}", "color": "#F4F8FC", "marker": "swatch",
                     "count": 1, "line": first_line, "source": dict(table.get("header_source") or {})},
                    {"key": "high", "label": f"{hi:g}", "color": "#2F6DB3", "marker": "swatch",
                     "count": 1, "line": first_line, "source": dict(table.get("header_source") or {})},
                ]
            else:
                spec["legend"] = chart_legend(ch, table)
            if not ch.get("legend_keys"):
                spec["legend_by_category"] = [dict(i) for i in spec["legend"]]
                spec["legend_by_series"] = [dict(i) for i in spec["legend"]]
            ch["y_label"] = ch["y"]
            ch["y_unit"] = table["units"].get(ch["y"], "")
            ch["x_label"] = ch["x"]
            ch["x_unit"] = table["units"].get(ch["x"], "")
            spec["caption"] = make_caption(spec)
            # 图题只取材料首行；CSV 没有图题时留空，不用列名拼造
        semantic_spec.attach_table_cells(spec, doc)
        attach_chart_legend_sources(spec)
        semantic_spec.finalize(spec, doc)
        return spec

    img_refs = re.findall(r"[^\s，,。；;]+\.(?:png|jpe?g|tiff?|bmp|gif)", text, flags=re.I)
    if img_refs:
        spec["missing"].append({
            "field": "image_material",
            "reason": "材料引用了位图 " + "、".join(sorted(set(img_refs))[:3]) +
                      "；本技能不读取图像像素、不做 OCR，图中实体与关系仅来自文字层，需人工补充图像内容",
        })
    entities = extract_entities(text)
    entities = semantic_spec.normalize_entities(entities, doc, spec)
    if case.get("entity_hint"):
        for hint in case["entity_hint"]:
            if not any(norm_label(hint) == norm_label(e["label"]) for e in entities):
                spec["missing"].append({
                    "field": f"entity:{hint}",
                    "reason": "case.json 指定了该实体，但材料字面中没有出现，按不编造原则不加入",
                })
    relations = extract_relations(text, entities)
    relations = semantic_spec.normalize_relations(relations, entities, doc, spec)
    if len(entities) < 1:
        spec["missing"].append({"field": "entities", "reason": "未从材料中抽到实体"})
    if not relations and len(entities) >= 2:
        spec["missing"].append({"field": "relations", "reason": "抽到实体但未识别出关系动词或箭头"})

    entities, relations = prune_and_tag(spec, entities, relations, text)
    spec["entities"] = entities
    spec["relations"] = relations
    spec["groups"] = semantic_spec.build_groups(relations)
    assign_levels(spec)
    annotate_granularity(spec)
    fit_canvas(spec)
    spec["zones"] = detect_zones(text) if spec["material_type"] == "workorder_relation" else []
    spec["legend"] = mechanism_legend(relations, entities)
    # 与 v4 回归兼容：机制图没有 category/series 两套数据语义，字段只作为
    # 单一实际 legend 的别名；verifier 会要求别名逐项等于 legend 且已渲染。
    spec["legend_by_category"] = [dict(i) for i in spec["legend"]]
    spec["legend_by_series"] = [dict(i) for i in spec["legend"]]
    if not spec["figure"]["title"]:
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        spec["figure"]["title"] = first[:160]
    spec["caption"] = make_caption(spec)
    semantic_spec.finalize(spec, doc, entities, relations)
    return spec


FIG_NO_RE = re.compile(r"^\s*(图\s*\d+|Figure\s*\d+|Fig\.?\s*\d+)\.?\s*")


def make_caption(spec: dict) -> str:
    """图注：图号 + 图型/量名 + 依据（文件与行号）+ n；数字全部取自 spec。"""
    title = spec["figure"].get("title") or ""
    m = FIG_NO_RE.match(title)
    no = m.group(1).replace("  ", " ") if m else "图 1"   # 单图运行无图号时按「图 1」编号
    src = os.path.basename(spec["material"].get("path") or "") or "(内联材料)"
    if spec.get("material_type") == "data_table":
        ch = (spec.get("data") or {}).get("chart") or {}
        table = (spec.get("data") or {}).get("table") or {}
        ylab = ch.get("y_label") or ch.get("y") or "数值"
        unit = ch.get("y_unit") or ""
        xlab = ch.get("x_label") or ch.get("x") or "类别"
        desc = f"{ylab}" + (f"（{unit}）" if unit else "") + f" 随 {xlab} 的分布"
        if ch.get("series"):
            desc += f"，按 {ch['series']} 分组"
            if ch.get("legend_keys"):
                n = len(ch.get("legend_keys") or [])
            elif ch["series"] in (table.get("columns") or []):
                si = table["columns"].index(ch["series"])
                n = len({r[si] for r in (table.get("rows") or []) if si < len(r)})
            else:
                n = 0
            unit_label = ch["series"]
        else:
            n = len(table.get("rows") or [])
            unit_label = ch.get("x_label") or ch.get("x") or "组"
        tail = f"{n} 个{unit_label}，数据来源：{src}"
    else:
        lines = [e["source"]["line"] for e in spec.get("entities", []) if e.get("source")]
        lines += [r["source"]["line"] for r in spec.get("relations", []) if r.get("source")]
        rng = f"L{min(lines)}–L{max(lines)}" if lines else "行号不可用"
        desc = "实体与关系示意"
        tail = f"依据：{src} {rng}"
    return (f"{no}  " if no else "") + f"{desc}（{tail}）"


def parse_table_text(text: str) -> dict:
    tmp_rows = [ln for ln in text.splitlines() if ln.strip()]
    if not tmp_rows:
        return {"columns": [], "rows": [], "units": {}, "line_map": [], "delimiter": ","}
    delim = "\t" if tmp_rows[0].count("\t") >= tmp_rows[0].count(",") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return {"columns": [], "rows": [], "units": {}, "line_map": [], "delimiter": delim}
    physical = [(i + 1, ln) for i, ln in enumerate(text.splitlines()) if ln.strip()]
    header_line = physical[0][0] if physical else 1
    header = [h.strip() for h in rows[0]]
    columns, units = [], {}
    for h in header:
        name, unit = parse_unit(h)
        columns.append(name or h)
        units[name or h] = unit
    data_rows, line_map = [], []
    for i, r in enumerate(rows[1:], start=2):
        vals = [c.strip() for c in r] + [""] * max(0, len(columns) - len(r))
        data_rows.append(vals[: len(columns)])
        line_map.append(physical[i - 1][0] if i - 1 < len(physical) else i)
    return {"columns": columns, "rows": data_rows, "units": units,
            "line_map": line_map, "delimiter": delim, "header_line": header_line}


def chart_domain(table: dict, chart: dict) -> dict:
    if chart["type"] == "heatmap":
        col = table["columns"].index(chart["y"])
        vals = [float(r[col]) for r in table["rows"] if NUM_RE.match(r[col])]
    else:
        col = table["columns"].index(chart["y"])
        vals = [float(r[col]) for r in table["rows"] if NUM_RE.match(r[col])]
    if not vals:
        return {"y_min": 0.0, "y_max": 1.0}
    lo, hi = min(vals), max(vals)
    if lo == hi:
        hi = lo + 1.0
    pad = (hi - lo) * 0.1
    if lo >= 0:
        return {"y_min": 0.0, "y_max": hi + pad}
    return {"y_min": lo - pad, "y_max": hi + pad}


def chart_legend(chart: dict, table: dict | None = None, by: str = "drawn") -> list[dict]:
    if by == "category":
        keys = chart["categories"]
    elif by == "series":
        keys = chart.get("legend_keys") or chart["categories"]
    else:
        keys = chart.get("legend_keys") or chart["categories"]
    counts = {c: 0 for c in keys}
    if table:
        cols = table["columns"]
        if chart["type"] == "heatmap":
            xi, si = cols.index(chart["x"]), cols.index(chart["series"])
            for r in table["rows"]:
                counts[r[xi]] = counts.get(r[xi], 0) + 1
        elif chart.get("legend_keys") and chart.get("series") in cols:
            si = cols.index(chart["series"])
            for r in table["rows"]:
                counts[r[si]] = counts.get(r[si], 0) + 1
        elif chart["x"] in cols:
            xi = cols.index(chart["x"])
            for r in table["rows"]:
                counts[r[xi]] = counts.get(r[xi], 0) + 1
    items = []
    for i, cat in enumerate(keys):
        if i >= len(COLORS):
            break
        line = 1
        if table and table.get("line_map"):
            line = table["line_map"][0]
        items.append({"key": cat, "label": str(cat), "color": COLORS[i], "marker": "swatch",
                      "count": counts.get(cat, 0), "line": line,
                      "source": (table or {}).get("header_source")})
    return items


def attach_chart_legend_sources(spec: dict) -> None:
    """v5: 把 chart legend 项绑定到真实的表格单元格 span，而不是只用首行行号。

    series legend 的 key 出现在 series 列；普通 bar/heatmap 的 category key 出现在 x 列。
    这样图例标记的 data-source / data-span 可以回查到包含该 key 的原始单元格。
    """
    chart = (spec.get("data") or {}).get("chart") or {}
    table = (spec.get("data") or {}).get("table") or {}
    cells = (spec.get("data") or {}).get("cells") or []
    cols = table.get("columns") or []
    candidates = []
    for col in (chart.get("series"), chart.get("x")):
        if col in cols:
            candidates.append(col)
    for item in spec.get("legend") or []:
        key = str(item.get("key"))
        found = None
        for cell in cells:
            if str(cell.get("value")) == key and cell.get("column") in candidates:
                found = cell
                break
        if found:
            src = dict(found.get("source") or {})
            if src:
                src["span_valid"] = True
                item["source"] = src
                item["line"] = src.get("line") or item.get("line", 1)
                continue
        # 折线/热图的单系列/色阶图例没有对应分类单元格，保留 header source；
        # 其后由 verifier 检查 header span 与色条/系列实际图元是否一致。
        src = dict(item.get("source") or {})
        if not src:
            src = dict(table.get("header_source") or {})
        if src:
            src.setdefault("span_valid", bool(src.get("span_id")))
        item["source"] = src


def mechanism_legend(relations: list[dict], entities: list[dict]) -> list[dict]:
    order = ["activation", "inhibition", "containment", "sequence", "membership", "unknown"]
    present = [t for t in order if any(r["type"] == t for r in relations)]
    if not present:
        present = ["unknown"] if entities else []
    items = []
    for i, t in enumerate(present):
        verbs = []
        for r in relations:
            if r["type"] == t and r["verb"] not in verbs:
                verbs.append(r["verb"])
        label = "/".join(verbs[:2]) if verbs else TYPE_LABEL.get(t, t)
        items.append({
            "key": t,
            "label": label,
            "color": TYPE_COLOR.get(t, COLORS[i % len(COLORS)]),
            "marker": "arrow" if t in ("activation", "inhibition", "sequence", "unknown") else "swatch",
            "count": sum(1 for r in relations if r["type"] == t),
            "line": next((r["source"]["line"] for r in relations if r["type"] == t), 1),
            "source": next((r.get("source") for r in relations if r["type"] == t), None),
        })
    return items


GRAN_SUFFIX = ["pathway", "通路", "protein", "蛋白", "gene", "基因",
               "factor", "因子", "complex", "复合物", "kinase", "激酶"]


ZONE_WORDS = [
    ("extracellular", ("膜外", "胞外", "细胞外", "extracellular")),
    ("intracellular", ("胞内", "胞质", "细胞内", "cytosol", "cytoplasm")),
    ("nucleus", ("核内", "细胞核", "nucleus", "nuclear")),
    ("membrane", ("膜上", "跨膜", "membrane")),
]


def detect_zones(text: str) -> list[dict]:
    """只认材料里明确出现的空间词；少于两类不画分区，避免臆造空间关系。"""
    hits = []
    for zone, words in ZONE_WORDS:
        line = next((i + 1 for i, ln in enumerate(text.splitlines())
                     if any(w.lower() in ln.lower() for w in words)), None)
        if line:
            hits.append({"zone": zone, "line": line})
    order = {"extracellular": 0, "membrane": 1, "intracellular": 2, "nucleus": 3}
    hits.sort(key=lambda h: order.get(h["zone"], 9))
    return hits if len(hits) >= 2 else []


def prune_and_tag(spec: dict, entities: list[dict], relations: list[dict], text: str):
    """保守化：拉丁实体必须原文精确出现；未参与任何关系的实体默认不画。"""
    used = {r["from"] for r in relations} | {r["to"] for r in relations}
    keep, dropped = [], []
    for e in entities:
        label = e["label"]
        src_line = ""
        lines = text.splitlines()
        if 0 < e["source"]["line"] <= len(lines):
            src_line = lines[e["source"]["line"] - 1]
        certain = "direct" if e["source"].get("quote", "")[:20] in src_line else "inferred"
        if semantic_spec.is_parser_artifact(label):
            spec.setdefault("parser_warnings", []).append({
                "field": f"entity:{label}",
                "reason": "句法片段被候选抽取器误当实体，已丢弃；不计入材料缺失",
                "source": e.get("source"),
            })
            continue
        if re.search(r"[A-Za-z]", label):
            exact = label in text or label.replace(" ", "") in text.replace(" ", "")
            if not exact:
                dropped.append({"field": f"entity:{label}",
                                "reason": "拉丁实体未在材料中精确匹配到，按宁可少画不画错的原则跳过",
                                "certainty": "undetermined"})
                continue
        if e["id"] not in used:
            dropped.append({"field": f"entity:{label}",
                            "reason": "材料只出现一次且未参与任何关系，默认不画",
                            "certainty": "inferred"})
            continue
        e["certainty"] = certain
        keep.append(e)
    idmap = {e["id"]: f"E{i+1}" for i, e in enumerate(keep)}
    for e in keep:
        e["id"] = idmap[e["id"]]
    new_rel = []
    for r in relations:
        if r["from"] in idmap and r["to"] in idmap:
            r["from"], r["to"] = idmap[r["from"]], idmap[r["to"]]
            r["certainty"] = "direct" if r["source"].get("quote", "")[:20] in text else "inferred"
            new_rel.append(r)
    for d in dropped:
        spec["missing"].append(d)
    return keep, new_rel


def annotate_granularity(spec: dict) -> None:
    """保留 canonical 与 alternatives：复合名可拆成前缀+类别词，缩写实体可回退中文全名。"""
    for e in spec.get("entities", []):
        alts = []
        for ab in e.get("alias", []):
            alts.append({"label": ab, "reason": "括号内缩写（图中用中文全名）"})
        label = e["label"]
        for suf in GRAN_SUFFIX:
            if label.lower().endswith(suf) and len(label) > len(suf):
                prefix = label[: -len(suf)].strip()
                if prefix:
                    alts.append({"label": prefix, "reason": f"去掉类别后缀「{suf}」"})
                    alts.append({"label": f"{prefix} + {suf}", "reason": "拆为两个实体"})
                break
        if " " in label:
            parts = label.split()
            if len(parts) == 2:
                alts.append({"label": parts[0], "reason": "取复合名首词"})
                alts.append({"label": parts[1], "reason": "取复合名末词"})
        if alts:
            e["canonical"] = label
            e["alternatives"] = alts


def fit_canvas(spec: dict, max_cols: int = 6) -> None:
    """层级过多或单层实体过多时，扩展画布高度，保证框不重叠。"""
    ents = spec.get("entities", [])
    if not ents:
        return
    levels = {}
    for e in ents:
        levels.setdefault(e.get("level", 0), []).append(e)
    n = max(levels) + 1
    cols = min(max(n, 1), max_cols)
    rows = (n + cols - 1) // cols
    per_row = []
    for r in range(rows):
        idxs = [lv for lv in range(r * cols, min((r + 1) * cols, n))]
        per_row.append(max(len(levels.get(i, [])) for i in idxs) if idxs else 1)
    mt, mb, box_h, gap = 110, 150, 96, 26
    need = mt + mb + sum(k * (box_h + gap) for k in per_row)
    cw, ch = spec["figure"]["canvas"]["width"], spec["figure"]["canvas"]["height"]
    if need > ch:
        spec["figure"]["canvas"]["height"] = int(min(need, 3600))
        spec["figure"]["viewBox"] = f"0 0 {cw} {spec['figure']['canvas']['height']}"
    spec["layout"] = {"levels": sorted(levels), "n_levels": n, "cols": cols, "rows": rows}


def assign_levels(spec: dict) -> None:
    ents = {e["id"]: e for e in spec["entities"]}
    edges = [(r["from"], r["to"], r["type"]) for r in spec["relations"]
             if r["type"] in ("activation", "inhibition", "sequence")]
    level = {k: 0 for k in ents}
    for _ in range(len(ents) + 1):
        changed = False
        for a, b, _t in edges:
            if level.get(b, 0) < level.get(a, 0) + 1 and level.get(a, 0) + 1 <= len(ents):
                level[b] = level[a] + 1
                changed = True
        if not changed:
            break
    for k, v in level.items():
        ents[k]["level"] = v
        ents[k]["group"] = f"L{v}"
    spec["layout"] = {"levels": sorted(set(level.values())),
                      "n_levels": max(level.values()) + 1 if level else 0}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args()
    case = load_case(args.case)
    spec = build_spec(case, args.case)
    if case.get("output_contract") is not None:
        spec["output_contract"] = case["output_contract"]
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=2)
    if args.stdout:
        json.dump(spec, sys.stdout, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
