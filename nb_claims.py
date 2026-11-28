# -*- coding: utf-8 -*-
"""
nb_claims.py —— 检查「结论文字」和「引文」是否在说同一件事。

为什么需要它：
    nb_verify.py 只回答「这段引文是不是真的在那一页」，不回答
    「这条结论是不是这句引文推出来的」。实测过一个真实漏洞：

        - 智谱的核心创新是完全抛弃了 Transformer 架构【p6】"智谱核心创新包括自回归空白填充预训练目标"

    引文 p6 真实存在，verify 判 OK，但结论跟引文意思相反。
    这是「引文真、结论假」的组合拳，也是 AI 写综述最危险的一种错法。

做法（刻意保守，只报可疑，不做判断）：
    把引文拆成实词集合，看结论里有多少个实词能在引文里找到。
    覆盖率过低 → 说明结论几乎没用到引文里的话，很可能各说各话。
    中文按 2-gram 处理（不分词，避免依赖 jieba），英文按词。

它给你的不是一个判决，是一个分数：
    coverage >= 0.35  看下一个
    0.15 ~ 0.35       提醒「结论和引文用词差异较大，请人工确认」
    < 0.15            标记「结论与引文几乎无共同实词」

用法:
    python nb_claims.py 笔记.md
    python nb_claims.py 笔记.md --strict    # 有低覆盖就退出码 1
"""

import sys, os, re, json, argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CITE_RE = re.compile(
    r"[【\[]\s*p?\.?\s*(\d+)\s*[】\]]\s*[\"“](.+?)[\"”]\s*$", re.IGNORECASE)
CITE_RE_TAIL = re.compile(
    r"[\"“](.+?)[\"”]\s*[【\[]\s*p?\.?\s*(\d+)\s*[】\]]\s*$", re.IGNORECASE)
BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")
HEADING_RE = re.compile(r"^\s*#{1,6}\s+(.*)$")
HR_RE = re.compile(r"^\s*---+\s*$")
SUBJECTIVE_RE = re.compile(r"我的判断|主观|个人评价|我的看法")
SKIP_SECTION_RE = re.compile(r"引用格式|格式说明|怎么用|使用方法|说明页")
CJK = re.compile(r"[\u4e00-\u9fff]")

# 中文虚词/高频功能词，不承载意义，剔除后剩下的才算「实词」
STOP_CN = set("的了和与是在为把被从对就都也而及以这那有可将会能所其之或则等个中上下不无如已再又更最很")

# 英文停用词
STOP_EN = set("""a an the of in on at to for from by with and or but is are was were be been being
this that these those it its as which who whom whose than then so such not no can could may might
will would shall should do does did done have has had we our you your they their he she his her""".split())


def _tokens(s):
    """把一段文字压成实词集合：中文取 2-gram，英文取词。"""
    s = s.lower()
    out = set()
    # 英文词
    for w in re.findall(r"[a-z][a-z\-]{1,}", s):
        if w not in STOP_EN and len(w) > 2:
            out.add(w)
    # 中文 2-gram（跳过含虚词的组合）
    cn = "".join(ch for ch in s if CJK.match(ch))
    for i in range(len(cn) - 1):
        bg = cn[i:i + 2]
        if bg[0] in STOP_CN and bg[1] in STOP_CN:
            continue
        out.add(bg)
    return out


def _lang(s):
    """粗判语种：CJK 占比 > 0.10 且英文字母占比 < 0.6 视为中文。"""
    if not s:
        return "en"
    cjk = sum(1 for ch in s if CJK.match(ch))
    lat = sum(1 for ch in s if ("a" <= ch.lower() <= "z"))
    total = len([ch for ch in s if not ch.isspace()]) or 1
    if cjk / float(total) > 0.10 and lat / float(total) < 0.6:
        return "zh"
    return "en"


