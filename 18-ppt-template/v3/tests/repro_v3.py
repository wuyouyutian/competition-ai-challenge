#!/usr/bin/env python3
"""Two clean-directory, independent-process builds must match canonical PDF/PNG."""
from __future__ import annotations
import json, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT.parent / "v3-runtime" / "repro"
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "examples"))
import bind_assets, make_template, plan_deck, verify_repro  # noqa: E402


def prep_inputs() -> Path:
    inp = OUT / "input"
    if inp.exists():
        shutil.rmtree(inp)
    inp.mkdir(parents=True)
    make_template.main(str(inp / "template.pptx"))
    case = ROOT / "examples" / "lab_7min"
    story = plan_deck.plan(str(case / "case.json"))
    manifest = {"assets": []}
    for i in range(2):
        p = inp / f"asset{i + 1}.png"
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_chart.py"),
                        "--case", str(case / "case.json"), "--out", str(p)],
                       check=True, capture_output=True, text=True)
        manifest["assets"].append({"asset_id": f"fig{i + 1}", "kind": "image",
                                   "source_locator": f"line:{10 + i}", "path": p.name})
    (inp / "assets.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    assets = bind_assets.load(inp / "assets.json", inp)
    bind_assets.assign(story, assets)
    (inp / "storyboard.json").write_text(json.dumps(story, ensure_ascii=False, indent=1), encoding="utf-8")
    return inp


def copy_clean(inp: Path, run: Path) -> None:
    if run.exists():
        shutil.rmtree(run)
    run.mkdir(parents=True)
    for name in ("template.pptx", "storyboard.json", "assets.json", "asset1.png", "asset2.png"):
        shutil.copy2(inp / name, run / name)


def build_run(run: Path) -> dict:
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_v2.py"),
                    "--storyboard", "storyboard.json", "--template", "template.pptx",
                    "--assets", "assets.json", "--out", "deck.pptx", "--meta", "build_meta.json"],
                   cwd=run, check=True, capture_output=True, text=True, timeout=180)
    subprocess.run([sys.executable, str(ROOT / "scripts" / "export_deck.py"),
                    "--pptx", "deck.pptx", "--outdir", "render"],
                   cwd=run, check=True, capture_output=True, text=True, timeout=240)
    m = json.loads((run / "render" / "export_manifest.json").read_text(encoding="utf-8"))
    return m


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    inp = prep_inputs()
    r1, r2, bad = OUT / "run1", OUT / "run2", OUT / "run_bad"
    copy_clean(inp, r1)
    copy_clean(inp, r2)
    m1 = build_run(r1)
    m2 = build_run(r2)
    good = verify_repro.compare(m1, m2)

    # Negative control: a second build from a deliberately changed input must
    # produce a different canonical hash and therefore FAIL comparison.
    copy_clean(inp, bad)
    sb = json.loads((bad / "storyboard.json").read_text(encoding="utf-8"))
    sb["pages"][1]["title"] = sb["pages"][1]["title"] + "（不一致负控）"
    (bad / "storyboard.json").write_text(json.dumps(sb, ensure_ascii=False, indent=1), encoding="utf-8")
    mb = build_run(bad)
    mismatch = verify_repro.compare(m1, mb)

    report = {
        "schema": "template-v3-repro/v1",
        "method": "two clean directories; separate python processes per build/export; same input bytes",
        "run1": {"dir": str(r1), "pdf_sha256": m1["sha256"]["pdf"],
                 "png_sha256": m1["sha256"]["png"], "pdf_pages": m1["pdf_pages"]},
        "run2": {"dir": str(r2), "pdf_sha256": m2["sha256"]["pdf"],
                 "png_sha256": m2["sha256"]["png"], "pdf_pages": m2["pdf_pages"]},
        "same_canonical_pdf": m1["sha256"]["pdf"] == m2["sha256"]["pdf"],
        "same_png_hashes": m1["sha256"]["png"] == m2["sha256"]["png"],
        "comparison": good,
        "negative_mismatch": {"status": "PASS_CAUGHT" if mismatch["status"] == "FAIL" else "FAIL_NOT_CAUGHT",
                              "comparison": mismatch},
        "ok": good["status"] == "PASS" and mismatch["status"] == "FAIL",
    }
    (HERE / "repro_v3_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": report["ok"], "run1_pdf": report["run1"]["pdf_sha256"],
                      "run2_pdf": report["run2"]["pdf_sha256"], "same_pdf": report["same_canonical_pdf"],
                      "same_png": report["same_png_hashes"],
                      "comparison": good["status"], "negative": report["negative_mismatch"]["status"]},
                     ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
