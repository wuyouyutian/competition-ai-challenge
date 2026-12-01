#!/usr/bin/env python3
"""Compare two drafts on the dimensions the task is graded on.

The platform runs its own baseline-vs-Skill comparison; this script is for the
author to check the same dimensions locally before submitting, and to attach a
reproducible comparison to the submission. It measures both drafts with the
same rubric, so the numbers come from the drafts themselves — nothing is
invented and no baseline is synthesised here.

Usage:
    python compare_draft.py --baseline base.md --skill output/草稿.md \
        --plan work/plan.json --chunks work/chunks.json -o output/对照.md

Metrics (per draft, same rubric):
    four_parts     研究背景 / 相关工作 / 研究空白 / 贡献 是否齐备（0–4）
    citations      不同引用键的数量
    cited_ratio    带 [@key] 的句子占比
    groups         Related Work 的技术路线分组数（### 小标题或 plan.group）
    grounded_ok    事实性核对 OK 的比例（数字与字面重合双过）
    grounded_fail  事实性核对 FAIL 条数
    long_sentences 超长句数量
    paragraphs     段落数（一句一段的骨架会接近句子数）
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ground_check import check as ground_check  # noqa: E402
from ground_check import load_chunks, sentences_with_citations  # noqa: E402
from validate_draft import CITE_RE, sentences  # noqa: E402

HEAD_RE = re.compile(r"^#{2,3}\s+(.+)$", re.M)
LONG_WORDS = 45
LONG_CHARS = 80


def load_json(path: Path | None, default):
    if not path or not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def paragraphs(text: str) -> list[str]:
    return [p for p in text.split("\n\n") if p.strip() and not p.lstrip().startswith("#")]


def four_parts(draft: str, plan: dict) -> dict:
    """按 plan 的修辞移动在草稿里的落地情况判四要素，缺一即 0 分项。"""
    blocks = [b for b in (plan.get("blocks") or plan.get("claims") or []) if isinstance(b, dict)]
    moves = {str(b.get("move") or "") for b in blocks}
    heads = " ".join(HEAD_RE.findall(draft)).lower()

    def landed(move: str) -> bool:
        claims = [str(b.get("claim") or "").strip() for b in blocks
                  if str(b.get("move") or "") == move and b.get("claim")]
        return any(c and c[:20] in draft for c in claims)

    has_rw = ("related work" in heads or "相关工作" in heads) and (
        "###" in draft or any(landed(m) for m in ("M0_related_work",)))
    contribution = str(plan.get("contribution") or "").strip()
    parts = {
        "研究背景": landed("M1_territory"),
        "相关工作": bool(has_rw),
        "研究空白": landed("M2_gap"),
        "贡献": bool(landed("M6_contribution") or landed("M3_purpose") or contribution),
    }
    parts["_score"] = sum(1 for k, v in parts.items() if not k.startswith("_") and v)
    return parts


def profile(draft: str, plan: dict, chunks: list[dict]) -> dict:
    sents = sentences(draft)
    cited = [s for s in sents if CITE_RE.search(s)]
    parts = four_parts(draft, plan)
    groups = len([h for h in HEAD_RE.findall(draft)
                  if h.lower() not in ("introduction", "related work", "引言", "相关工作")
                  and not h.lower().startswith(("引言", "相关工作"))])
    if groups == 0:
        groups = len({str(b.get("group")) for b in (plan.get("blocks") or plan.get("claims") or [])
                      if isinstance(b, dict) and b.get("group")})

    grounded = {"units": 0, "ok": 0, "weak": 0, "fail": 0}
    if chunks:
        grounded = ground_check(sentences_with_citations(draft), chunks)["stats"]

    long_s = 0
    for s in sents:
        if len(re.findall(r"[A-Za-z]+", s)) > LONG_WORDS or len(re.findall(r"[\u4e00-\u9fff]", s)) > LONG_CHARS:
            long_s += 1

    return {
        "four_parts": parts,
        "citations": len(set(CITE_RE.findall(draft))),
        "cited_ratio": round(len(cited) / len(sents), 3) if sents else 0.0,
        "groups": groups,
        "grounded": grounded,
        "grounded_ok_rate": round(grounded["ok"] / grounded["units"], 3) if grounded["units"] else 0.0,
        "long_sentences": long_s,
        "paragraphs": len(paragraphs(draft)),
        "sentences": len(sents),
    }


ROWS = [
    ("四要素齐备", lambda p: p["four_parts"]["_score"], "满分 4"),
    ("引用键数", lambda p: p["citations"], "覆盖的关键工作数量"),
    ("带引用句占比", lambda p: p["cited_ratio"], "论断是否落在具体引用上"),
    ("相关工作分组数", lambda p: p["groups"], "按技术路线分组而非逐篇罗列"),
    ("事实性核对通过率", lambda p: p["grounded_ok_rate"], "数字与字面双过"),
    ("事实性 FAIL 条数", lambda p: p["grounded"]["fail"], "越低越好"),
    ("超长句", lambda p: p["long_sentences"], "越低越好"),
]


def render(base: dict, skill: dict, base_name: str, skill_name: str) -> str:
    lines = ["# 草稿对照（同一把尺子量两份稿）", "",
             f"- 基线：`{base_name}`", f"- Skill 产出：`{skill_name}`", "",
             "| 指标 | 基线 | Skill | 差值 | 说明 |", "|---|---:|---:|---:|---|"]
    for label, fn, note in ROWS:
        b, s = fn(base), fn(skill)
        try:
            diff = round(s - b, 3)
        except TypeError:
            diff = "—"
        lines.append(f"| {label} | {b} | {s} | {diff:+} | {note} |" if isinstance(diff, (int, float))
                     else f"| {label} | {b} | {s} | — | {note} |")
    lines += ["", "四要素明细（Skill 产出）：", ""]
    for k, v in skill["four_parts"].items():
        if not k.startswith("_"):
            lines.append(f"- {k}：{'✓' if v else '✗'}")
    lines += ["", "口径：",
              "- 四要素按 plan 的修辞移动在草稿中的落地判断，缺一不加分；",
              "- 带引用句占比 = 含 `[@key]` 的句子 / 全部句子；",
              "- 事实性核对沿用 `ground_check.py`（数字必须在所引文献出现，字面重合 ≥0.45 记 OK）；",
              "- 本脚本只量化两份现成草稿，不生成基线、不替代平台对照，数字可由他人复跑。"]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--baseline", type=Path, required=True, help="基线草稿（如未加载 Skill 时的稿）")
    ap.add_argument("--skill", type=Path, required=True, help="加载 Skill 后的草稿")
    ap.add_argument("--plan", type=Path, help="plan.json（用于四要素与分组判断）")
    ap.add_argument("--chunks", type=Path, nargs="*", default=[], help="原文 chunks.json")
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()

    plan = load_json(args.plan, {}) or {}
    chunks = load_chunks(args.chunks) if args.chunks else []
    base_text = args.baseline.read_text(encoding="utf-8")
    skill_text = args.skill.read_text(encoding="utf-8")

    base = profile(base_text, plan, chunks)
    skill = profile(skill_text, plan, chunks)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(base, skill, args.baseline.name, args.skill.name), encoding="utf-8")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({"baseline": base, "skill": skill},
                                        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Compare -> {args.output}  "
          f"四要素 {base['four_parts']['_score']}→{skill['four_parts']['_score']}  "
          f"引用 {base['citations']}→{skill['citations']}  "
          f"分组 {base['groups']}→{skill['groups']}")


if __name__ == "__main__":
    main()
