#!/usr/bin/env python3
"""Create refs.bib from a JSON reference list.

Usage:
    python make_bib.py refs.json -o work/refs.bib

refs.json: [{"key":"wei2022micro","type":"article","author":"Wei L, Qin W",
             "title":"...","journal":"Corrosion Science","year":2022,
             "volume":"206","pages":"110525","doi":"..."}]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

FIELDS = ["author", "title", "journal", "booktitle", "year", "volume", "number", "pages", "doi", "publisher", "note"]


def clean(value: object) -> str:
    return str(value).replace("{", "").replace("}", "").strip()


_INITIALS = re.compile(r"^[A-Z]\.?([A-Z]\.?)*$")


def _is_initials(token: str) -> bool:
    return bool(_INITIALS.match(token.strip()))


def _name_with_initials(part: str) -> bool:
    """“Wang Y” / “Qin W.” 这种“姓 + 缩写”的写法。"""
    toks = part.split()
    return len(toks) >= 2 and _is_initials(toks[-1])


def _to_bib_name(part: str) -> str:
    """把 “Wang Y” 转成 BibTeX 认的 “Wang, Y”。"""
    toks = part.split()
    if len(toks) >= 2 and _is_initials(toks[-1]):
        return toks[0] + ", " + " ".join(toks[1:])
    return part


def normalize_authors(value: object) -> str:
    """把常见的作者写法规范成 BibTeX 的 “A and B and others”。

    BibTeX 用 and 分隔作者、用逗号分隔“姓, 名”。把
    “Wang Y, Wang D, Li Y, et al.” 原样塞进 author 字段会让 bibtex 报
    “Too many commas in name 1”，条目直接排不出来。
    """
    s = clean(value)
    if not s:
        return s
    if " and " in s:                      # 已经是 BibTeX 写法
        return s
    parts = [p.strip() for p in s.split(",") if p.strip()]
    if len(parts) <= 2 and not any(p.lower().rstrip(".") == "et al" for p in parts):
        # “Last, First” 或单个名字：保持原样
        if not all(_name_with_initials(p) for p in parts):
            return ", ".join(parts)
    names = []
    for part in parts:
        low = part.lower().rstrip(".").strip()
        if low in ("et al", "others", "等"):
            names.append("others")
        else:
            names.append(_to_bib_name(part))
    return " and ".join(names)


CSL_FIELDS = {"container-title": "journal", "issued": "year", "type": "type",
              "DOI": "doi", "page": "pages", "volume": "volume", "issue": "number",
              "publisher": "publisher"}


def _csl_year(value) -> str:
    if isinstance(value, dict):
        parts = value.get("date-parts") or []
        if parts and parts[0]:
            return str(parts[0][0])
    if isinstance(value, list) and value:
        return str(value[0])
    return str(value or "")


def _csl_authors(value) -> str:
    if isinstance(value, list):
        names = []
        for a in value:
            if isinstance(a, dict):
                fam = a.get("family") or a.get("literal") or ""
                giv = a.get("given") or ""
                names.append((fam + " " + giv).strip() if fam else giv)
            elif isinstance(a, str):
                names.append(a)
        return ", ".join(n for n in names if n)
    return str(value or "")


def normalize_refs(obj) -> list[dict]:
    """把各种参考文献 JSON 写法归一成带 key 的条目列表。

    支持：顶层列表 / {"refs"|"references"|"items"|...: [...]} /
    {key: {字段...}} 字典 / CSL-JSON（id + author[] + issued）。
    归一化失败时返回空列表，由调用方报错而不是写一个空 .bib。
    """
    if isinstance(obj, dict):
        for key in ("references", "refs", "items", "entries", "bibliography", "data"):
            if isinstance(obj.get(key), list):
                obj = obj[key]
                break
        else:
            # 字典形式：{key: {...}}
            if obj and all(isinstance(v, dict) for v in obj.values()):
                obj = [dict(v, key=v.get("key") or k) for k, v in obj.items()]
            elif isinstance(obj.get("reference"), list):
                obj = obj["reference"]
            else:
                obj = []
    out = []
    for ref in obj or []:
        if not isinstance(ref, dict):
            continue
        item = {k: v for k, v in ref.items() if k not in ("id", "author", "issued")}
        for src, dst in CSL_FIELDS.items():
            if src in ref and dst not in item:
                item[dst] = ref[src]
        if "issued" in ref:
            item["year"] = _csl_year(ref["issued"])
        if ref.get("author"):
            item["author"] = _csl_authors(ref["author"])
        item["key"] = str(ref.get("key") or ref.get("id") or ref.get("citation-key") or "").strip()
        if item.get("type") in ("article-journal", "journal-article"):
            item["type"] = "article"
        elif item.get("type") in ("paper-conference", "proceedings-article"):
            item["type"] = "inproceedings"
        out.append(item)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    args = ap.parse_args()

    refs = normalize_refs(json.loads(args.input.read_text(encoding="utf-8")))
    entries = []
    for ref in refs:
        key = clean(ref.get("key", ""))
        if not key:
            continue
        typ = clean(ref.get("type", "misc")) or "misc"
        lines = [f"@{typ}{{{key},"]
        for field in FIELDS:
            if ref.get(field):
                val = normalize_authors(ref[field]) if field == "author" else clean(ref[field])
                lines.append(f"  {field} = {{{val}}},")
        lines[-1] = lines[-1].rstrip(",")
        lines.append("}")
        entries.append("\n".join(lines))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    if not entries:
        # 不写空 .bib：空文件会让 bibtex 报 "didn't find a database entry"，
        # 却看不出是输入格式没认出来。直接失败，由调用方如实报 partial。
        args.output.write_text("", encoding="utf-8")
        print("ERROR: 参考文献 JSON 没有可用条目（需要 key/id 字段，或 refs/references 列表）",
              file=sys.stderr)
        raise SystemExit(2)
    args.output.write_text("\n\n".join(entries) + "\n", encoding="utf-8")
    print(f"BibTeX -> {args.output} ({len(entries)} entries)")


if __name__ == "__main__":
    main()
