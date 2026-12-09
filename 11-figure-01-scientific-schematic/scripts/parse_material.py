#!/usr/bin/env python3
"""Turn source material into spec.json — the single place where numbers and labels live.

Reads a work order (free text), a manuscript caption, or a data table, and decides
which of the three figure families it is. Nothing is invented: every entity, relation
and metric records the line it came from, and anything that cannot be found is listed
under ``missing`` instead of being filled in by a guess.

Usage:
    python parse_material.py --material workorder.txt -o spec.json [--width-mm 180] [--dpi 300]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------- vocabularies

# Relation verbs, grouped by the arrow they produce. Order matters: the first match wins,
# so "招募并激活" must be tried before "招募".
REL_VERBS = [
    ("inhibits", r"抑制|阻断|阻碍|下调|削弱|inhibit\w*|suppress\w*|block\w*|reduc\w*|attenuat\w*|antagoni\w*"),
    ("activates", r"激活|促进|诱导|上调|增强|招募并激活|招募|催化|驱动|结合并激活|"
                  r"activat\w*|promot\w*|induc\w*|enhanc\w*|driv\w*|stimulat\w*|upregulat\w*|stabili[sz]\w*"),
    ("contains", r"包含|包括|组成|由.+?构成|compos\w*|compris\w*|consist\w*|contain\w*"),
    ("converts", r"转化为|转换成|converts?\s+into|is\s+converted\s+to"),
    ("binds", r"结合|bind\w*|bound\s+to"),
]

# Words that usually end a Chinese noun phrase. Used to find entity candidates.
ZH_SUFFIX = ("受体", "通路", "因子", "蛋白", "酶", "细胞", "配体", "复合物",
             "结构", "激酶", "转录因子", "信号", "分子")

# Latin entity tokens: EGFR, PI3K, LRP5/6, GSK3beta, GSK3β, c-Myc, Cyclin D1, PIP2
# Three shapes cover nearly every protein / gene name in a caption:
#   EGFR, PI3K, LRP5/6      internal capital or digit
#   Frizzled, Axin, Wnt     capitalised word
#   beta-catenin            lowercase hyphenated
LATIN_TOKEN = re.compile(
    r"(?<![A-Za-z])(?:"
    r"[A-Z][A-Za-z0-9]*[A-Z0-9][A-Za-z0-9]*(?:[/\-][A-Za-z0-9]+)?"
    r"|[A-Z][a-z]{2,}\d*"
    r"|[a-z]{3,}-[a-z]{3,}"
    r"|c-[A-Z][a-z]+"
    r")(?![A-Za-z])"
)

# Tokens that look like entities but are not
STOP_TOKENS = {"Figure", "Fig", "Table", "The", "This", "These", "That", "Those",
               "A", "An", "In", "By", "At", "On", "For", "With", "And", "Or", "But",
               "Data", "Note", "Notes", "Both", "Each", "Such", "Which", "While",
               "N", "L", "P", "H", "D", "W", "S", "E", "C",
               "Accumulated", "Activated", "Phosphorylated", "Increased", "Reduced",
               "Wnt"}  # Wnt is picked up again by the dedicated rule below  # Wnt is re-added explicitly below

# A value only counts when it stands on its own: not the "3K" inside PI3K, and not a
# line number such as "3." — hence the lookbehind and the trailing guard.
METRIC_RE = re.compile(
    r"(?<![A-Za-z\d.])(?P<value>-?\d+(?:\.\d+)?)\s*"
    r"(?P<unit>wt%|at%|°C|℃|mV|V|μA\s*cm-?2|mA\s*cm-?2|A\s*cm-?2|MPa|GPa|kPa|"
    r"nm|μm|um|mm|cm|h|min|s|%|mM|μM|nM|mol)\b(?![A-Za-z])"
)

TYPE_HINTS = [
    ("pathway", r"通路|信号|pathway|signall?ing|cascade"),
    ("receptor", r"受体|receptor|Frizzled|EGFR|LRP"),
    ("complex", r"复合物|complex"),
    ("factor", r"因子|factor|ligand|配体|Wnt|EGF|R-spondin|cytokine"),
    ("enzyme", r"酶|kinase|ase\b|PI3K|PTEN|GSK|ZNRF|Axin|APC"),
    ("process", r"存活|增殖|凋亡|迁移|分化|phosphorylation|proliferation|survival|apoptosis"),
]


def die(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    raise SystemExit(2)


def read_text(path: Path) -> tuple[str, list[str]]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        die(f"cannot decode {path.name}")
    return text, text.splitlines()


def classify(path: Path, text: str) -> str:
    """Return chart / mechanism / relations."""
    if path.suffix.lower() in {".csv", ".tsv"}:
        return "chart"
    lines = [ln for ln in text.splitlines() if ln.strip()]
    # A table pasted into text: first line has >=3 comma or tab separated fields,
    # and the following lines keep the same field count.
    if len(lines) >= 2:
        sep = "," if lines[0].count(",") >= 2 else "\t" if lines[0].count("\t") >= 2 else None
        if sep:
            n = lines[0].count(sep)
            if all(ln.count(sep) == n for ln in lines[1:4]):
                return "chart"
    has_rel = any(re.search(p, text, re.I) for _, p in REL_VERBS)
    return "mechanism" if has_rel else "relations"


# Fragments that mean the window swallowed a verb or a measure word rather than a noun.
ZH_LEAD_JUNK = re.compile(
    r"^(?:的|了|并|和|与|使|被|对|在|向|从|由|经|通过|观察|研究|对象|为|该|其|此|"
    r"激活|促进|抑制|招募|结合|催化|生成|转化|定位|定位于|表达|包括|包含|由|可|能|"
    r"一|两|三|四|五|每|各)+"
)
ZH_VERB = re.compile(r"激活|促进|抑制|招募|结合|催化|生成|转化|定位|表达|包括|包含|存活|增殖|"
                     r"观察|研究|要求|需要|用于|位于")


def zh_candidates(line: str) -> list[str]:
    """Chinese noun-phrase candidates ending in a known suffix.

    The window is trimmed from the left until it stops swallowing verbs, then rejected
    outright if a verb or measure word survives — a fragment like "研究对象为表皮生长因子"
    is not an entity, it is a sentence.
    """
    out = []
    for suffix in ZH_SUFFIX:
        for m in re.finditer(rf"([\u4e00-\u9fa5A-Za-z0-9β\-]{{2,10}}{suffix})", line):
            cand = m.group(1)
            prev = None
            while prev != cand:
                prev = cand
                cand = ZH_LEAD_JUNK.sub("", cand)
            if len(cand) < 3 or len(cand) > 10:
                continue
            head = cand[: len(cand) - len(suffix)]
            if not head or ZH_VERB.search(head):
                continue
            out.append(cand)
    return out


def type_of(label: str) -> str:
    for name, pat in TYPE_HINTS:
        if re.search(pat, label, re.I):
            return name
    return "other"


META_LINE = re.compile(r"^\s*(?:工作单|要求|任务|说明|注|备注|格式|约束|Work\s*order|"
                       r"Requirements?|Notes?|Deliverables?)\s*[:：]")


def extract_entities(lines: list[str]) -> list[dict]:
    """Collect entity candidates with the first line they appear on.

    Latin tokens win over Chinese phrases when they sit next to each other: in
    "表皮生长因子受体 EGFR" the canonical label is EGFR and the Chinese phrase becomes
    an alternative, because that is what a reader will match against the source text.
    """
    seen: dict[str, dict] = {}
    order: list[str] = []

    for idx, line in enumerate(lines, start=1):
        if META_LINE.match(line):
            continue
        latin = [m.group(0) for m in LATIN_TOKEN.finditer(line)]
        latin = [re.sub(r"-(?:mediated|dependent|independent|induced|driven|specific|like)$", "", t)
                 for t in latin]
        latin = [t for t in latin if t not in STOP_TOKENS and len(t) >= 2]
        # "Cyclin D1" arrives as two tokens; the bare "D1" is a fragment of the first one.
        merged: list[str] = []
        for tok in latin:
            if merged and re.fullmatch(r"[A-Z]\d", tok) and \
               re.search(rf"{re.escape(merged[-1])}\s+{re.escape(tok)}", line):
                merged[-1] = f"{merged[-1]} {tok}"
            else:
                merged.append(tok)
        latin = merged
        zh = zh_candidates(line)

        # Wnt is filtered by STOP_TOKENS to keep sentence-initial words out; add it back
        # when it is followed by a ligand/receptor word, which is how it appears in captions.
        if re.search(r"\bWnt\b\s+(?:ligand|signal|pathway|proteins?)", line, re.I):
            latin.append("Wnt")
        for tok in latin:
            key = tok.lower()
            if key not in seen:
                seen[key] = {"label": tok, "source": f"L{idx}", "alts": set()}
                order.append(key)

        # When the line already names a Latin entity, a free-standing Chinese phrase on the
        # same line is almost always its description ("表皮生长因子受体 EGFR"), not a
        # separate node. Attach the ones that sit next to the token; drop the rest.
        for phrase in zh:
            attached = False
            for tok in latin:
                if re.search(rf"{re.escape(phrase)}[\s（(]{{0,3}}{re.escape(tok)}", line) or \
                   re.search(rf"{re.escape(tok)}[\s）)]{{0,3}}{re.escape(phrase)}", line):
                    seen[tok.lower()]["alts"].add(phrase)
                    attached = True
                    break
                # same noun phrase, Chinese part contains the latin token's meaning
            if attached:
                continue
            if latin:
                continue
            key = phrase.lower()
            if key not in seen:
                seen[key] = {"label": phrase, "source": f"L{idx}", "alts": set()}
                order.append(key)

    entities = []
    for i, key in enumerate(order, start=1):
        item = seen[key]
        entities.append({
            "id": f"e{i}",
            "label": item["label"],
            "type": type_of(item["label"]),
            "canonical": item["label"],
            "alternatives": sorted(item["alts"]),
            "source": item["source"],
        })
    return entities


def find_entity(entities: list[dict], token: str) -> dict | None:
    low = token.lower().strip()
    for e in entities:
        if e["label"].lower() == low:
            return e
        if low in [a.lower() for a in e.get("alternatives", [])]:
            return e
    # containment fallback: "β-catenin" vs "beta-catenin"
    norm = re.sub(r"[^a-z0-9]", "", low)
    for e in entities:
        if norm and norm == re.sub(r"[^a-z0-9]", "", e["label"].lower()):
            return e
    return None


def occurrences(entities: list[dict], line: str) -> list[tuple[int, dict]]:
    """Entity mentions in a line, ordered by position, longest label first."""
    hits: list[tuple[int, dict]] = []
    for e in entities:
        for name in [e["label"]] + e.get("alternatives", []):
            for m in re.finditer(re.escape(name), line, re.I):
                hits.append((m.start(), e))
    hits.sort(key=lambda x: (x[0], -len(x[1]["label"])))
    # drop overlapping shorter mentions inside a longer one
    out: list[tuple[int, dict]] = []
    for pos, e in hits:
        if any(pos >= p and pos < p + len(o["label"]) and e["id"] != o["id"] and o["label"].lower() in line[pos:pos + len(o["label"])].lower()
               for p, o in out):
            continue
        out.append((pos, e))
    return out


def extract_relations(lines: list[str], entities: list[dict]) -> list[dict]:
    relations = []
    seen = set()
    for idx, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        mentions = occurrences(entities, line)
        if len(mentions) < 2:
            continue
        verb_hits = []
        for rel, pat in REL_VERBS:
            for m in re.finditer(pat, line, re.I):
                verb_hits.append((m.start(), m.end(), rel))
        verb_hits.sort()
        # More than one verb in a line means the sentence has subordinate clauses; the
        # nearest-entity heuristic can then attach the wrong pair, so flag it rather than
        # present it as certain.
        low_conf = len({v[0] // 1 for v in verb_hits}) > 1 and len(verb_hits) > 1
        for vstart, vend, rel in verb_hits:
            left = [e for pos, e in mentions if pos < vstart]
            right = [e for pos, e in mentions if pos >= vend]
            if not left or not right:
                continue
            src, dst = left[-1], right[0]
            if src["id"] == dst["id"]:
                continue
            key = (src["id"], dst["id"], rel)
            if key in seen:
                continue
            seen.add(key)
            relations.append({
                "from": src["id"],
                "to": dst["id"],
                "rel": rel,
                "confidence": "low" if low_conf else "high",
                "direction_basis": f"L{idx}「{line.strip()[:60]}」",
                "source": f"L{idx}",
            })
    return relations


def extract_metrics(lines: list[str]) -> list[dict]:
    out = []
    for idx, line in enumerate(lines, start=1):
        for m in METRIC_RE.finditer(line):
            # the metric name is the nearest noun phrase before the number
            head = line[:m.start()]
            name = ""
            for suffix in ZH_SUFFIX + ("potential", "density", "hardness", "rate", "temperature",
                                       "strength", "current", "voltage", "size"):
                mm = re.search(rf"([\u4e00-\u9fa5A-Za-z\-]{{2,16}}{re.escape(suffix)})\s*$", head, re.I)
                if mm:
                    name = mm.group(1)
                    break
            out.append({
                "name": name or "(未命名指标)",
                "value": float(m.group("value")),
                "unit": m.group("unit").replace(" ", ""),
                "source": f"L{idx}",
            })
    return out


UNIT_TOKENS = ["wt%", "at%", "uA_cm2", "mA_cm2", "A_cm2", "μA_cm2", "mA_cm-2",
               "mV", "V", "MPa", "GPa", "kPa", "nm", "um", "mm", "cm", "h", "min",
               "s", "d", "%", "K", "M", "mM", "uM", "nM", "FPKM", "TPM", "rpm"]
UNIT_TAIL = re.compile(
    r"(?:\((?P<u>[^()]{1,18})\)|_(?P<u2>" + "|".join(re.escape(t) for t in UNIT_TOKENS) + r"))$")
QTY_WORDS = [
    ("电流密度", r"current[_ ]?density|电流密度"),
    ("电位", r"potential|电位"),
    ("硬度", r"hardness|硬度"),
    ("强度", r"strength|强度"),
    ("温度", r"temperature|温度"),
    ("浓度", r"concentration|浓度|content"),
    ("表达量", r"expression|表达量|fpkm|tpm"),
    ("速率", r"rate|速率"),
    ("尺寸", r"size|尺寸"),
]


def axis_from_header(header: list[str]) -> dict:
    """Work out axis titles from a table header.

    A header cell like ``current_density_uA_cm2`` or ``电流密度 (μA cm⁻²)`` carries both
    the quantity and the unit. When it carries neither, the axis still gets a title — a
    chart without one is not publishable — but the title says what is actually known, and
    the gap is recorded in ``missing`` rather than filled with an invented unit.
    """
    axis = {"x_title": "", "y_title": "", "y_unit": "", "unit_missing": False}
    data_cols = header[1:] if len(header) > 1 else []

    # x axis: a column of time/condition labels
    if data_cols and all(re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*(?:h|min|s|d|%)?\s*", c) for c in data_cols):
        unit = ""
        for c in data_cols:
            m = re.search(r"(h|min|s|d|%)", c)
            if m:
                unit = m.group(1)
                break
        axis["x_title"] = f"时间 ({unit})" if unit else "时间"
    first = header[0].strip() if header else ""
    if first:
        low = first.lower()
        m = re.match(r"(time|时间|t)_?(h|min|s|d)?$", low)
        if m:
            axis["x_title"] = f"时间 ({m.group(2)})" if m.group(2) else "时间"
        elif re.fullmatch(r"\s*(treatment|group|condition|sample|处理|组别)\s*", low):
            axis["x_title"] = "处理组"
        else:
            axis["x_title"] = first.replace("_", " ")
    # x axis: a row of numeric/time labels
    if data_cols and all(re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*(?:h|min|s|d|%)?\s*", c) for c in data_cols):
        unit = ""
        for c in data_cols:
            mm = re.search(r"(h|min|s|d|%)", c)
            if mm:
                unit = mm.group(1)
                break
        axis["x_title"] = f"时间 ({unit})" if unit else "时间"

    # y axis: quantity name + unit from the header's own name, if it has one
    label = ""
    for name, pat in QTY_WORDS:
        for cell in data_cols + [first]:
            if re.search(pat, cell, re.I):
                label = name
                break
        if label:
            break
    unit = ""
    for cell in data_cols:
        m = UNIT_TAIL.search(cell)
        if m:
            unit = (m.group("u") or m.group("u2") or "").replace("_", " ").strip()
            unit = unit.replace("uA", "μA").replace("um", "μm").replace("uM", "μM")
            break
    if label:
        axis["y_title"] = f"{label} ({unit})" if unit else label
        axis["y_unit"] = unit
    else:
        axis["y_title"] = "测量值"
        axis["unit_missing"] = True
    return axis


def parse_table(path: Path) -> tuple[list[str], list[dict], list[list[str]]]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    dialect = "\t" if path.suffix.lower() == ".tsv" else ","
    rows = list(csv.reader(text.splitlines(), delimiter=dialect))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        return [], [], rows
    header = [c.strip() for c in rows[0]]

    # Two columns means x-value pairs, not a group x category matrix: that is a line
    # chart over a continuous axis, and drawing it as grouped bars would be wrong.
    if len(header) == 2:
        xs, ys = [], []
        for row in rows[1:]:
            if len(row) < 2:
                continue
            try:
                ys.append(float(row[1]))
                xs.append(row[0].strip())
            except ValueError:
                continue
        if xs and len(xs) == len(ys):
            return xs, [{"name": header[1], "values": ys, "chart_kind": "line"}], rows

    categories = header[1:]
    series = []
    for row in rows[1:]:
        name = row[0].strip()
        vals = []
        for cell in row[1:]:
            try:
                vals.append(float(cell))
            except (TypeError, ValueError):
                vals.append(None)
        if name and all(v is not None for v in vals):
            series.append({"name": name, "values": vals})
    return categories, series, rows


PALETTE = ["#4C78A8", "#F58518", "#54A24B", "#E45756",
           "#72B7B2", "#EECA3B", "#B279A2", "#9D755D"]


def build_spec(path: Path, width_mm: float, dpi: int) -> dict:
    text, lines = read_text(path) if path.suffix.lower() not in {".csv", ".tsv"} else ("", [])
    ftype = classify(path, text if text else path.read_text(encoding="utf-8-sig", errors="replace"))

    spec = {
        "figure_type": ftype,
        "title": "",
        "lang": "zh" if text and re.search(r"[\u4e00-\u9fa5]", text) else "en",
        "canvas": {"width_mm": width_mm, "dpi": dpi},
        "entities": [],
        "relations": [],
        "metrics": [],
        "categories": [],
        "series": [],
        "legend_by_category": {},
        "legend_by_series": {},
        "axis": {},
        "caption": "",
        "missing": [],
        "notes": [],
    }

    if ftype == "chart":
        categories, series, rows = parse_table(path)
        if not categories or not series:
            spec["missing"].append("表格里没有可直接绘制的数值列")
            return spec
        spec["categories"] = categories
        spec["series"] = series
        spec["legend_by_category"] = {c: PALETTE[i % len(PALETTE)] for i, c in enumerate(categories)}
        spec["legend_by_series"] = {s["name"]: PALETTE[i % len(PALETTE)] for i, s in enumerate(series)}
        header = rows[0] if rows else []
        spec["axis"] = axis_from_header(header)
        spec["title"] = spec["axis"].get("y_title") or path.stem.replace("_", " ")
        if spec["axis"].get("unit_missing"):
            spec["missing"].append("表头未给出 Y 轴量名与单位，轴标题只能写中性的「测量值」")
        n = len(categories)
        src = path.name
        if series and series[0].get("chart_kind") == "line":
            spec["caption"] = (f"图 1  {spec['axis']['y_title']} 随 "
                               f"{spec['axis']['x_title']} 的变化（{n} 个时间点，数据来源：{src}）")
        else:
            spec["caption"] = (f"图 1  {spec['axis']['y_title']} 在 {n} 个处理组间的分布"
                               f"（数据来源：{src}）")
        spec["notes"].append(f"表头：{', '.join(header)}")
        return spec

    # text material: title from the first non-empty line
    first = next((ln.strip() for ln in lines if ln.strip()), "")
    spec["title"] = re.sub(r"^(工作单|任务|说明)[：:]\s*", "", first)[:60] or path.stem

    entities = extract_entities(lines)
    relations = extract_relations(lines, entities)
    metrics = extract_metrics(lines)

    if not entities:
        spec["missing"].append("材料里没有识别到任何实体")
        return spec

    # relations that reference an entity we did not register are impossible by construction,
    # but a mechanism figure without relations is just a list: say so.
    if ftype == "mechanism" and not relations:
        spec["missing"].append("材料含关系词，但未能确定任何一对实体间的方向")
        ftype = "relations"
        spec["figure_type"] = "relations"

    spec["entities"] = entities
    spec["relations"] = relations
    spec["metrics"] = metrics

    # Caption states what the figure shows and which lines it came from. It repeats no
    # numbers that are not already in the spec, so it cannot drift from the drawing.
    if relations:
        used = []
        for r in relations:
            src = r.get("source", "")
            if src.startswith("L") and src not in used:
                used.append(src)
        span = f"{used[0]}–{used[-1]}" if len(used) > 1 else (used[0] if used else "")
        chain = " / ".join(e["label"] for e in entities[:4])
        spec["caption"] = f"图 1  {chain} 等 {len(entities)} 个实体的关系示意（依据：{path.name} {span}）"
    else:
        spec["caption"] = f"图 1  {len(entities)} 个实体的关系示意（依据：{path.name}）"

    low = [r for r in relations if r.get("confidence") == "low"]
    if low:
        spec["notes"].append(f"{len(low)} 条关系出自含多个从句的句子，方向需人工确认")
    unknown = [r for r in relations if r["rel"] == "unknown"]
    if unknown:
        spec["notes"].append(f"{len(unknown)} 条关系不在词表内，标为 unknown")

    # flag entities that only appear once and never in a relation, as a soft hint
    used = {r["from"] for r in relations} | {r["to"] for r in relations}
    singles = [e["label"] for e in entities if e["id"] not in used]
    if singles:
        spec["notes"].append(f"以下实体未参与任何关系：{', '.join(singles[:5])}")
    return spec


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--material", type=Path, required=True)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--width-mm", type=float, default=180.0)
    ap.add_argument("--dpi", type=int, default=300)
    args = ap.parse_args()

    if not args.material.exists():
        die(f"material not found: {args.material}")

    spec = build_spec(args.material, args.width_mm, args.dpi)
    spec["source"] = {
        "name": args.material.name,
        "sha256": hashlib.sha256(args.material.read_bytes()).hexdigest(),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"spec: {spec['figure_type']} | 实体 {len(spec['entities'])} | "
          f"关系 {len(spec['relations'])} | 指标 {len(spec['metrics'])} | "
          f"类别 {len(spec['categories'])} | 缺 {len(spec['missing'])} -> {args.output}")


if __name__ == "__main__":
    main()
