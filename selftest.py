#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
material-note-builder 自检脚本 —— 不需要任何外部文件。

为什么要有这个：这个包的卖点是「脚本能抓出编造」，而这句话只有跑起来才能证明。
但原来的 examples 依赖作者本机 Zotero 里的真论文，换台机器就演示不了，
评委/同事拿到包的第一件事就卡住。所以这里用 pymupdf 现场造一份两页的
测试 PDF（有章节、有正文、有图注、有句末标点），再跑完整链路：

    造 PDF → nb_quote 抽引文 → nb_scaffold 猜章节 → build_draft 出草稿
           → nb_verify 校验「合格笔记 / 掺错笔记」 → nb_claims 查语义反转

用法：
    python selftest.py              # 自造 PDF 跑全套
    python selftest.py --keep       # 保留中间产物，方便看
    python selftest.py --pdf 论文.pdf   # 用你自己的 PDF 跑（跳过自造）
    python selftest.py --json       # 机器可读结果
"""

import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "scripts"))

try:
    import pymupdf
except ImportError:  # 老版本 PyMuPDF 只有 fitz
    try:
        import fitz as pymupdf
    except ImportError:
        sys.stderr.write(
            "缺少依赖 pymupdf。安装：pip install 'pymupdf==1.24.14'\n")
        sys.exit(2)

import nb_pdf
import nb_quote
import nb_scaffold
import nb_verify
import nb_claims

nb_pdf.utf8_console()


# ---------------------------------------------------------------- 造测试 PDF

PAGES = [
    # (标题行, [正文段落], [图注])
    (
        "1. Introduction",
        [
            "Ultra-high-purity metals are critical strategic materials for advanced semiconductor devices and detectors.",
            "The spatial location and chemical environment of trace impurities remain difficult to characterize with conventional methods.",
            "In this study, we develop a cross-scale methodology to link structural evolution with impurity separation efficiency.",
        ],
        ["Fig. 1. Schematic diagram of the cross-scale methodology used in this work."],
    ),
    (
        "2. Results and Discussion",
        [
            "The equilibrium distribution coefficients of all typical impurity elements were below one, indicating preferential segregation into the liquid phase.",
            "Increasing the fusion rate induced a transition in growth orientation from the (104) plane to the (012) plane.",
            "The overall impurity removal rate of the (012) oriented samples increased from 27.4% to 42.9%.",
            "These findings provide a quantitative basis for controlling interface microstructures during purification.",
        ],
        ["Fig. 2. Impurity removal rate as a function of fusion rate for three crystal orientations."],
    ),
    (
        "3. Conclusion",
        [
            "A structure-efficiency relationship in ultra-high-purity metal systems was established using tellurium as a prototype.",
            "The multi-scale method has the potential to be applied to other ultra-high-purity metal systems.",
        ],
        [],
    ),
]


def make_test_pdf(path):
    """造一份三页的测试 PDF：有章节标题、正文、图注、一张真位图。"""
    doc = pymupdf.open()
    for idx, (title, paras, caps) in enumerate(PAGES):
        page = doc.new_page(width=595, height=842)
        y = 80.0
        page.insert_text((60, y), title, fontsize=15, fontname="helv")
        y += 34
        # 第一页塞一张真位图（图区检测只认 raster，矢量矩形不算）
        if idx == 0:
            pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 160, 90))
            pix.samples_mv[:] = bytes([200] * (160 * 90))
            page.insert_image(pymupdf.Rect(60, y, 360, y + 150),
                              stream=pix.tobytes("png"))
            y += 170
        for para in paras:
            # 手工换行，避免 insert_textbox 溢出报警
            words = para.split()
            line, lines = "", []
            for w in words:
                if len(line) + len(w) + 1 > 62:
                    lines.append(line)
                    line = w
                else:
                    line = (line + " " + w).strip()
            if line:
                lines.append(line)
            for ln in lines:
                page.insert_text((60, y), ln, fontsize=10.5, fontname="helv")
                y += 16
            y += 8
        for cap in caps:
            page.insert_text((60, y), cap, fontsize=9.5, fontname="helv")
            y += 14
    doc.save(path)
    doc.close()
    return path


GOOD_NOTE = """# 测试论文 —— 结构化笔记

## 引言：问题是什么

- 超高纯金属里杂质的位置和化学态很难表征。【p1】"The spatial location and chemical environment of trace impurities remain difficult to characterize with conventional methods."
- 作者提出跨尺度方法把组织演化和提纯效率联系起来。【p1】"In this study, we develop a cross-scale methodology to link structural evolution with impurity separation efficiency."

## 结果：看到了什么

