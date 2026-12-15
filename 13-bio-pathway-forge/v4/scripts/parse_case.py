#!/usr/bin/env python3
"""机制材料 → 结构化图规格：命名、语义、区室、SCC 布局、数据编码。

v2：所有判断写进 spec，实体/边/数值/编码都带可逐字复核的来源。
"""
from __future__ import annotations

import json
import os
import re
from collections import defaultdict

VERBS = [
    ("磷酸化", "phosphorylation"), ("泛素化", "ubiquitination"),
    ("结合", "binding"), ("募集", "recruitment"), ("转运", "transport"),
    ("激活", "activation"), ("促进", "activation"), ("抑制", "inhibition"),
    ("包含", "containment"), ("抑制", "inhibition"),
]
VERB_ALT = "|".join(sorted({v for v, _ in VERBS}, key=len, reverse=True))
REL_RE = re.compile(rf"([A-Za-z0-9\u4e00-\u9fa5/:\-β]+)\s*({VERB_ALT})\s*([A-Za-z0-9\u4e00-\u9fa5/:\-β]+)")
ZONE_RE = [("extracellular", ("膜外", "胞外")), ("membrane", ("膜上", "跨膜")),
           ("intracellular", ("胞内", "胞质")), ("nucleus", ("核内", "细胞核"))]
GENE_VOCAB = {"TP53", "MYC", "MDM2", "BRCA1", "BRCA2", "RAD51", "PTEN", "CDKN1A", "KRAS"}
PROTEIN_VOCAB = {"EGFR", "AKT", "PI3K", "GSK3β", "β-catenin", "STAT3", "FOXO1", "mTOR",
                 "Grb2", "EGF", "MAPK", "ERK", "MEK", "RAS", "RAF", "PTEN蛋白"}
SPECIES_RE = re.compile(r"^([hmr])(?=[A-Z])")
RECEPTOR_WORDS = ("受体", "跨膜", "receptor", "egfr", "her2", "gpcr")
ENCODING_KEYS = {"颜色": "color", "大小": "size", "线宽": "width",
                 "边框": "significance", "虚线框": "time"}
EVIDENCE_WIDTH = {"inferred": 1.6, "direct": 2.2, "strong": 2.8}


def detect_type(label: str, line: str):
    """按材料明写的词判定；不靠大小写。返回 (type, basis)。"""
    if ":" in label or "复合物" in label:
        return "complex", "label"
    if "/" in label:
        return "family", "label"
    if label.endswith(("通路", "过程", "表型")):
        return "process", "label"
    for word in ("蛋白", "受体", "激酶", "转录因子", "酶"):
        if re.search(rf"{re.escape(label)}.{{0,8}}{word}", line) or re.search(rf"{word}.{{0,8}}{re.escape(label)}", line):
            return "protein", f"材料写“{word}”"
    for word in ("基因", "mRNA", "转录", "位点"):
        if re.search(rf"{re.escape(label)}.{{0,8}}{word}", line) or re.search(rf"{word}.{{0,8}}{re.escape(label)}", line):
            return "gene", f"材料写“{word}”"
    core = label
    if core in GENE_VOCAB or core.lower() in {g.lower() for g in GENE_VOCAB}:
        return "gene", "常见基因符号词表"
    if core in PROTEIN_VOCAB or core.lower() in {g.lower() for g in PROTEIN_VOCAB}:
        return "protein", "常见蛋白词表"
    return "undetermined", "材料未标明，词表未覆盖"


def species_of(label: str):
    m = SPECIES_RE.match(label)
    return (m.group(1), label[1:]) if m else ("", label)


def split_entities(phrase: str):
    return [p for p in re.split(r"[、,，]", phrase) if p.strip()]


def _zone_of(line: str) -> str | None:
    # Earliest explicit zone wins; a word inside an entity name such as
    # "跨膜受体X" must not override the leading "胞内".
    hits = []
    for zone, words in ZONE_RE:
        for w in words:
            pos = line.find(w)
            if pos >= 0:
                hits.append((pos, zone))
    return min(hits)[1] if hits else None


def _is_receptor(label: str) -> bool:
    low = label.lower()
    return any(w in low for w in RECEPTOR_WORDS)


# ---------------------------------------------------------------- v4 分句解析

