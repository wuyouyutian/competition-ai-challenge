#!/usr/bin/env python3
"""L4/L5 验收：页数、预算、哈希、placeholder、soffice 打开。"""
from __future__ import annotations
import json, os, subprocess, sys, tempfile
from pypdf import PdfReader

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
CASES = ("lab_10min", "defense_15min", "review_8min")


def run(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True)


def main() -> int:
    base = tempfile.mkdtemp(prefix="l45-")
    run([sys.executable, os.path.join(SCRIPTS, "run_l3.py"), "--out", base])
    tpl = os.path.join(base, "template.pptx")
    run([sys.executable, os.path.join(SCRIPTS, "make_template.py"), tpl])
    rows = []
    for c in CASES:
        d = os.path.join(base, c)
        r1, r2 = os.path.join(d, "run1"), os.path.join(d, "run2")
        for r in (r1, r2):
            run([sys.executable, os.path.join(SCRIPTS, "l4_planner.py"), c,
                 "--units", os.path.join(d, "units.json"), "--audience", os.path.join(d, "audience.json"),
                 "--constraints", os.path.join(d, "constraints.json"), "--ledger", os.path.join(d, "cut_ledger.json"),
                 "--out", r])
        s1 = json.load(open(os.path.join(r1, "storyboard.json"), encoding="utf-8"))
        s2 = json.load(open(os.path.join(r2, "storyboard.json"), encoding="utf-8"))
        deck = os.path.join(r1, "deck.pptx")
        run([sys.executable, os.path.join(SCRIPTS, "build_deck.py"), "--storyboard", os.path.join(r1, "storyboard.json"),
             "--template", tpl, "--out", deck, "--meta", os.path.join(r1, "deck_meta.json")])
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", r1, deck],
                       check=True, capture_output=True, timeout=180)
        pdf = os.path.join(r1, "deck.pdf")
        total_pages = s1["page_count"]
        main_pages = [p for p in s1["pages"] if not p.get("is_appendix") and p.get("page_role") != "appendix"]
        appendix_pages = [p for p in s1["pages"] if p.get("is_appendix") or p.get("page_role") == "appendix"]
        pdf_pages = len(PdfReader(pdf).pages) if os.path.exists(pdf) else 0
        meta = json.load(open(os.path.join(r1, "deck_meta.json"), encoding="utf-8"))
        # 备用的 seconds 为 0，但 page_fields 仍要求有 q/claim/evidence。
        missing = [p["slide_id"] for p in s1["pages"]
                   if not p.get("audience_question") or not p.get("evidence_refs")]
        led = json.load(open(os.path.join(r1, "cut_ledger_final.json"), encoding="utf-8"))
        page_ids = [p["primary_unit"] for p in s1["pages"]]
        include_ids = {r["unit_id"] for r in led["rows"] if r.get("decision") == "include"}
        ledger_ok = set(page_ids) == include_ids and len(page_ids) == len(set(page_ids))
        target_pages = int(s1["budget"]["target_pages"])
        slide_limit = s1["budget"].get("slide_limit")
        page_limit_ok = (slide_limit is None or (len(main_pages) <= int(slide_limit) and total_pages <= int(slide_limit)))
        rows.append({
            "case": c, "pages": len(main_pages), "appendix_pages": len(appendix_pages),
            "total_pages": total_pages, "pdf_pages": pdf_pages,
            "target_pages": target_pages,
            "slide_limit": slide_limit,
            "page_count_ok": len(main_pages) == target_pages,
            "page_limit_ok": page_limit_ok,
            "ledger_consistency_ok": ledger_ok,
            "pdf_open_ok": pdf_pages == total_pages,
            "budget": s1["budget"], "total_seconds": s1["budget"]["total_seconds"],
            "budget_ok": s1["budget"]["total_seconds"] <= s1["budget"]["available_seconds"],
            "hash_same": s1["structure_sha256"] == s2["structure_sha256"],
            "structure_sha256": s1["structure_sha256"],
            "omissions": s1["critical_omissions"],
            "omissions_recorded": all("unit_id" in x and "locator" in x for x in s1["critical_omissions"]),
            "missing_page_fields": missing,
            "deck_bytes": os.path.getsize(deck), "overflow": sum(1 for m in meta["fit"] if m["overflow"]),
            "degraded": sum(1 for m in meta["fit"] if m["degraded"]),
            "placeholder": meta["layout"], "notes": meta["notes"],
        })
    out = {"cases": rows, "pass": all(r["page_count_ok"] and r["page_limit_ok"] and r["pdf_open_ok"] and r["budget_ok"]
                                      and r["ledger_consistency_ok"] and r["hash_same"]
                                      and not r["missing_page_fields"] and r["overflow"] == 0 for r in rows)}
    json.dump(out, open(os.path.join(ROOT, "tests", "l45_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
