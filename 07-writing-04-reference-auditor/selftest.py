# -*- coding: utf-8 -*-
"""ref-audit selftest：不依赖 PDF，用一份人造文献表 + 正文跑通全流程。"""
import os, sys, json, tempfile, shutil

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + os.sep + "scripts")
import ref_audit as R

REFS = """[1] Zhang S., Li W. Grain refinement in tungsten[J]. Journal of Materials Science, 2020, 55(3): 101-110.
[2] 王强, 李明. 电子束熔炼工艺参数优化[J]. 稀有金属, 2021, 45(02): 12-20.
[3] Zhang S., Li W. Grain refinement in tungsten[J]. Journal of Materials Science, 2020, 55(3): 101-110.
[4] Karma A., Rappel W.-J. Quantitative phase-field modeling[J]. Physical Review E, 1998, 57(4): 4323-4345.
[5] 刘洋. 高纯金属制备技术[M]. 北京: 冶金工业出版社, 2019.
[6] 陈晨, 赵磊. 钨提纯研究进展[J]. 中国钨业, 2022, 37(01): 33-40.
"""

BODY = """电子束熔炼能显著细化晶粒[1-2]，相场模拟给出了定量判据[4]。
这里再引用一次晶粒细化[1]，但全文没有引用[7]。
"""


