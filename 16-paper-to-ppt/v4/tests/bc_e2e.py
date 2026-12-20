#!/usr/bin/env python3
"""B+C gate: three fixture shapes, adaptive pages, traceable evidence, wrong-ref FAIL."""
from __future__ import annotations
import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
from build_from_template import build as build_deck  # noqa: E402
from build_storyline import build as build_story  # noqa: E402
from evidence import supports_claim  # noqa: E402
from parse_paper import parse  # noqa: E402
from template_profile import read_template  # noqa: E402
from verify_pptx import check as check_pptx, report as report_pptx  # noqa: E402
from verify_export import verify as verify_pdf  # noqa: E402

TEMPLATE = ROOT / "examples" / "template.pptx"
if not TEMPLATE.exists():
    _tmpl = Path(tempfile.mkdtemp(prefix="ppt-demo-template-")) / "template.pptx"
    _r = subprocess.run([sys.executable, str(ROOT / "examples" / "make_template.py"),
                         "--out", str(_tmpl)], capture_output=True, text=True, timeout=120)
    if _r.returncode != 0:
        raise RuntimeError(f"make_template failed: {_r.stderr}")
    TEMPLATE = _tmpl
CASES = [
    ("short", ROOT / "examples" / "cases" / "short.md", "one result evidence, no discussion, limitation folded into conclusion"),
    ("multi", ROOT / "examples" / "cases" / "multi.md", "five result evidence items, discussion, no limitation"),
    ("limited", ROOT / "examples" / "cases" / "limited.md", "two result evidence items, discussion, three limitation sentences on standalone page"),
]


def shape_case(name: str, path: Path, shape: str) -> dict:
    text = path.read_text(encoding="utf-8")
    paper = parse(text, name)
    story = build_story(paper, text)
    bad_refs = []
    for page in story["pages"]:
        if not page["evidence_refs"]:
            bad_refs.append(f"p{page['page']}:none")
        for ref in page["evidence_refs"]:
            ok, score, how = supports_claim(page["claim"], page["claim_line"], ref, paper)
            if not ok:
                bad_refs.append(f"p{page['page']}:{ref['id']}({how})")
    return {
        "name": name,
        "fixture": str(path.relative_to(ROOT)),
        "shape": shape,
        "page_count": story["page_count"],
        "components": story["components"],
        "page_kinds": [p["kind"] for p in story["pages"]],
        "page_titles": [p["title"] for p in story["pages"]],
        "evidence_pages": sum(1 for p in story["pages"] if p["kind"] == "evidence"),
        "limitation_policy": story["limitation_policy"],
        "folded_limitation_pages": [p["page"] for p in story["pages"]
                                    if p.get("folded_limitation")],
        "limitation_bullets": len(next((p["bullets"] for p in story["pages"]
                                        if p["kind"] == "limitation"), [])),
        "ref_count": sum(len(p["evidence_refs"]) for p in story["pages"]),
        "evidence_bad": bad_refs,
        "missing": story["missing"],
        "story": story,
    }


