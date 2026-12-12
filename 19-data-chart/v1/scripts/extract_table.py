#!/usr/bin/env python3
"""L1：CSV/JSON 源表 → dataset.json，逐格记来源与缺失。"""
from __future__ import annotations
import hashlib, json, os, re, sys
from ingest import read_table

MISSING = {"", "na", "n/a", "nan", "null", "-", "—"}


def sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()





WORD_N = {"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10}


def parse_n(case: dict) -> list[dict]:
    cap = case.get("caption", "")
    found = []
    for m in re.finditer(r"n\s*=\s*(\d+)", cap, re.I):
        found.append({"value": int(m.group(1)), "scope": "caption", "raw": m.group(0),
                      "source": {"file": "caption", "locator": f"char:{m.start()}"},
                      "confidence": 0.9})
    for w, v in WORD_N.items():
        m = re.search(rf"\b{w}\b\s*(?:mice|samples|replicates|subjects)", cap, re.I)
        if m:
            found.append({"value": v, "scope": "caption", "raw": m.group(0),
                          "source": {"file": "caption", "locator": f"char:{m.start()}"},
                          "confidence": 0.8})
    if not found:
        found.append({"value": None, "scope": "undetermined", "raw": "",
                      "source": {"file": "caption", "locator": ""}, "confidence": 0.0,
                      "reason": "图注与源表均未给出 n"})
    return found


def extract(case: dict, base: str) -> dict:
    tables, missing = [], []
    for t in case["tables"]:
        path = os.path.join(base, t["path"])
        head, body, ingest_meta = read_table(path, {**t, "path": t["path"]})
        if ingest_meta.get("status") != "ok":
            tables.append({"name": t["name"], "path": t["path"], "sha256": sha(path),
                           "columns": [], "rows": [], "ingest": ingest_meta})
            missing.append({"table": t["name"], "row_id": None, "field": None, "cell": None,
                            "reason": ingest_meta.get("reason", "table_unavailable"),
                            "confidence": 0.0,
                            "needs_manual_review": bool(ingest_meta.get("needs_manual_review"))})
            continue
        cols = {c["name"]: c for c in t.get("columns", [])}
        out_rows = []
        for i, row in enumerate(body, start=2):
            vals, raws = {}, {}
            for j, name in enumerate(head):
                raw = row[j] if j < len(row) else ""
                if raw is None:
                    merged = ingest_meta.get("merged_fill", [])
                    if f"{i},{j + 1}" in merged:
                        vals[name] = None
                        raws[name] = None
                        continue
                    missing.append({"table": t["name"], "row_id": f"{t['name']}:r{i:04d}",
                                    "field": name, "cell": f"{name}{i}", "reason": "源表为空/NA",
                                    "confidence": 0.0})
                    vals[name] = None
                    continue
                raw = str(raw).strip()
                spec = cols.get(name, {})
                if raw.lower() in MISSING:
                    vals[name] = None
                    missing.append({"table": t["name"], "row_id": f"{t['name']}:r{i:04d}",
                                    "field": name, "cell": f"{name}{i}", "reason": "源表为空/NA",
                                    "confidence": 0.0})
                    continue
                try:
                    raw_v = float(raw.replace(",", ""))
                except ValueError:
                    raw_v = raw
                factor = spec.get("factor", 1)
                vals[name] = raw_v * factor if isinstance(raw_v, float) and factor != 1 else raw_v
                raws[name] = raw_v
            out_rows.append({"row_id": f"{t['name']}:r{i:04d}", "values": vals,
                             "raw_values": raws,
                             "source": {"file": t["path"], "row": i}})
        tables.append({"name": t["name"], "path": t["path"], "sha256": sha(path),
                       "ingest": ingest_meta,
                       "columns": [{"name": h, "raw_unit": cols.get(h, {}).get("raw_unit", ""),
                                    "plot_unit": cols.get(h, {}).get("plot_unit", ""),
                                    "factor": cols.get(h, {}).get("factor", 1),
                                    "role": cols.get(h, {}).get("role", "value")} for h in head],
                       "rows": out_rows})
    nvals = parse_n(case)
    if all(x.get("value") is None for x in nvals):
        for t in tables:
            col = next((c for c in t["columns"] if c.get("role") == "n"), None)
            if not col:
                continue
            v = next((r["values"].get(col["name"]) for r in t["rows"]
                      if isinstance(r["values"].get(col["name"]), (int, float))), None)
            if v is not None:
                nvals = [{"value": int(v), "scope": "table", "raw": str(v),
                          "source": {"file": t["path"], "locator": col["name"]},
                          "confidence": 0.85}]
                break
    status = "ok"
    if any(t.get("ingest", {}).get("status") != "ok" for t in tables) or missing:
        status = "partial"
    return {"case_id": case["case_id"], "tables": tables, "missing": missing,
            "n_values": nvals, "status": status}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case")
    ap.add_argument("--base", default=".")
    ap.add_argument("--out", default="dataset.json")
    a = ap.parse_args()
    case = json.load(open(a.case, encoding="utf-8"))
    d = extract(case, a.base)
    json.dump(d, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps({"tables": len(d["tables"]), "rows": sum(len(t["rows"]) for t in d["tables"]),
                      "missing": len(d["missing"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
