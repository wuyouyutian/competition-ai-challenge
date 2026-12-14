#!/usr/bin/env python3
"""wording_permissions 负控：descriptive 写“显著/导致/介导/证明”必须被拦。"""
from __future__ import annotations
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
from strength import assess, check_wording

CASES = [
    ("descriptive", "肿瘤体积小于对照，差异在第二批实验中减弱。"),
    ("inferential", "A 组肿瘤体积为 420±85 mm³，p=0.012。"),
    ("causal", "随机对照实验显示，GPR81 敲除导致肿瘤生长减慢。"),
    ("mechanistic", "GPR81 敲除 rescue 实验表明该效应通过精氨酸酶通路介导。"),
    ("proof_multi", "两项独立队列均显示该效应，多因素校正后无混杂。"),
    ("proof_random_dose", "随机对照实验呈剂量依赖，原文无 hedge。"),
    ("proof_hedge", "两项独立队列均显示该效应，但尚不能证明。"),
]
SENTENCES = [("significant", "该药显著改善肿瘤生长。"), ("causal", "该药导致肿瘤缩小。"),
             ("mechanism", "该药通过抑制髓系细胞介导肿瘤缩小。"), ("proof", "该研究证明该药有效。")]


def main() -> int:
    rows = []
    for label, text in CASES:
        u = assess(text, "result")
        for kind, s in SENTENCES:
            v = check_wording(s, u)
            rows.append({"unit": label, "strength": u["strength"], "sentence_kind": kind,
                         "sentence": s, "violations": v, "blocked": bool(v)})
    print(json.dumps(rows, ensure_ascii=False, indent=1))
    json.dump(rows, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "wording_control.json"),
                         "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