EN_VERBS = {
    "activates": "activation", "activate": "activation", "promotes": "activation",
    "promote": "activation", "inhibits": "inhibition", "inhibit": "inhibition",
    "suppresses": "inhibition", "suppress": "inhibition",
    "phosphorylates": "phosphorylation", "phosphorylate": "phosphorylation",
    "ubiquitinates": "ubiquitination", "ubiquitinate": "ubiquitination",
    "binds": "binding", "bind": "binding", "recruits": "recruitment",
    "recruit": "recruitment", "transports": "transport", "transport": "transport",
    "contains": "containment", "contain": "containment",
}
EN_VERB_ALT = "|".join(sorted(EN_VERBS, key=len, reverse=True))
EN_ACTIVE_RE = re.compile(rf"^(?P<left>.+?)\s+(?P<verb>{EN_VERB_ALT})\s+(?P<right>.+)$", re.I)
EN_PASSIVE_RE = re.compile(
    r"^(?P<obj>.+?)\s+(?:is|are|was|were)\s+"
    r"(?P<part>activated|inhibited|phosphorylated|ubiquitinated|transported|recruited|"
    r"suppressed|promoted|bound)\s+by\s+(?P<subj>.+)$", re.I)
EN_PART_TYPE = {"activated": "activation", "inhibited": "inhibition",
                "phosphorylated": "phosphorylation", "ubiquitinated": "ubiquitination",
                "transported": "transport", "recruited": "recruitment",
                "suppressed": "inhibition", "promoted": "activation", "bound": "binding"}
TAG_TYPE = {
    "activation": "activation", "activate": "activation", "激活": "activation",
    "inhibition": "inhibition", "inhibit": "inhibition", "抑制": "inhibition",
    "phosphorylation": "phosphorylation", "phosphorylate": "phosphorylation",
    "磷酸化": "phosphorylation", "ubiquitination": "ubiquitination",
    "泛素化": "ubiquitination", "binding": "binding", "bind": "binding",
    "结合": "binding", "recruitment": "recruitment", "recruit": "recruitment",
    "募集": "recruitment", "transport": "transport", "转运": "transport",
    "containment": "containment", "包含": "containment",
}
ARROW_RE = re.compile(
    r"^(?P<left>.+?)\s*(?:->|→|=>)\s*(?P<right>.+?)\s*(?:\((?P<tag>[^()]*)\)\s*)?$")
CLAUSE_SPLIT_RE = re.compile(r"[。；;！!？?]+|\.(?=\s|$)|[，,]")
CONJ_SPLIT_RE = re.compile(
    r"(?=(?:并且|并|且|而|进而|随后|然后|同时|之后|从而|继而|以及)\s*(?:%s))" % VERB_ALT)
LEAD_CONN_RE = re.compile(r"^(?:并且|并|且|而|进而|随后|然后|同时|之后|从而|继而|以及)\s*")
LEAD_MODAL_RE = re.compile(r"^(?:可能|推测|提示|显著|明显|强|微弱|大概)\s*")
TRAIL_STRIP_RE = re.compile(
    r"\s*(?:的)?(?:转录|表达|活性|蛋白|mRNA|基因|磷酸化|泛素化|水平)\s*$")
STOPWORDS = {"并", "且", "而", "进而", "随后", "然后", "同时", "之后", "从而", "继而",
             "以及", "并且", "的", "在", "与", "和", "被", "可能", "显著", "强", "这",
             "该", "其", "它", "他们", "蛋白", "基因", "复合物", "分子", "通路", "过程",
             "表型", "细胞", "受体", "激酶", "转录因子", "酶", "调节", "调控", "影响"}
ZONE_WORDS = {"膜外", "膜上", "跨膜", "胞外", "胞内", "胞质", "核内", "细胞核"}
LIST_HEAD_RE = re.compile(
    r"^(蛋白质?|基因|复合物|家族|转录因子|受体|激酶|酶|蛋白复合物)\s*[:：]\s*(.+)$")
LIST_TYPE = {"蛋白": "protein", "蛋白质": "protein", "基因": "gene",
             "复合物": "complex", "家族": "family", "转录因子": "protein",
             "受体": "protein", "激酶": "protein", "酶": "protein",
             "蛋白复合物": "complex"}
METRIC_WORDS = ("表达量", "显著性", "时间点")


def _strip_lead_zone(s: str):
    for w, z in (("膜外", "extracellular"), ("胞外", "extracellular"),
                 ("膜上", "membrane"), ("胞内", "intracellular"),
                 ("胞质", "intracellular"), ("核内", "nucleus"),
                 ("细胞核", "nucleus")):
        if s.startswith(w) and len(s) > len(w):
            return s[len(w):].strip(), z
    if s.startswith("跨膜") and (len(s) == 2 or s[2].isascii()):
        return s[2:].strip(), "membrane"
    return s, None


