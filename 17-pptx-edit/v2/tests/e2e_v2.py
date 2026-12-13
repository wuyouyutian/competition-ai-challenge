#!/usr/bin/env python3
"""Three synthetic cases: plan -> template deck -> PDF/PNG -> six checks -> determinism."""
from __future__ import annotations
import hashlib, io, json, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT.parent / "v2-runtime"
sys.path.insert(0, str(ROOT / "scripts"))
import build_v2, export_deck, make_template, make_chart, plan_deck, verify_export  # noqa: E402
from template_chain import assert_template  # noqa: E402

CASES = [ROOT / "examples" / "lab_7min", ROOT / "examples" / "defense_12min", ROOT / "examples" / "review_5min"]

def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()

def run_case(cdir: Path) -> dict:
    case = json.loads((cdir / "case.json").read_text(encoding="utf-8"))
    work = OUT / case["case_id"]
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    tpl = work / "template.pptx"
    make_template.main(str(tpl))
    chart = work / "chart.png"
    import subprocess
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_chart.py"), "--case", str(cdir / "case.json"),
                    "--out", str(chart)], check=True, capture_output=True, text=True)
    story = plan_deck.plan(str(cdir / "case.json"))
    (work / "storyboard.json").write_text(json.dumps(story, ensure_ascii=False, indent=1), encoding="utf-8")
    image = chart.read_bytes()
    deck_a, meta = build_v2.build(story, tpl.read_bytes(), image)
    deck_b, _ = build_v2.build(story, tpl.read_bytes(), image)
    (work / "deck_a.pptx").write_bytes(deck_a)
    (work / "deck_b.pptx").write_bytes(deck_b)
    (work / "build_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    ra = export_deck.export(str(work / "deck_a.pptx"), str(work / "render_a"))
    rb = export_deck.export(str(work / "deck_b.pptx"), str(work / "render_b"))
    ver = verify_export.verify(str(work / "deck_a.pptx"), str(work / "render_a" / "deck_a.pdf"),
                               str(work / "render_a" / "png"), story["page_count"])
    chain = assert_template(deck_a)
    import zipfile
    with zipfile.ZipFile(io.BytesIO(deck_a)) as z:
        notes_slides = len([n for n in z.namelist() if n.startswith("ppt/notesSlides/notesSlide") and n.endswith(".xml")])
    pdf_a = Path(ra["pdf"]).read_bytes()
    pdf_b = Path(rb["pdf"]).read_bytes()
    png_a = {p.name: p.read_bytes() for p in sorted((work / "render_a" / "png").glob("page-*.png"))}
    png_b = {p.name: p.read_bytes() for p in sorted((work / "render_b" / "png").glob("page-*.png"))}
    deterministic = deck_a == deck_b and pdf_a == pdf_b and png_a == png_b
    rows = [{"page": p["page"], "role": p["role"], "title": p["title"],
             "claim": p["one_sentence_claim"], "locator": p["source_locator"],
             "evidence_refs": [r["id"] for r in p["evidence_refs"]],
             "seconds": p["seconds"]} for p in story["pages"]]
    return {"case_id": case["case_id"], "audience": case["audience"]["profile"],
            "notes_slides": notes_slides,
            "constraints": case["constraints"], "page_count": story["page_count"],
            "budget_seconds": story["budget_seconds"], "planned_seconds": story["planned_seconds"],
            "pages": rows, "export": ver, "template_chain": chain,
            "determinism": {"deck_bytes": deck_a == deck_b, "pdf_bytes": pdf_a == pdf_b,
                            "png_bytes": png_a == png_b, "all": deterministic,
                            "deck_sha": sha(deck_a), "pdf_sha": sha(pdf_a),
                            "png_sha": {k: sha(v) for k, v in png_a.items()}},
            "artifacts": {"dir": str(work), "deck": str(work / "deck_a.pptx"),
                          "pdf": ra["pdf"], "png_dir": ra["png_dir"]}}

def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    report = {"schema": "pptx-v2-e2e/v1", "cases": []}
    ok = True
    for c in CASES:
        r = run_case(c)
        # hard constraints
        c_ok = (r["export"]["status"] == "PASS" and r["template_chain"]["status"] == "PASS"
                and r["determinism"]["all"] and r["page_count"] == r["constraints"]["slide_limit"]
                and r["planned_seconds"] <= r["budget_seconds"]
                and all(p["role"] in ("question", "method", "result", "boundary", "conclusion") for p in r["pages"])
                and all(p["evidence_refs"] for p in r["pages"])
                and r["notes_slides"] == r["page_count"])
        r["ok"] = c_ok
        ok = ok and c_ok
        report["cases"].append(r)
        print(f"{r['case_id']}: pages={r['page_count']} roles={[p['role'] for p in r['pages']]} "
              f"export={r['export']['status']} template={r['template_chain']['status']} "
              f"determinism={r['determinism']['all']} ok={c_ok}", flush=True)
    import subprocess
    neg = subprocess.run([sys.executable, str(HERE / "template_conflict.py")], capture_output=True, text=True)
    report["template_conflict"] = {"status": "PASS" if neg.returncode == 0 and "PASS" in neg.stdout else "FAIL",
                                   "output": neg.stdout.strip()[:300]}
    pic = subprocess.run([sys.executable, str(HERE / "picture_optional.py")], capture_output=True, text=True)
    report["picture_optional"] = {"status": "PASS" if pic.returncode == 0 and '"status": "PASS"' in pic.stdout else "FAIL",
                                  "output": pic.stdout.strip()[:600]}
    ver = subprocess.run([sys.executable, str(HERE / "version_e2e.py")], capture_output=True, text=True)
    report["version_layer"] = {"status": "PASS" if ver.returncode == 0 and '"status": "PASS"' in ver.stdout else "FAIL",
                               "output": ver.stdout.strip()[:600]}
    ok = ok and all(report[k]["status"] == "PASS" for k in ("template_conflict", "picture_optional", "version_layer"))
    report["ok"] = ok
    (HERE / "e2e_v2_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("ALL", "PASS" if ok else "FAIL")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
