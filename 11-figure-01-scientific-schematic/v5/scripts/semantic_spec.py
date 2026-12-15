#!/usr/bin/env python3
"""B 层：把候选抽取结果规范化为可核验的语义对象。

这里不做布局，也不改材料文本。它只回答四件事：
1. 每个实体/关系/单元格对应哪一段原文；
2. 实体类型是否有原文证据（没有证据就是 unknown，不贴“基因/蛋白”标签）；
3. 关系方向是否符合原句的主语/宾语（被动句反向）；
4. containment / parallel 是否形成组，而不是普通边。
"""
from __future__ import annotations

import re
from typing import Any

from source_document import SourceDocument, SourceSpan

NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?$")
PARSER_ARTIFACT_RE = re.compile(
    r"^(?:by|of|in|on|at|to|for|with|from|as|and|or)\s+", re.I)

# 只认后缀/显式类型词；不根据“字母大写”猜基因。
TYPE_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("gene", ("基因", "gene")),
    ("protein", ("蛋白", "protein", "酶", "kinase", "受体", "receptor", "因子", "factor")),
    ("cell", ("细胞", "cell")),
    ("compound", ("化合物", "compound", "药物", "drug", "抑制剂", "inhibitor")),
    ("process", ("通路", "pathway", "过程", "process", "反应", "处理", "分离",
                 "检测", "分析", "制备", "提取", "纯化", "培养", "测序")),
]


def is_parser_artifact(label: str) -> bool:
    """句子片段（by PTEN / of EGFR）不是实体；静默丢弃，不记成材料缺失。"""
    return bool(PARSER_ARTIFACT_RE.match((label or "").strip()))


def infer_entity_type(label: str, line_text: str) -> tuple[str, str | None, int | None]:
    """返回 (type, type_word, line 内起点)。类型词必须出现在原文行里。

    支持两种来源写法：
    - 类型词是标签后缀：`EGFR pathway`、`Wnt 信号通路`、`表皮生长因子`；
    - 类型词紧跟在标签后：`EGFR 蛋白`、`PTEN protein`。
    仅凭大写字母不产生类型。
    """
    low_label = (label or "").lower()
    low_line = (line_text or "").lower()
    label_pos = low_line.find(low_label) if low_label else -1
    for value, words in TYPE_RULES:
        for word in words:
            w = word.lower()
            # 1) 标签后缀
            if low_label.endswith(w) and w in low_line:
                start = low_line.rfind(w)
                return value, word, start
            # 2) 标签后紧跟类型词（允许空格/括号）
            if label_pos >= 0:
                tail = low_line[label_pos + len(low_label):]
                tail_lstrip = tail.lstrip(" \t（(：:")
                if tail_lstrip.startswith(w):
                    offset = len(tail) - len(tail_lstrip)
                    return value, word, label_pos + len(low_label) + offset
    return "unknown", None, None


def _span_at(doc: SourceDocument, line_no: int, start: int, quote: str) -> dict[str, Any] | None:
    if start is None or start < 0 or not quote:
        return None
    line_text = doc.line(line_no)
    if line_text[start:start + len(quote)] != quote:
        return None
    span = SourceSpan(
        doc=doc.doc_id, line=line_no, char_start=start, char_end=start + len(quote),
        quote=quote, sha256=doc.sha256,
        span_id=f"{doc.doc_id}:L{line_no}:{start}-{start + len(quote)}",
    )
    out = span.to_dict()
    out["span_valid"] = True
    return out


def _warn(spec: dict, field: str, reason: str, *, kind: str = "semantic") -> None:
    key = "parser_warnings" if kind == "parser" else "semantic_warnings"
    spec.setdefault(key, []).append({"field": field, "reason": reason})


def _attach_source(doc: SourceDocument, source: dict, line_no: int, quote: str,
                   spec: dict, field: str) -> dict:
    span = doc.span(line_no, quote)
    out = dict(source or {})
    if span is None:
        out.update({"span_id": None, "char_start": None, "char_end": None,
                    "span_valid": False})
        _warn(spec, field, f"引文无法在 L{line_no} 精确定位：{quote[:40]}")
    else:
        out.update(span.to_dict())
        out["span_valid"] = True
    return out


def normalize_entities(entities: list[dict], doc: SourceDocument, spec: dict) -> list[dict]:
    for e in entities:
        src = e.get("source") or {}
        line_no = int(src.get("line") or 0)
        quote = src.get("quote") or ""
        source = _attach_source(doc, src, line_no, quote, spec, f"entity:{e['label']}")
        e["source"] = source
        line_text = doc.line(line_no)
        typ, word, start = infer_entity_type(e["label"], line_text)
        e["type"] = typ
        if typ == "unknown":
            e["type_evidence"] = None
        else:
            type_span = _span_at(doc, line_no, start, word or "")
            e["type_evidence"] = {
                "value": typ,
                "word": word,
                "source": type_span,
                "reason": f"原文类型词「{word}」",
            }
    return entities


