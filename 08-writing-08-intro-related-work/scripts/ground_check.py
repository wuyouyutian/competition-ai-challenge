#!/usr/bin/env python3
"""Check that every cited claim can be traced back to the source text.

Writing checks that compare the draft with the plan only prove the draft agrees
with itself. This script compares the draft (or plan) with the material: for
each sentence carrying [@key] it looks up that paper's chunks and asks

  1. do the numbers in the sentence appear in that paper's text?
  2. does enough of the sentence's wording appear in some chunk to call it
     "supported" rather than "invented"?

Usage:
    python ground_check.py --draft output/draft.md --chunks work/chunks.json \
        -o output/grounding.md --json output/grounding.json [--strict]

    python ground_check.py --plan work/plan.json --chunks a.json b.json ...

Verdict per claim:
    OK    数字都能在原文找到，且字面重合度过线（默认 ≥0.45）
    WEAK  能定位但重合度偏低（0.25–0.45），需人工确认
    FAIL  出现原文没有的数字，或完全定位不到（<0.25）

跨语言材料（原文英文、草稿中文）无法做字面比对：此时只核对数字与引用键，
判定为 WEAK 并在报告里说明，不假装做了语义核对。
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

CITE = re.compile(r"\[@([^\]]+)\]")
# 只把「独立出现的数」当作量：S32205、AlCoCrFeNi2.1 这类编号不算
NUM = re.compile(r"(?<![A-Za-z0-9.])(\d+(?:[.,]\d+)?)\s*"
                 r"(%|wt%|at%|°C|K|MPa|mV|nm|μm|um|mm|mg|g|mol|M|h|min|s)?"
                 r"(?![A-Za-z0-9])")
SPLIT = re.compile(r"(?<=[。！？；!?])\s*|\n+|(?<=\.)\s+(?=[A-Z\u4e00-\u9fff])")
CJK = re.compile(r"[\u4e00-\u9fff]")
LATIN = re.compile(r"[A-Za-z][A-Za-z\-']+")

FAIL_AT = 0.25
OK_AT = 0.45
# 这些词在草稿里高频但与原文无关，参与比对只会制造噪声
STOP = {"研究", "本文", "工作", "表明", "显示", "发现", "提出", "报道", "已有", "以及",
        "the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "has"}


def load_chunks(paths: list[Path]) -> list[dict]:
    chunks: list[dict] = []
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        default_key = data.get("key")
        for chunk in data.get("chunks", []):
            chunk = dict(chunk)
            chunk.setdefault("key", default_key)
            if not chunk.get("key"):
                # 从 source 文件名猜键（weihai2022__xxx.pdf → weihai2022）
                stem = Path(str(data.get("source") or "")).stem
                chunk["key"] = stem.split("__")[0] if stem else None
            chunks.append(chunk)
    return chunks


def norm(text: str) -> str:
    text = text.replace("，", ",").replace("％", "%").replace("．", ".")
    return re.sub(r"\s+", " ", text)


def numbers_in(text: str) -> set[str]:
    """抽取声明里的量（先去掉 [@key]，否则键名里的年份会被当成数字）。"""
    out = set()
    for raw, _unit in NUM.findall(norm(CITE.sub(" ", text))):
        out.add(raw.replace(",", ".").rstrip("."))
    return out


def number_present(num: str, corpus: str) -> bool:
    pattern = r"(?<![\d.])" + re.escape(num) + r"(?![\d])"
    return re.search(pattern, corpus) is not None


def tokens(text: str) -> set[str]:
    """中文字二元组 + 英文词，用于和原文比字面重合。"""
    text = CITE.sub(" ", text)
    text = norm(text)
    grams = set()
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        for i in range(len(run) - 1):
            grams.add(run[i:i + 2])
    for word in LATIN.findall(text):
        word = word.lower()
        if len(word) > 2 and word not in STOP:
            grams.add(word)
    return {g for g in grams if g not in STOP}


def overlap(claim: str, corpus: str) -> float:
    a, b = tokens(claim), tokens(corpus)
    if not a:
        return 0.0
    return len(a & b) / len(a)


def cross_lingual(claim: str, corpus: str) -> bool:
    """草稿是中文而原文基本是英文（或反之）——字面比对没有意义。"""
    claim_cjk = len(CJK.findall(claim)) > len(LATIN.findall(claim))
    corpus_cjk = len(CJK.findall(corpus)) > len(LATIN.findall(corpus))
    return claim_cjk != corpus_cjk


def sentences_with_citations(text: str) -> list[tuple[str, list[str]]]:
    units = []
    for raw in SPLIT.split(text):
        raw = raw.strip()
        if not raw:
            continue
        keys = [k.strip() for m in CITE.findall(raw) for k in m.split(",") if k.strip()]
        if keys:
            units.append((raw, keys))
    return units


def plan_claims(path: Path) -> list[tuple[str, list[str]]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    units = []
    for block in data.get("blocks", []):
        claim = (block.get("claim") or "").strip()
        keys = [k for k in block.get("evidence") or [] if isinstance(k, str)]
        if claim and keys:
            units.append((claim, keys))
    return units


def check(units: list[tuple[str, list[str]]], chunks: list[dict]) -> dict:
    by_key: dict[str, list[dict]] = {}
    for chunk in chunks:
        by_key.setdefault(chunk.get("key") or "_unknown", []).append(chunk)

    has_any_key = any(c.get("key") for c in chunks)
    results = []
    for claim, keys in units:
        pool = []
        for key in keys:
            pool.extend(by_key.get(key, []))
        unknown = [k for k in keys if k not in by_key]
        if not pool:
            if has_any_key:
                # 素材标注了引用键，但没有这个键的原文 —— 说明这篇没提供
                results.append({
                    "claim": claim[:200], "keys": keys, "verdict": "FAIL",
                    "why": "素材里没有该引用键对应的原文：" + "、".join(unknown or keys),
                    "numbers_missing": [], "overlap": 0.0, "locator": {},
                    "unknown_keys": unknown,
                })
                continue
            pool = chunks
        corpus = "\n".join(c.get("text") or "" for c in pool)
        nums = numbers_in(claim)
        missing = [n for n in sorted(nums) if not number_present(n, corpus)]
        best, best_score = None, 0.0
        for chunk in pool:
            score = overlap(claim, chunk.get("text") or "")
            if score > best_score:
                best, best_score = chunk, score
        xl = cross_lingual(claim, corpus)
        if missing:
            verdict, why = "FAIL", "原文里找不到这些数字：" + "、".join(missing)
        elif xl:
            verdict, why = "WEAK", "跨语言材料：只核对了数字与引用键，未做字面比对"
        elif best_score >= OK_AT:
            verdict, why = "OK", f"字面重合 {best_score:.2f}"
        elif best_score >= FAIL_AT:
            verdict, why = "WEAK", f"字面重合偏低（{best_score:.2f}），需人工确认"
        else:
            verdict, why = "FAIL", f"无法在原文定位（最高重合 {best_score:.2f}）"
        results.append({
            "claim": claim[:200],
            "keys": keys,
            "verdict": verdict,
            "why": why,
            "numbers_missing": missing,
            "overlap": round(best_score, 3),
            "locator": ({"chunk": best.get("id"), "section": best.get("section"),
                         "key": best.get("key")} if best else {}),
            "unknown_keys": unknown,
        })
    stats = {"units": len(results),
             "ok": sum(1 for r in results if r["verdict"] == "OK"),
             "weak": sum(1 for r in results if r["verdict"] == "WEAK"),
             "fail": sum(1 for r in results if r["verdict"] == "FAIL")}
    return {"stats": stats, "units": results}


def render(data: dict) -> str:
    stats = data["stats"]
    lines = ["# 事实性核对报告", "",
             f"结论：**{stats['fail']} FAIL / {stats['weak']} WEAK / {stats['ok']} OK**"
             f"（共 {stats['units']} 条带引用的声明）", "",
             "| 判定 | 声明 | 引用键 | 依据 | 原文位置 |", "|---|---|---|---|---|"]
    for item in data["units"]:
        loc = item.get("locator") or {}
        where = "、".join(str(loc.get(k)) for k in ("chunk", "section") if loc.get(k)) or "—"
        lines.append(f"| {item['verdict']} | {item['claim'][:60]} | {', '.join(item['keys'])} | "
                     f"{item['why']} | {where} |")
    if not data["units"]:
        lines.append("| — | 未发现带引用键的声明 | — | 请在草稿里用 [@key] 标注引用 | — |")
    lines += ["", "判定口径：",
              f"- `OK`：声明中的数字都能在该文献原文找到，且字面重合 ≥ {OK_AT}。",
              f"- `WEAK`：能定位但重合 {FAIL_AT}–{OK_AT}，或材料与草稿语言不同（只核数字）。",
              f"- `FAIL`：原文没有该数字，或字面重合 < {FAIL_AT}（视为无法溯源）。", "",
              "字面重合用中文二元组与英文词计算；同义改写可能被判 WEAK，需人工确认。"
              "该检查只能发现「凭空写出的数字/句子」，不能判断转述是否在语义上准确。"]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--draft", type=Path, help="草稿 Markdown（按 [@key] 找声明）")
    src.add_argument("--plan", type=Path, help="plan.json（按 blocks[].claim + evidence 找声明）")
    ap.add_argument("--chunks", type=Path, nargs="+", required=True, help="chunks.json（可多个）")
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--json", type=Path, help="机器可读结果")
    ap.add_argument("--strict", action="store_true", help="有 FAIL 时退出码 1")
    args = ap.parse_args()

    chunks = load_chunks(args.chunks)
    units = (sentences_with_citations(args.draft.read_text(encoding="utf-8"))
             if args.draft else plan_claims(args.plan))
    data = check(units, chunks)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(data), encoding="utf-8")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Grounding -> {args.output} ({data['stats']['fail']} FAIL / "
          f"{data['stats']['weak']} WEAK / {data['stats']['ok']} OK)")
    if args.strict and data["stats"]["fail"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