def _split_operands(phrase: str):
    parts = re.split(r"[、]|\s+and\s+", phrase or "")
    return [p.strip() for p in parts if p.strip()]


def _clean_operand(phrase: str):
    s = (phrase or "").strip()
    s = LEAD_CONN_RE.sub("", s).strip()
    s = LEAD_MODAL_RE.sub("", s).strip()
    s, zone = _strip_lead_zone(s)
    prev = None
    while prev != s:
        prev = s
        s = TRAIL_STRIP_RE.sub("", s).strip()
    s = s.strip(" \t\"'“”()（）[]【】").strip()
    return s, zone


def _ok_operand(s: str) -> bool:
    return (bool(s) and s not in STOPWORDS and s not in ZONE_WORDS
            and len(s) <= 40 and not s.startswith(("图", "Figure")))


def split_clauses(line: str) -> list:
    out = []
    for sent in CLAUSE_SPLIT_RE.split(line):
        for piece in CONJ_SPLIT_RE.split(sent):
            piece = piece.strip()
            if piece:
                out.append(piece)
    return out


def _parse_clause(c: str):
    """One clause -> {type, verb, lhs, rhs, passive}; lhs/rhs are phrase lists."""
    text = c.strip()
    search = LEAD_CONN_RE.sub("", text).strip()
    search = LEAD_MODAL_RE.sub("", search).strip() or search

    m = ARROW_RE.match(search)
    if m and not re.search(r"\s(?:is|are|was|were)\s", search):
        tag = (m.group("tag") or "").strip().lower()
        etype = TAG_TYPE.get(tag)
        if etype is not None or not tag:
            return {"type": etype or "activation", "verb": tag or "->",
                    "lhs": _split_operands(m.group("left")),
                    "rhs": _split_operands(m.group("right")), "passive": False}

    m = EN_PASSIVE_RE.match(search)
    if m:
        part = m.group("part").lower()
        return {"type": EN_PART_TYPE[part], "verb": part,
                "lhs": _split_operands(m.group("obj")),
                "rhs": _split_operands(m.group("subj")), "passive": True}

    m = EN_ACTIVE_RE.match(search)
    if m:
        verb = m.group("verb").lower()
        return {"type": EN_VERBS[verb], "verb": verb,
                "lhs": _split_operands(m.group("left")),
                "rhs": _split_operands(m.group("right")), "passive": False}

    if "被" in search:
        left, rest = search.split("被", 1)
        mv = re.search(VERB_ALT, rest)
        if mv:
            verb = mv.group(0)
            subj = rest[:mv.start()].strip()
            return {"type": dict(VERBS)[verb], "verb": verb,
                    "lhs": _split_operands(left), "rhs": _split_operands(subj),
                    "passive": True}

    mv = re.search(VERB_ALT, search)
    if mv:
        verb = mv.group(0)
        left = search[:mv.start()].strip()
        right = search[mv.end():].strip()
        etype = dict(VERBS)[verb]
        if not right and etype == "binding" and re.search(r"[与和]", left):
            parts = re.split(r"[与和]", left, maxsplit=1)
            return {"type": etype, "verb": verb,
                    "lhs": _split_operands(parts[0]),
                    "rhs": _split_operands(parts[1]), "passive": False}
        return {"type": etype, "verb": verb,
                "lhs": _split_operands(left), "rhs": _split_operands(right),
                "passive": False}
    return None


def _parse_metric_line(ln: str):
    """Metric declarations: old space form plus list form '表达量 A=1、B=2'."""
    found = []
    found += [(m, l, v) for m, l, v in re.findall(
        r"(表达量|显著性|时间点)\s*([A-Za-z0-9\-β]+)\s*=\s*([0-9.]+h?)", ln)]
    found += [(m, l, v) for l, m, v in re.findall(
        r"(?<![0-9.=])([A-Za-z][A-Za-z0-9\-β]*)\s*(表达量|显著性|时间点)\s*=\s*([0-9.]+h?)", ln)]
    subject = re.match(r"^([A-Za-z][A-Za-z0-9\-β]*)", ln)
    if subject:
        found += [(metric, subject.group(1), val) for metric, val in re.findall(
            r"(表达量|显著性|时间点)\s*=\s*([0-9.]+h?)", ln)]
    m = re.match(r"^(表达量|显著性|时间点)\s*[:：]?\s+(.*)$", ln.strip())
    if m:
        metric = m.group(1)
        for item in re.split(r"[、，,;；]", m.group(2)):
            it = re.match(r"^\s*([A-Za-z][A-Za-z0-9\-β]*)\s*=\s*([0-9.]+h?)\s*$", item)
            if it:
                found.append((metric, it.group(1), it.group(2)))
    out, seen = [], set()
    for metric, label, val in found:
        key = (metric, label, val)
        if key in seen:
            continue
        seen.add(key)
        out.append((metric, label, val))
    return out


