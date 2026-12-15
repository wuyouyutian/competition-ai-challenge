#!/usr/bin/env python3
"""v3 受众渲染对比：同一源/约束下三受众逐页 PNG diff，另含 PDF 文本 diff。"""
from __future__ import annotations
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
from PIL import Image
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from audience_audit import audit_dirs

CASES = ("lab_10min", "defense_15min", "review_8min")
ROLES = ("mentor", "reviewer", "peer")
PROFILE = {
    "mentor": ("课题组组会导师（同一实验室）", "熟悉本领域与常用模型，不需要从基础讲起", "高；术语共享，无需解释"),
    "reviewer": ("基金评审组（临床肿瘤、统计学）", "不熟悉本团队前期数据，需要背景", "低；首次出现术语需解释"),
    "peer": ("同行研究者（肿瘤免疫会议）", "熟悉本领域常用方法", "高；同行共享术语，无需解释"),
}


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1000:] or r.stdout[-1000:])


def prepare(case_name: str, kind: str, work: Path) -> Path:
    work.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "examples" / case_name / "source.md", work / "source.md")
    case = json.load(open(ROOT / "examples" / case_name / "case.json", encoding="utf-8"))
    case["source"] = "source.md"
    role, prior, term = PROFILE[kind]
    case["audience"]["role"] = {"value": role, "source_ref": "case:audience.role"}
    case["audience"]["prior_knowledge"] = {"value": prior, "source_ref": "case:audience.prior_knowledge"}
    case["audience"]["terminology_tolerance"] = {"value": term, "source_ref": "case:audience.terminology"}
    (work / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    return work


def png_diff(a: Path, b: Path) -> dict:
    ia, ib = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    if ia.size != ib.size:
        return {"changed_pixels": ia.size[0] * ia.size[1], "fraction": 1.0, "size_mismatch": True}
    aa, bb = np.asarray(ia), np.asarray(ib)
    d = np.any(aa != bb, axis=2)
    return {"changed_pixels": int(d.sum()), "fraction": round(float(d.mean()), 6),
            "size_mismatch": False}


def pdf_text(path: Path) -> list[str]:
    try:
        return [(p.extract_text() or "") for p in PdfReader(str(path)).pages]
    except Exception:
        return []


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="talk-v3-render-") as td:
        base = Path(td)
        out_root = base / "out"
        case_reports, failures = [], []
        for c in CASES:
            case_root = out_root / c
            for role in ROLES:
                work = prepare(c, role, base / "work" / c / role)
                out = case_root / role
                run([sys.executable, str(SCRIPTS / "run_l6.py"), str(work),
                     "--out", str(out), "--dpi", "45"])
            au = audit_dirs(str(case_root), 0.25)
            if au["status"] != "PASS":
                failures.append(f"audit:{c}:{au.get('reason', '')}")
            first_role = ROLES[0]
            pages_n = len(sorted((case_root / first_role / "render" / "png").glob("page-*.png")))
            pairs = []
            for i, a in enumerate(ROLES):
                for b in ROLES[i + 1:]:
                    pa = sorted((case_root / a / "render" / "png").glob("page-*.png"))
                    pb = sorted((case_root / b / "render" / "png").glob("page-*.png"))
                    png_rows = []
                    for k in range(min(len(pa), len(pb))):
                        png_rows.append({"page": k + 1, **png_diff(pa[k], pb[k])})
                    pdf_a, pdf_b = case_root / a / "deck.pdf", case_root / b / "deck.pdf"
                    ta, tb = pdf_text(pdf_a), pdf_text(pdf_b)
                    text_changed = sum(1 for x, y in zip(ta, tb) if x != y) if len(ta) == len(tb) else max(len(ta), len(tb))
                    p = {"pair": [a, b], "pages": len(png_rows),
                         "changed_pages": sum(1 for x in png_rows if x["changed_pixels"] > 0),
                         "total_changed_pixels": sum(x["changed_pixels"] for x in png_rows),
                         "min_changed_pixels": min((x["changed_pixels"] for x in png_rows), default=0),
                         "pdf_text_changed_pages": text_changed,
                         "pdf_pages_a": len(ta), "pdf_pages_b": len(tb),
                         "pdf_bytes_differ": pdf_a.read_bytes() != pdf_b.read_bytes(),
                         "page_rows": png_rows}
                    pairs.append(p)
                    if p["changed_pages"] != pages_n or p["min_changed_pixels"] <= 0 or p["pdf_bytes_differ"] is False:
                        failures.append(f"render:{c}:{a}-{b}")
            case_reports.append({"case": c, "pages": pages_n, "audience_audit": au,
                                 "pairwise": pairs})
        report = {"schema": "talk-v3-audience-render/v1", "dpi": 45,
                  "cases": case_reports, "failures": failures,
                  "status": "PASS" if not failures else "FAIL"}
        (ROOT / "tests" / "audience_render_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"status": report["status"], "cases": len(case_reports),
                          "failures": failures[:5],
                          "summary": [{"case": r["case"], "pages": r["pages"],
                                       "pair_changed": [x["changed_pages"] for x in r["pairwise"]],
                                       "min_px": [x["min_changed_pixels"] for x in r["pairwise"]]} for r in case_reports]},
                         ensure_ascii=False))
        return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
