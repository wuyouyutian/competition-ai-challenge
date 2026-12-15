#!/usr/bin/env python3
"""L1：格式探测、源材料树、稳定 locator、死约束。"""
from __future__ import annotations
import hashlib, json, os, re, sys
from textutil import split_sentences, stable_id
from data_intake import load_tables, load_constraints

CAPTION = re.compile(r"^(Figure|Fig\.?|Table|图|表)\s*([0-9]+[A-Za-z]?)(?!\s*(?:显示|表明|结果|提示|shows?|indicates?|summari[sz]e))[.:：、]?\s*(.*)$", re.I)
HEAD = re.compile(r"^(#{1,4})\s+(.+)$")


def probe(path: str) -> dict:
    with open(path, "rb") as f:
        head = f.read(8)
    ext = os.path.splitext(path)[1].lower()
    if head.startswith(b"%PDF") or ext == ".pdf":
        fmt = "pdf"
    elif head.startswith(b"PK") and ext in (".xlsx", ".docx"):
        fmt = "zip-office"
    elif ext in (".md", ".markdown"):
        fmt = "markdown"
    elif ext == ".json":
        fmt = "json"
    else:
        fmt = "text"
    return {"format": fmt, "ext": ext, "magic": head[:4].hex()}


def read_source(path: str) -> str:
    p = probe(path)
    if p["format"] == "pdf":
        from pypdf import PdfReader
        return "\n".join((pg.extract_text() or "") for pg in PdfReader(path).pages)
    return open(path, encoding="utf-8-sig", errors="replace").read()


def sha(path: str) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def parse_document(text: str) -> dict:
    lines = text.splitlines()
    sections, cur = [], {"section_id": "sec:0", "title": "正文", "level": 0, "paragraphs": []}
    buf = []

    def flush_para():
        nonlocal buf
        raw = " ".join(x.strip() for x in buf if x.strip()).strip()
        buf = []
        if not raw:
            return
        pid = f"p{len(cur['paragraphs'])}"
        sents = split_sentences(raw)
        locs = [f"{cur['section_id']}:{pid}:s{i}" for i in range(len(sents))]
        cur["paragraphs"].append({"para_id": pid, "text": raw, "sentences": sents,
                                  "sentence_locators": locs,
                                  "is_caption": bool(CAPTION.match(raw))})

    for line in lines:
        m = HEAD.match(line.strip())
        if m:
            flush_para()
            if cur["paragraphs"]:
                sections.append(cur)
            title = m.group(2).strip()
            sid = f"sec:{len(sections)}"
            cur = {"section_id": sid, "title": title, "level": len(m.group(1)), "paragraphs": []}
            continue
        if not line.strip():
            flush_para()
        elif CAPTION.match(line.strip()):
            flush_para()
            buf.append(line.strip())
            flush_para()
        else:
            buf.append(line)
    flush_para()
    if cur["paragraphs"]:
        sections.append(cur)
    if not sections:
        sections = [cur]
    figures = []
    for sec in sections:
        for para in sec["paragraphs"]:
            m = CAPTION.match(para["text"])
            if m:
                label = f"{m.group(1)} {m.group(2)}"
                figures.append({"figure_id": f"fig:{m.group(2)}", "label": label,
                                "caption": para["text"], "section_id": sec["section_id"],
                                "locator": para["sentence_locators"][0] if para["sentence_locators"] else para["para_id"],
                                "object_type": "table" if m.group(1).lower().startswith("表") or m.group(1).lower() == "table" else "figure"})
    n_paras = sum(len(s["paragraphs"]) for s in sections)
    n_sents = sum(len(p["sentences"]) for s in sections for p in s["paragraphs"])
    return {"sections": sections, "figures": figures,
            "stats": {"sections": len(sections), "paragraphs": n_paras, "sentences": n_sents,
                      "figures": len(figures)}}


def run(case_path: str, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    case = json.load(open(case_path, encoding="utf-8"))
    base = os.path.dirname(os.path.abspath(case_path))
    src = os.path.join(base, case["source"])
    text = read_source(src)
    doc = parse_document(text)
    tables = load_tables(case, base)
    sid = stable_id("src", text, case["case_id"])
    source_index = {"doc_id": sid, "case_id": case["case_id"], "path": case["source"],
                    "sha256": sha(src), "format": probe(src)["format"],
                    "language": case.get("language", "zh"), "tables": tables, **doc}
    constraints = load_constraints(case, base)
    constraints["case_id"] = case["case_id"]
    constraints["audience_source"] = "case:audience"
    json.dump(source_index, open(os.path.join(outdir, "source_index.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    json.dump(constraints, open(os.path.join(outdir, "constraints.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    return {"case_id": case["case_id"], "format": source_index["format"],
            "sections": doc["stats"]["sections"], "paragraphs": doc["stats"]["paragraphs"],
            "sentences": doc["stats"]["sentences"], "figures": doc["stats"]["figures"],
            "sha256": source_index["sha256"][:12],
            "tables": len(tables),
            "table_errors": sum(len(t.get("errors", [])) for t in tables),
            "constraints_uncertainty": len(constraints.get("uncertainty", []))}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case_json"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(json.dumps(run(a.case_json, a.out), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