def main():
    tmp = tempfile.mkdtemp(prefix="ref_audit_selftest_")
    checks = []
    try:
        rf = os.path.join(tmp, "refs.txt")
        bf = os.path.join(tmp, "body.txt")
        with open(rf, "w", encoding="utf-8") as f:
            f.write(REFS)
        with open(bf, "w", encoding="utf-8") as f:
            f.write(BODY)
        payload, outdir = R.run(refs_file=rf, body_file=bf, outdir=os.path.join(tmp, "out"))

        checks.append(("条目数=6", len(payload["entries"]) == 6))
        checks.append(("区间 [1-2] 展开为 1,2", payload["citations"]["counts"].get("1") == 2 and payload["citations"]["counts"].get("2") == 1))
        checks.append(("引用缺失抓到 [7]", payload["audit"]["missing_cited"] == [7]))
        checks.append(("未引用抓到 [3][5][6]", payload["audit"]["unused"] == [3, 5, 6]))
        checks.append(("重复抓到 [1]vs[3]", [(d["a"], d["b"]) for d in payload["audit"]["duplicates"]] == [(1, 3)]))
        bib = open(os.path.join(outdir, "refs.bib"), encoding="utf-8").read()
        checks.append(("BibTeX 6 条", bib.count("@") == 6))
        md = open(os.path.join(outdir, "references.md"), encoding="utf-8").read()
        checks.append(("清单 6 行", md.count("\n- [") == 6))
        audit = open(os.path.join(outdir, "audit.txt"), encoding="utf-8").read()
        checks.append(("审计结论 FAIL", "结论: **FAIL**" in audit))
        checks.append(("[2] 解析出中文期刊", next(e for e in payload["entries"] if e["n"] == 2)["venue"] == "稀有金属"))
        # ---- 改稿模式：重复合并 + 按首引顺序重排 ----
        payload2, outdir2 = R.run(refs_file=rf, body_file=bf,
                                  outdir=os.path.join(tmp, "out_fix"), fix=True,
                                  case_id="selftest-case",
                                  contract={"refs_bib": "更新后的文献库", "verdict": "审计结论"},
                                  contract_values={"refs_bib": "refs_fixed.bib"})
        body_fixed = open(os.path.join(outdir2, "body_fixed.txt"), encoding="utf-8").read()
        refs_fixed = open(os.path.join(outdir2, "refs_fixed.txt"), encoding="utf-8").read()
        env = json.load(open(os.path.join(outdir2, "result.json"), encoding="utf-8"))
        fixed_lines = [l for l in refs_fixed.splitlines() if l.startswith("[")]
        checks.append(("改稿：正文 [4] 重排为 [3] 且 [4] 不再出现",
                       "[3]" in body_fixed and "[4]" not in body_fixed))
        checks.append(("改稿：重复条目合并后 5 条", len(fixed_lines) == 5))
        checks.append(("信封：case_id 与契约字段回填",
                       env.get("case_id") == "selftest-case"
                       and env.get("refs_bib") == "refs_fixed.bib"
                       and env.get("verdict") == "FAIL"))
        checks.append(("[1] 解析出年份/卷/页", next(e for e in payload["entries"] if e["n"] == 1)["year"] == "2020" and next(e for e in payload["entries"] if e["n"] == 1)["volume"] == "55"))

        # ---- 新增：GB/T 7714 复合类型标记 [EB/OL] / [M/CD] ----
        eb = {"n": 100, "raw": "张三, 李四. 深度学习综述[EB/OL]. (2023-05-01)[2024-01-15]. https://www.example.com/review.html."}
        R.parse_record(eb)
        checks.append(("[EB/OL] type/carrier/url 正确",
                       eb["type"] == "EB" and eb["carrier"] == "online"
                       and eb["url"] == "https://www.example.com/review.html"))
        checks.append(("[EB/OL] venue 不被日期/URL 污染",
                       eb["venue"] == "" and eb["year"] == "2023" and eb["title"] == "深度学习综述"))
        mcd = {"n": 101, "raw": "王强. 材料科学基础[M/CD]. 北京: 高等教育出版社, 2018."}
        R.parse_record(mcd)
        checks.append(("[M/CD] type/carrier/venue/year 正确",
                       mcd["type"] == "M" and mcd["carrier"] == "CD-ROM"
                       and mcd["venue"] == "北京: 高等教育出版社" and mcd["year"] == "2018"))

        # ---- 新增：evidence 直接支撑审计结论 ----
        env0 = json.load(open(os.path.join(outdir, "result.json"), encoding="utf-8"))
        ev0 = env0["evidence"]["items"]
        mc = next((it for it in ev0 if it.get("kind") == "missing_cited"
                   and it.get("locator", {}).get("ref") == 7), None)
        checks.append(("[7] 缺失证据带 token 与上下文",
                       mc is not None and mc.get("token") == "[7]"
                       and "[7]" in (mc.get("context") or "")))

        rf2 = os.path.join(tmp, "refs2.txt")
        bf2 = os.path.join(tmp, "body2.txt")
        with open(rf2, "w", encoding="utf-8") as f:
            f.write("[14] Bozhko S., Glebovsky V. G., Semenov V., et al. Study on the growth of tungsten single crystals of high structural quality[J]. Journal of Crystal Growth, 2008, 311(1): 1-6.\n[24] Bozhko S., Glebovsky V., Semenov V., et al. On the growth of tungsten single crystals of high structural quality[J]. Journal of Crystal Growth, 2008, 311(1): 1-6.\n")
        with open(bf2, "w", encoding="utf-8") as f:
            f.write("正文引用[14]和[24]。")
        payload3, outdir3 = R.run(refs_file=rf2, body_file=bf2, outdir=os.path.join(tmp, "out3"))
        env3 = json.load(open(os.path.join(outdir3, "result.json"), encoding="utf-8"))
        dupev = [it for it in env3["evidence"]["items"] if it.get("kind") == "duplicate"]
        checks.append(("[14]/[24] 重复证据带题名原文与分值",
                       bool(dupev) and "Study on the growth" in dupev[0].get("raw_a", "")
                       and "On the growth" in dupev[0].get("raw_b", "")
                       and abs(dupev[0].get("score", 0) - 0.866) < 0.001))

        # ---- 新增：后续小节停止 + 800 条硬上限 ----
        pages3 = ["正文\n", "References\n[1] A. T[J]. J, 2020, 1(1): 1-2.\nData availability\nsome data.\n"]
        freq3 = R.line_frequencies(pages3)
        start3 = R.find_start(pages3)
        out3, trunc3 = R.collect_ref_lines(pages3, start3, freq3, skip_translation=False)
        checks.append(("后续小节 Data availability 不再多收", len(out3) == 1 and trunc3 is None))

        big_lines = ["References"] + ["[%d] Author%d. Title %d[J]. Journal, 2020, 1(1): 1-5." % (i, i, i) for i in range(1, 806)]
        pages4 = ["\n".join(big_lines)]
        out4, trunc4 = R.collect_ref_lines(pages4, R.find_start(pages4), R.line_frequencies(pages4), skip_translation=False)
        entries4 = R.parse_entries(out4)
        checks.append(("800 条硬上限截断并显式报告",
                       len(entries4) == 800 and trunc4 == {"reason": "count", "n": 800}))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, passed in checks if passed)
    for name, passed in checks:
        print(("[PASS] " if passed else "[FAIL] ") + name)
    print("\n%d/%d 项通过" % (ok, len(checks)))
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
