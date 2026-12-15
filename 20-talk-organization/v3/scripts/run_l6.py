#!/usr/bin/env python3
"""L6：端到端生成 result.json（含 page_trace）。"""
from __future__ import annotations
import glob, hashlib, io, json, os, shutil, subprocess, sys
from pypdf import PdfReader, PdfWriter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from l6_verify import deck_slides, trace, verify


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def canonicalize_pdf(path: str) -> None:
    """去掉 LibreOffice 的 CreationDate，保证跨进程 PDF 字节可复现。"""
    r = PdfReader(path)
    w = PdfWriter()
    for page in r.pages:
        w.add_page(page)
    w.add_metadata({"/Creator": "Impress", "/Producer": "LibreOffice 24.2",
                    "/CreationDate": "D:20000101000000Z"})
    buf = io.BytesIO()
    w.write(buf)
    open(path, "wb").write(buf.getvalue())


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case_dir"); ap.add_argument("--out", required=True); ap.add_argument("--template", default="")
    ap.add_argument("--dpi", type=int, default=150)
    a = ap.parse_args()
    d = os.path.abspath(a.out); os.makedirs(d, exist_ok=True)
    case = os.path.abspath(a.case_dir)
    tpl = a.template or os.path.join(d, "template.pptx")
    if not os.path.exists(tpl):
        run([sys.executable, os.path.join(HERE, "make_template.py"), tpl])
    run([sys.executable, os.path.join(HERE, "l1_intake.py"), os.path.join(case, "case.json"), "--out", d])
    run([sys.executable, os.path.join(HERE, "l2_audience.py"), os.path.join(case, "case.json"),
         "--source-index", os.path.join(d, "source_index.json"), "--out", d])
    run([sys.executable, os.path.join(HERE, "l3_units.py"), os.path.join(case, "case.json"),
         "--source-index", os.path.join(d, "source_index.json"), "--audience", os.path.join(d, "audience.json"),
         "--constraints", os.path.join(d, "constraints.json"), "--out", d])
    run([sys.executable, os.path.join(HERE, "l4_planner.py"), os.path.basename(case.rstrip("/")),
         "--units", os.path.join(d, "units.json"), "--audience", os.path.join(d, "audience.json"),
         "--constraints", os.path.join(d, "constraints.json"), "--ledger", os.path.join(d, "cut_ledger.json"), "--out", d])
    run([sys.executable, os.path.join(HERE, "build_deck.py"), "--storyboard", os.path.join(d, "storyboard.json"),
         "--template", tpl, "--out", os.path.join(d, "deck.pptx"), "--meta", os.path.join(d, "deck_meta.json")])
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", d, os.path.join(d, "deck.pptx")],
                   check=True, capture_output=True, timeout=180)
    pdf_path = os.path.join(d, "deck.pdf")
    canonicalize_pdf(pdf_path)
    render_dir = os.path.join(d, "render", "png")
    if os.path.isdir(render_dir):
        shutil.rmtree(render_dir)
    os.makedirs(render_dir, exist_ok=True)
    subprocess.run(["pdftoppm", "-png", "-r", str(a.dpi), pdf_path, os.path.join(render_dir, "page")],
                   check=True, capture_output=True, timeout=180)

    story = json.load(open(os.path.join(d, "storyboard.json"), encoding="utf-8"))
    units_path = os.path.join(d, "units_final.json")
    if not os.path.exists(units_path):
        units_path = os.path.join(d, "units.json")
    units = json.load(open(units_path, encoding="utf-8"))
    ledger = json.load(open(os.path.join(d, "cut_ledger_final.json"), encoding="utf-8"))
    cons = json.load(open(os.path.join(d, "constraints.json"), encoding="utf-8"))
    aud = json.load(open(os.path.join(d, "audience.json"), encoding="utf-8"))
    deck = os.path.join(d, "deck.pptx"); pdf = os.path.join(d, "deck.pdf")
    checks = verify(story, units, ledger, cons, deck, pdf)
    meta = json.load(open(os.path.join(d, "deck_meta.json"), encoding="utf-8"))
    slides = deck_slides(deck)
    result = {
        "case_id": story["case_id"],
        "status": "partial" if (story.get("critical_omissions") or any(c["status"] == "fail" for c in checks)) else "ok",
        "constraints": cons,
        "audience": aud,
        "units": units,
        "ledger": ledger,
        "storyboard": {**story, "page_trace": trace(story, units, ledger)},
        "deck": {"path": "deck.pptx", "sha256": sha(deck), "bytes": os.path.getsize(deck),
                 "slides": len(slides), "pdf_path": "deck.pdf", "pdf_sha256": sha(pdf),
                 "pdf_pages": len(PdfReader(pdf).pages), "notes": meta["notes"],
                 "render_png_dir": "render/png", "render_dpi": a.dpi,
                 "render_png_pages": len(glob.glob(os.path.join(render_dir, "page-*.png"))),
                 "layout": meta["layout"], "overflow": sum(1 for m in meta["fit"] if m["overflow"]),
                 "degraded": sum(1 for m in meta["fit"] if m["degraded"])},
        "verify": {"checks": checks, "pass": sum(1 for c in checks if c["status"] == "pass"),
                   "fail": sum(1 for c in checks if c["status"] == "fail")},
        "uncertainty": {
            "critical_omissions": story.get("critical_omissions", []),
            "audience": aud.get("uncertainty", []),
            "method_segmentation": "方法段切分是启发式；校准样本只覆盖 3 段",
            "speaking_rate": "语速是假设，不是实测；预算按分钟与 Q&A 扣除计算",
        },
    }
    json.dump(result, open(os.path.join(d, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    json.dump(checks, open(os.path.join(d, "verify.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    json.dump(result["storyboard"]["page_trace"], open(os.path.join(d, "page_trace.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"case_id": result["case_id"], "status": result["status"],
                      "pass": result["verify"]["pass"], "fail": result["verify"]["fail"],
                      "pages": story["page_count"], "pdf_pages": result["deck"]["pdf_pages"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
