#!/usr/bin/env python3
"""端到端：材料 → 主线 → 3 页 deck → 自检 → LibreOffice 预览（可选）。"""
from __future__ import annotations
import hashlib, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from build_pptx import DEFAULT_SPEC, build, load_template_spec  # noqa: E402
from build_storyline import build as build_story  # noqa: E402
from parse_paper import parse  # noqa: E402
from verify_pptx import check, report  # noqa: E402

MAT = os.path.join(ROOT, "examples", "paper.md")


def main() -> int:
    text = open(MAT, encoding="utf-8").read()
    paper = parse(text, "demo")
    story = build_story(paper, text)
    spec = load_template_spec(os.path.dirname(MAT))
    a = build(story, spec)
    b = build(story, spec)
    chk = check(a, story, paper, text, spec, b)
    fails = [c for c in chk if c["status"] == "fail"]

    out = tempfile.mkdtemp(prefix="ppt-")
    pptx = os.path.join(out, "deck.pptx")
    open(pptx, "wb").write(a)
    preview = "unavailable"
    if shutil.which("soffice"):
        r = subprocess.run(["soffice", "--headless", "--norestore", "--convert-to", "pdf",
                            "--outdir", out, pptx], capture_output=True, timeout=180)
        preview = "pdf" if r.returncode == 0 and os.path.exists(os.path.join(out, "deck.pdf")) else "failed"

    lines = ["# 论文转 PPT 端到端", "",
             f"- 页数 {story['page_count']}，deck {len(a)} B",
             f"- 两次生成 SHA-256：`{hashlib.sha256(a).hexdigest()[:16]}` / `{hashlib.sha256(b).hexdigest()[:16]}`",
             f"- 预览：{preview}", "", report(chk), "",
             f"结论：**{'PASS' if not fails else 'FAIL'}**", ""]
    open(os.path.join(HERE, "e2e.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines[-8:]))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