def _coverage(claim, quote):
    """
    claim 的实词有多大比例能在 quote 里找到。
    分母只算 claim，因为我们要问的是「结论有没有依据」，
    而不是「引文有没有被用尽」。

    这里刻意用**严格 2-gram 命中**，不给单字半分。
    早先给过「单字包含算半分」，结果实测放过了一个结论与引文相反的样例：
      结论「智谱的核心创新是完全抛弃了 Transformer 架构」
      引文「智谱核心创新包括自回归空白填充预训练目标」
    两个句子的 2-gram 有一半能靠单字蒙对，覆盖率被抬到阈值以上。
    宁可多报几条让人看一眼，也不能把反向结论判成通过。

    跨语言情况（中文结论 + 英文引文，或反过来）返回 None：
    这时词形根本不重合，任何覆盖率都是 0，测了等于没测，
    必须明确告诉用户「这一条没法自动判断」，而不是报一个 0% 吓人。
    """
    if _lang(claim) != _lang(quote):
        return None
    ct = _tokens(claim)
    qt = _tokens(quote)
    if not ct:
        return 1.0
    if not qt:
        return 0.0
    hit = sum(1 for t in ct if t in qt)
    return round(hit / float(len(ct)), 3)


def parse(path):
    rows = []
    heading = ""
    in_appendix = False
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for lineno, raw in enumerate(f, 1):
            line = raw.rstrip("\n")
            if HR_RE.match(line):
                in_appendix = True
                continue
            mh = HEADING_RE.match(line)
            if mh:
                heading = mh.group(1).strip()
                continue
            mb = BULLET_RE.match(line)
            if not mb:
                continue
            body = mb.group(1).strip()
            if not body or in_appendix:
                continue
            if SUBJECTIVE_RE.search(heading) or SKIP_SECTION_RE.search(heading):
                continue
            page = quote = None
            claim = body
            m = CITE_RE.search(body)
            if m:
                page, quote, claim = int(m.group(1)), m.group(2), body[:m.start()].strip()
            else:
                m2 = CITE_RE_TAIL.search(body)
                if m2:
                    quote, page, claim = m2.group(1), int(m2.group(2)), body[:m2.start()].strip()
            if not quote:
                continue
            claim = re.sub(r"[，,；;、\s]+$", "", claim)
            rows.append({"line": lineno, "heading": heading, "claim": claim,
                         "page": page, "quote": quote,
                         "coverage": _coverage(claim, quote)})
    return rows


def check(path, strict=False):
    rows = parse(path)
    cross = [r for r in rows if r["coverage"] is None]
    weak = [r for r in rows if r["coverage"] is not None and r["coverage"] < 0.35]
    suspicious = [r for r in rows if r["coverage"] is not None and r["coverage"] < 0.15]
    print("=== 结论与引文一致性检查 ===")
    print("笔记: %s" % path)
    print("带引文的结论: %d   用词重合度偏低: %d   几乎无重合: %d   跨语言跳过: %d" %
          (len(rows), len(weak), len(suspicious), len(cross)))
    print("")
    for r in sorted(weak, key=lambda x: x["coverage"]):
        flag = "几乎无共同实词" if r["coverage"] < 0.15 else "用词差异较大"
        print("第 %d 行  %s（重合 %.0f%%）" % (r["line"], flag, r["coverage"] * 100))
        print("  结论: %s" % r["claim"][:80])
        print("  引文: %s" % r["quote"][:80])
        print("")
    if not weak:
        if cross and len(cross) == len(rows):
            print("本次全部 %d 条都是跨语言引用，词形比对用不上，本工具对它们不作判断。" % len(rows))
        elif cross:
            print("同语言的结论与引文都有足够用词重合。")
        else:
            print("所有结论与引文都有足够用词重合。")
    if cross:
        print("")
        print("跨语言条目（%d 条，中文结论引英文原文或反之）：" % len(cross))
        for r in cross[:5]:
            print("  第 %d 行  %s" % (r["line"], r["claim"][:60]))
        print("  → 这类条目没法用词形比对判断，需要人工确认意思是否一致。")
    print("-" * 46)
    print("说明: 这是一个提示器，不是判决器。重合度低也可能只是你换了个说法")
    print("      —— 但换说法本身就该人工确认：换说法最容易被读成另一件事。")
    return rows, weak, suspicious


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="检查笔记里结论与引文是否在用同一批词")
    ap.add_argument("note")
    ap.add_argument("--strict", action="store_true", help="有「几乎无重合」时退出码 1")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    rows, weak, suspicious = check(args.note, args.strict)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    if args.strict and suspicious:
        sys.exit(1)


if __name__ == "__main__":
    main()
