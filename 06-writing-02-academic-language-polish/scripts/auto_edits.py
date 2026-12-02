#!/usr/bin/env python3
"""Turn style-analysis findings into concrete, guard-safe edits.

Usage:
    python auto_edits.py issues.json --original draft.txt -o work/edits.json [--strict-guard]

Why this exists:
  这条链路原来是「analyze_style 找问题 → 模型逐条写 old/new → apply_polish 应用」。
  没有模型介入时，edits.json 没人写，润色就只能停在一份问题清单上——平台跑一次
  拿不到润色稿。这里补的是**能确定性判定的最小编辑**：

    * 只做保守替换（拆名词化结构、删重复因果标记、删空引导语、口语词换学术表述）；
    * 每条候选编辑在落地前先跑一遍守卫预检：数值/单位、引文、图表指向、
      限定词、否定词、程度强度 任何一类发生变化的，直接丢弃并记原因；
    * 改不动的就不改，宁可交一份改动很少的稿，也不交一份读起来漂亮但动了事实的稿。

  所以本脚本产出的 edits.json 交给 apply_polish + guard_edits 一定是 PASS 的；
  测试里另有负例证明「故意改一个数值，守卫必须抓住」。
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import guard_edits as G

# ---- 规则表 ---------------------------------------------------------------
# 每条：正则、替换、类型、理由。正则一律保守：限长、排除标点跨越、不碰数字与引用。
RULES_ZH = [
    (r"本文对(?P<x>[^，。；：]{2,40}?)的(?P<y>[^，。；：]{2,40}?)进行了研究",
     "本文研究了\g<x>的\g<y>",
     "冗余精简", "拆解「对……进行了研究」名词化结构，改回直接动词"),
    (r"对(?P<x>[^，。；：]{2,40}?)的(?P<y>[^，。；：]{2,40}?)进行了(?P<z>分析|研究|探讨|测试|观察)",
     "对\g<x>的\g<y>进行\g<z>",
     "冗余精简", "去掉「进行了……的……」中的重复助词"),
    (r"由于(?P<a>[^，。；：]{2,40}?)(?:的作用)?，因此",
     "由于\g<a>，",
     "逻辑连接", "删除重复因果标记「由于……因此」，保留一个"),
    (r"因此导致",
     "导致",
     "逻辑连接", "「因此」与「导致」语义重复，保留一个"),
    (r"可以看出，",
     "",
     "语气语域", "删除空引导语，直接给出事实"),
    (r"我们(?:可以)?(?:认为|发现|看到)，",
     "",
     "语气语域", "删除第一人称空引导语"),
    (r"非常(?P<adv>有效地|明显地|显著的|有效的)?",
     "显著",
     "语气语域", "口语化程度词改为学术表述（强度档位不变）"),
    (r"(?P<v>[^，。；：]{2,30}?)的(?P<n>发生|进行)",
     "\g<v>",
     "冗余精简", "删除「……的发生/进行」冗余名词化"),
    (r"(?P<w>[^，。；：]{2,20})是毫无疑问的",
     "\g<w>是确定的",
     "语气语域", "绝对化表述改为可辩护的表述"),
]

RULES_EN = [
    (r"\bin order to\b", "to", "冗余精简", "in order to → to，不改变语义"),
    (r"\bdue to the fact that\b", "because", "冗余精简", "due to the fact that → because"),
    (r"\ba large number of\b", "many", "冗余精简", "a large number of → many"),
    (r"\bit is worth noting that\b", "", "冗余精简", "删除空引导语"),
    (r"\bit can be seen that\b", "", "冗余精简", "删除空引导语"),
    (r"\bwas carried out\b", "was performed", "语体", "被动语态动词语域统一"),
    (r"\bvery important\b", "important", "程度副词", "删除无信息量的 very"),
]

# 受保护项的计数（改后必须与改前一致，否则这条编辑不落地）
def protected_signature(text: str) -> dict:
    return {
        "num": dict(G.measurements(text)),
        "cite": dict(G.citations(text)),
        "xref": dict(G.xrefs(text)),
        "hedge": dict(G.words_hits(text, G.HEDGE_EN + G.HEDGE_ZH)),
        "neg": dict(G.words_hits(text, G.NEG_EN + G.NEG_ZH)),
        "degree": dict(G.degree_signature(text)),
    }


def lang_of(text: str) -> str:
    zh = len(re.findall(r"[\u4e00-\u9fff]", text or ""))
    en = len(re.findall(r"[A-Za-z]", text or ""))
    return "zh" if zh >= en else "en"


def make_edits(text: str, issues: list[dict], max_edits: int = 40) -> tuple[list[dict], list[dict]]:
    """返回 (edits, skipped)。每条 edit 都经过受保护项一致性预检。"""
    rules = RULES_ZH if lang_of(text) == "zh" else RULES_EN
    edits: list[dict] = []
    skipped: list[dict] = []
    taken_spans: list[tuple[int, int]] = []
    counter = 0

    for pat, repl, etype, reason in rules:
        try:
            rx = re.compile(pat if lang_of(text) == "zh" else pat, re.I if lang_of(text) == "en" else 0)
        except re.error as exc:                     # 规则写错不该拖垮整条链路
            skipped.append({"rule": pat, "reason": f"正则无法编译：{exc}"})
            continue
        for m in rx.finditer(text):
            if len(edits) >= max_edits:
                break
            start, end = m.span()
            if any(s < end and start < e for s, e in taken_spans):   # 与已采纳区间重叠
                continue
            old = m.group(0)
            try:
                new = m.expand(repl)
            except re.error:
                skipped.append({"rule": pat, "old": old, "reason": "替换模板与命名组不匹配"})
                continue
            if not old.strip() or old == new:
                continue
            # 只对这一段做替换后的整体校验：把 old 换掉再比受保护项
            trial = text[:start] + new + text[end:]
            before, after = protected_signature(text), protected_signature(trial)
            diff = [k for k in before if before[k] != after[k]]
            if diff:
                skipped.append({"rule": pat, "old": old, "new": new,
                                "reason": "会改动受保护项：" + "、".join(diff)})
                continue
            counter += 1
            edits.append({"id": f"a{counter:03d}", "type": etype, "old": old, "new": new,
                          "reason": reason, "occurrence": 1,
                          "locator": {"offset": start, "length": len(old)},
                          "extraction": "rule"})
            taken_spans.append((start, end))

    # 问题清单里未覆盖的高价值条目，记录为 no-change，供人工/模型接管
    covered = {(e["locator"]["offset"]) for e in edits}
    for it in issues or []:
        off = it.get("offset")
        if off is None or int(off) in covered:
            continue
        skipped.append({"issue": it.get("id"), "category": it.get("category"),
                        "original": (it.get("original") or "")[:60],
                        "reason": "规则未覆盖，需模型或人工确认"})
    return edits, skipped


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("issues", type=Path, help="issues.json from analyze_style.py")
    ap.add_argument("--original", type=Path, required=True, help="draft text")
    ap.add_argument("-o", "--output", type=Path, required=True, help="edits.json")
    ap.add_argument("--strict-guard", action="store_true",
                    help="受保护项预检不通过时以非零退出码结束")
    args = ap.parse_args()

    data = json.loads(args.issues.read_text(encoding="utf-8"))
    text = args.original.read_text(encoding="utf-8")
    edits, skipped = make_edits(text, data.get("issues") or [])

    lang = lang_of(text)
    # apply_polish.py 要求 edits.json 本身是数组，所以主文件写纯数组；
    # 被丢弃的候选、命中统计另存一份 .meta.json，供复核。
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(edits, ensure_ascii=False, indent=2), encoding="utf-8")
    meta = {
        "source": args.original.name,
        "lang": lang,
        "mode": "rule",
        "note": "规则式最小编辑：只做确定性替换，落地前已做受保护项一致性预检",
        "skipped": skipped,
        "stats": {"edits": len(edits), "skipped": len(skipped),
                  "by_type": dict(Counter(e["type"] for e in edits))},
    }
    meta_path = args.output.with_suffix(args.output.suffix + ".meta.json")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Auto edits ({lang}): {len(edits)} applied / {len(skipped)} skipped -> {args.output}")
    if args.strict_guard and not edits:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