def _positions(text: str, entity: dict) -> list[int]:
    labels = [entity.get("label", "")] + list(entity.get("alias") or [])
    positions = []
    for label in labels:
        if not label:
            continue
        idx = text.find(label)
        if idx >= 0:
            positions.append(idx)
    return positions


def _relation_direction(rel: dict, entities: dict[str, dict]) -> dict[str, Any]:
    """判断 from→to 是否符合原句；返回 forward/reverse/unverified 和依据。"""
    quote = (rel.get("source") or {}).get("quote") or ""
    from_e = entities.get(rel.get("from"))
    to_e = entities.get(rel.get("to"))
    if not quote or not from_e or not to_e:
        return {"direction": "unverified", "basis": "缺少端点或引文"}
    fp = _positions(quote, from_e)
    tp = _positions(quote, to_e)
    if not fp or not tp:
        return {"direction": "unverified", "basis": "引文中找不到端点名称"}
    fpos, tpos = min(fp), min(tp)
    verb = (rel.get("verb") or "").strip()
    low = quote.lower()
    verb_pos = low.find(verb.lower()) if verb else -1

    arrow = min([p for p in (quote.find("→"), quote.find("->"), quote.find("—>")) if p >= 0],
                default=-1)
    if arrow >= 0:
        if fpos < arrow < tpos:
            return {"direction": "forward", "basis": "箭头方向：from 在箭头前、to 在箭头后"}
        if tpos < arrow < fpos:
            return {"direction": "reverse", "basis": "箭头方向与 from/to 相反"}

    # 英文被动：to is <verb> by from
    by_pos = low.find(" by ")
    if by_pos >= 0 and tpos < by_pos < fpos and verb_pos < by_pos:
        return {"direction": "forward", "basis": "英文被动句：to 在 by 前、from 在 by 后"}

    # 中文被动：to 被 from <verb>
    bei_pos = quote.find("被")
    if bei_pos >= 0 and tpos < bei_pos < fpos and verb_pos > bei_pos:
        return {"direction": "forward", "basis": "中文被动句：to 在“被”前、from 在“被”后"}

    if verb_pos >= 0:
        if fpos < verb_pos < tpos:
            return {"direction": "forward", "basis": "主动句：from 在动词前、to 在动词后"}
        if tpos < verb_pos < fpos:
            return {"direction": "reverse", "basis": "主动句的 from/to 与语序相反"}

    return {"direction": "unverified", "basis": "未匹配到主动/被动/箭头语序"}


def normalize_relations(relations: list[dict], entities: list[dict], doc: SourceDocument,
                        spec: dict) -> list[dict]:
    by_id = {e["id"]: e for e in entities}
    for r in relations:
        src = r.get("source") or {}
        line_no = int(src.get("line") or 0)
        quote = src.get("quote") or ""
        r["source"] = _attach_source(doc, src, line_no, quote, spec, f"relation:{r['id']}")
        checked = _relation_direction(r, by_id)
        r["direction"] = checked["direction"]
        r["direction_basis"] = checked["basis"]
        r["family"] = r.get("type")
        if checked["direction"] != "forward":
            _warn(spec, f"relation:{r['id']}",
                  f"关系方向未确认（{checked['direction']}）：{checked['basis']}；引文：{quote[:60]}")
    return relations


def build_groups(relations: list[dict]) -> list[dict]:
    """containment / membership 变成组；关系本身保留，供溯源与图例使用。"""
    groups: list[dict] = []
    for kind, group_kind in (("containment", "containment"), ("membership", "parallel")):
        by_container: dict[str, list[dict]] = {}
        for r in relations:
            if r.get("family") == kind:
                by_container.setdefault(r["from"], []).append(r)
        for container, rs in by_container.items():
            members = []
            for r in rs:
                if r["to"] not in members:
                    members.append(r["to"])
            first = rs[0]
            groups.append({
                "id": f"G{len(groups) + 1}",
                "kind": group_kind,
                "container": container,
                "members": members,
                "relation_ids": [r["id"] for r in rs],
                "source": dict(first.get("source") or {}),
            })
    return groups