- 所有典型杂质元素的平衡分配系数都小于 1，倾向富集到液相。【p2】"The equilibrium distribution coefficients of all typical impurity elements were below one, indicating preferential segregation into the liquid phase."
- 提高熔速会让择优取向从 (104) 转到 (012)。【p2】"Increasing the fusion rate induced a transition in growth orientation from the (104) plane to the (012) plane."
- (012) 取向样品的总去除率从 27.4% 提高到 42.9%。【p2】"The overall impurity removal rate of the (012) oriented samples increased from 27.4% to 42.9%."

## 我的判断（主观，不需要页码）

- 最有价值的地方：把「晶面取向」变成可调的工艺参数。
"""

BAD_NOTE = """# 测试论文 —— 掺错笔记

## 引言：问题是什么

- 超高纯金属里杂质的位置和化学态很难表征。【p1】"The spatial location and chemical environment of trace impurities remain difficult to characterize with conventional methods."

## 结果：看到了什么

- 这句真的在第 2 页，但笔记标成了第 1 页。【p1】"The equilibrium distribution coefficients of all typical impurity elements were below one, indicating preferential segregation into the liquid phase."
- 编造：熔速越高每个元素的杂质含量都单调下降。【p2】"Increasing the fusion rate always reduces the impurity content for every element."
- 只标了页码没有引原文。【p2】
- 这条既没页码也没引文。
"""

REVERSE_NOTE = """# 语义反转测试

## 结果

