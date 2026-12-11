#!/usr/bin/env python3
"""图形摘要材料 → 四要素 + 数值 + panel_map（只认原文，不编造）。

输出 panel_map.json：四要素固定映射到 4 个面板，阅读顺序写死。
"""
from __future__ import annotations

import json
import re
import sys

ROLE_ORDER = ["problem", "approach", "finding", "implication"]
ROLE_CN = {"problem": "研究问题", "approach": "方法路线",
           "finding": "核心结果", "implication": "结论"}
ROLE_WORDS = {
    "problem": ("研究问题", "问题", "旨在", "目的", "探究", "提出", "假设"),
    "approach": ("方法", "采用", "通过", "构建", "建立", "设计", "策略", "实验"),
    "finding": ("结果", "发现", "表明", "显示", "提高", "降低", "增加", "抑制", "增强"),
    "implication": ("结论", "意义", "提示", "有望", "因此", "综上", "说明", "推广"),
}
UNIT_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(%|％|μmol/L|mmol/L|nmol/L|mg/kg|mg/L|μg/mL|倍|小时|h|天|min|℃)")
BARE_RE = re.compile(r"(?<![A-Za-z\d.])(\d+(?:\.\d+)?)(?![\d.])")


def split_sentences(line: str):
    parts = re.split(r"(?<=[。；;])", line)
    return [p.strip() for p in parts if p.strip()]


def pick_role(sentence: str):
    for role in ROLE_ORDER:
        if any(w in sentence for w in ROLE_WORDS[role]):
            return role
    return None


def extract_values(sentence: str, role: str = "finding"):
    """结果数值（finding）才编码；方法参数（approach）只随文字进面板。"""
    found = []
    spans = []
    for m in UNIT_RE.finditer(sentence):
        spans.append((m.start(), m.end()))
        found.append((m.start(), {"raw": m.group(0), "value": float(m.group(1)),
                                  "unit": m.group(2),
                                  "status": "ok" if role == "finding" else "text_only",
                                  "reason": "" if role == "finding" else "方法参数，仅文字不编码"}))
    for m in BARE_RE.finditer(sentence):
        if any(a <= m.start() < b for a, b in spans):
            continue
        found.append((m.start(), {"raw": m.group(0), "value": float(m.group(0)),
                                  "unit": None,
                                  "status": "undetermined" if role == "finding" else "text_only",
                                  "reason": "材料未给单位，不猜" if role == "finding" else "方法参数，仅文字不编码"}))
    found.sort(key=lambda x: x[0])
    return [v for _, v in found]


def parse(text: str, case_id: str = "case") -> dict:
    lines = text.splitlines()
    elements = []
    taken = set()
    for i, raw in enumerate(lines, 1):
        if re.match(r"^\s*(图|表|Figure|Fig\.?)\s*\d", raw):
            continue                      # 标题行不参与四要素判定
        for sent in split_sentences(raw):
            role = pick_role(sent)
            if not role or role in taken:
                continue
            taken.add(role)
            elements.append({
                "role": role, "role_cn": ROLE_CN[role], "sentence": sent,
                "evidence": {"line": i, "quote": raw.strip()},
                "values": extract_values(sent, role),
            })
    missing = []
    for role in ROLE_ORDER:
        if role not in taken:
            missing.append({"field": f"element:{role}", "role": role, "reason": "材料未写该要素，不编造"})
    panels = []
    for idx, role in enumerate(ROLE_ORDER, 1):
        el = next((e for e in elements if e["role"] == role), None)
        if el is None:
            panels.append({"id": f"P{idx}", "role": role, "role_cn": ROLE_CN[role],
                          "missing": True, "point": None, "entities": [], "values": [],
                          "evidence": None})
            continue
        ents = sorted({t for t in re.findall(r"[A-Za-z][A-Za-z0-9\-]{1,}", el["sentence"])},
                      key=lambda s: (el["sentence"].find(s), s))
        panels.append({"id": f"P{idx}", "role": role, "role_cn": ROLE_CN[role],
                       "missing": False, "point": el["sentence"], "entities": ents,
                       "values": el["values"], "evidence": el["evidence"]})
    spec = {"case_id": case_id, "elements": elements, "panels": panels,
            "reading_order": [p["id"] for p in panels], "missing": missing,
            "title": next((ln.strip() for ln in lines if ln.strip()), "图形摘要")}
    return spec


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("material")
    ap.add_argument("--out", default="panel_map.json")
    ap.add_argument("--case-id", default="case")
    a = ap.parse_args()
    spec = parse(open(a.material, encoding="utf-8").read(), a.case_id)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps({"elements": len(spec["elements"]),
                      "panels": len(spec["panels"]),
                      "missing": [m["field"] for m in spec["missing"]]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