def _field_bounds(line_text: str, delimiter: str) -> list[tuple[int, int]]:
    """返回一行中每个 CSV/TSV 字段的 [start,end)；用于把单元格绑到正确的列。"""
    bounds: list[tuple[int, int]] = []
    start = 0
    quoted = False
    i = 0
    while i < len(line_text):
        ch = line_text[i]
        if ch == '"':
            quoted = not quoted
        elif ch == delimiter and not quoted:
            bounds.append((start, i))
            start = i + 1
        i += 1
    bounds.append((start, len(line_text)))
    return bounds


def attach_table_cells(spec: dict, doc: SourceDocument) -> list[dict]:
    """把每一行每一列变成带 row/column/unit/span 的单元格对象。"""
    table = ((spec.get("data") or {}).get("table") or {})
    rows = table.get("rows") or []
    columns = table.get("columns") or []
    units = table.get("units") or {}
    line_map = table.get("line_map") or []
    header_line = int(table.get("header_line") or 1)
    header_text = doc.line(header_line)
    column_sources: dict[str, dict | None] = {}
    unit_sources: dict[str, dict | None] = {}
    for column in columns:
        cspan = doc.span(header_line, column) if column and column in header_text else None
        column_sources[column] = cspan.to_dict() if cspan else None
        if column_sources[column]:
            column_sources[column]["span_valid"] = True
        unit = units.get(column, "")
        uspan = doc.span(header_line, unit) if unit and unit in header_text else None
        unit_sources[column] = uspan.to_dict() if uspan else None
        if unit_sources[column]:
            unit_sources[column]["span_valid"] = True
    table["header_source"] = doc.span(header_line, header_text).to_dict() if header_text else None
    if table["header_source"]:
        table["header_source"]["span_valid"] = True
    spec.setdefault("data", {})["axis_sources"] = {
        "header": table["header_source"],
        "columns": column_sources,
        "units": unit_sources,
    }
    cells: list[dict] = []
    occurrences: dict[tuple[int, int, str], int] = {}
    delimiter = table.get("delimiter") or ","
    for ri, row in enumerate(rows):
        line_no = line_map[ri] if ri < len(line_map) else 0
        bounds = _field_bounds(doc.line(line_no), delimiter) if line_no else []
        for ci, cell in enumerate(row):
            if cell is None or str(cell) == "":
                continue
            text = str(cell)
            field_start, field_end = bounds[ci] if ci < len(bounds) else (0, len(doc.line(line_no)))
            key = (line_no, ci, text)
            occ = occurrences.get(key, 0)
            occurrences[key] = occ + 1
            span = doc.span_in_range(line_no, text, field_start, field_end,
                                     occurrence=occ) if line_no else None
            source = span.to_dict() if span else None
            if source:
                source["span_valid"] = True
            column = columns[ci] if ci < len(columns) else f"col{ci + 1}"
            cells.append({
                "row": ri,
                "column": column,
                "value": text,
                "numeric": bool(NUM_RE.fullmatch(text)),
                "unit": units.get(column, ""),
                "unit_source": unit_sources.get(column),
                "column_source": column_sources.get(column),
                "source": source,
            })
            if source is None:
                _warn(spec, f"cell:{ri + 1}:{column}",
                      f"单元格无法在 L{line_no} 精确定位：{text}")
    if "data" not in spec:
        spec["data"] = {}
    spec["data"]["cells"] = cells
    table["cells"] = cells
    return cells


def attach_text_sources(spec: dict, doc: SourceDocument) -> None:
    """标题/图注的来源单独记录；生成式图注只用行范围，不伪造 quote。"""
    title = (spec.get("figure") or {}).get("title") or ""
    if title:
        span = doc.span_any(title)
        spec["figure"]["title_source"] = span.to_dict() if span else None
    lines: list[int] = []
    for e in spec.get("entities", []):
        if e.get("source", {}).get("line"):
            lines.append(int(e["source"]["line"]))
    for r in spec.get("relations", []):
        if r.get("source", {}).get("line"):
            lines.append(int(r["source"]["line"]))
    table = ((spec.get("data") or {}).get("table") or {})
    for ln in table.get("line_map") or []:
        if ln:
            lines.append(int(ln))
    if lines:
        spec["caption_source"] = doc.line_range(min(lines), max(lines))
        spec["caption_source"]["generated"] = True


def finalize(spec: dict, doc: SourceDocument, entities: list[dict] | None = None,
             relations: list[dict] | None = None) -> dict:
    spec["semantic_schema"] = "2.0"
    spec["source_document"] = doc.to_dict()
    spec.setdefault("parser_warnings", [])
    spec.setdefault("semantic_warnings", [])
    if entities is not None:
        spec["entities"] = entities
    if relations is not None:
        spec["relations"] = relations
    attach_text_sources(spec, doc)
    return spec