def is_substantive_line(ln: str) -> bool:
    s = ln.strip()
    if not s:
        return False
    if re.search(VERB_ALT, s):
        return True
    if re.search(r"\b(?:%s)\b" % EN_VERB_ALT, s, re.I):
        return True
    if "->" in s or "→" in s or "=>" in s:
        return True
    if LIST_HEAD_RE.match(s):
        return True
    if re.search(r"(表达量|显著性|时间点|编码)", s):
        return True
    return len(re.findall(r"[A-Za-z][A-Za-z0-9\-β/]*", s)) >= 2


def parse_material(text: str) -> dict:
    lines = text.splitlines()
    title, title_line = "", 0
    for i, ln in enumerate(lines, 1):
        if ln.strip().startswith(("图", "Figure")):
            title, title_line = ln.strip(), i
            break
    spec = {"title": title, "entities": [], "edges": [], "compartments": [],
            "encodings": {}, "missing": [], "aliases": {}, "alias_sources": {},
            "lines": lines, "metric_sources": {}, "encoding_source": {},
            "compartment_conflicts": []}

    # 别名：p53=TP53，保留来源行，不能只做字符串替换。
    for i, ln in enumerate(lines, 1):
        for a, b in re.findall(r"([A-Za-z0-9\-]+)\s*=\s*([A-Za-z0-9\-]+)", ln):
            if a != b and ("别名" in ln or "又名" in ln or "同义" in ln):
                spec["aliases"][a] = b
                spec["alias_sources"][a] = {"line": i, "quote": ln[:120]}

    zone_order = [z for z, _ in ZONE_RE]
    comp = "intracellular"
    comp_source = {"line": 0, "quote": "默认 intracellular", "inherited": True}
    by_label = {}

    def add_entity(label: str, line_no: int, quote: str, zone: str | None = None,
                   zone_src: dict | None = None):
        label = label.strip()
        if not label or label in ("图",):
            return None
        original = label
        label = spec["aliases"].get(label, label)
        key = label.lower()
        if key in by_label:
            e = by_label[key]
            # Update an existing entity when a later explicit zone mentions it.
            # A receptor at the extracellular face is still a membrane protein;
            # "胞内 EGFR" later is a signalling context, not a second location.
            if zone:
                history = e.setdefault("compartment_history", [])
                if not history or history[-1]["zone"] != zone:
                    history.append({"zone": zone, "line": line_no, "quote": quote[:120]})
                e.setdefault("compartment_candidates", [])
                if zone not in e["compartment_candidates"]:
                    e["compartment_candidates"].append(zone)
                if _is_receptor(label):
                    if "membrane" in e["compartment_candidates"]:
                        new_zone = "membrane"
                    elif zone == "extracellular" and ("结合" in quote or "受体" in label or "跨膜" in label):
                        new_zone = "membrane"
                    else:
                        new_zone = zone
                else:
                    new_zone = zone
                if new_zone != e["compartment"] or zone_src:
                    e["compartment"] = new_zone
                    e["compartment_source"] = (dict(zone_src) if zone_src
                                               else {"line": line_no, "quote": quote[:120],
                                                     "inherited": False})
            return e
        sp, core = species_of(label)
        etype, basis = detect_type(core, lines[line_no - 1] if line_no <= len(lines) else "")
        if etype == "undetermined" and core != label:
            etype, basis = detect_type(label, lines[line_no - 1] if line_no <= len(lines) else "")
        assigned = zone or comp
        if _is_receptor(label) and zone == "extracellular":
            assigned = "membrane"
        e = {"id": f"{etype}-{len(spec['entities'])+1}", "label": label, "core": core,
             "species": sp, "type": etype, "italic": etype == "gene",
             "type_basis": basis, "compartment": assigned,
             "compartment_candidates": [zone] if zone else [],
             "compartment_history": ([{"zone": zone, "line": line_no, "quote": quote[:120]}]
                                     if zone else []),
             "compartment_source": (dict(zone_src) if zone_src
                                    else {**comp_source, "inherited": True}),
             "source": {"line": line_no, "quote": quote[:120]}}
        if original != label:
            e["alias_of"] = original
        if etype == "undetermined":
            spec["missing"].append({"field": f"entity_type:{label}",
                                    "reason": f"未判定基因/蛋白：{basis}",
                                    "certainty": "undetermined"})
        spec["entities"].append(e)
        by_label[key] = e
        return e

    for i, ln in enumerate(lines, 1):
        # encodings: whole line, before clause splitting
        for phrase in re.findall(r"编码[:：]([^。;；]+)", ln):
            for item in re.split(r"[；;]", phrase):
                if "=" in item:
                    k, v = item.split("=", 1)
                    k = k.strip()
                    k = ENCODING_KEYS.get(k, k)
                    spec["encodings"][k] = v.strip()
                    spec["encoding_source"][k] = {"line": i, "quote": ln[:120]}

        for metric, label, val in _parse_metric_line(ln):
            v = val if metric == "时间点" else float(val)
            spec.setdefault("metrics", {}).setdefault(label, {})[metric] = v
            spec["metric_sources"].setdefault(label, {})[metric] = {"line": i, "quote": ln[:120]}

        # declarative entity lists: 蛋白：EGFR、AKT、PTEN、MYC
        lm = LIST_HEAD_RE.match(ln.strip())
        if lm:
            etype = LIST_TYPE.get(lm.group(1), "undetermined")
            for item in re.split(r"[、,，]", lm.group(2)):
                item = item.strip()
                if not item or not _ok_operand(item):
                    continue
                e = add_entity(item, i, ln, None, None)
                if e and e["type"] == "undetermined" and etype != "undetermined":
                    e["type"] = etype
                    e["italic"] = etype == "gene"
                    e["type_basis"] = f"列表声明“{lm.group(1)}”"
                if e and e["type"] != "undetermined":
                    # drop the "undetermined" note if the list type resolved it
                    spec["missing"] = [m for m in spec["missing"]
                                       if m.get("field") != f"entity_type:{e['label']}"]

        evidence = ("inferred" if any(w in ln for w in ("可能", "推测", "提示")) else
                    "strong" if any(w in ln for w in ("显著", "强")) else "direct")
        cur_subject = None
        for c in split_clauses(ln):
            parsed = _parse_clause(c)
            if not parsed:
                continue

            def _prep(phrases):
                out = []
                for ph in phrases:
                    s, z = _clean_operand(ph)
                    if _ok_operand(s):
                        out.append((s, z))
                return out

            lhs = _prep(parsed["lhs"])
            rhs = _prep(parsed["rhs"])
            clause_zone = next((z for _, z in (lhs + rhs) if z), None) or _zone_of(c)
            if clause_zone:
                comp = clause_zone
                comp_source = {"line": i, "quote": c[:120], "inherited": False}
            zone_src = {"line": i, "quote": c[:120], "inherited": False}

            ents_l, ents_r = [], []
            if not lhs and cur_subject:
                e = by_label.get(cur_subject.lower())
                if e:
                    ents_l = [e]
            for s, z in lhs:
                e = add_entity(s, i, c, z or clause_zone,
                               zone_src if (z or clause_zone) else None)
                if e:
                    ents_l.append(e)
            for s, z in rhs:
                e = add_entity(s, i, c, z or clause_zone,
                               zone_src if (z or clause_zone) else None)
                if e:
                    ents_r.append(e)

            if ents_l:
                cur_subject = ents_l[0]["label"]
            if not ents_l or not ents_r:
                continue
            srcs, dsts = (ents_r, ents_l) if parsed["passive"] else (ents_l, ents_r)
            for ea in srcs:
                for eb in dsts:
                    spec["edges"].append({
                        "id": f"edge-{len(spec['edges'])+1}", "from": ea["id"], "to": eb["id"],
                        "type": parsed["type"], "verb": parsed["verb"], "evidence": evidence,
                        "label": {"phosphorylation": "P", "ubiquitination": "Ub",
                                  "binding": "结合", "recruitment": "募集",
                                  "transport": "转运"}.get(parsed["type"], parsed["verb"]),
                        "source": {"line": i, "quote": c[:120]}})

    # A likely transmembrane receptor with explicit extracellular and
    # intracellular locations is a real conflict, not a silent update.
    for e in spec["entities"]:
        zones = set(e.get("compartment_candidates") or [])
        if _is_receptor(e["label"]) and "跨膜" in e["label"] and {"extracellular", "intracellular"} <= zones:
            spec["compartment_conflicts"].append({
                "entity": e["id"], "label": e["label"], "zones": sorted(zones),
                "reason": "跨膜受体同时出现膜外与胞内定位"})
            spec["missing"].append({
                "field": f"compartment_conflict:{e['label']}",
                "reason": "跨膜受体同时出现膜外与胞内定位，未静默选定"})

    seen = {z for e in spec["entities"] for z in [e["compartment"]]}
    spec["compartments"] = [z for z in zone_order if z in seen] or ["intracellular"]
    spec["layout"] = layout(spec)
    spec["encodings"] = build_encodings(spec)
    # Every rendered encoding (including derived colour/width) needs a source.
    for key in spec["encodings"]:
        if key in spec["encoding_source"]:
            continue
        src = None
        if key in ("color", "size", "significance", "time"):
            for metrics in (spec.get("metric_sources") or {}).values():
                for metric, msrc in metrics.items():
                    if metric in ("表达量", "显著性", "时间点"):
                        src = msrc
                        break
                if src:
                    break
        elif key == "width" and spec["edges"]:
            src = spec["edges"][0].get("source")
        if src:
            spec["encoding_source"][key] = {"line": src.get("line"), "quote": src.get("quote"),
                                            "derived_from": "metric" if key != "width" else "edge"}

    # v4: material -> spec coverage (reverse audit of source_verbatim).
    claimed = set()
    for e in spec["entities"]:
        if (e.get("source") or {}).get("line"):
            claimed.add(int(e["source"]["line"]))
        cs = e.get("compartment_source") or {}
        if cs.get("line"):
            claimed.add(int(cs["line"]))
    for ed in spec["edges"]:
        if (ed.get("source") or {}).get("line"):
            claimed.add(int(ed["source"]["line"]))
    for _, ms in (spec.get("metric_sources") or {}).items():
        for _, s in ms.items():
            if s.get("line"):
                claimed.add(int(s["line"]))
    for _, s in (spec.get("encoding_source") or {}).items():
        if s.get("line"):
            claimed.add(int(s["line"]))
    for _, s in (spec.get("alias_sources") or {}).items():
        if s.get("line"):
            claimed.add(int(s["line"]))
    if title_line:
        claimed.add(title_line)
    uncovered = []
    for i, ln in enumerate(lines, 1):
        if ln.strip() and i not in claimed and is_substantive_line(ln):
            uncovered.append({"line": i, "text": ln.strip()[:120]})
    unclaimed = [i for i, ln in enumerate(lines, 1)
                 if ln.strip() and i not in claimed
                 and i not in {u["line"] for u in uncovered}]
    spec["coverage"] = {"lines_total": len(lines), "title_line": title_line,
                        "claimed_lines": sorted(claimed), "uncovered": uncovered,
                        "ignored_lines": unclaimed}
    for u in uncovered:
        spec["missing"].append({
            "field": f"material_line_uncovered:L{u['line']}",
            "reason": "该行含关系词或实体但未被任何实体/边/数值/编码来源引用",
            "certainty": "undetermined"})
    if spec["entities"] and not spec["edges"]:
        spec["missing"].append({"field": "relations",
                                "reason": "材料未声明可解析的关系动词",
                                "certainty": "undetermined"})

    spec["caption"] = caption(spec)
    return spec


