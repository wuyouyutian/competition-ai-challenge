#!/usr/bin/env python3
"""B: revalidate v1 versioning, per-page diff, master protection and rollback on a v2 deck."""
from __future__ import annotations
import json, shutil, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
from diff_pptx import diff_decks  # noqa: E402
from edits import compress_body, get_part, rewrite, split_body_bullets  # noqa: E402
from version_store import (deck_of, load_manifest, mark_delivery, rollback,  # noqa: E402
                           sha_bytes, snapshot)
import verify_version  # noqa: E402

def main() -> int:
    base = ROOT.parent / "v2-runtime" / "lab-7min" / "deck_a.pptx"
    if not base.exists():
        print("SKIP: run e2e_v2.py first")
        return 0
    src = base.read_bytes()
    work = Path(tempfile.mkdtemp(prefix="v2-version-"))
    v1 = snapshot(str(work), src, "初始 deck", "建立基线", [])
    rows, checks = [], []

    # 1 compress page 3
    s3 = get_part(src, "ppt/slides/slide3.xml").decode("utf-8")
    d2 = rewrite(src, {"ppt/slides/slide3.xml": compress_body(s3, 36).encode("utf-8")})
    v2 = snapshot(str(work), d2, "压缩要点", "控制信息密度", [3])
    diff2 = diff_decks(src, d2, [3])
    checks.append({"step": "compress_page3", "changed_pages": diff2["changed_pages"],
                   "undeclared": diff2["undeclared_changes"], "master_changed": diff2["master_changed"],
                   "ok": diff2["changed_pages"] == [3] and not diff2["undeclared_changes"] and not diff2["master_changed"]})

    # 2 split page 2 bullets
    s2 = get_part(d2, "ppt/slides/slide2.xml").decode("utf-8")
    d3 = rewrite(d2, {"ppt/slides/slide2.xml": split_body_bullets(s2, 2).encode("utf-8")})
    v3 = snapshot(str(work), d3, "拆条", "方法页压到 2 条", [2])
    diff3 = diff_decks(d2, d3, [2])
    checks.append({"step": "split_page2", "changed_pages": diff3["changed_pages"],
                   "undeclared": diff3["undeclared_changes"], "master_changed": diff3["master_changed"],
                   "ok": diff3["changed_pages"] == [2] and not diff3["undeclared_changes"] and not diff3["master_changed"]})

    # 3 rollback to v2
    restored, ok_sha = rollback(str(work), v2["version"])
    target = next(x for x in load_manifest(str(work))["versions"] if x["version"] == v2["version"])
    rb = verify_version.check_rollback(str(work), v2["version"], restored)
    checks.append({"step": "rollback_v2", "ok": ok_sha and sha_bytes(restored) == target["sha"] and rb["status"] == "pass",
                   "sha": sha_bytes(restored)[:16], "expected": target["sha"][:16], "detail": rb["detail"]})

    # 4 master sha before/after all edits
    masters_before = load_manifest(str(work))["versions"][0]["masters"]
    masters_after = load_manifest(str(work))["versions"][-1]["masters"]
    master_ok = masters_before == masters_after
    checks.append({"step": "master_intact", "ok": master_ok,
                   "parts": sorted(masters_before), "before": {k: v[:10] for k, v in sorted(masters_before.items())},
                   "after": {k: v[:10] for k, v in sorted(masters_after.items())}})

    # 5 unique delivery
    mark_delivery(str(work), v2["version"])
    deliv = verify_version.check_delivery(str(work))
    checks.append({"step": "delivery_unique", "ok": deliv["status"] == "pass", "detail": deliv["detail"]})

    # 6 verify_version per-edit checks
    for before, after in ((v1["version"], v2["version"]), (v2["version"], v3["version"])):
        for c in verify_version.check_edit(str(work), before, after):
            checks.append({"step": c["id"], "ok": c["status"] == "pass", "detail": c["detail"]})

    ok = all(c["ok"] for c in checks)
    report = {"status": "PASS" if ok else "FAIL", "workdir": str(work),
              "versions": [v1["version"], v2["version"], v3["version"]],
              "checks": checks, "manifest": load_manifest(str(work))}
    (HERE / "version_e2e_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"status": report["status"],
                      "checks": [{k: c[k] for k in ("step", "ok")} for c in checks]}, ensure_ascii=False))
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
