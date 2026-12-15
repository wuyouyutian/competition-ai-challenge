#!/usr/bin/env python3
"""Three hard negative controls required by the v4 acceptance contract:
1) deleting a retained support sentence must fail source binding;
2) three identical audience decks must fail the audience audit;
3) v3-style defense page order (missing second method) must fail page-order audit.
"""
from __future__ import annotations
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
import plan_deck, build_v2, audit_visible, run_case
import make_template


def support_sentence_control(td: Path) -> dict:
    case = ROOT / "examples" / "lab_7min" / "case.json"
    story = plan_deck.plan(str(case), "mentor")
    source = (ROOT / "examples" / "lab_7min" / "source.md").read_text(encoding="utf-8")
    page3 = story["pages"][2]
    support = page3["selected_points"][1]["text"]
    mutated = source.replace(support, "")
    tpl = td / "tpl.pptx"
    make_template.main(str(tpl))
    chart = td / "chart.png"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_chart.py"),
                    "--case", str(case), "--out", str(chart)], check=True, capture_output=True, text=True)
    caught, detail = False, ""
    try:
        build_v2.build(story, tpl.read_bytes(), chart.read_bytes(), source_text=mutated)
        detail = "build unexpectedly succeeded"
    except Exception as e:
        caught = "source_binding_failed" in str(e)
        detail = type(e).__name__ + ": " + str(e)[:180]
    return {"name": "delete_support_source_sentence", "caught": caught,
            "observed": "FAIL" if caught else "NOT_CAUGHT", "detail": detail,
            "support_sentence": support[:100]}


def same_audience_control(td: Path) -> dict:
    out = td / "same-case"
    r = run_case.run(str(ROOT / "examples" / "lab_7min"), str(out), audiences=("mentor", "reviewer", "peer"), dpi=60)
    croot = out / "lab-7min"
    mentor = croot / "mentor"
    for a in ("reviewer", "peer"):
        dst = croot / a
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(mentor, dst)
    v = audit_visible.audience_audit(croot)
    caught = v["status"] == "FAIL" and bool(v["failures"])
    return {"name": "three_audience_decks_identical", "caught": caught,
            "observed": "FAIL" if caught else "NOT_CAUGHT",
            "detail": {"status": v["status"], "failures": v["failures"][:5],
                       "png_changed_pages": [x["changed_pages"] for x in v["pairwise_png_diff"]]}}


def page_order_control(td: Path) -> dict:
    out = td / "order-case"
    r = run_case.run(str(ROOT / "examples" / "defense_12min"), str(out), audiences=("mentor", "reviewer", "peer"), dpi=60)
    croot = out / "defense-12min"
    # Reproduce v3's regression: q, m, 5 results, b, c (no second method).
    bad = ["question", "method", "result", "result", "result", "result", "result", "boundary", "conclusion"]
    for a in ("mentor", "reviewer", "peer"):
        sp = croot / a / "storyboard.json"
        s = json.loads(sp.read_text(encoding="utf-8"))
        for p, role in zip(s["pages"], bad):
            p["role"] = role
        sp.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    po = audit_visible.page_order_audit(croot, ROOT / "examples" / "defense_12min" / "case.json")
    caught = po["status"] == "FAIL" and bool(po["failures"])
    return {"name": "v2_page_order_mismatch", "caught": caught,
            "observed": "FAIL" if caught else "NOT_CAUGHT",
            "detail": {"status": po["status"], "expected": po["expected"],
                       "actual": po["audiences"][0]["actual"]}}


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="pptx-v4-negative-") as td:
        base = Path(td)
        rows = [support_sentence_control(base), same_audience_control(base), page_order_control(base)]
        report = {"schema": "pptx-v4-negative/v1", "rows": rows,
                  "summary": {"caught": sum(1 for r in rows if r["caught"]), "total": len(rows)},
                  "status": "PASS" if all(r["caught"] for r in rows) else "FAIL"}
        (HERE / "negative_v4_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"status": report["status"],
                          "rows": [{k: r[k] for k in ("name", "caught", "observed")} for r in rows]},
                         ensure_ascii=False))
        return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
