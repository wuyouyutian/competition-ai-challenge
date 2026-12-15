#!/usr/bin/env python3
"""C 层 LayoutPlan：先算 bbox，再交给 Scene 画。

规则：
- activation / inhibition / sequence 参与层级；containment / parallel 进入 groups；
- 最长路径 + Tarjan SCC；同一 SCC 同层；
- 同层多实体分车道；containment 画嵌套边界；
- 标题/图例/图注先按真实字体 bbox 预留，再排内容；
- 每个节点、边、标签、图例项都有 bbox 和 source。
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from text_metrics import text_bbox, text_height, text_width, wrap, ellipsize

MARGIN = 44
TITLE_SIZE = 28
CAPTION_SIZE = 14
LEGEND_SIZE = 16
NODE_SIZE = 20
TYPE_SIZE = 12
EDGE_SIZE = 17

TYPE_CN = {"gene": "基因", "protein": "蛋白", "cell": "细胞",
           "compound": "化合物", "process": "过程", "unknown": ""}


def _union(boxes: list[tuple[float, float, float, float]]) -> tuple[float, float, float, float]:
    if not boxes:
        return (0.0, 0.0, 0.0, 0.0)
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def _inside(box: tuple[float, float, float, float], W: float, H: float, pad: float = 0.0) -> bool:
    return box[0] >= pad and box[1] >= pad and box[2] <= W - pad and box[3] <= H - pad


def _overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float],
             gap: float = 0.0) -> bool:
    return not (a[2] + gap <= b[0] or b[2] + gap <= a[0] or
                a[3] + gap <= b[1] or b[3] + gap <= a[1])


def _bbox_dict(box: tuple[float, float, float, float]) -> dict[str, float]:
    return {"x0": round(box[0], 2), "y0": round(box[1], 2),
            "x1": round(box[2], 2), "y1": round(box[3], 2),
            "w": round(box[2] - box[0], 2), "h": round(box[3] - box[1], 2)}


def _source_of(obj: dict) -> dict:
    return dict(obj.get("source") or {})


# ---------------------------------------------------------------- 文本区

def _title_plan(spec: dict, W: float) -> dict:
    title = (spec.get("figure") or {}).get("title") or ""
    if not title:
        return {"lines": [], "bbox": (MARGIN, MARGIN, W - MARGIN, MARGIN), "source": None}
    lines = wrap(title, TITLE_SIZE, W - 2 * MARGIN, bold=True)
    if len(lines) > 2:
        lines = lines[:2]
        lines[1] = ellipsize(lines[1], TITLE_SIZE, W - 2 * MARGIN, bold=True)
    boxes = []
    y = 42
    for i, line in enumerate(lines):
        boxes.append(text_bbox(W / 2, y + i * 32, line, TITLE_SIZE, "middle", True))
    return {"lines": lines, "baseline": 42, "bbox": _union(boxes),
            "source": spec.get("figure", {}).get("title_source")}


def _caption_plan(spec: dict, W: float, H: float) -> dict:
    cap = (spec.get("caption") or "").strip()
    if not cap:
        return {"lines": [], "bbox": (MARGIN, H - 18, W - MARGIN, H - 18),
                "source": spec.get("caption_source")}
    lines = wrap(cap, CAPTION_SIZE, W - 2 * MARGIN)
    if len(lines) > 2:
        lines = lines[:2]
        lines[1] = ellipsize(lines[1], CAPTION_SIZE, W - 2 * MARGIN)
    boxes = []
    y = H - 16 - (len(lines) - 1) * 18
    for i, line in enumerate(lines):
        boxes.append(text_bbox(W / 2, y + i * 18, line, CAPTION_SIZE, "middle"))
    return {"lines": lines, "baseline": y, "bbox": _union(boxes),
            "source": spec.get("caption_source")}


def _legend_plan(spec: dict, W: float, bottom: float) -> dict:
    items = []
    rows: list[list[dict]] = []
    cur: list[dict] = []
    cur_w = 0.0
    avail = W - 2 * MARGIN
    for idx, item in enumerate(spec.get("legend") or []):
        label = f'{item.get("label", "")}（{item.get("count", 0)}）'
        lw = text_width(label, LEGEND_SIZE)
        iw = 34 + 8 + lw
        if cur and cur_w + 18 + iw > avail:
            rows.append(cur)
            cur, cur_w = [], 0.0
        cur.append({"item": item, "label": label, "width": iw, "label_w": lw})
        cur_w += (18 if len(cur) > 1 else 0) + iw
    if cur:
        rows.append(cur)
    row_h = 24
    total_h = max(18, len(rows) * row_h)
    top = bottom - total_h - 26
    title_bbox = text_bbox(MARGIN, top + 16, "图例", 16, "start")
    y = top + 30
    all_boxes = [title_bbox]
    for row in rows:
        x = MARGIN
        for cell in row:
            sym = (x, y, x + 30, y + 16)
            lbl_bbox = text_bbox(x + 38, y + 13, cell["label"], LEGEND_SIZE)
            cell["symbol_bbox"] = sym
            cell["label_bbox"] = lbl_bbox
            cell["bbox"] = _union([sym, lbl_bbox])
            all_boxes.append(cell["bbox"])
            x += cell["width"] + 18
        y += row_h
    return {"rows": rows, "title_bbox": title_bbox,
            "bbox": _union(all_boxes) if all_boxes else (MARGIN, top, MARGIN, top),
            "height": total_h + 26, "top": top}


# ---------------------------------------------------------------- 图与层级

def _tarjan(nodes: list[str], adj: dict[str, list[str]]) -> tuple[dict[str, int], int]:
    index = 0
    stack: list[str] = []
    on_stack: set[str] = set()
    idx: dict[str, int] = {}
    low: dict[str, int] = {}
    comp: dict[str, int] = {}
    ncomp = 0

    def strong(v: str) -> None:
        nonlocal index, ncomp
        idx[v] = low[v] = index
        index += 1
        stack.append(v)
        on_stack.add(v)
        for w in adj.get(v, []):
            if w not in idx:
                strong(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], idx[w])
        if low[v] == idx[v]:
            while True:
                w = stack.pop()
                on_stack.discard(w)
                comp[w] = ncomp
                if w == v:
                    break
            ncomp += 1

    for n in nodes:
        if n not in idx:
            strong(n)
    return comp, ncomp


def _ranks(nodes: list[str], relations: list[dict]) -> dict[str, int]:
    adj: dict[str, list[str]] = {n: [] for n in nodes}
    for r in relations:
        if r.get("type") in ("activation", "inhibition", "sequence"):
            if r.get("from") in adj and r.get("to") in adj:
                adj[r["from"]].append(r["to"])
    comp, ncomp = _tarjan(nodes, adj)
    dag: dict[int, set[int]] = defaultdict(set)
    indeg = {i: 0 for i in range(ncomp)}
    for a, bs in adj.items():
        for b in bs:
            ca, cb = comp[a], comp[b]
            if ca != cb and cb not in dag[ca]:
                dag[ca].add(cb)
                indeg[cb] += 1
    q = [i for i in range(ncomp) if indeg[i] == 0]
    rank = {i: 0 for i in range(ncomp)}
    while q:
        a = q.pop(0)
        for b in dag[a]:
            rank[b] = max(rank[b], rank[a] + 1)
            indeg[b] -= 1
            if indeg[b] == 0:
                q.append(b)
    return {n: rank[comp[n]] for n in nodes}


def _group_map(spec: dict) -> tuple[dict[str, dict], set[str]]:
    by_container: dict[str, dict] = {}
    members: set[str] = set()
    for g in spec.get("groups") or []:
        container = g.get("container")
        if not container:
            continue
        by_container[container] = g
        members.update(g.get("members") or [])
    return by_container, members


def _node_size(entity: dict, W: float) -> tuple[list[str], float, float, bool]:
    label = entity.get("label", "")
    type_label = TYPE_CN.get(entity.get("type", "unknown"), "")
    max_text_w = min(160.0, max(96.0, W * 0.14))
    lines = wrap(label, NODE_SIZE, max_text_w)
    size = NODE_SIZE
    if len(lines) > 2:
        size = 16
        lines = wrap(label, size, max_text_w)
    if len(lines) > 2:
        lines = lines[:2]
        lines[1] = ellipsize(lines[1], size, max_text_w)
    line_h = size * 1.25
    tw = max(text_width(line, size) for line in lines) if lines else 0
    w = max(104.0, min(190.0, tw + 26))
    h = max(58.0, len(lines) * line_h + (18 if type_label else 0) + 18)
    return lines, w, h


# ---------------------------------------------------------------- 主计划

def _build_with_height(spec: dict, W: float, H: float) -> dict:
    title = _title_plan(spec, W)
    caption = _caption_plan(spec, W, H)
    legend_bottom = caption["bbox"][1] - 16 if caption["lines"] else H - 28
    legend = _legend_plan(spec, W, legend_bottom)
    content_top = max(MARGIN, title["bbox"][3] + 26)
    content_bottom = legend["top"] - 22
    content_left, content_right = MARGIN, W - MARGIN
    content_w = content_right - content_left
    content_h = max(120.0, content_bottom - content_top)

    zones = []
    if spec.get("zones"):
        zone_names = {"extracellular": "膜外", "membrane": "膜上",
                      "intracellular": "胞内", "nucleus": "核内"}
        zband = content_h / len(spec["zones"])
        for i, z in enumerate(spec["zones"]):
            ztop = content_top + i * zband
            zbox = (content_left, ztop, content_right, ztop + zband - 6)
            zlabel = text_bbox(content_left + 10, ztop + 18,
                               zone_names.get(z.get("zone"), z.get("zone", "")), 14)
            zones.append({"zone": z, "bbox": zbox, "label_bbox": zlabel,
                          "source": {"line": z.get("line")}})

    entities = {e["id"]: e for e in spec.get("entities", [])}
    by_container, group_members = _group_map(spec)
    normal_ids = [eid for eid in entities if eid not in by_container]
    ranks = _ranks(normal_ids, spec.get("relations") or [])

    # parallel group: members share the max rank of the group
    for g in spec.get("groups") or []:
        if g.get("kind") != "parallel":
            continue
        vals = [ranks.get(m, 0) for m in g.get("members") or [] if m in ranks]
        if vals:
            for m in g.get("members") or []:
                if m in ranks:
                    ranks[m] = max(vals)

    n_ranks = max(ranks.values(), default=0) + 1
    # 层级很多时按“网格行”折行，否则 33 个 rank 会挤在同一行、框互相重叠。
    cols = min(max(n_ranks, 1), 7)
    rows = (n_ranks + cols - 1) // cols
    band_h = content_h / max(rows, 1)
    colw = content_w / max(cols, 1)
    levels: dict[int, list[str]] = defaultdict(list)
    for eid in normal_ids:
        levels[ranks.get(eid, 0)].append(eid)
    for lv in levels:
        levels[lv].sort(key=lambda eid: (int(entities[eid].get("source", {}).get("line") or 0),
                                         eid))

    boxes: dict[str, dict] = {}
    node_bboxes: list[tuple[float, float, float, float]] = []
    for lv in sorted(levels):
        ids = levels[lv]
        row, col = lv // cols, lv % cols
        band_top = content_top + row * band_h
        sizes = [_node_size(entities[eid], W) for eid in ids]
        total_h = sum(s[2] for s in sizes) + max(0, len(ids) - 1) * 26
        gap = 26.0
        if total_h > band_h:
            gap = max(8.0, (band_h - sum(s[2] for s in sizes)) / max(len(ids) - 1, 1))
            total_h = sum(s[2] for s in sizes) + max(0, len(ids) - 1) * gap
        y = band_top + max(0.0, (band_h - min(total_h, band_h)) / 2)
        for eid, (lines, bw, bh) in zip(ids, sizes):
            x = content_left + colw * col + (colw - bw) / 2
            box = {"x": x, "y": y, "w": bw, "h": bh, "lines": lines,
                   "entity_id": eid, "kind": "node"}
            boxes[eid] = box
            node_bboxes.append((x, y, x + bw, y + bh))
            y += bh + gap

    # containment / parallel boundaries
    group_boxes: list[dict] = []
    for g in spec.get("groups") or []:
        member_boxes = [(boxes[m]["x"], boxes[m]["y"],
                         boxes[m]["x"] + boxes[m]["w"], boxes[m]["y"] + boxes[m]["h"])
                        for m in g.get("members") or [] if m in boxes]
        if not member_boxes:
            continue
        u = _union(member_boxes)
        pad = 14
        gb = (u[0] - pad, u[1] - pad - 24, u[2] + pad, u[3] + pad)
        # clamp horizontally; vertical expansion is safe inside content
        gb = (max(MARGIN, gb[0]), max(content_top, gb[1]),
              min(W - MARGIN, gb[2]), min(content_bottom, gb[3]))
        container = entities.get(g.get("container") or "")
        label = container.get("label", "") if container else ""
        lbl_bbox = text_bbox(gb[0] + 10, gb[1] + 18, label, 14) if label else None
        group_boxes.append({"group": g, "bbox": gb, "label_bbox": lbl_bbox,
                            "container": g.get("container"), "source": _source_of(g)})
        if container:
            # 容器不画普通框；给兼容层一个组标签的 box
            if lbl_bbox:
                boxes[container["id"]] = {"x": lbl_bbox[0], "y": lbl_bbox[1],
                                          "w": lbl_bbox[2] - lbl_bbox[0],
                                          "h": lbl_bbox[3] - lbl_bbox[1],
                                          "lines": [label], "kind": "group-label",
                                          "entity_id": container["id"]}

    # edges
    edges: list[dict] = []
    edge_obstacles = list(node_bboxes)
    edge_obstacles += [gb["bbox"] for gb in group_boxes]
    for idx, r in enumerate(spec.get("relations") or []):
        if r.get("type") in ("containment", "membership"):
            continue
        a, b = boxes.get(r.get("from")), boxes.get(r.get("to"))
        if not a or not b or a.get("kind") == "group-label" or b.get("kind") == "group-label":
            continue
        level_a, level_b = ranks.get(r.get("from"), 0), ranks.get(r.get("to"), 0)
        long_edge = abs(level_b - level_a) > 1 or abs(b["x"] - a["x"]) > colw * 1.8
        path, label_pos, path_bbox = _route_edge(a, b, idx, content_bottom, long_edge)
        if _path_hits_nodes(path, a, b, node_bboxes):
            path, label_pos, path_bbox = _route_edge(a, b, idx, content_bottom, True)
        if _path_hits_nodes(path, a, b, node_bboxes):
            path, label_pos, path_bbox = _route_long(a, b, idx, content_bottom,
                                                      content_left, content_right)
        label = r.get("verb") or ""
        label_bbox = _place_label(label, label_pos, path_bbox, edge_obstacles,
                                  [e["label_bbox"] for e in edges if e.get("label_bbox")],
                                  content_left, content_right, content_top, content_bottom)
        item = {"id": r.get("id"), "from": r.get("from"), "to": r.get("to"),
                "type": r.get("type"), "path": path, "bbox": _union([path_bbox, label_bbox]),
                "label": label, "label_pos": label_pos, "label_bbox": label_bbox,
                "source": _source_of(r)}
        edges.append(item)
        edge_obstacles.append(label_bbox)

    items = []
    for eid, b in boxes.items():
        items.append({"id": f"node:{eid}", "kind": b.get("kind", "node"),
                      "bbox": (b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]),
                      "source": _source_of(entities[eid])})
    for gb in group_boxes:
        items.append({"id": f"group:{gb['group'].get('id')}", "kind": "group",
                      "bbox": gb["bbox"], "source": gb["source"]})
        if gb.get("label_bbox"):
            items.append({"id": f"group-label:{gb['group'].get('id')}", "kind": "label",
                          "bbox": gb["label_bbox"], "source": gb["source"]})
    for e in edges:
        items.append({"id": f"edge:{e['id']}", "kind": "edge", "bbox": e["bbox"],
                      "source": e["source"]})
        if e.get("label_bbox"):
            items.append({"id": f"edge-label:{e['id']}", "kind": "label",
                          "bbox": e["label_bbox"], "source": e["source"]})
    for z in zones:
        items.append({"id": f"zone:{z['zone'].get('line')}", "kind": "zone",
                      "bbox": z["bbox"], "source": z["source"]})
        items.append({"id": f"zone-label:{z['zone'].get('line')}", "kind": "label",
                      "bbox": z["label_bbox"], "source": z["source"]})
    items.append({"id": "title", "kind": "title", "bbox": title["bbox"],
                  "source": title["source"]})
    items.append({"id": "caption", "kind": "caption", "bbox": caption["bbox"],
                  "source": caption["source"]})
    for row in legend["rows"]:
        for cell in row:
            items.append({"id": f"legend:{cell['item'].get('key')}", "kind": "legend",
                          "bbox": cell["bbox"],
                          "source": cell["item"].get("source") or {"line": cell["item"].get("line")}})

    plan = {
        "canvas": {"width": W, "height": H},
        "content": {"x0": content_left, "y0": content_top,
                    "x1": content_right, "y1": content_bottom},
        "title": title, "caption": caption, "legend": legend,
        "boxes": boxes, "groups": group_boxes, "edges": edges, "zones": zones,
        "items": items, "rank_of": ranks, "cols": cols, "rows": rows,
    }
    plan["bbox_ok"] = all(_inside(i["bbox"], W, H) for i in items)
    plan["outside"] = [i for i in items if not _inside(i["bbox"], W, H)]
    return plan


def _content_need(plan: dict) -> float:
    """按每个网格行的实体栈高度估内容区，不含底部回环的临时长度。"""
    ranks = plan.get("rank_of") or {}
    boxes = plan.get("boxes") or {}
    cols = int(plan.get("cols") or 1)
    rows = int(plan.get("rows") or 1)
    row_need = [120.0] * max(rows, 1)
    levels: dict[int, list[str]] = defaultdict(list)
    for eid, lv in ranks.items():
        levels[int(lv)].append(eid)
    for lv, ids in levels.items():
        hs = [boxes[eid]["h"] for eid in ids if eid in boxes and boxes[eid].get("kind") == "node"]
        if not hs:
            continue
        total = sum(hs) + 26 * max(0, len(hs) - 1)
        row = int(lv) // cols
        row_need[row] = max(row_need[row], total + 80)
    need = sum(row_need) + 24 * max(0, rows - 1)
    return max(260.0, need)


def build(spec: dict) -> dict:
    """自适应画布：先按初始高度排一次，再按实体栈高度定高并重排。

    高度只由标题/图例/图注的真实高度与内容区需要决定；边路由在第二次
    布局中重新计算，不能把第一次的底部回环当成内容高度。
    """
    W = float((spec.get("figure") or {}).get("canvas", {}).get("width") or 1200)
    H0 = float((spec.get("figure") or {}).get("canvas", {}).get("height") or 800)
    p0 = _build_with_height(spec, W, H0)
    need = _content_need(p0)
    title_bottom = float(p0["title"]["bbox"][3])
    caption_h = float(p0["caption"]["bbox"][3] - p0["caption"]["bbox"][1])
    legend_h = float(p0["legend"].get("height") or 0)
    H = title_bottom + 26 + need + 22 + legend_h + (16 + caption_h + 12 if p0["caption"].get("lines") else 12)
    H = max(360.0, round(H, 1))
    p = _build_with_height(spec, W, H)
    spec.setdefault("figure", {})["canvas"] = {"width": W, "height": H}
    spec["figure"]["viewBox"] = f"0 0 {W:g} {H:g}"
    return p


def _route_edge(a: dict, b: dict, idx: int, floor: float,
                long_edge: bool) -> tuple[str, tuple[float, float], tuple[float, float, float, float]]:
    ax, ay = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2
    bx, by = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
    if long_edge or bx < a["x"]:
        track = max(a["y"] + a["h"] + 14, floor - 20 - (idx % 4) * 13)
        path = (f"M{ax:.1f},{a['y'] + a['h']:.1f} V{track:.1f} "
                f"H{bx:.1f} V{b['y'] + b['h']:.1f}")
        return path, ((ax + bx) / 2, track - 7), (min(ax, bx), min(a["y"] + a["h"], b["y"] + b["h"]),
                                                  max(ax, bx), track)
    if abs(by - ay) < 4:
        x1, y1 = a["x"] + a["w"], a["y"] + a["h"] / 2
        x2, y2 = b["x"], b["y"] + b["h"] / 2
        path = f"M{x1:.1f},{y1:.1f} H{x2:.1f}"
        return path, ((x1 + x2) / 2, y1 - 7), (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
    x1, y1 = a["x"] + a["w"], ay
    x2, y2 = b["x"], by
    mid = (x1 + x2) / 2
    path = f"M{x1:.1f},{y1:.1f} H{mid:.1f} V{y2:.1f} H{x2:.1f}"
    return path, (mid, (y1 + y2) / 2 - 7), (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))


def _route_long(a: dict, b: dict, idx: int, floor: float,
                left: float, right: float) -> tuple[str, tuple[float, float], tuple[float, float, float, float]]:
    """长边走外侧竖直通道 + 底部回环，避开源/目标列上的节点。"""
    cy_a = a["y"] + a["h"] / 2
    cy_b = b["y"] + b["h"] / 2
    if a["x"] + a["w"] + 30 <= right:
        start = (a["x"] + a["w"], cy_a)
        sx = a["x"] + a["w"] + 16
    elif a["x"] - 30 >= left:
        start = (a["x"], cy_a)
        sx = a["x"] - 16
    else:
        start = (a["x"] + a["w"] / 2, a["y"] + a["h"])
        sx = start[0]
    if b["x"] - 30 >= left:
        end = (b["x"], cy_b)
        tx = b["x"] - 16
    elif b["x"] + b["w"] + 30 <= right:
        end = (b["x"] + b["w"], cy_b)
        tx = b["x"] + b["w"] + 16
    else:
        end = (b["x"] + b["w"] / 2, b["y"] + b["h"])
        tx = end[0]
    track = max(max(a["y"] + a["h"], b["y"] + b["h"]) + 16,
                floor - 18 - (idx % 4) * 10)
    path = (f"M{start[0]:.1f},{start[1]:.1f} H{sx:.1f} V{track:.1f} "
            f"H{tx:.1f} V{end[1]:.1f} H{end[0]:.1f}")
    return path, ((sx + tx) / 2, track - 7), (min(start[0], sx, tx, end[0]),
                                                min(start[1], end[1], track),
                                                max(start[0], sx, tx, end[0]),
                                                max(start[1], end[1], track))


def _path_segments(path: str) -> list[tuple[float, float, float, float]]:
    """解析本模块生成的 M/H/V 正交路径，返回线段。"""
    toks = re.findall(r"[MHV]|-?\d*\.?\d+", path)
    segs = []
    x = y = 0.0
    started = False
    i = 0
    while i < len(toks):
        t = toks[i]
        if t == "M":
            x, y = float(toks[i + 1]), float(toks[i + 2])
            started = True
            i += 3
        elif t == "L":
            nx, ny = float(toks[i + 1]), float(toks[i + 2])
            if started:
                segs.append((x, y, nx, ny))
            x, y = nx, ny
            i += 3
        elif t == "H":
            nx = float(toks[i + 1])
            segs.append((x, y, nx, y))
            x = nx
            i += 2
        elif t == "V":
            ny = float(toks[i + 1])
            segs.append((x, y, x, ny))
            y = ny
            i += 2
        else:
            i += 1
    return segs


def _seg_hits_rect(seg: tuple[float, float, float, float],
                   r: tuple[float, float, float, float], pad: float = 2.0) -> bool:
    x1, y1, x2, y2 = seg
    rx0, ry0, rx1, ry1 = r[0] - pad, r[1] - pad, r[2] + pad, r[3] + pad
    if abs(x1 - x2) < 0.01:
        return rx0 <= x1 <= rx1 and max(min(y1, y2), ry0) <= min(max(y1, y2), ry1)
    if abs(y1 - y2) < 0.01:
        return ry0 <= y1 <= ry1 and max(min(x1, x2), rx0) <= min(max(x1, x2), rx1)
    return False


def _path_hits_nodes(path: str, a: dict, b: dict,
                     nodes: list[tuple[float, float, float, float]]) -> bool:
    own = {(round(a["x"]), round(a["y"])), (round(b["x"]), round(b["y"]))}
    for seg in _path_segments(path):
        for r in nodes:
            if (round(r[0]), round(r[1])) in own:
                continue
            if _seg_hits_rect(seg, r):
                return True
    return False


def _place_label(text: str, anchor: tuple[float, float], path_bbox: tuple[float, float, float, float],
                 obstacles: list[tuple[float, float, float, float]],
                 labels: list[tuple[float, float, float, float]],
                 left: float, right: float, top: float, bottom: float) -> tuple[float, float, float, float]:
    if not text:
        return (anchor[0], anchor[1], anchor[0], anchor[1])
    size = EDGE_SIZE
    w = text_width(text, size)
    candidates = [
        (anchor[0] - w / 2, anchor[1]),
        (anchor[0] - w / 2, anchor[1] + 18),
        (anchor[0] - w / 2, anchor[1] + 26),
        (path_bbox[0] + 4, path_bbox[1] - 6),
        (path_bbox[2] - w - 4, path_bbox[3] + 14),
    ]
    # 密集图里很多长边共享同一条底部回环；沿回环分散标签，避免全部叠在 x=600。
    span = max(1.0, path_bbox[2] - path_bbox[0])
    for k in range(1, 20):
        fx = k / 20.0
        candidates.append((path_bbox[0] + span * fx - w / 2, anchor[1]))
        candidates.append((path_bbox[0] + span * fx - w / 2, anchor[1] + 18))
    best = None
    best_score = None
    for x, y in candidates:
        box = text_bbox(x, y, text, size)
        # inside content; allow title/caption area only if content is tight
        score = 0
        if not _inside(box, right + 1, bottom + 1):
            score += 1000
        if box[0] < left or box[2] > right or box[1] < top or box[3] > bottom:
            score += 1000
        for ob in obstacles:
            if _overlap(box, ob, gap=2):
                score += 100
        for lb in labels:
            if _overlap(box, lb, gap=2):
                score += 80
        if best_score is None or score < best_score:
            best, best_score = box, score
    box = best or text_bbox(anchor[0], anchor[1], text, size)
    # clamp inside content if no collision-free candidate
    x0 = min(max(box[0], left), max(left, right - (box[2] - box[0])))
    y0 = min(max(box[1], top), max(top, bottom - (box[3] - box[1])))
    return (x0, y0, x0 + (box[2] - box[0]), y0 + (box[3] - box[1]))
