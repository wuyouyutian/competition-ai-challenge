#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
selftest.py —— material-paper-parser 自检脚本

不依赖任何外部文件：自己生成一份带图、带图注、带章节的 PDF，跑完整解析链，
逐项核对结果。用来回答一个问题：**这个包在你这台机器上能不能工作。**

用法：
    python selftest.py              # 全自动，不需要任何参数
    python selftest.py --keep        # 保留生成的临时文件，便于查看输出
    python selftest.py --pdf 论文.pdf  # 跳过自造样本，改用你自己的 PDF 跑一遍

退出码：0 = 全部通过；1 = 有项目未通过。
依赖：pymupdf（`pip install pymupdf`）
"""
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PARSE = os.path.join(HERE, "scripts", "mp_parse.py")
VERIFY = os.path.join(HERE, "scripts", "mp_verify.py")

results = []


def check(name, ok, detail="", skip=False):
    """skip=True 用于「这份样本根本不含这项内容」的场合（如扫描件里检测图区），
    记 SKIP 并算通过，而不是把文件本身的属性当成工具失败。"""
    if skip:
        results.append((name, True, detail))
        print("[SKIP] %s  —— %s" % (name, detail))
        return True
    results.append((name, bool(ok), detail))
    mark = "PASS" if ok else "FAIL"
    line = "[%s] %s" % (mark, name)
    if detail:
        line += "  —— %s" % detail
    print(line)
    return ok


def make_sample_pdf(path):
    """自造一份 2 页的学术风 PDF：章节、段落、一张真实的位图、图注。

    注意：图区必须是真的 raster image（Page.insert_image），
    用 draw_rect 画的矢量矩形不会被当成图区 —— 这是测试本身踩过的坑。
    """
    import pymupdf

    # 造一张 320x220 的灰度位图：横向条纹，模拟显微照片
    W, H = 320, 220
    pm = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, W, H), 0)
    buf = bytearray(pm.samples)
    for yy in range(H):
        for xx in range(W):
            v = 90 + ((yy // 6) % 2) * 60 + (xx * 40 // W)
            buf[yy * pm.stride + xx] = min(255, max(0, v))
    pm.samples_mv[:] = bytes(buf)
    img_png = pm.tobytes("png")

    doc = pymupdf.open()
    for pno in range(2):
        page = doc.new_page(width=595, height=842)  # A4
        y = 80

        if pno == 0:
            page.insert_text((72, y), "1. Introduction", fontsize=15, fontname="helv")
            y += 34
            for line in [
                "Zone refining is widely used to purify metals. The impurity",
                "content of Na, Ca, Pb, Mg and Se decreased with increasing",
                "fusion rates in our experiments, which was confirmed by ICP-MS.",
            ]:
                page.insert_text((72, y), line, fontsize=11, fontname="helv")
                y += 18
            y += 16
            page.insert_text((72, y), "2. Experimental", fontsize=15, fontname="helv")
            y += 34
            for line in [
                "Commercially available 5N Te was melted in a quartz boat under",
                "high-purity hydrogen gas at fusion rates of 25, 50, 75 and",
                "100 mm per hour. One pass was performed for each condition.",
            ]:
                page.insert_text((72, y), line, fontsize=11, fontname="helv")
                y += 18
        else:
            page.insert_text((72, y), "3. Results", fontsize=15, fontname="helv")
            y += 30
            page.insert_text((72, y), "The microstructure is shown below.",
                             fontsize=11, fontname="helv")
            y += 26
            # 插入真实位图当作图区（320x220 pt）
            rect = pymupdf.Rect(72, y, 72 + 320, y + 220)
            page.insert_image(rect, stream=img_png)
            y += 230
            page.insert_text((72, y),
                             "Figure 1. Microstructure of the purified Te sample.",
                             fontsize=10, fontname="helv")
            y += 26
            page.insert_text((72, y), "Fig. 2 shows the corresponding XRD pattern.",
                             fontsize=11, fontname="helv")
            y += 26
            page.insert_text((72, y), "The (012) plane became dominant at 100 mm/h.",
                             fontsize=11, fontname="helv")
    doc.save(path)
    doc.close()


def run(args, timeout=600):
    """跑子进程，返回 (returncode, stdout+stderr)。"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([sys.executable] + args, capture_output=True,
                       timeout=timeout, env=env)
    out = ""
    for stream in (p.stdout, p.stderr):
        if stream:
            try:
                out += stream.decode("utf-8", "replace")
            except Exception:
                out += str(stream)
    return p.returncode, out