def main() -> int:
    results = []
    for name, path, shape in CASES:
        r = shape_case(name, path, shape)
        results.append(r)
    counts = [r["page_count"] for r in results]
    distinct = len(set(counts)) == len(counts)
    range_ok = all(6 <= n <= 12 for n in counts)
    evidence_ok = all(not r["evidence_bad"] for r in results)

    # C negative 1: page 3 ref is replaced by a non-existent figure ID.
    base_text = (ROOT / "examples" / "paper.md").read_text(encoding="utf-8")
    base_paper = parse(base_text, "base")
    base_story = build_story(base_paper, base_text)
    profile = read_template(str(TEMPLATE))
    # Build each fixture through the real template and run the C checks too.
    for r in results:
        d, dm = build_deck(r["story"], str(TEMPLATE))
        c = check_pptx(d, r["story"], parse((ROOT / r["fixture"]).read_text(encoding="utf-8"), r["name"]),
                       (ROOT / r["fixture"]).read_text(encoding="utf-8"), profile=profile)
        r["deck_check"] = {"slides": len(c), "fail_ids": [x["id"] for x in c if x["status"] == "fail"],
                           "slide_count": dm["slide_count"], "degrade_count": dm["degrade_count"]}
    deck, meta = build_deck(base_story, str(TEMPLATE))
    bad_story = copy.deepcopy(base_story)
    if len(bad_story["pages"]) < 3:
        raise RuntimeError("base story has no page 3")
    bad_story["pages"][2]["evidence_refs"][0] = {
        "type": "figure", "id": "F999", "line": 999, "quote": "不存在的图 999"
    }
    bad_chk = check_pptx(deck, bad_story, base_paper, base_text, profile=profile)
    bad_fail = [c for c in bad_chk if c["status"] == "fail"]
    bad_report = report_pptx(bad_chk)

    # C negative 2 (stronger): replace an existing good ref with an existing
    # but unrelated table on a result page; semantics, not just existence, must fail.
    wrong_story = copy.deepcopy(base_story)
    ev_page = next((p for p in wrong_story["pages"] if p["kind"] == "evidence"), None)
    if ev_page:
        ev_page["evidence_refs"][0] = {"type": "table", "id": "T2",
                                       "line": 16, "quote": "药代动力学参数"}
    wrong_chk = check_pptx(deck, wrong_story, base_paper, base_text, profile=profile)
    wrong_fail = [c for c in wrong_chk if c["status"] == "fail"]

    # A regression smoke: normal example still builds through the template and
    # exports with embedded fonts / extractable text / in-page bbox.
    tmp = Path(tempfile.mkdtemp(prefix="ppt-bc-"))
    pptx = tmp / "base.pptx"
    pptx.write_bytes(deck)
    import shutil
    pdf = tmp / "base.pdf"
    so = shutil.which("soffice")
    if so:
        subprocess.run([so, "--headless", "--norestore", "--convert-to", "pdf",
                        "--outdir", str(tmp), str(pptx)], capture_output=True, timeout=240)
    a_export = verify_pdf(str(pdf), expected_pages=base_story["page_count"],
                          expected_page_size_pt=[x / 12700 for x in profile["slide_size_emu"]],
                          pptx=str(pptx), allowed_fonts=profile.get("allowed_fonts")) if pdf.exists() else {"status": "NO_SOFFICE"}

    all_decks = all(not r["deck_check"]["fail_ids"] for r in results)
    report = {
        "fixtures": results,
        "page_counts": counts,
        "distinct_page_counts": distinct,
        "range_6_12": range_ok,
        "all_evidence_supported": evidence_ok,
        "all_fixture_decks_pass": all_decks,
        "c_negative_nonexistent": {
            "mutated": "page 3 evidence_refs[0] = figure F999 (line 999, nonexistent)",
            "status": "FAIL" if bad_fail else "PASS_WRONG",
            "fail_ids": [c["id"] for c in bad_fail],
            "report": bad_report,
        },
        "c_negative_wrong_existing": {
            "mutated": "first evidence page: ref -> existing but unrelated T2 (药代动力学参数)",
            "status": "FAIL" if wrong_fail else "PASS_WRONG",
            "fail_ids": [c["id"] for c in wrong_fail],
        },
        "a_regression_export": a_export,
    }
    (HERE / "bc_e2e.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    lines = ["# B+C gate", ""]
    for r in results:
        lines.append(f"- {r['name']}: {r['page_count']} pages; evidence={r['evidence_pages']}; "
                     f"limitation={r['limitation_policy']}; refs={r['ref_count']}")
    lines += [
        f"- distinct page counts: {distinct} ({counts})",
        f"- 6–12 range: {range_ok}",
        f"- all evidence supported: {evidence_ok}",
        f"- all fixture decks pass: {all_decks}",
        f"- C nonexistent-ref negative: {report['c_negative_nonexistent']['status']} "
        f"fail_ids={report['c_negative_nonexistent']['fail_ids']}",
        f"- C wrong-existing-ref negative: {report['c_negative_wrong_existing']['status']} "
        f"fail_ids={report['c_negative_wrong_existing']['fail_ids']}",
        f"- A export smoke: {a_export.get('status')} checks={a_export.get('checks')}",
    ]
    (HERE / "bc_e2e.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    ok = (distinct and range_ok and evidence_ok and all_decks and bool(bad_fail)
          and bool(wrong_fail) and a_export.get("status") == "PASS")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