def layout(spec: dict) -> dict:
    ids = [e["id"] for e in spec["entities"]]
    adj = defaultdict(list)
    for ed in spec["edges"]:
        adj[ed["from"]].append((ed["to"], ed["id"]))

    # 1) DFS 找回边（反馈环），回边不参与分层
    color, back = {}, set()
    order = []

    def dfs(v):
        color[v] = 1
        for w, eid in adj[v]:
            if color.get(w, 0) == 1:
                back.add(eid)
            elif color.get(w, 0) == 0:
                dfs(w)
        color[v] = 2
        order.append(v)

    for v in ids:
        if color.get(v, 0) == 0:
            dfs(v)

    # 2) 去回边后做最长路径分层
    indeg = {v: 0 for v in ids}
    dag = defaultdict(list)
    for ed in spec["edges"]:
        if ed["id"] in back:
            continue
        dag[ed["from"]].append(ed["to"])
        indeg[ed["to"]] += 1
    level = {v: 0 for v in ids}
    queue = [v for v in ids if indeg[v] == 0]
    while queue:
        v = queue.pop(0)
        for w in dag[v]:
            level[w] = max(level[w], level[v] + 1)
            indeg[w] -= 1
            if indeg[w] == 0:
                queue.append(w)

    # 3) Tarjan SCC（报告用，证明环被识别）
    index, low, on, stack, comps = {}, {}, set(), [], []
    counter = [0]

    def strong(v):
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        for w, _ in adj[v]:
            if w not in index:
                strong(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            comps.append(comp)

    for v in ids:
        if v not in index:
            strong(v)

    # 4) 环上节点放到相邻层：同一 SCC 的层级压到该分量最小值
    comp_of = {v: i for i, c in enumerate(comps) for v in c}
    for comp in comps:
        if 1 < len(comp) <= 3:  # 短环放同层相邻；长反馈环保留上下游顺序，靠回边绕行
            lo = min(level[v] for v in comp)
            for v in comp:
                level[v] = lo
            for v in comp:
                level[v] = lo
    return {"levels": level, "components": comps, "feedback_edges": sorted(back),
            "n_levels": (max(level.values()) + 1) if level else 1}


def build_encodings(spec: dict) -> dict:
    metrics = spec.get("metrics") or {}
    values = [v.get("表达量") for v in metrics.values() if v.get("表达量") is not None]
    out = {}
    if values:
        lo, hi = min(values), max(values)
        out["color"] = {"by": "表达量", "min": lo, "max": hi,
                        "map": {k: round((v["表达量"] - lo) / (hi - lo or 1), 3)
                                for k, v in metrics.items() if v.get("表达量") is not None}}
        out["size"] = {"by": "表达量", "min": lo, "max": hi,
                       "map": {k: round((v["表达量"] - lo) / (hi - lo or 1), 3)
                               for k, v in metrics.items() if v.get("表达量") is not None}}
    sig = {k: v.get("显著性") for k, v in metrics.items() if v.get("显著性") is not None}
    if sig:
        def stars(p):
            return "***" if p < 0.001 else "**" if p < 0.01 else "*" if p < 0.05 else ""
        out["significance"] = {"by": "显著性", "map": {k: stars(v) for k, v in sig.items()},
                               "width": {k: 1.8 + 1.4 * len(stars(v)) for k, v in sig.items()}}
    tp = {k: v.get("时间点") for k, v in metrics.items() if v.get("时间点") is not None}
    if tp:
        out["time"] = {"by": "时间点", "groups": tp}
    ev = sorted({e["evidence"] for e in spec["edges"]})
    if len(ev) > 1:
        out["width"] = {"by": "证据强度", "values": ev,
                        "scale": {v: EVIDENCE_WIDTH.get(v, 2.2) for v in ev}}
    return out


def caption(spec: dict) -> str:
    no = re.match(r"^(图\s*\d+|Figure\s*\d+)", spec["title"])
    prefix = (no.group(1) + "  ") if no else ""
    names = {"extracellular": "膜外", "membrane": "膜上", "intracellular": "胞内", "nucleus": "核内"}
    comps = "/".join(names.get(z, z) for z in spec["compartments"])
    return f"{prefix}机制示意（区室：{comps}；实体 {len(spec['entities'])} 个，关系 {len(spec['edges'])} 条）"


VALID_ZONES = {"extracellular", "membrane", "intracellular", "nucleus"}
VALID_TYPES = {"gene", "protein", "complex", "family", "process", "undetermined"}


def spec_from_structured(case: dict) -> dict:
    """Build a spec from case.json entities/relations/metrics (no text parse).

    Sources are marked provenance="structured" unless the input gives a real
    line+quote; nothing is invented.
    """
    spec = {"title": str(case.get("title") or case.get("case_id") or ""),
            "entities": [], "edges": [], "compartments": [], "encodings": {},
            "missing": [], "aliases": {}, "alias_sources": {}, "lines": [],
            "metric_sources": {}, "encoding_source": {}, "compartment_conflicts": [],
            "metrics": {}}
    refs: dict[str, dict] = {}
    for i, item in enumerate(case.get("entities") or []):
        if isinstance(item, str):
            item = {"label": item}
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or item.get("name") or item.get("id") or f"entity-{i + 1}")
        sp, core = species_of(label)
        etype = str(item.get("type") or "undetermined")
        if etype not in VALID_TYPES:
            etype = "undetermined"
        zone = str(item.get("compartment") or "intracellular")
        if zone not in VALID_ZONES:
            spec["missing"].append({
                "field": f"entity_compartment:{label}",
                "reason": f"未识别的区室 {zone!r}，按 intracellular 处理",
                "certainty": "undetermined"})
            zone = "intracellular"
        src = item.get("source") if isinstance(item.get("source"), dict) else {
            "provenance": "structured"}
        e = {"id": str(item.get("id") or f"{etype}-{i + 1}"), "label": label,
             "core": core or label, "species": sp, "type": etype,
             "italic": etype == "gene",
             "type_basis": str(item.get("type_basis") or "结构化输入"),
             "compartment": zone, "compartment_candidates": [zone],
             "compartment_history": [],
             "compartment_source": {"provenance": "structured"},
             "source": src}
        spec["entities"].append(e)
        refs[e["id"]] = e
        refs[e["label"]] = e
        refs[e["core"]] = e

    edge_types = {v for _, v in VERBS}
    for i, rel in enumerate(case.get("relations") or case.get("edges") or []):
        if not isinstance(rel, dict):
            spec["missing"].append({"field": f"relation:{i}",
                                    "reason": "relations 项不是对象",
                                    "certainty": "undetermined"})
            continue
        a = refs.get(str(rel.get("from") or rel.get("source") or rel.get("a") or ""))
        b = refs.get(str(rel.get("to") or rel.get("target") or rel.get("b") or ""))
        if not a or not b:
            spec["missing"].append({"field": f"relation:{i}",
                                    "reason": "from/to 未匹配到已声明实体",
                                    "certainty": "undetermined"})
            continue
        etype = str(rel.get("type") or "activation")
        if etype not in edge_types:
            spec["missing"].append({"field": f"relation_type:{i}",
                                    "reason": f"未知关系类型 {etype!r}",
                                    "certainty": "undetermined"})
            continue
        evidence = str(rel.get("evidence") or "direct")
        if evidence not in {"inferred", "direct", "strong"}:
            evidence = "direct"
        src = rel.get("source") if isinstance(rel.get("source"), dict) else {
            "provenance": "structured"}
        spec["edges"].append({
            "id": str(rel.get("id") or f"edge-{len(spec['edges']) + 1}"),
            "from": a["id"], "to": b["id"], "type": etype,
            "verb": rel.get("verb"),
            "evidence": evidence,
            "label": str(rel.get("label") or {"phosphorylation": "P",
                                              "ubiquitination": "Ub",
                                              "binding": "结合",
                                              "recruitment": "募集",
                                              "transport": "转运"}.get(etype, etype)),
            "source": src})

    raw_metrics = case.get("metrics") or {}
    metric_items: list[tuple[str, str, object]] = []
    if isinstance(raw_metrics, dict):
        for label, mv in raw_metrics.items():
            if isinstance(mv, dict):
                for metric, value in mv.items():
                    metric_items.append((str(label), str(metric), value))
            else:
                metric_items.append((str(label), "表达量", mv))
    elif isinstance(raw_metrics, list):
        for it in raw_metrics:
            if isinstance(it, dict):
                metric_items.append((str(it.get("entity") or it.get("label") or ""),
                                     str(it.get("metric") or "表达量"),
                                     it.get("value")))
    for label, metric, value in metric_items:
        e = refs.get(label)
        key = (e.get("core") if e else None) or label
        if metric == "时间点":
            value = str(value)
        else:
            try:
                value = float(value)
            except (TypeError, ValueError):
                spec["missing"].append({"field": f"metric:{label}:{metric}",
                                        "reason": f"非数值 {value!r}",
                                        "certainty": "undetermined"})
                continue
        spec["metrics"].setdefault(key, {})[metric] = value
        spec["metric_sources"].setdefault(key, {})[metric] = {
            "provenance": "structured"}

    seen = {e["compartment"] for e in spec["entities"]}
    spec["compartments"] = [z for z, _ in ZONE_RE if z in seen] or ["intracellular"]
    spec["layout"] = layout(spec)
    spec["encodings"] = build_encodings(spec)
    for k in spec["encodings"]:
        spec["encoding_source"].setdefault(k, {"provenance": "structured"})
    spec["caption"] = caption(spec)
    return spec


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return parse_material(fh.read())


if __name__ == "__main__":
    import sys
    spec = load(sys.argv[1])
    print(json.dumps({"entities": len(spec["entities"]), "edges": len(spec["edges"]),
                      "levels": spec["layout"]["n_levels"],
                      "feedback": len(spec["layout"]["feedback_edges"]),
                      "encodings": list(spec["encodings"])}, ensure_ascii=False))