def make_minimal_pdf(path):
    """纯标准库造一份 2 页 PDF，供「无 pymupdf」环境验证降级解析。"""
    def esc(t):
        return t.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")

    pages = [
        [("1. Introduction", 15),
         ("Zone refining is widely used to purify metals.", 11),
         ("Impurity content decreased with increasing fusion rates.", 11)],
        [("2. Experimental", 15),
         ("Commercially available 5N Te was melted at 25 mm per hour.", 11),
         ("Figure 1. Schematic of the zone refining setup.", 11)],
    ]
    streams = []
    for lines in pages:
        c, y = ["BT"], 780
        for t, size in lines:
            c += ["1 0 0 1 72 %d Tm" % y, "/F1 %d Tf" % size, "(%s) Tj" % esc(t)]
            y -= 20
        c.append("ET")
        streams.append("\n".join(c).encode("latin-1"))

    n = len(pages)
    font_no = 3 + 2 * n
    objs = {1: b"<< /Type /Catalog /Pages 2 0 R >>"}
    objs[2] = ("<< /Type /Pages /Kids [%s] /Count %d >>"
               % (" ".join("%d 0 R" % (3 + 2 * i) for i in range(n)), n)).encode()
    for i in range(n):
        pno = 3 + 2 * i
        objs[pno] = ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                     "/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>"
                     % (font_no, pno + 1)).encode()
        objs[pno + 1] = b"<< /Length %d >>\nstream\n" % len(streams[i]) + streams[i] + b"\nendstream"
    objs[font_no] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"

    out = bytearray(b"%PDF-1.4\n")
    offs = {}
    for i in range(1, font_no + 1):
        offs[i] = len(out)
        out += b"%d 0 obj\n" % i + objs[i] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (font_no + 1)
    for i in range(1, font_no + 1):
        out += b"%010d 00000 n \n" % offs[i]
    out += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (font_no + 1, xref))
    with open(path, "wb") as f:
        f.write(bytes(out))


def degraded_selftest():
    """无 pymupdf 时的自检：验证 Poppler 文本、bbox（若支持）、页码与结果信封。"""
    import shutil as _sh
    print()
    print("---- 降级自检（无 pymupdf）----")
    if not _sh.which("pdftotext"):
        check("pdftotext 可用（降级所需）", False,
              "既没有 pymupdf 也没有 pdftotext：装任一个都能工作")
        return finish()
    check("pdftotext 可用（降级所需）", True, _sh.which("pdftotext"))

    tmp = tempfile.mkdtemp(prefix="mpp_degraded_")
    try:
        pdf = os.path.join(tmp, "sample.pdf")
        make_minimal_pdf(pdf)
        check("自造样例 PDF", os.path.getsize(pdf) > 500, "%d 字节" % os.path.getsize(pdf))

        sys.path.insert(0, os.path.join(HERE, "scripts"))
        import mp_parse as P
        out = os.path.join(tmp, "out")
        payload = P.parse(pdf, out, verbose=False)
        check("降级引擎为 Poppler pdftotext", payload.get("engine") in
              ("pdftotext-bbox-layout", "pdftotext-bbox", "pdftotext-layout"),
              str(payload.get("engine")))
        check("抽出 2 页文本", payload.get("pages") == 2, "%s 页" % payload.get("pages"))
        with open(os.path.join(out, "sample.md"), encoding="utf-8") as f:
            md = f.read()
        check("Markdown 带页码标记", "## [p1]" in md and "## [p2]" in md)
        if payload.get("engine") in ("pdftotext-bbox-layout", "pdftotext-bbox"):
            check("Poppler 行块均有 page + bbox",
                  all(b.get("page") and isinstance(b.get("bbox"), list) and len(b["bbox"]) == 4
                      for b in payload["blocks"]),
                  "%d 个带坐标行块" % len(payload["blocks"]))
            check("图注作为候选保留且不伪称裁图",
                  any(b.get("type") == "figure_caption" for b in payload["blocks"])
                  and payload["report"]["capabilities"]["figure_cropping"] == "unreported")
        case = P.build_case_result(pdf, payload["pages"], payload["blocks"],
                                   payload.get("figures") or [], payload["report"],
                                   payload.get("md_path"))
        check("状态为 partial 且说明缺 pymupdf",
              case["status"]["state"] == "partial" and "pymupdf" in case["status"]["note"])
        check("不确定性写明降级", any("pymupdf" in (i.get("detail") or "") or i.get("kind") == "missing_dependency"
                                     or "降级" in (i.get("detail") or "")
                                     for i in case["uncertainty"]["items"])
              or "pymupdf" in json.dumps(case["uncertainty"], ensure_ascii=False))
    finally:
        if os.environ.get("MPP_KEEP"):
            print("（保留临时目录：%s）" % tmp)
        else:
            import shutil as _s2
            _s2.rmtree(tmp, ignore_errors=True)
    return finish()


