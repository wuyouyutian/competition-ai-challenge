#!/usr/bin/env python3
"""v3 三条负控：claim 重合超阈值、页数超 slide_limit、第二次构建不一致。"""
from __future__ import annotations
import copy, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from audience_audit import claim_overlap
from build_compare import compare_run_dirs
from l6_verify import verify


def run_l6(case: str, out: Path) -> None:
    r = subprocess.run([sys.executable, str(SCRIPTS / "run_l6.py"), str(ROOT / "examples" / case),
                        "--out", str(out), "--dpi", "30"], capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1000:] or r.stdout[-1000:])


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="talk-v3-negative-") as td:
        base = Path(td)
        # 1) audience claim 重合超阈值：把同一组 claims 复制给三受众。
        bad_claims = {"mentor": ["同一句 A", "同一句 B"],
                      "reviewer": ["同一句 A", "同一句 B"],
                      "peer": ["同一句 A", "同一句 B"]}
        overlap = claim_overlap(bad_claims, 0.25)
        neg_claim = {"name": "audience_claim_overlap_over_threshold",
                     "caught": not overlap["ok"] and overlap["max_pair_rate"] > 0.25,
                     "observed": "FAIL" if not overlap["ok"] else "NOT_CAUGHT",
                     "detail": overlap}
        # 用一份真实 v3 构建做页数超限与第二次构建不一致负控。
        run_dir = base / "valid" / "lab_10min"
        run_l6("lab_10min", run_dir)
        story = json.load(open(run_dir / "storyboard.json", encoding="utf-8"))
        units = json.load(open(run_dir / "units_final.json", encoding="utf-8"))
        ledger = json.load(open(run_dir / "cut_ledger_final.json", encoding="utf-8"))
        cons = json.load(open(run_dir / "constraints.json", encoding="utf-8"))
        deck, pdf = str(run_dir / "deck.pptx"), str(run_dir / "deck.pdf")
        bad_story = copy.deepcopy(story)
        bad_story["pages"].append(copy.deepcopy(bad_story["pages"][-1]))
        bad_story["pages"][-1]["order"] = len(bad_story["pages"])
        bad_story["pages"][-1]["slide_id"] = "s99"
        bad_story["page_count"] = len(bad_story["pages"])
        bad_story["main_page_count"] = len(bad_story["pages"])
        checks = verify(bad_story, units, ledger, cons, deck, pdf)
        bad_slide = next((x for x in checks if x["id"] == "slide_limit"), {})
        neg_page = {"name": "page_count_over_slide_limit",
                    "caught": bad_slide.get("status") == "fail",
                    "observed": "FAIL" if bad_slide.get("status") == "fail" else "NOT_CAUGHT",
                    "detail": bad_slide}
        # 3) 第二次构建一个字节被改动 -> compare_run_dirs 必须 FAIL。
        a_root, b_root = base / "build_a", base / "build_b"
        shutil.copytree(run_dir, a_root / "lab_10min")
        shutil.copytree(run_dir, b_root / "lab_10min")
        p = b_root / "lab_10min" / "deck.pptx"
        p.write_bytes(p.read_bytes() + b"x")
        cmp = compare_run_dirs(str(a_root), str(b_root))
        neg_build = {"name": "second_build_bytes_mismatch",
                     "caught": cmp["status"] == "FAIL" and bool(cmp["mismatches"]),
                     "observed": "FAIL" if cmp["status"] == "FAIL" else "NOT_CAUGHT",
                     "detail": {"status": cmp["status"], "mismatches": cmp["mismatches"]}}
        rows = [neg_claim, neg_page, neg_build]
        report = {"schema": "talk-v3-negative-controls/v1", "rows": rows,
                  "status": "PASS" if all(r["caught"] for r in rows) else "FAIL"}
        (ROOT / "tests" / "negative_controls_v3_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"status": report["status"],
                          "rows": [{k: r[k] for k in ("name", "caught", "observed")} for r in rows]},
                         ensure_ascii=False))
        return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
