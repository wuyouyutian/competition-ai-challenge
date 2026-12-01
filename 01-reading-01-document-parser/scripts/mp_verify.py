# -*- coding: utf-8 -*-
"""
mp_verify.py —— 解析质量自检（把「解析得对不对」量化成数字）

思路：
    解析结果是从 PDF 文本层抽的。如果文本层本身就是错的（乱码、只抽到半页、
    字体缺失导致丢字），md 里看不出来 —— 它读起来通顺，但数字是错的。
    所以本脚本做**独立复核**：重新把页面渲染成图，用 OCR 认一遍，
    再和解析结果比对字符覆盖率。

指标：
    recall     = OCR 字符中有多少能在解析文本里找到（低 → 解析漏了内容）
    precision  = 解析文本中有多少能在 OCR 里找到（低 → 解析混入乱码/多余内容）
    这两个都不该是 100%（OCR 本身有错），但都在 0.85 以上说明解析没大问题；
    低于 0.6 就是解析失败，必须报告。

用法：
    python mp_verify.py <pdf路径> <解析输出目录> [-n 20] [--dpi 180]
"""

import sys, os, re, json, argparse, random, shutil, subprocess, tempfile

def _winocr_script():
    """Windows OCR 的 PowerShell 脚本路径（源码内嵌在 mp_winocr.py，运行时落临时文件）。"""
    try:
        import mp_winocr
        return mp_winocr.script_path()
    except Exception:
        return None

def _utf8_console():
    """Windows 控制台默认 GBK，中文输出会乱码。强制 UTF-8。"""
    for name in ("stdout", "stderr"):
        st = getattr(sys, name, None)
        if st is None:
            continue
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

_utf8_console()

try:
    import pymupdf
except ImportError:
    try:
        import fitz as pymupdf
    except ImportError:
        sys.stderr.write("\n[mp_verify] 错误: 缺少 pymupdf。安装: pip install pymupdf\n")
        sys.exit(2)


# 只比对「有实意」的字符：去掉空白和标点，降低 OCR 标点差异带来的噪声
def sig_chars(s):
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"[，。、；：？！“”‘’（）【】《》〈〉—…·.,;:?!\"'()\[\]<>/\\|~`@#$%^&*+=_\-]", "", s)
    return s


def char_recall(hay, needle_set):
    """needle_set 中的字符有多少比例出现在 hay 里（按多重集合算）。"""
    from collections import Counter
    h = Counter(hay)
    need = Counter(needle_set)
    hit = 0
    tot = 0
    for ch, n in need.items():
        tot += n
        hit += min(n, h.get(ch, 0))
    return (hit / tot) if tot else 0.0


WIN_PS_CANDIDATES = [
    # Windows.Media.Ocr 依赖 WinRT，只有 powershell.exe（5.1）能加载。
    # pwsh 7 会报 "Unable to find type [Windows.Media.Ocr.OcrEngine...]" 后静默返回空文本，
    # 而且 PATH 里经常没有 powershell（子进程环境尤其常见），所以直接按绝对路径找。
    r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
    r"C:\Windows\Sysnative\WindowsPowerShell\v1.0\powershell.exe",   # 32 位 Python 跑在 64 位系统
]


def _find_windows_powershell():
    """找 Windows PowerShell 5.1；找不到返回 None（不回退 pwsh，见上）。"""
    if sys.platform != "win32":
        return None
    for p in WIN_PS_CANDIDATES:
        if os.path.exists(p):
            return p
    found = shutil.which("powershell")
    if found and "windowspowershell" in found.lower().replace("/", "\\"):
        return found
    return None


def ocr_images(img_paths, outdir, lang="zh-Hans-CN", dpi=180):
    script = _winocr_script()
    if not os.path.exists(script):
        return {}
    ps = _find_windows_powershell()
    if not ps:
        # 不静默降级：复核器拿不到 OCR 就直说，调用方按「无法复核」处理
        sys.stderr.write(
            "[mp_verify] 没有可用的 Windows PowerShell 5.1，无法做 OCR 复核。\n"
            "  期望路径：C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe\n"
        )
        return {}
    listfile = os.path.join(outdir, "_list.txt")
    with open(listfile, "w", encoding="utf-8") as f:
        f.write("\n".join(img_paths))
    subprocess.run(
        [ps, "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-File", script, "-ListFile", listfile, "-OutDir", outdir, "-Lang", lang],
        check=False, capture_output=True, timeout=3600,
    )
    out = {}
    for p in img_paths:
        base = os.path.splitext(os.path.basename(p))[0]
        tp = os.path.join(outdir, base + ".txt")
        if os.path.exists(tp):
            with open(tp, encoding="utf-8", errors="replace") as f:
                out[base] = f.read()
    return out