- Higher fusion rates always lower the impurity content of every element.【p2】"Increasing the fusion rate induced a transition in growth orientation from the (104) plane to the (012) plane."
"""


# ---------------------------------------------------------------- 检查项

def main():
    ap_keep = "--keep" in sys.argv
    use_pdf = None
    if "--pdf" in sys.argv:
        i = sys.argv.index("--pdf")
        if i + 1 < len(sys.argv):
            use_pdf = sys.argv[i + 1]
    want_json = "--json" in sys.argv

    tmp = tempfile.mkdtemp(prefix="nb_selftest_")
    checks = []

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:400]})
        return ok

    try:
        pdf = use_pdf or make_test_pdf(os.path.join(tmp, "selftest.pdf"))
        check("准备 PDF", os.path.isfile(pdf), pdf)

        # ---- 1. 文档能打开、页数与文本层对得上
        doc = nb_pdf.Doc(pdf)
        npages = doc.npages
        empty = doc.empty_pages()
        p1 = doc.page_text(1)
        doc.close()
        check("PDF 可打开", npages >= 1, "页数 %d" % npages)
        check("有文本层（未触发 OCR）", len(empty) == 0, "空白页 %d" % len(empty))
        check("首页能取到正文", "impurit" in nb_pdf.norm_sig(p1).lower() or
              len(nb_pdf.norm_sig(p1)) > 80, "%d 字符" % len(p1))

        # ---- 2. 引文抽取：有句子、都带页码、不含套话
        rows = nb_quote.extract(pdf)
        check("抽到候选引文", len(rows) >= 6, "%d 句" % len(rows))
        check("每句都带页码", all(isinstance(r.get("page"), int) and r["page"] >= 1
                                for r in rows), "")
        boiler = [r for r in rows if any(k in r["text"].lower() for k in
                                         ("terms and conditions", "downloaded from",
                                          "creative commons", "all rights reserved"))]
        check("无出版方套话", len(boiler) == 0, "%d 条" % len(boiler))

        # ---- 3. 章节骨架
        secs = nb_scaffold.guess_sections(pdf, with_pages=True)
        check("猜出章节", len(secs) >= 2, str(secs))
        check("章节带页码", all(isinstance(s[1], int) for s in secs), str(secs))

        # ---- 4. 草稿模式
        draft_path = os.path.join(tmp, "draft.md")
        dp, dn = nb_quote.build_draft(pdf, draft_path)
        dtext = open(draft_path, encoding="utf-8").read() if dp else ""
        check("生成草稿", dp is not None and dn >= 3, "%d 条" % dn)
        check("草稿每条都抄了原文", dtext.count('【p') >= 3 and '""' not in dtext, "")

        # ---- 5. 合格笔记应该全过
        good = os.path.join(tmp, "good.md")
        open(good, "w", encoding="utf-8").write(GOOD_NOTE)
        gs = nb_verify.verify(good, pdf, verbose=False)
        summ = gs["summary"]
        check("合格笔记全部通过", summ["passed"], "OK=%d/%d 通过率 %.1f%%" %
              (summ["OK"], summ["entries"], summ["pass_rate"] * 100))
        check("合格笔记无失败项", summ["NOT_FOUND"] == 0 and summ["WRONG_PAGE"] == 0,
              "NOT_FOUND=%d WRONG_PAGE=%d" % (summ["NOT_FOUND"], summ["WRONG_PAGE"]))

        # ---- 6. 掺错笔记应该被抓
        bad = os.path.join(tmp, "bad.md")
        open(bad, "w", encoding="utf-8").write(BAD_NOTE)
        bs = nb_verify.verify(bad, pdf, verbose=False)
        bsum = bs["summary"]
        check("掺错笔记被判失败", not bsum["passed"], "通过率 %.1f%%" % (bsum["pass_rate"] * 100))
        check("抓到页码错位", bsum["WRONG_PAGE"] >= 1, "WRONG_PAGE=%d" % bsum["WRONG_PAGE"])
        check("抓到编造引文", bsum["NOT_FOUND"] >= 1, "NOT_FOUND=%d" % bsum["NOT_FOUND"])
        check("抓到缺引文", bsum["NO_QUOTE"] >= 1, "NO_QUOTE=%d" % bsum["NO_QUOTE"])
        check("抓到缺页码", bsum["NO_PAGE"] >= 1, "NO_PAGE=%d" % bsum["NO_PAGE"])

        # ---- 7. 主观小节不参与校验
        check("「我的判断」不计入", summ.get("skipped_subjective", 0) >= 1,
              "skipped_subjective=%d" % summ.get("skipped_subjective", 0))

        # ---- 8. 语义反转检测
        rev = os.path.join(tmp, "rev.md")
        open(rev, "w", encoding="utf-8").write(REVERSE_NOTE)
        # check() 返回 (rows, weak, suspicious) 三元组
        _rows, _weak, _susp = nb_claims.check(rev)
        check("提示语义反转", len(_weak) >= 1,
              "低重合 %d 条 / 几乎无重合 %d 条" % (len(_weak), len(_susp)))

        # ---- 9. 零文本层 PDF 要明确拒答而不是逐条报错
        scan = os.path.join(tmp, "notxt.pdf")
        d = pymupdf.open()
        pg = d.new_page(width=595, height=842)
        pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 100, 100))
        pix.samples_mv[:] = bytes([240] * (100 * 100))
        pg.insert_image(pymupdf.Rect(60, 60, 545, 780), stream=pix.tobytes("png"))
        d.save(scan)
        d.close()
        ss = nb_verify.verify(good, scan, verbose=False)
        check("零文本层 PDF 明确拒答",
              ss["summary"].get("no_text_layer") is True,
              str(ss["summary"].get("no_text_layer")))

        # ---- 10. 案例结构化结果（交付要求）
        case = nb_verify.build_case_result(good, pdf, gs)
        need = ["input", "main_result", "evidence", "status", "uncertainty"]
        miss = [k for k in need if k not in case]
        check("案例结构化结果字段齐全", not miss,
              "缺失 %s" % miss if miss else "5 个必填块齐全")
        check("结果里带输入哈希", bool(case["input"].get("pdf_sha256"))
              and bool(case["input"].get("note_sha256")),
              "pdf/note 各 64 位 sha256")
        badcase = nb_verify.build_case_result(bad, pdf, bs)
        check("掺错笔记的状态是 partial", badcase["status"]["state"] == "partial",
              "%s / uncertainty %d 条"
              % (badcase["status"]["state"], badcase["uncertainty"]["count"]))
        check("成功笔记的状态是 success",
              case["status"]["state"] == "success",
              "%s" % case["status"]["state"])
        refcase = nb_verify.build_case_result(good, scan, ss)
        check("拒答场景状态是 refused", refcase["status"]["state"] == "refused",
              "%s" % refcase["status"]["state"])

        # ---- 11. Harbor 入口端到端（case.json → result.json）
        import subprocess
        import nb_case_runner
        run_out = os.path.join(tmp, "run_out")
        run_work = os.path.join(tmp, "run_work")
        rcode = subprocess.call(
            [sys.executable, os.path.join(HERE, "scripts", "nb_case_runner.py"),
             "--pdf", pdf, "--out", run_out, "--work", run_work],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        rj = {}
        if os.path.isfile(os.path.join(run_out, "result.json")):
            with open(os.path.join(run_out, "result.json"), encoding="utf-8") as f:
                rj = json.load(f)
        check("Harbor 入口端到端成功", rcode == 0 and rj.get("status", {}).get("state") == "success",
              "exit=%d state=%s" % (rcode, rj.get("status", {}).get("state")))
        need = ["input", "main_result", "evidence", "status", "uncertainty"]
        check("Harbor result.json 五块齐全",
              all(k in rj for k in need) and rj.get("case_id") is not None,
              "case_id=%r" % rj.get("case_id"))

    finally:
        if ap_keep:
            print("[selftest] 中间产物保留在: %s" % tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)

    npass = sum(1 for c in checks if c["ok"])
    if want_json:
        print(json.dumps({"passed": npass, "total": len(checks), "checks": checks},
                         ensure_ascii=False, indent=1))
    else:
        for c in checks:
            print(("  [OK]   " if c["ok"] else "  [FAIL] ") + c["name"] +
                  (("  —— " + c["detail"]) if c["detail"] else ""))
        print("\n[selftest] 通过 %d/%d" % (npass, len(checks)))
    return 0 if npass == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
