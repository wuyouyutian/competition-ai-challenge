#!/usr/bin/env python3
"""三份编辑场景：压缩要点、换受众、加页后回退。"""
from __future__ import annotations
import json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "..", "skill-pptx", "scripts"))
from diff_pptx import diff_decks  # noqa: E402
from edits import add_slide, compress_body, get_part, rewrite, split_body_bullets  # noqa: E402
from build_pptx import DEFAULT_SPEC, build  # noqa: E402
from build_storyline import build as build_story  # noqa: E402
from parse_paper import parse  # noqa: E402
from version_store import (deck_of, load_manifest, mark_delivery, rollback,  # noqa: E402
                           sha_bytes, snapshot)


def base_deck():
    text = open(os.path.join(ROOT, "..", "skill-pptx", "examples", "paper.md"), encoding="utf-8").read()
    paper = parse(text, "demo")
    story = build_story(paper, text)
    return build(story, DEFAULT_SPEC), story


def main() -> int:
    work = tempfile.mkdtemp(prefix="ver-")
    deck, story = base_deck()
    v1 = snapshot(work, deck, "初始 deck", "建立基线", [])
    rows, fails = [], 0

    def scenario(name, declared, edited, op, intent, delivery=False):
        nonlocal fails
        before = deck_of(work, load_manifest(work)["latest"])
        after = snapshot(work, edited, op, intent, declared, delivery)
        d = diff_decks(before, after and deck_of(work, after["version"]), declared)
        ok = (not d["undeclared_changes"]) and (not d["master_changed"]) \
             and d["changed_pages"] == sorted(declared)
        fails += 0 if ok else 1
        rows.append((name, d["changed_pages"], d["undeclared_changes"], len(d["master_changed"]), ok))
        return after["version"]

    # 1 压缩第 3 页要点
    s3 = get_part(deck, "ppt/slides/slide3.xml").decode("utf-8")
    deck2 = rewrite(deck, {"ppt/slides/slide3.xml": compress_body(s3, 36).encode("utf-8")})
    v2 = scenario("压缩第 3 页", [3], deck2, "压缩要点", "控制信息密度")

    # 2 换受众：方法保留 3 条
    deck3 = rewrite(deck2, {"ppt/slides/slide3.xml": split_body_bullets(s3, 3).encode("utf-8")})
    v3 = scenario("换受众", [3], deck3, "方法压到 3 条", "评审视角", delivery=True)

    # 3 加页后回退
    page_xml = get_part(deck3, "ppt/slides/slide8.xml")
    deck4 = add_slide(deck3, page_xml.decode("utf-8"))
    v4 = scenario("插入第 9 页", [9], deck4, "追加一页", "补充材料")
    restored, ok_sha = rollback(work, v3)
    m = load_manifest(work)
    target = next(x for x in m["versions"] if x["version"] == v3)
    ok = ok_sha and sha_bytes(restored) == target["sha"]
    fails += 0 if ok else 1
    rows.append(("回退到 v{}".format(v3), "sha 一致" if ok else "sha 不一致", "-", 0, ok))
    mark_delivery(work, v3)
    m = load_manifest(work)
    ok_del = m["delivery"] == v3 and next(x for x in m["versions"] if x["version"] == v3)["is_delivery"]
    fails += 0 if ok_del else 1
    rows.append(("交付版标记", f"delivery=v{m['delivery']}", "-", 0, ok_del))

    lines = ["# 版本层与逐页 diff 自测", "",
             "| 场景 | 变更页 | 未声明变更 | 母版变更 | 判定 |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {'✓' if r[4] else '✗'} |")
    lines += ["", f"结论：**{'PASS' if fails == 0 else 'FAIL'}**（{fails} 项失败）", ""]
    open(os.path.join(HERE, "e2e.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
