#!/usr/bin/env python3
"""图形摘要严格自检（v3）。

关键原则：
- 行号 + quote 严格逐项校验，不再用全文子串；
- 字号、文字框、图例位置从实际 SVG 几何重算，不信任 build 的 meta 自报；
- 实体、关系、数值、图例都必须能在 SVG 中按 id 找到来源属性；
- 导出后检查 PNG 实际尺寸/DPI、PDF 打开/页数/字体嵌入/文本层/矢量模式；
- 检查结果中 pass 必须 >0，且关键能力必须真正触发。
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
from collections import Counter

W, H = 1200, 700
LAYERS = ["layer-panels", "layer-entities", "layer-arrows", "layer-labels", "layer-legend", "layer-annotations"]

ATTR_RE = re.compile(r'([\w:-]+)="([^"]*)"')
TEXT_RE = re.compile(r"<text\b([^>]*)>(.*?)</text>", re.S)
G_RE = re.compile(r"<g\b([^>]*)>(.*?)</g>", re.S)


def _attrs(tag: str) -> dict:
    return dict(ATTR_RE.findall(tag))


def _texts(svg: str):
    out = []
    for m in TEXT_RE.finditer(svg):
        a = _attrs(m.group(1))
        content = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        out.append((a, content))
    return out


def _approx_width(s: str, size: float) -> float:
    return sum(size if ord(c) > 127 else size * 0.55 for c in s)


def _strict_source(rec: dict, source_lines: list[str]) -> tuple[bool, str]:
    src = rec.get("source") if isinstance(rec, dict) else None
    if src is None and isinstance(rec, dict):
        src = rec.get("evidence")
    if not isinstance(src, dict):
        return False, "缺少 source/evidence"
    line = src.get("line")
    quote = src.get("quote")
    if not isinstance(line, int) or line < 1 or line > len(source_lines):
        return False, f"行号非法 {line!r}"
    if not isinstance(quote, str) or not quote:
        return False, "quote 为空"
    if quote not in source_lines[line - 1]:
        return False, f"quote 不在第 {line} 行"
    return True, f"L{line}"


def _source_line(rec: dict):
    src = rec.get("source") if isinstance(rec, dict) else None
    if src is None and isinstance(rec, dict):
        src = rec.get("evidence")
    return src.get("line") if isinstance(src, dict) else None


def check(spec: dict, svg: str, meta: dict, source: str, svg2: str | None = None,
          exports: dict | None = None) -> list[dict]:
    chk = []

    def add(cid, group, ok, detail):
        chk.append({"id": cid, "group": group,
                    "status": "pass" if ok else "fail", "detail": detail})

    source_lines = source.splitlines()
    panels = spec["panels"]
    roles = [p["role"] for p in panels]
    declared = {m["role"] for m in spec["missing"] if m.get("role")}
    missing_panels = {p["role"] for p in panels if p["missing"]}

    # ---------- 结构和缺失 ----------
    add("elements_four", "要素",
        len(roles) == 4 and roles == ["problem", "approach", "finding", "implication"],
        f"面板角色 {roles}")
    add("missing_declared", "要素", missing_panels == declared,
        f"缺失面板 {sorted(missing_panels)}，missing 声明 {sorted(declared)}")

    # ---------- 严格 line + quote ----------
    bad_panel = []
    for p in panels:
        if p["missing"]:
            continue
        ok, detail = _strict_source(p, source_lines)
        if not ok:
            bad_panel.append(f"{p['id']}: {detail}")
        elif p.get("point") and p["point"] not in source_lines[p["evidence"]["line"] - 1]:
            bad_panel.append(f"{p['id']}: point 不在引用行")
    add("panel_source_line_quote", "证据", not bad_panel,
        "面板 line+quote 严格匹配" if not bad_panel else "；".join(bad_panel))

    ents = spec.get("entities", [])
    bad_ent = []
    for e in ents:
        ok, detail = _strict_source(e, source_lines)
        if not ok:
            bad_ent.append(f"{e.get('id')}: {detail}")
        elif e.get("label") not in e.get("source", {}).get("quote", ""):
            bad_ent.append(f"{e.get('id')}: 实体名不在 quote")
    add("entity_source_line_quote", "证据", bool(ents) and not bad_ent,
        f"{len(ents)} 个实体均 line+quote 严格" if ents and not bad_ent
        else ("材料未抽到实体" if not ents else "；".join(bad_ent)))

    vals = spec.get("values", [])
    bad_val = []
    for v in vals:
        ok, detail = _strict_source(v, source_lines)
        if not ok:
            bad_val.append(f"{v.get('id')}: {detail}")
        elif v.get("raw") not in v.get("source", {}).get("quote", ""):
            bad_val.append(f"{v.get('id')}: raw 不在 quote")
    add("value_source_line_quote", "数值", not bad_val,
        f"{len(vals)} 个数值 line+quote 严格" if not bad_val else "；".join(bad_val))

    rels = spec.get("relations", [])
    bad_rel = []
    for r in rels:
        ok, detail = _strict_source(r, source_lines)
        if not ok:
            bad_rel.append(f"{r.get('id')}: {detail}")
        else:
            q = r.get("source", {}).get("quote", "")
            if r.get("from_label") and r["from_label"] not in q:
                bad_rel.append(f"{r.get('id')}: from_label 不在 quote")
            if r.get("to_label") and r["to_label"] not in q:
                bad_rel.append(f"{r.get('id')}: to_label 不在 quote")
    add("relation_source_line_quote", "证据", not bad_rel,
        f"{len(rels)} 个关系 line+quote 严格" if not bad_rel else "；".join(bad_rel))

    # 仍保留旧检查名，但改为严格 source 校验，避免下游按名查找失败。
    add("point_verbatim", "证据", not bad_panel and not bad_ent and not bad_val and not bad_rel,
        "所有点/实体/数值/关系逐项 line+quote 严格")
    add("value_traceable", "数值", not bad_val,
        f"{len(vals)} 个数值均可逐项追溯" if not bad_val else "；".join(bad_val))

    # ---------- v3：source_hash = sha256(quote) ----------
    hash_errors = []
    hash_checked = 0

    def check_hash(rec, label):
        nonlocal hash_checked
        src = rec.get("source") if isinstance(rec, dict) else None
        if src is None and isinstance(rec, dict):
            src = rec.get("evidence")
        if not isinstance(src, dict) or "quote" not in src:
            return
        hash_checked += 1
        want = hashlib.sha256(str(src.get("quote", "")).encode("utf-8")).hexdigest()
        if src.get("source_hash") != want:
            hash_errors.append(f"{label}: {src.get('source_hash')!r} != {want[:12]}…")

    for p in panels:
        if not p["missing"]:
            check_hash(p, f"panel:{p['id']}")
    for e in ents:
        check_hash(e, f"entity:{e.get('id')}")
    for r in rels:
        check_hash(r, f"relation:{r.get('id')}")
    for v in vals:
        check_hash(v, f"value:{v.get('id')}")
    add("source_hash_valid", "证据", hash_checked > 0 and not hash_errors,
        f"{hash_checked} 个 source/evidence 的 sha256(quote) 一致" if not hash_errors
        else "；".join(hash_errors[:6]))

    # ---------- v3：候选账本对当前 spec 的漏抽召回 ----------
    cand = spec.get("candidates")
    if not isinstance(cand, dict) or not cand:
        recall_missing = ["缺少候选账本 candidates"]
    else:
        recall_missing = []
    cand = cand if isinstance(cand, dict) else {}
    ent_labels_now = {e.get("label") for e in ents}
    rel_tuples_now = {
        (re.sub(r"\s+", "", str(r.get("from_label", ""))),
         re.sub(r"\s+", "", str(r.get("to_label", ""))),
         str(r.get("verb", "")))
        for r in rels
    }
    val_raws_now = [str(v.get("raw", "")) for v in vals]
    for item in cand.get("entities", []):
        if item.get("label") not in ent_labels_now:
            recall_missing.append(f"entity:{item.get('label')}@L{item.get('line')}")
    for item in cand.get("relations", []):
        key = (re.sub(r"\s+", "", str(item.get("from", ""))),
               re.sub(r"\s+", "", str(item.get("to", ""))),
               str(item.get("verb", "")))
        if key not in rel_tuples_now:
            recall_missing.append(f"relation:{item.get('cue')}@L{item.get('line')}")
    for item in cand.get("values", []):
        n = str(item.get("value", ""))
        if not any(n in raw for raw in val_raws_now):
            recall_missing.append(f"value:{n}@L{item.get('line')}")
    for item in cand.get("unbound", []):
        recall_missing.append(f"unbound:{item.get('kind')}:{item.get('value')}@L{item.get('line')}")
    add("source_recall_complete", "证据", not recall_missing,
        (f"候选账本 {len(cand.get('entities', []))} 实体 / "
         f"{len(cand.get('relations', []))} 关系 / {len(cand.get('values', []))} 数值全部绑定")
        if not recall_missing else "漏抽: " + "；".join(recall_missing[:8]))

    # ---------- SVG 结构 / 可编辑源 ----------
    layer_ok = {lid: (f'id="{lid}"' in svg) for lid in LAYERS}
    add("svg_six_layers", "版式", all(layer_ok.values()),
        f"六层齐全" if all(layer_ok.values()) else f"缺层 {[k for k,v in layer_ok.items() if not v]}")
    text_nodes = _texts(svg)
    add("svg_editable_text", "可编辑源",
        "<image" not in svg and len(text_nodes) > 0,
        f"text 节点 {len(text_nodes)} 个，image 节点 {svg.count('<image')} 个")

    # ---------- 实体 / 数值 / 关系逐项渲染 ----------
    ent_nodes = [(a, c) for a, c in text_nodes if "data-entity" in a]
    ent_labels = {a["data-entity"] for a, _ in ent_nodes}
    bad_ent_render = []
    for e in ents:
        matches = [(a, c) for a, c in ent_nodes if a.get("data-entity") == e["label"]]
        if not matches:
            bad_ent_render.append(f"{e['id']} 未渲染")
            continue
        a, c = matches[0]
        if a.get("data-source") != f"L{_source_line(e)}":
            bad_ent_render.append(f"{e['id']} data-source={a.get('data-source')}")
        if a.get("data-entity-id") != e["id"]:
            bad_ent_render.append(f"{e['id']} data-entity-id 缺失")
        if c != e["label"]:
            bad_ent_render.append(f"{e['id']} 文本不一致")
    add("entity_render_match", "证据", bool(ents) and not bad_ent_render,
        f"{len(ents)} 个实体在 SVG 中逐项带来源" if ents and not bad_ent_render
        else ("材料未抽到实体" if not ents else "；".join(bad_ent_render)))

    ok_vals = [v for v in vals if v.get("status") == "ok"]
    ok_ids = {v["id"] for v in ok_vals}
    value_rects = []
    for m in re.finditer(r"<rect\b([^>]*)/?>", svg):
        a = _attrs(m.group(1))
        if "data-value" in a:
            value_rects.append(a)
    value_labels = [(a, c) for a, c in text_nodes if "data-value-label" in a]
    svg_value_ids = {a.get("data-value") for a in value_rects}
    label_ids = {a.get("data-value-label") for a, _ in value_labels}
    bad_value_render = []
    for v in ok_vals:
        rmatches = [a for a in value_rects if a.get("data-value") == v["id"]]
        lmatches = [(a, c) for a, c in value_labels if a.get("data-value-label") == v["id"]]
        if not rmatches:
            bad_value_render.append(f"{v['id']} 未渲染 bar")
            continue
        if not lmatches:
            bad_value_render.append(f"{v['id']} 未渲染 label")
            continue
        a = rmatches[0]
        la, lc = lmatches[0]
        if a.get("data-source") != f"L{_source_line(v)}":
            bad_value_render.append(f"{v['id']} bar data-source={a.get('data-source')}")
        if la.get("data-source") != f"L{_source_line(v)}":
            bad_value_render.append(f"{v['id']} label data-source={la.get('data-source')}")
        if lc != v["raw"]:
            bad_value_render.append(f"{v['id']} 标签不一致")
    # undetermined / text_only 不应被画成 data-value
    bad_undet = [v["id"] for v in vals if v.get("status") != "ok"
                 and (v["id"] in svg_value_ids or v["id"] in label_ids)]
    add("value_render_match", "数值", not bad_value_render and not bad_undet,
        f"{len(ok_vals)} 个可画数值逐项带来源；undetermined/text_only 不画"
        if not bad_value_render and not bad_undet else "；".join(bad_value_render + ["非ok值被画: " + ",".join(bad_undet)]))
    add("value_drawn_count", "数值", len(svg_value_ids) == len(ok_ids) and len(label_ids) == len(ok_ids),
        f"图上 bar id {len(svg_value_ids)} 个，label id {len(label_ids)} 个，可画数值 {len(ok_ids)} 个")
    # 不许把无单位值伪装成 ok；同时保留 status 原样（不是字符串自证）。
    status_bad = [v["id"] for v in vals
                  if v.get("status") not in ("ok", "undetermined", "text_only")
                  or (v.get("unit") is None and v.get("status") == "ok")]
    add("status_honest", "数值", not status_bad,
        f"status 合法且无单位值不冒充 ok（undetermined={sum(1 for v in vals if v.get('status')=='undetermined')}）"
        if not status_bad else "status 异常: " + ",".join(status_bad))

    rel_nodes = [(a, c) for a, c in text_nodes if "data-relation" in a]
    rel_ids = {a["data-relation"] for a, _ in rel_nodes}
    expect_rel = [r for r in rels if r.get("render", True)]
    bad_rel_render = []
    for r in expect_rel:
        matches = [(a, c) for a, c in rel_nodes if a.get("data-relation") == r["id"]]
        if not matches:
            bad_rel_render.append(f"{r['id']} 未渲染")
            continue
        a, c = matches[0]
        if a.get("data-source") != f"L{_source_line(r)}":
            bad_rel_render.append(f"{r['id']} data-source={a.get('data-source')}")
    add("relation_render_match", "证据", not bad_rel_render and rel_ids == {r["id"] for r in expect_rel},
        f"{len(expect_rel)} 个 render 关系逐项带来源" if not bad_rel_render
        else "；".join(bad_rel_render))

    # ---------- 实际 SVG 几何：字号 / 文字框 / 图例 / 画布 ----------
    sizes = []
    for a, _ in text_nodes:
        try:
            sizes.append(float(a.get("font-size", 0)))
        except ValueError:
            pass
    actual_min_font = min(sizes) if sizes else 0.0
    add("font_min", "版式", bool(sizes) and actual_min_font >= 8.0,
        f"实际 SVG 最小字号 {actual_min_font:.2f}（阈值 8）")

    panel_rects = {}
    for m in re.finditer(r"<rect\b([^>]*)/?>", svg):
        a = _attrs(m.group(1))
        if a.get("data-panel", "").startswith("panel-") and a.get("data-role"):
            try:
                panel_rects[a["data-panel"]] = tuple(float(a.get(k, 0)) for k in ("x", "y", "width", "height"))
            except ValueError:
                pass
    over = []
    for a, content in text_nodes:
        pid = a.get("data-panel")
        if not pid or pid not in panel_rects:
            continue
        px, py, pw, ph = panel_rects[pid]
        try:
            x, y, fs = float(a.get("x", 0)), float(a.get("y", 0)), float(a.get("font-size", 0))
        except ValueError:
            continue
        anchor = a.get("text-anchor", "start")
        width = _approx_width(content, fs)
        x0 = x - (width / 2 if anchor == "middle" else width if anchor == "end" else 0)
        if x0 < px - 1 or x0 + width > px + pw + 1 or y > py + ph + 1:
            over.append(f"{pid}:{content[:12]}")
    add("text_fit", "版式", not over,
        "实际 SVG 文字未超面板" if not over else "超框: " + "；".join(over[:6]))

    # 图例从实际 SVG 几何重算，不用 build 自报坐标。
    lg = re.search(r'<g id="layer-legend".*?</g>', svg, re.S)
    legend_rects, legend_texts = [], []
    if lg:
        for m in re.finditer(r"<rect\b([^>]*)/?>", lg.group(0)):
            a = _attrs(m.group(1))
            if "data-legend" in a:
                try:
                    legend_rects.append(tuple(float(a.get(k, 0)) for k in ("x", "y", "width", "height")))
                except ValueError:
                    pass
        for a, c in _texts(lg.group(0)):
            if "data-legend-label" in a:
                try:
                    legend_texts.append((float(a.get("x", 0)), float(a.get("y", 0)),
                                         float(a.get("font-size", 0)), c))
                except ValueError:
                    pass
    legend_bbox = None
    if legend_rects or legend_texts:
        xs, ys, xe, ye = [], [], [], []
        for x, y, w, h in legend_rects:
            xs.append(x); ys.append(y); xe.append(x + w); ye.append(y + h)
        for x, y, fs, c in legend_texts:
            w = _approx_width(c, fs)
            xs.append(x); ys.append(y - fs); xe.append(x + w); ye.append(y)
        legend_bbox = [min(xs), min(ys), max(xe), max(ye)]
    legend_n = svg.count('data-legend="')
    legend_ok = ((not ok_vals and legend_n == 0 and legend_bbox is None)
                 or (bool(legend_bbox) and legend_bbox[0] >= -1 and legend_bbox[1] >= -1
                     and legend_bbox[2] <= W + 1 and legend_bbox[3] <= H + 1))
    add("legend_in_canvas", "图例", legend_ok,
        f"实际图例 bbox {legend_bbox} / 画布 {W}x{H}；可画数值 {len(ok_vals)}")
    legend_text = " ".join(c for _, _, _, c in legend_texts)
    legend_labels_ok = all(v["raw"] in legend_text for v in ok_vals)
    channels = "长度=数值" in svg and "颜色=数值" in svg
    add("legend_covers", "图例", legend_n == len(ok_vals) and legend_labels_ok and channels,
        f"图例 {legend_n} 条 / 数值 {len(ok_vals)} 个；逐值标签 {legend_labels_ok}；通道 {channels}")

    # 全画布实际几何（不检查比例式自证）。
    max_x, max_y = 0.0, 0.0
    for m in re.finditer(r"<rect\b([^>]*)/?>", svg):
        a = _attrs(m.group(1))
        try:
            max_x = max(max_x, float(a.get("x", 0)) + float(a.get("width", 0)))
            max_y = max(max_y, float(a.get("y", 0)) + float(a.get("height", 0)))
        except ValueError:
            pass
    for a, content in text_nodes:
        try:
            x, y, fs = float(a.get("x", 0)), float(a.get("y", 0)), float(a.get("font-size", 0))
        except ValueError:
            continue
        anchor = a.get("text-anchor", "start")
        width = _approx_width(content, fs)
        if anchor == "middle":
            x0 = x - width / 2
        elif anchor == "end":
            x0 = x - width
        else:
            x0 = x
        max_x = max(max_x, x0 + width)
        max_y = max(max_y, y)
    add("canvas_no_overflow", "版式", max_x <= W + 1 and max_y <= H + 1,
        f"实际最大右缘/下缘 {max_x:.1f}/{max_y:.1f}，画布 {W}/{H}")

    # ---------- 缺失项不编造 ----------
    missing_ok = all("材料未提供" in svg for p in panels if p["missing"])
    # 同时确认 missing 面板没有实体/数值/关系被画出来
    missing_panel_ids = []
    for p in panels:
        if p["missing"]:
            missing_panel_ids.extend(p.get("entity_ids", []))
            missing_panel_ids.extend(v["id"] for v in p.get("values", []))
            missing_panel_ids.extend(r["id"] for r in p.get("relations", []))
    missing_render_ok = all((e not in ent_labels) for e in missing_panel_ids)
    add("no_fabrication", "要素", missing_ok and missing_render_ok,
        "缺失面板未编造内容" if missing_ok and missing_render_ok else "缺失面板可能被渲染")

    # ---------- 导出件实际检查 ----------
    if exports is not None:
        png = exports.get("png_path") or exports.get("png")
        pdf = exports.get("pdf_path") or exports.get("pdf")
        png_ok, png_detail = False, "未提供 PNG 路径"
        pdf_ok, pdf_detail = False, "未提供 PDF 路径"
        if png and os.path.exists(png):
            try:
                from PIL import Image
                with Image.open(png) as im:
                    size = im.size
                    dpi = im.info.get("dpi", (0, 0))
                    exp_px = exports.get("expected_px") or exports.get("target_px")
                    want_dpi = float(exports.get("dpi", 300))
                    png_ok = (exp_px is None or list(size) == list(exp_px)) and abs(float(dpi[0]) - want_dpi) <= 2
                    png_detail = f"实际 {size[0]}x{size[1]}，dpi={dpi[0]:.1f}，期望 dpi={want_dpi}"
            except Exception as exc:  # noqa: BLE001
                png_detail = f"PNG 读取失败: {type(exc).__name__}: {exc}"
        add("export_png_pixels_dpi", "导出", png_ok, png_detail)

        if pdf and os.path.exists(pdf):
            try:
                from pypdf import PdfReader
                reader = PdfReader(pdf)
                pages = len(reader.pages)
                text = "\n".join((pg.extract_text() or "") for pg in reader.pages)
                fonts = []
                for pg in reader.pages:
                    res = pg.get("/Resources")
                    if res and "/Font" in res:
                        for _, f in res["/Font"].items():
                            fo = f.get_object()
                            fonts.append(fo)
                embedded = True
                for fo in fonts:
                    desc = fo.get("/FontDescriptor")
                    if desc is not None:
                        d = desc.get_object()
                        if not any(k in d for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                            embedded = False
                    elif fo.get("/Subtype") == "/Type3":
                        pass
                    else:
                        # Type0 descendants
                        descendants = fo.get("/DescendantFonts")
                        if not descendants:
                            embedded = False
                # 文本层至少包含面板角色与关键标签
                expected = [p["role_cn"] for p in panels if "role_cn" in p]
                expected += [v["raw"] for v in ok_vals]
                expected += [e["label"] for e in ents[:2]]
                text_norm = re.sub(r"\s+", "", text)
                text_missing = [x for x in expected if re.sub(r"\s+", "", x) not in text_norm]
                vector = exports.get("pdf_mode") == "vector"
                pdf_ok = pages == 1 and embedded and not text_missing and vector
                pdf_detail = (f"pages={pages}，字体嵌入={embedded}，文本层缺={text_missing or '无'}，"
                              f"pdf_mode={exports.get('pdf_mode')}，renderer={exports.get('renderer')}")
            except Exception as exc:  # noqa: BLE001
                pdf_detail = f"PDF 读取失败: {type(exc).__name__}: {exc}"
        add("export_pdf_open_pages", "导出", bool(pdf and os.path.exists(pdf)) and pages == 1 if 'pages' in locals() else False,
            pdf_detail if 'pdf' in locals() else "未提供 PDF 路径")
        add("export_pdf_font_text_vector", "导出", pdf_ok if 'pdf_ok' in locals() else False, pdf_detail)
        add("export_pdf_honest_mode", "导出", exports.get("pdf_mode") in ("vector", "raster"),
            f"明确记录 pdf_mode={exports.get('pdf_mode')!r}（raster 不冒充矢量）")
        add("export_files_present", "导出",
            bool(png and pdf and os.path.exists(png) and os.path.exists(pdf)),
            f"png={png} pdf={pdf}")

    # ---------- 字节级确定性（调用方传入的两次构建） ----------
    if svg2 is not None:
        add("byte_identical", "确定性", svg == svg2,
            "两次渲染字节级一致" if svg == svg2 else "两次渲染不一致")
    return chk


REQUIRED_IDS = [
    "elements_four", "missing_declared",
    "panel_source_line_quote", "entity_source_line_quote",
    "value_source_line_quote", "relation_source_line_quote",
    "source_hash_valid", "source_recall_complete",
    "entity_render_match", "value_render_match", "relation_render_match",
    "font_min", "text_fit", "legend_in_canvas", "legend_covers",
    "canvas_no_overflow", "export_png_pixels_dpi",
    "export_pdf_open_pages", "export_pdf_font_text_vector",
    "export_pdf_honest_mode", "export_files_present",
]


def capability_gate(chk: list[dict], require_export: bool = True) -> dict:
    """pass>0、fail=0 且关键能力 ID 必须全部出现；不靠检查数量或字符串。"""
    ids = {c.get("id") for c in chk}
    required = REQUIRED_IDS if require_export else [x for x in REQUIRED_IDS if not x.startswith("export_")]
    missing = [x for x in required if x not in ids]
    npass = sum(1 for c in chk if c.get("status") == "pass")
    nfail = sum(1 for c in chk if c.get("status") == "fail")
    return {"ok": npass > 0 and nfail == 0 and not missing,
            "pass": npass, "fail": nfail, "missing": missing}

def report(spec: dict, chk: list[dict], meta: dict) -> str:
    p = sum(1 for c in chk if c["status"] == "pass")
    f = len(chk) - p
    lines = [f"# 图形摘要校验：{spec.get('case_id', '')}", "",
             f"- 结论：**pass {p} / fail {f}**",
             f"- 面板 {len(spec['panels'])}，缩放 {meta.get('scale')}，最小字号 {meta.get('min_font')} pt", "",
             "| 检查 | 分组 | 结果 | 说明 |", "|---|---|---|---|"]
    for c in chk:
        lines.append(f"| {c['id']} | {c['group']} | {'PASS' if c['status']=='pass' else 'FAIL'} | {c['detail']} |")
    lines += ["", "## 面板、实体、关系与数值来源", "",
              "| 项 | 来源 | 正文 |", "|---|---|---|"]
    for pnl in spec["panels"]:
        vals = "；".join(f"{v['raw']}（{v['status']}）" for v in pnl["values"]) or "—"
        lines.append(f"| {pnl['id']} {pnl['role_cn']} | L{pnl['evidence']['line'] if pnl['evidence'] else '—'} | {vals} |")
    for e in spec.get("entities", []):
        lines.append(f"| 实体 {e['id']} | L{e['source']['line']} | {e['label']} |")
    for r in spec.get("relations", []):
        lines.append(f"| 关系 {r['id']} | L{r['source']['line']} | {r['label']} |")
    lines.append("")
    return "\n".join(lines)
