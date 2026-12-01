# -*- coding: utf-8 -*-
"""抽取式字段填充的回归：断言"填进去的每一句都真在原文里"。

这条红线比"字段有没有填满"重要得多——填错一句就是编造证据。
所以本测试做两件事：

1. 每条 quote 必须是原 chunk 文本的子串（去掉引用标记后仍能对上）；
2. 抽不到时必须留空 + 写 uncertainty，绝不拿模板句凑数。

    python tests/check_fields.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import draft_fields  # noqa: E402

# 合成论文：四个章节，每章两句，句子都编得能互相区分
CHUNKS = [
    {"id": "c000", "section": "Abstract", "page": 1, "text":
        "This study investigates whether niobium microalloying improves the "
        "microbiologically influenced corrosion resistance of duplex stainless steel. "
        "The corrosion current density decreased by 53% after niobium addition."},
    {"id": "c001", "section": "2. Materials and methods", "page": 3, "text":
        "Samples were prepared by vacuum arc melting followed by solution treatment "
        "at 1050 °C for 1 h. Electrochemical tests were carried out in artificial "
        "seawater inoculated with sulfate-reducing bacteria."},
    {"id": "c002", "section": "3. Results", "page": 5, "text":
        "The pitting potential increased from 0.28 V to 0.40 V after microalloying. "
        "Pit initiation was significantly suppressed by the niobium-rich precipitates."},
    {"id": "c003", "section": "4. Conclusion", "page": 7, "text":
        "This work provides the first direct evidence that core-shell precipitates "
        "control pit initiation in duplex stainless steel. Further work is needed to "
        "verify the mechanism under industrial flow conditions."},
]

NORMALIZE = re.compile(r"\s+")


def norm(text: str) -> str:
    return NORMALIZE.sub(" ", (text or "")).strip().lower()


def in_source(quote: str, chunks: list[dict]) -> bool:
    # 一句话速览可能被截断并加了「…（截断，原文见 p.N）」标记：
    # 截断本身是允许的（有标注），核对时去掉标记再比对剩余部分。
    quote = re.sub(r"…（截断，原文见 p\.\d+）$", "", quote or "")
    q = norm(re.sub(r"\[\s*\d+[\d,\s–-]*\]", "", quote))
    if not q:
        return False
    return any(q in norm(c["text"]) for c in chunks)


def main() -> int:
    checks: list[tuple[str, bool, str]] = []
    filled = draft_fields.build(CHUNKS)
    st = filled["structured"]
    prov = filled["provenance"]

    checks.append(("研究问题有内容", bool(st["research_question"]),
                   str(st["research_question"])))
    checks.append(("方法有内容", bool(st["method"]), str(st["method"])))
    checks.append(("关键发现 ≥2 条", len(st["findings"]) >= 2, str(len(st["findings"]))))
    checks.append(("一句话速览有内容", bool(filled["tldr"]["one_liner"]),
                   str(filled["tldr"]["one_liner"])))

    # 红线 1：所有填入的句子都必须是原文
    all_quotes = []
    for name, p in prov.items():
        for q in p.get("quotes") or []:
            all_quotes.append((name, q.get("quote", "")))
    bad = [(n, q[:40]) for n, q in all_quotes if not in_source(q, CHUNKS)]
    checks.append((f"全部 {len(all_quotes)} 句引用都能在原文找到", not bad, str(bad[:3])))

    # 红线 2：字段间不复用同一句（findings 除外）
    rq = [q["quote"] for q in (prov.get("research_question") or {}).get("quotes") or []]
    mt = [q["quote"] for q in (prov.get("method") or {}).get("quotes") or []]
    checks.append(("方法句与问题句不重复", not (set(rq) & set(mt)),
                   f"{len(set(rq) & set(mt))} 句重叠"))

    # 红线 3：证据定位齐全
    locs_ok = all(f.get("locator", {}).get("chunk") for f in st["findings"])
    pages_ok = all(f.get("locator", {}).get("page") for f in st["findings"])
    checks.append(("发现带 chunk 定位", locs_ok, "缺少 chunk"))
    checks.append(("发现带页码", pages_ok, "缺少 page"))
    checks.append(("标注为原文选句而非生成",
                   all(p.get("extraction") == "sentence-select"
                       for k, p in prov.items() if p.get("quotes")),
                   "extraction 标记缺失"))

    # 红线 4：抽不到就留空，不进估
    bare = draft_fields.build([{"id": "c000", "section": "Abstract", "page": 1,
                                "text": "Lorem ipsum dolor sit amet, consectetur adipiscing elit."}])
    checks.append(("无可用句时字段为 None 而不是模板句",
                   bare["structured"]["research_question"] is None
                   and bare["structured"]["method"] is None
                   and not bare["structured"]["findings"],
                   str(bare["structured"])[:80]))
    kinds = {u["kind"] for u in bare["uncertainty"]}
    checks.append(("缺字段写进 uncertainty", "missing_field" in kinds, str(kinds)))

    # 覆盖率报告
    cov = draft_fields.coverage_report(filled)
    checks.append(("覆盖率报告给出每字段条数与页码",
                   cov["filled"] >= 3 and any(r["pages"] for r in cov["fields"]),
                   str(cov["filled"])))

    # 命令行可用
    tmp = Path(tempfile.mkdtemp(prefix="r10-fields-"))
    try:
        cj = tmp / "chunks.json"
        cj.write_text(json.dumps({"chunks": CHUNKS}, ensure_ascii=False), encoding="utf-8")
        out = tmp / "fields.json"
        proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "draft_fields.py"),
                               str(cj), "-o", str(out)],
                              capture_output=True, text=True, encoding="utf-8")
        data = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        checks.append(("命令行产出可读 JSON", proc.returncode == 0 and "coverage" in data,
                       proc.stdout + proc.stderr))
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, p, _ in checks if p)
    for name, passed, detail in checks:
        print(("[PASS] " if passed else "[FAIL] ") + name + ("" if passed else f"  <- {detail}"))
    print(f"\n{ok}/{len(checks)} 项通过")
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