def verify(pdf_path, parsed_dir, n_sample=20, dpi=180, lang="zh-Hans-CN", verbose=True, seed=20260101):
    log = (lambda *a: print(*a) if verbose else (lambda *a: None))
    stem = os.path.splitext(os.path.basename(pdf_path))[0]
    json_path = os.path.join(parsed_dir, stem + ".json")
    if not os.path.exists(json_path) and os.path.isdir(parsed_dir):
        # 目录里可能有 result.json / *.result.json 这类信封，不能当成解析结果
        cands = [f for f in os.listdir(parsed_dir)
                 if f.endswith(".json") and not f.endswith(".result.json")
                 and not f.endswith(".verify.json") and f != "result.json"]
        if len(cands) == 1:
            json_path = os.path.join(parsed_dir, cands[0])
    if not os.path.exists(json_path):
        sys.stderr.write("[mp_verify] 找不到解析 JSON（应为 <文件名>.json）: %s\n" % json_path)
        return None

    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)
    if "blocks" not in data:
        sys.stderr.write("[mp_verify] %s 不是解析结果（缺 blocks 键），"
                         "请用 mp_parse.py 产出的 <文件名>.json\n" % json_path)
        return None

    # 按页聚合解析文本
    by_page = {}
    for b in data["blocks"]:
        by_page.setdefault(b["page"], []).append(b["text"])
    npages = data["pages"]

    doc = pymupdf.open(pdf_path)
    # 抽样：正文页（跳过第 1 页封面/首页版式复杂），固定随机种子保证可复现。
    # 不固定种子的话，同一份解析结果连跑三次会给出三个不同的分数，无法用来做回归。
    body_pages = list(range(2, npages + 1)) or [1]
    k = min(n_sample, len(body_pages))
    rng = random.Random(seed)
    sample = sorted(rng.sample(body_pages, k)) if k < len(body_pages) else body_pages

    tmpdir = tempfile.mkdtemp(prefix="mpver_")
    imgs, page_of = [], {}
    for pno in sample:
        pix = doc[pno - 1].get_pixmap(dpi=dpi)
        fn = os.path.join(tmpdir, "p%04d.png" % pno)
        pix.save(fn)
        imgs.append(fn)
        page_of["p%04d" % pno] = pno
    doc.close()

    log("[mp_verify] 抽样 %d 页做 OCR 复核 ..." % len(sample))
    ocr = ocr_images(imgs, tmpdir, lang=lang, dpi=dpi)
    if not ocr:
        log("[mp_verify] OCR 不可用，无法复核：本机没有可用的 OCR 后端"
            "（Windows: PowerShell 5.1；Linux/macOS: tesseract + chi_sim）")
        # 明确写出 n/a，避免调用方把「算不出来」误读成「抛异常/没跑」
        print("recall: n/a（本机无 OCR 后端，未做抽样复核）")
        return None

    rows = []
    tot_recall_num = tot_recall_den = 0
    tot_prec_num = tot_prec_den = 0
    for key, txt in ocr.items():
        pno = page_of[key]
        parsed = "\n".join(by_page.get(pno, []))
        a = sig_chars(txt)          # OCR（独立来源）
        b = sig_chars(parsed)       # 解析结果
        if not a and not b:
            continue
        rec = char_recall(b, a)     # OCR 的字符有多少被解析覆盖
        prec = char_recall(a, b)    # 解析的字符有多少被 OCR 覆盖
        rows.append({"page": pno, "ocr_chars": len(a), "parsed_chars": len(b),
                     "recall": round(rec, 3), "precision": round(prec, 3)})
        tot_recall_num += len(a) * rec; tot_recall_den += len(a)
        tot_prec_num += len(b) * prec; tot_prec_den += len(b)

    macro_recall = (tot_recall_num / tot_recall_den) if tot_recall_den else 0.0
    macro_prec = (tot_prec_num / tot_prec_den) if tot_prec_den else 0.0

    verdict = "OK"
    worst = min((r["recall"] for r in rows), default=1.0)
    if worst < 0.60:
        verdict = "FAIL"
    elif worst < 0.85:
        verdict = "WARN"

    result = {
        "pages_total": npages,
        "pages_sampled": len(rows),
        "recall": round(macro_recall, 3),
        "precision": round(macro_prec, 3),
        "worst_page_recall": round(worst, 3),
        "verdict": verdict,
        "per_page": rows,
    }

    # 写报告
    lines = []
    lines.append("=== 解析质量复核（OCR 独立比对） ===")
    lines.append("文件: " + pdf_path)
    lines.append("总页数: %d   抽样: %d 页" % (npages, len(rows)))
    lines.append("整体召回 recall   = %.3f   （OCR 里有多少被解析覆盖）" % macro_recall)
    lines.append("整体精确 precision = %.3f   （解析里有多少被 OCR 佐证）" % macro_prec)
    lines.append("最差单页 recall   = %.3f" % worst)
    lines.append("结论: " + verdict)
    lines.append("")
    lines.append("逐页:")
    lines.append("  页码  OCR字符  解析字符  recall  precision")
    for r in rows:
        lines.append("  %4d  %7d  %8d  %6.3f  %9.3f" % (
            r["page"], r["ocr_chars"], r["parsed_chars"], r["recall"], r["precision"]))
    bad = [r for r in rows if r["recall"] < 0.60]
    if bad:
        lines.append("")
        lines.append("!!! 以下页 recall < 0.60，解析可能漏内容，需人工核对:")
        for r in bad:
            lines.append("    p%d  recall=%.3f" % (r["page"], r["recall"]))

    out_path = os.path.join(parsed_dir, stem + ".verify.txt")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    with open(os.path.join(parsed_dir, stem + ".verify.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    log("\n".join(lines[:8]))
    log("[mp_verify] 报告: " + out_path)
    return result


def main():
    ap = argparse.ArgumentParser(description="解析质量复核")
    ap.add_argument("pdf")
    ap.add_argument("parsed_dir")
    ap.add_argument("-n", "--sample", type=int, default=20)
    ap.add_argument("--seed", type=int, default=20260101, help="抽样随机种子，保证可复现")
    ap.add_argument("--dpi", type=int, default=180)
    ap.add_argument("--lang", default="zh-Hans-CN")
    args = ap.parse_args()
    r = verify(args.pdf, args.parsed_dir, args.sample, args.dpi, args.lang, seed=args.seed)
    if r is None:
        sys.exit(2)
    sys.exit(0 if r["verdict"] != "FAIL" else 1)


if __name__ == "__main__":
    main()
