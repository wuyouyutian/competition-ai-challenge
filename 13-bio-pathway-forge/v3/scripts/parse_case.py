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


def parse_material(text: str) -> dict:
    lines = text.splitlines()
    title = next((ln.strip() for ln in lines if ln.strip().startswith(("图", "Figure"))), "")
    spec = {"title": title, "entities": [], "edges": [], "compartments": [], "encodings": {},
            "missing": [], "aliases": {}, "alias_sources": {}, "lines": lines,
            "metric_sources": {}, "encoding_source": {}, "compartment_conflicts": []}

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
        low = ln.lower()
        line_zone = _zone_of(ln)
        if line_zone:
            comp = line_zone
            comp_source = {"line": i, "quote": ln[:120], "inherited": False}
        for phrase in re.findall(r"编码[:：]([^。;；]+)", ln):
            for item in re.split(r"[；;]", phrase):
                if "=" in item:
                    k, v = item.split("=", 1)
                    k = k.strip()
                    k = ENCODING_KEYS.get(k, k)
                    spec["encodings"][k] = v.strip()
                    spec["encoding_source"][k] = {"line": i, "quote": ln[:120]}
        found = re.findall(r"(表达量|显著性|时间点)\s*([A-Za-z0-9\-β]+)\s*=\s*([0-9.]+h?)", ln)
        found += [(m, l, v) for l, m, v in re.findall(
            r"(?<![0-9.=])([A-Za-z][A-Za-z0-9\-β]*)\s*(表达量|显著性|时间点)\s*=\s*([0-9.]+h?)", ln)]
        subject = re.match(r"^([A-Za-z][A-Za-z0-9\-β]*)", ln)
        if subject:
            for metric, val in re.findall(r"(表达量|显著性|时间点)\s*=\s*([0-9.]+h?)", ln):
                found.append((metric, subject.group(1), val))
        for metric, label, val in found:
            v = val if metric == "时间点" else float(val)
            spec.setdefault("metrics", {}).setdefault(label, {})[metric] = v
            spec["metric_sources"].setdefault(label, {})[metric] = {"line": i, "quote": ln[:120]}
        for m in REL_RE.finditer(ln):
            left, verb, right = m.group(1), m.group(2), m.group(3)
            if left in ("图", "编码"):
                continue
            for a in split_entities(left):
                ea = add_entity(a, i, ln, line_zone, comp_source if line_zone else None)
                for b in split_entities(right):
                    eb = add_entity(b, i, ln, line_zone, comp_source if line_zone else None)
                    if not ea or not eb:
                        continue
                    etype = dict(VERBS)[verb]
                    evidence = ("inferred" if any(w in ln for w in ("可能", "推测", "提示")) else
                                "strong" if any(w in ln for w in ("显著", "强")) else "direct")
                    spec["edges"].append({
                        "id": f"edge-{len(spec['edges'])+1}", "from": ea["id"], "to": eb["id"],
                        "type": etype, "verb": verb, "evidence": evidence,
                        "label": {"phosphorylation": "P", "ubiquitination": "Ub",
                                  "binding": "结合", "recruitment": "募集",
                                  "transport": "转运"}.get(etype, verb),
                        "source": {"line": i, "quote": ln[:120]}})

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
