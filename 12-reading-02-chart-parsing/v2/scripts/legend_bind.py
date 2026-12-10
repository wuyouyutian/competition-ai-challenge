#!/usr/bin/env python3
"""图例条目 → 系列绑定：颜色、线型、顺序三线索加权，记录主票。"""
from __future__ import annotations

WEIGHTS = {
    "vector": {"dash": 0.45, "marker": 0.35, "order": 0.20},
    "bitmap": {"order": 0.45, "dash": 0.35, "marker": 0.20},
}


def _dash_match(a, b) -> float:
    if not a or not b:
        return 0.0
    return 1.0 if a == b else -0.5


def bind(series: list[dict], entries: list[dict], renderer: str = "bitmap") -> dict:
    from itertools import permutations
    w = WEIGHTS.get(renderer, WEIGHTS["bitmap"])
    n = min(len(series), len(entries))
    if n == 0:
        return {"status": "undetermined", "basis": "none", "assignments": []}
    s_dash = [s.get("dash") for s in series[:n]]
    e_dash = [e.get("dash") for e in entries[:n]]
    same_color = len({s.get("color") for s in series[:n]}) == 1
    no_style = (all(d is None for d in s_dash) or all(d is None for d in e_dash)
                or s_dash == e_dash)
    if same_color and no_style:
        return {"status": "undetermined", "basis": "order_only",
                "reason": "同色且线型相同，只有顺序线索，冲突时不猜", "assignments": []}

    def score(perm):
        total = 0.0
        for i, j in enumerate(perm):
            s, e = series[i], entries[j]
            if s.get("color") and e.get("color") and s["color"] != e["color"]:
                return -99.0
            total += (w["order"] * (1.0 if i == j else 0.0)
                      + w["dash"] * _dash_match(s.get("dash"), e.get("dash"))
                      + w["marker"] * (1.0 if s.get("dash") and e.get("dash") else 0.0))
        return total

    best = max(permutations(range(n)), key=score)
    scores = sorted((score(pm) for pm in permutations(range(n))), reverse=True)
    margin = scores[0] - (scores[1] if len(scores) > 1 else -99)
    if margin < 0.05:
        return {"status": "undetermined", "basis": "ambiguous",
                "reason": f"最优与次优绑定得分接近（{scores[0]:.2f} vs {scores[1]:.2f}）",
                "assignments": []}
    basis = "order" if best == tuple(range(n)) else "style_override"
    assignments = []
    for i, j in enumerate(best):
        s, e = series[i], entries[j]
        assignments.append({"series": i, "legend": j,
                            "score": round(score(best), 3),
                            "series_dash": s.get("dash"), "legend_dash": e.get("dash")})
    return {"status": "ok", "basis": basis, "assignments": assignments}