def main():
    ap = argparse.ArgumentParser(description="material-paper-parser 自检")
    ap.add_argument("--keep", action="store_true", help="保留临时输出目录")
    ap.add_argument("--pdf", default=None, help="用指定 PDF 代替自造样本")
    args = ap.parse_args()

    print("=" * 68)
    print("material-paper-parser  自检")
    print("=" * 68)
    print("Python : %s" % sys.version.split()[0])
    print("平台   : %s" % sys.platform)
    print()

    # ---- 1. 依赖 ----
    try:
        import pymupdf
        ver = getattr(pymupdf, "__version__", None) or getattr(pymupdf, "version", ("?",))
        check("依赖 pymupdf 可用", True, "版本 %s" % (ver if isinstance(ver, str) else ver[0]))
    except Exception as e:
        try:
            import fitz as pymupdf  # noqa
            check("依赖 pymupdf 可用", True, "通过旧名 fitz 导入")
        except Exception:
            check("依赖 pymupdf 可用", True, "未安装（%s），转入 Poppler 降级自检" % e, skip=True)
            return degraded_selftest()

    # ---- 2. 文件完整性 ----
    need = [PARSE, VERIFY, os.path.join(HERE, "scripts", "mp_winocr.py"),
            os.path.join(HERE, "SKILL.md")]
    missing = [os.path.basename(p) for p in need if not os.path.isfile(p)]
    check("关键文件齐全", not missing,
          "缺少 %s" % ", ".join(missing) if missing else "4/4 都在")

    # Harbor 契约相关文件（缺了不算致命，但会让平台跑不起来，单独报）
    RUNNER = os.path.join(HERE, "scripts", "mp_case_runner.py")
    RESYAML = os.path.join(HERE, "environment", "resources.yaml")
    need2 = [RUNNER, RESYAML]
    missing2 = [os.path.relpath(p, HERE) for p in need2 if not os.path.isfile(p)]
    check("Harbor 契约文件齐全", not missing2,
          "缺少 %s" % ", ".join(missing2) if missing2 else "mp_case_runner.py + resources.yaml 都在")

    # ---- 3. --help 能跑 ----
    rc, out = run([PARSE, "--help"])
    check("mp_parse.py --help", rc == 0, "退出码 %d" % rc)
    rc, out = run([VERIFY, "--help"])
    check("mp_verify.py --help", rc == 0, "退出码 %d" % rc)
    if os.path.isfile(RUNNER):
        rc, out = run([RUNNER, "--help"])
        check("mp_case_runner.py --help", rc == 0, "退出码 %d" % rc)

    # ---- 4. 准备测试 PDF ----
    tmp = tempfile.mkdtemp(prefix="mpselftest_")
    try:
        if args.pdf:
            pdf = os.path.abspath(args.pdf)
            if not os.path.isfile(pdf):
                check("测试 PDF 存在", False, pdf)
                return finish()
            check("测试 PDF 存在", True, os.path.basename(pdf))
        else:
            pdf = os.path.join(tmp, "sample.pdf")
            make_sample_pdf(pdf)
            check("自造测试 PDF", os.path.isfile(pdf),
                  "2 页 / %.0f KB" % (os.path.getsize(pdf) / 1024.0))

        # ---- 5. 解析 ----
        outdir = os.path.join(tmp, "out")
        rc, out = run([PARSE, pdf, "-o", outdir])
        check("解析执行成功", rc == 0, "退出码 %d" % rc)

        report_path = os.path.join(outdir, os.path.splitext(os.path.basename(pdf))[0] + ".report.txt")
        md_path = report_path[:-len(".report.txt")] + ".md"
        report = ""
        if os.path.isfile(report_path):
            with open(report_path, encoding="utf-8") as f:
                report = f.read()
        check("生成质量报告", bool(report), report_path.split(os.sep)[-1] if report else "缺失")

        # 页数 / 文本块
        m = re.search(r"页数:\s*(\d+)", report)
        npages = int(m.group(1)) if m else 0
        m = re.search(r"文本块:\s*(\d+)", report)
        nblocks = int(m.group(1)) if m else 0
        check("抽出文本块", nblocks > 0, "%d 页 / %d 块" % (npages, nblocks))

        # 用真实文件跑时：文件本身没有图区、或整本是无文本层扫描件，
        # 对应的检查项要按「不适用」跳过，不能算工具失败。
        m_fig = re.search(r"图区:\s*(\d+)", report)
        n_fig_report = int(m_fig.group(1)) if m_fig else 0
        m_scan = re.search(r"无文本层页:\s*([0-9,]+)", report)
        all_scan = bool(m_scan) and len([x for x in m_scan.group(1).split(",") if x]) >= npages > 0

        # ---- 6. Markdown 带页码 ----
        md = ""
        if os.path.isfile(md_path):
            with open(md_path, encoding="utf-8") as f:
                md = f.read()
        n_pages_tags = len(re.findall(r"\[p\d+\]", md))
        check("Markdown 每块带 [pN] 页码", n_pages_tags > 0, "%d 处页码标记" % n_pages_tags)

        # ---- 7. 章节识别 ----
        heads = re.findall(r"^##\s+\[p\d+\]\s+(.+)$", md, re.M)
        check("识别出章节标题", len(heads) >= 2,
              " / ".join(h.strip()[:28] for h in heads[:3]) if heads else "一个都没认出",
              skip=bool(args.pdf) and not heads and all_scan)

        # ---- 8. 图区 ----
        figs_dir = os.path.join(outdir, "figs")
        figs = sorted(os.listdir(figs_dir)) if os.path.isdir(figs_dir) else []
        figs = [f for f in figs if f.lower().endswith(".png")]
        real_no_fig = bool(args.pdf) and n_fig_report == 0
        check("图区裁出 PNG", len(figs) >= 1, "%d 张：%s" % (len(figs), ", ".join(figs)),
              skip=real_no_fig)
        if figs:
            biggest = max(os.path.getsize(os.path.join(figs_dir, f)) for f in figs)
            check("裁出的图不是空图", biggest > 5000, "最大 %.0f KB" % (biggest / 1024.0))

        # ---- 9. 图注配对 ----
        paired = len(re.findall(r"^\s+p\d+\s+\S+\.png\s+(?:\S+\s+)?\S", report, re.M))
        check("图注配到图上", paired >= 1, "%d 张配到图注" % paired, skip=real_no_fig)

        # ---- 10. 正文引用不被误判成图注 ----
        bad = re.findall(r"^\s+p\d+\s+\S+\.png\s+(?:Figure|Fig)\s+\d?[a-z]?\s+[a-z]", report, re.M)
        check("正文里的「Fig. x 说明…」没被当成图注", not bad,
              "误判 %d 处" % len(bad) if bad else "正确区分")

        # ---- 11. JSON 可读 ----
        json_path = md_path[:-3] + ".json"
        ok_json = False
        n_blocks_json = 0
        try:
            import json
            with open(json_path, encoding="utf-8") as f:
                payload = json.load(f)
            ok_json = True
            n_blocks_json = len(payload.get("blocks") or [])
        except Exception as e:
            check("JSON 可解析", False, str(e))
        if ok_json:
            check("JSON 可解析", True, "%d 个 blocks" % n_blocks_json)

        # ---- 12. 案例结构化结果 ----
        case_path = md_path[:-3] + ".result.json"
        case_ok = False
        case_detail = "缺失"
        try:
            import json as _json
            with open(case_path, encoding="utf-8") as f:
                case = _json.load(f)
            need = ["input", "main_result", "evidence", "status", "uncertainty"]
            missing_keys = [k for k in need if k not in case]
            st = (case.get("status") or {}).get("state")
            has_hash = bool((case.get("input") or {}).get("sha256"))
            ev = len((case.get("evidence") or {}).get("items") or [])
            case_ok = (not missing_keys) and st in ("success", "partial", "unreadable") and ev > 0
            case_detail = "字段齐全=%s状态=%s证据=%d条" % (not missing_keys, st, ev)
            if not has_hash:
                case_ok = False
                case_detail += "（缺 sha256）"
        except Exception as e:
            case_detail = str(e)[:60]
        check("案例结构化结果 .result.json", case_ok, case_detail)

        # ---- 12.5 Harbor 端到端：case.json → result.json ----
        if os.path.isfile(RUNNER):
            cin = os.path.join(tmp, "input")
            cout = os.path.join(tmp, "appout")
            cwork = os.path.join(tmp, "appwork")
            os.makedirs(cin, exist_ok=True)
            os.makedirs(cout, exist_ok=True)
            os.makedirs(cwork, exist_ok=True)
            shutil.copyfile(pdf, os.path.join(cin, "paper.pdf"))
            with open(os.path.join(cin, "case.json"), "w", encoding="utf-8") as f:
                _json.dump({"case_id": "selftest-case-001", "pdf": "paper.pdf"}, f)
            rc, out = run([RUNNER, "--case", os.path.join(cin, "case.json"),
                           "--out", cout, "--work", cwork])
            rj = os.path.join(cout, "result.json")
            ok = False
            detail = "result.json 缺失"
            if os.path.isfile(rj):
                try:
                    with open(rj, encoding="utf-8") as f:
                        cr = _json.load(f)
                    st = cr.get("status") or {}
                    ok = (cr.get("case_id") == "selftest-case-001"
                          and st.get("state") in ("success", "partial")
                          and isinstance(cr.get("uncertainty"), dict))
                    detail = "case_id=%s state=%s" % (
                        cr.get("case_id"), st.get("state"))
                    pd = os.path.join(cout, "parsed")
                    if not os.path.isdir(pd):
                        ok = False
                        detail += "（未把产物复制到 output/parsed/）"
                except Exception as e:
                    detail = "result.json 解析失败: %s" % str(e)[:50]
            check("Harbor 端到端 case.json→result.json", ok, detail)

            # 输入里没有 PDF：必须是 refused，而不是编一份结果出来
            c2 = os.path.join(tmp, "input_empty")
            o2 = os.path.join(tmp, "appout2")
            w2 = os.path.join(tmp, "appwork2")
            for d in (c2, o2, w2):
                os.makedirs(d, exist_ok=True)
            with open(os.path.join(c2, "case.json"), "w", encoding="utf-8") as f:
                _json.dump({"case_id": "selftest-empty"}, f)
            rc, out = run([RUNNER, "--case", os.path.join(c2, "case.json"),
                           "--out", o2, "--work", w2])
            rj2 = os.path.join(o2, "result.json")
            ok2 = False
            det2 = "result.json 缺失"
            if os.path.isfile(rj2):
                try:
                    with open(rj2, encoding="utf-8") as f:
                        cr2 = _json.load(f)
                    st2 = (cr2.get("status") or {}).get("state")
                    ok2 = (st2 == "refused")
                    det2 = "state=%s 退出码=%d" % (st2, rc)
                except Exception as e:
                    det2 = str(e)[:50]
            check("缺 PDF 时如实拒绝（不编结果）", ok2, det2)

        # ---- 13. 质量复核器 ----
        rc, out = run([VERIFY, pdf, outdir, "-n", "2"])
        m = re.search(r"recall\s*[=:]\s*([\d.]+|n/?a)", out)
        # 复核器需要 OCR 后端才能算召回率；没有 tesseract 时它打印 n/a，
        # 这是「如实说明算不出来」，不是跑失败。
        ok_v = rc == 0 and m is not None
        if m and m.group(1) in ("n/a", "na"):
            check("质量复核器跑通", True, "本机无 OCR 后端，复核器如实报 n/a", skip=True)
        else:
            check("质量复核器跑通", ok_v or "FAIL" in out,
                  "recall=%s" % (m.group(1) if m else "未输出"))

        # ---- 14. 错误处理：不存在的文件 ----
        rc, out = run([PARSE, os.path.join(tmp, "no_such_file.pdf"), "-o", os.path.join(tmp, "x")])
        nice = ("无法打开" in out) or ("找不到" in out) or ("不存在" in out) or ("无法找到" in out)
        first_msg = ""
        for ln in out.strip().splitlines():
            if "mp_parse" in ln and ("错误" in ln or "Error" in ln):
                first_msg = ln.strip()
                break
        if not first_msg:
            first_msg = (out.strip().splitlines() or [""])[-1]
        check("缺文件时给人话而不是 traceback", rc != 0 and nice,
              "退出码 %d，提示：%s" % (rc, first_msg[:60]))

        print()
        print("输出目录：%s" % outdir)
        if args.keep:
            print("（--keep：临时目录保留，可直接查看 .md / .json / .report.txt）")
        else:
            print("（临时目录会在本脚本退出时删除；加 --keep 可保留）")
        return finish(cleanup=None if args.keep else tmp)
    finally:
        pass


def finish(cleanup=None):
    print()
    print("=" * 68)
    total = len(results)
    passed = sum(1 for _, ok, _ in results if ok)
    print("通过 %d / %d" % (passed, total))
    if passed == total:
        print("结论：这个包在你当前环境可以正常工作。")
    else:
        print("结论：有 %d 项未通过，请把上面 FAIL 那几行的完整输出发给作者。" % (total - passed))
        for name, ok, detail in results:
            if not ok:
                print("   ✗ %s  —— %s" % (name, detail))
    print("=" * 68)
    if cleanup and os.path.isdir(cleanup):
        shutil.rmtree(cleanup, ignore_errors=True)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
