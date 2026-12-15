#!/usr/bin/env python3
"""五项自检 + 并行可达性：编号、逐字证据、回边目标、终止来源、编号对照。"""
from __future__ import annotations
import re

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
TERMINAL_WORDS = ("达到", "完成", "结束", "终止", "直至")


def check(spec: dict, source: str) -> list[dict]:
    chk = []

    def add(cid, group, ok, detail):
        chk.append({"id": cid, "group": group, "status": "pass" if ok else "fail", "detail": detail})

    steps = spec["steps"]
    lines = source.splitlines()

    # 1 编号连续
    orders = [s["order"] for s in steps]
    ok = orders == list(range(1, len(steps) + 1))
    add("order_contiguous", "编号", ok, f"order 序列 {orders}")

    # 2 编号与正文一致（带圈/阿拉伯都按自身数值对 order）
    bad = []
    for s in steps:
        n = s["number"]
        val = CIRCLED.index(n) + 1 if n in CIRCLED else (int(n) if str(n).isdigit() else None)
        if val != s["order"]:
            bad.append(f"{s['id']}:{n}≠{s['order']}")
    add("number_matches_order", "编号", not bad, "编号与顺序一致" if not bad else "；".join(bad))

    # 3 逐字证据
    miss = []
    for s in steps:
        quote = s["evidence"]["quote"]
        parts = [p for p in quote.split() if p]
        if not all(any(p in ln for ln in lines) for p in parts):
            miss.append(s["id"])
    add("quote_verbatim", "证据", not miss, f"证据片段可在原文逐字找到" if not miss else f"未找到 {miss}")

    # 4 回边目标存在且在前的
    bad_loop = []
    for e in spec["edges"]:
        if e["kind"] != "loop_back":
            continue
        src = next((s for s in steps if s["id"] == e["from"]), None)
        dst = next((s for s in steps if s["id"] == e["to"]), None)
        if not dst or not src or dst["order"] >= src["order"]:
            bad_loop.append(f"{e['from']}→{e['to']}")
    add("loop_target_valid", "循环", not bad_loop, "回边目标均存在且在前" if not bad_loop else f"非法 {bad_loop}")

    # 5 终止条件来自原文
    bad_term = []
    for s in steps:
        if s["kind"] != "terminal":
            continue
        if not any(w in s["text"] for w in TERMINAL_WORDS):
            bad_term.append(f"{s['id']} 无终止词")
        elif not any(p in ln for p in s["evidence"]["quote"].split() for ln in lines):
            bad_term.append(f"{s['id']} 证据不在原文")
    add("terminal_from_source", "终止", not bad_term,
        "终止步骤均来自原文" if not bad_term else "；".join(bad_term))

    # 6 并行可达性：组内每个成员都要能到达汇合点
    rows, i = [], 0
    while i < len(steps):
        if steps[i]["kind"] == "parallel":
            j = i
            while j < len(steps) and steps[j]["kind"] == "parallel":
                j += 1
            rows.append([s["id"] for s in steps[i:j]])
            i = j
        else:
            i += 1
    adj = {}
    for e in spec["edges"]:
        adj.setdefault(e["from"], []).append(e["to"])
    reach_bad = []
    for group in rows:
        merge = steps[[s["id"] for s in steps].index(group[-1]) + 1]["id"] if group[-1] != steps[-1]["id"] else None
        if not merge:
            reach_bad.append(f"{group} 无汇合点")
            continue
        for g in group:
            seen, stack, ok = set(), [g], False
            while stack:
                v = stack.pop()
                if v == merge:
                    ok = True
                    break
                for w in adj.get(v, []):
                    if w not in seen:
                        seen.add(w); stack.append(w)
            if not ok:
                reach_bad.append(f"{g} 到不了 {merge}")
    add("parallel_reach_merge", "并行", not reach_bad,
        "并行成员均可到达汇合点" if not reach_bad else "；".join(reach_bad))

    # 7 孤儿/断头
    ids = [s["id"] for s in steps]
    indeg = {x: 0 for x in ids}
    outdeg = {x: 0 for x in ids}
    for e in spec["edges"]:
        outdeg[e["from"]] = outdeg.get(e["from"], 0) + 1
        indeg[e["to"]] = indeg.get(e["to"], 0) + 1
    parallel_ids = {s["id"] for s in steps if s["kind"] == "parallel"}
    orphan = [x for x in ids if indeg[x] == 0 and x != ids[0] and x not in parallel_ids]
    dead = [x for x in ids if outdeg[x] == 0 and x != ids[-1]]
    add("no_orphan", "连通", not orphan and not dead,
        "无孤儿/断头" if not orphan and not dead else f"孤儿 {orphan} 断头 {dead}")
    return chk


def report(spec: dict, chk: list[dict]) -> str:
    p = sum(1 for c in chk if c["status"] == "pass")
    f = len(chk) - p
    lines = [f"# 流程校验：{spec.get('case_id', '')}", "",
             f"- 结论：**pass {p} / fail {f}**",
             f"- 步骤 {len(spec['steps'])}，边 {len(spec['edges'])}，缺口 {len(spec['missing'])}", "",
             "## 1. 五项自检", "", "| 检查 | 分组 | 结果 | 说明 |", "|---|---|---|---|"]
    for c in chk:
        lines.append(f"| {c['id']} | {c['group']} | {'PASS' if c['status']=='pass' else 'FAIL'} | {c['detail']} |")
    lines += ["", "## 2. 图上编号 ↔ 正文编号", "", "| 图元 | 图上编号 | 样式 | 正文行 | 原文 |", "|---|---|---|---|---|"]
    for s in spec["steps"]:
        q = s["evidence"]["quote"].replace("|", "\\|")
        lines.append(f"| {s['id']} | {s['number']} | {s['number_style']} | L{s['evidence']['line']} | {q[:60]} |")
    lines += ["", "## 3. 边", "", "| from → to | 类型 | 来源行 |", "|---|---|---|"]
    for e in spec["edges"]:
        lines.append(f"| {e['from']} → {e['to']} | {e['kind']} | L{e['evidence']['line']} |")
    if spec.get("missing"):
        lines += ["", "## 4. 材料缺口", ""]
        for m in spec["missing"]:
            lines.append(f"- `{m['field']}`：{m['reason']}")
    lines.append("")
    return "\n".join(lines)
