#!/usr/bin/env python3
"""规则指令 + 术语保全 + 四条版本判据的端到端自测。"""
from __future__ import annotations
import os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "..", "skill-pptx", "scripts"))
from build_pptx import DEFAULT_SPEC, build  # noqa: E402
from build_storyline import build as build_story  # noqa: E402
from instruct import apply, parse  # noqa: E402
from parse_paper import parse as parse_paper  # noqa: E402
from version_store import deck_of, mark_delivery, rollback, snapshot  # noqa: E402
from verify_version import check_delivery, check_edit, check_rollback, report  # noqa: E402

MAT = os.path.join(ROOT, "..", "skill-pptx", "examples", "paper.md")
GLOSSARY = [x.strip() for x in open(os.path.join(ROOT, "examples", "terms.txt"), encoding="utf-8") if x.strip()]


def main() -> int:
    text = open(MAT, encoding="utf-8").read()
    story = build_story(parse_paper(text, "demo"), text)
    deck = build(story, DEFAULT_SPEC)
    work = tempfile.mkdtemp(prefix="instr-")
    v1 = snapshot(work, deck, "初始 deck", "基线", [])
    checks = []

    cases = [("压缩第 3 页", "compress"), ("方法压到 3 条", "split"), ("改成给评审看", "audience")]
    cur, base = deck, v1["version"]
    for label, want in cases:
        ins = parse(label, story)
        if ins["action"] != want:
            checks.append({"id": f"parse:{want}", "status": "fail",
                           "detail": f"解析为 {ins}"})
            continue
        src = deck if want == "split" else cur
        out = apply(src, story, ins, GLOSSARY)
        entry = snapshot(work, out["deck"], label, label, out["declared"])
        ev = check_edit(work, base, entry["version"])
        term_ok = (not out["missing_terms"]) or out.get("term_check") == "not_applicable"
        checks += ev
        checks.append({"id": f"terms:{want}", "status": "pass" if term_ok else "fail",
                       "detail": f"术语表 {len(GLOSSARY)} 项，缺失 {out['missing_terms'] or '无'}（{out.get('term_check','required')}）"})
        checks.append({"id": f"declared:{want}", "status": "pass" if out["declared"] else "fail",
                       "detail": f"声明页 {out['declared']}，实际变更见上"})
        cur, base = out["deck"], entry["version"]

    restored, ok = rollback(work, v1["version"])
    checks.append(check_rollback(work, v1["version"], restored))
    mark_delivery(work, v1["version"])
    checks.append(check_delivery(work))

    md = report(checks)
    open(os.path.join(HERE, "instruct.md"), "w", encoding="utf-8").write(md)
    print(md)
    fails = [c for c in checks if c["status"] == "fail"]
    print(f"\n结论：**{'PASS' if not fails else 'FAIL'}**")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
