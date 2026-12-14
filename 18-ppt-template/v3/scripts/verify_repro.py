#!/usr/bin/env python3
"""Compare two independent export manifests for reproducibility."""
from __future__ import annotations
import json


def compare(a: dict, b: dict) -> dict:
    checks = {}
    for key in ("pdf", "png"):
        av = a.get("sha256", {}).get(key)
        bv = b.get("sha256", {}).get(key)
        ok = bool(av) and av == bv
        checks[key] = {"status": "PASS" if ok else "FAIL", "run1": av, "run2": bv}
    pages_ok = a.get("pdf_pages") == b.get("pdf_pages") and a.get("png_pages") == b.get("png_pages")
    checks["pages"] = {"status": "PASS" if pages_ok else "FAIL",
                       "run1": [a.get("pdf_pages"), a.get("png_pages")],
                       "run2": [b.get("pdf_pages"), b.get("png_pages")]}
    return {"status": "PASS" if all(x["status"] == "PASS" for x in checks.values()) else "FAIL",
            "checks": checks}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--run1", required=True)
    ap.add_argument("--run2", required=True)
    ap.add_argument("--out", default="")
    x = ap.parse_args()
    a = json.loads(open(x.run1, encoding="utf-8").read())
    b = json.loads(open(x.run2, encoding="utf-8").read())
    r = compare(a, b)
    text = json.dumps(r, ensure_ascii=False, indent=1)
    if x.out:
        open(x.out, "w", encoding="utf-8").write(text)
    print(json.dumps({"status": r["status"],
                      **{k: v["status"] for k, v in r["checks"].items()}}, ensure_ascii=False))
    return 0 if r["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
