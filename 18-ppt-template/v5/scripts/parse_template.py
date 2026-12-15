#!/usr/bin/env python3
"""解析 pptx 模板：按 rels 建部件图，输出 layout/master/theme 与 slide 继承链。"""
from __future__ import annotations
import io, json, re, sys, zipfile
from xml.etree import ElementTree as ET

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"a": A, "p": P, "r": R}


def q(tag: str) -> str:
    return f"{{{P}}}{tag}"


def qa(tag: str) -> str:
    return f"{{{A}}}{tag}"


class Pkg:
    def __init__(self, data: bytes):
        self.z = zipfile.ZipFile(io.BytesIO(data))
        self.names = set(self.z.namelist())

    def xml(self, name: str):
        return ET.fromstring(self.z.read(name))

    def rels(self, part: str) -> dict[str, tuple[str, str]]:
        d, f = part.rsplit("/", 1)
        rp = f"{d}/_rels/{f}.rels"
        if rp not in self.names:
            return {}
        out = {}
        for rel in self.xml(rp):
            rid = rel.get("Id")
            tgt = rel.get("Target")
            base = "" if tgt.startswith("/") else d + "/"
            path = tgt.lstrip("/") if tgt.startswith("/") else base + tgt
            # 规范化 ../ 与 ./
            parts = []
            for seg in path.split("/"):
                if seg == "..":
                    parts.pop()
                elif seg not in ("", "."):
                    parts.append(seg)
            out[rid] = (rel.get("Type", ""), "/".join(parts))
        return out


def theme_map(pkg: Pkg, path: str) -> dict:
    root = pkg.xml(path)
    clr = {}
    cs = root.find(".//a:clrScheme", NS)
    if cs is not None:
        for slot in cs:
            name = slot.tag.split("}")[-1]
            v = slot.find("a:srgbClr", NS)
            if v is not None:
                clr[name] = v.get("val", "")
    fonts = {}
    fs = root.find(".//a:fontScheme", NS)
    if fs is not None:
        for kind in ("majorFont", "minorFont"):
            node = fs.find(f"a:{kind}", NS)
            if node is not None:
                lat = node.find("a:latin", NS)
                ea = node.find("a:ea", NS)
                fonts[kind] = {"latin": lat.get("typeface", "") if lat is not None else "",
                               "ea": ea.get("typeface", "") if ea is not None else ""}
    return {"colors": clr, "fonts": fonts}


def geom(sp) -> dict:
    xfrm = sp.find("p:spPr/a:xfrm", NS)
    if xfrm is None:
        xfrm = sp.find("p:xfrm", NS)
    if xfrm is None:
        return {}
    off, ext = xfrm.find("a:off", NS), xfrm.find("a:ext", NS)
    if off is None or ext is None:
        return {}
    return {"x": int(off.get("x")), "y": int(off.get("y")),
            "cx": int(ext.get("cx")), "cy": int(ext.get("cy"))}


def ph_key(sp):
    ph = sp.find("p:nvSpPr/p:nvPr/p:ph", NS)
    if ph is None:
        ph = sp.find("p:nvPicPr/p:nvPr/p:ph", NS)
    if ph is None:
        ph = sp.find("p:nvGraphicFramePr/p:nvPr/p:ph", NS)
    if ph is None:
        return None
    return {"type": ph.get("type", "body"), "idx": int(ph.get("idx", "0"))}


def ph_shapes(root):
    """Shapes that can carry a placeholder, including real pictures and graphic frames."""
    return (root.findall(".//p:spTree/p:sp", NS) +
            root.findall(".//p:spTree/p:pic", NS) +
            root.findall(".//p:spTree/p:graphicFrame", NS))


def tx_sz(sp, style="lvl1pPr"):
    node = sp.find(f"p:txBody/a:lstStyle/a:{style}/a:defRPr", NS)
    if node is not None and node.get("sz"):
        return int(node.get("sz")) / 100.0
    return None


def scheme_color(sp):
    node = sp.find("p:txBody/a:lstStyle/a:lvl1pPr/a:defRPr/a:solidFill/a:schemeClr", NS)
    if node is None:
        node = sp.find("p:spPr/a:solidFill/a:schemeClr", NS)
    return node.get("val") if node is not None else None


def shape_name(sp) -> str:
    n = sp.find("p:nvSpPr/p:cNvPr", NS)
    if n is None:
        n = sp.find("p:nvPicPr/p:cNvPr", NS)
    if n is None:
        n = sp.find("p:nvGraphicFramePr/p:cNvPr", NS)
    return n.get("name", "") if n is not None else ""


def shape_text(sp) -> str:
    return "".join(t.text or "" for t in sp.findall(".//a:t", NS))


def shape_descr(sp) -> str:
    for path in ("p:nvSpPr/p:cNvPr", "p:nvPicPr/p:cNvPr", "p:nvGraphicFramePr/p:cNvPr"):
        n = sp.find(path, NS)
        if n is not None:
            return n.get("descr", "")
    return ""


def parse(data: bytes, case_id: str = "template") -> dict:
    pkg = Pkg(data)
    pres = pkg.xml("ppt/presentation.xml")
    prels = pkg.rels("ppt/presentation.xml")
    master_paths = [p for t, p in prels.values() if t.endswith("/slideMaster")]
    if not master_paths:
        raise ValueError("template has no slideMaster")
    masters, layouts = [], []
    for mi, mpath in enumerate(master_paths, 1):
        mroot = pkg.xml(mpath)
        mrels = pkg.rels(mpath)
        theme_path = next((p for t, p in mrels.values() if t.endswith("/theme")), "")
        theme = theme_map(pkg, theme_path) if theme_path else {"colors": {}, "fonts": {}}
        cm = mroot.find("p:clrMap", NS)
        m_clr = dict(cm.attrib) if cm is not None else {}
        m_ph, m_sz = {}, {}
        for sp in ph_shapes(mroot):
            k = ph_key(sp)
            if k:
                m_ph[f"{k['type']}:{k['idx']}"] = {"type": k["type"], "idx": k["idx"],
                                                   "name": shape_name(sp), "geom": geom(sp),
                                                   "font_pt": tx_sz(sp), "color_scheme": scheme_color(sp)}
        for style, key in (("titleStyle", "title"), ("bodyStyle", "body"), ("otherStyle", "other")):
            node = mroot.find(f"p:txStyles/p:{style}/a:lvl1pPr/a:defRPr", NS)
            if node is not None and node.get("sz"):
                m_sz[key] = int(node.get("sz")) / 100.0
        m_layouts = [p for t, p in mrels.values() if t.endswith("/slideLayout")]
        master_layouts = []
        for path in m_layouts:
            root = pkg.xml(path)
            name = root.find("p:cSld", NS).get("name", path)
            typ = root.get("type", "")
            phs = []
            for sp in ph_shapes(root):
                k = ph_key(sp)
                if not k:
                    continue
                key = f"{k['type']}:{k['idx']}"
                base = m_ph.get(key) or m_ph.get(f"{k['type']}:{k['idx']}") or {}
                phs.append({"idx": k["idx"], "type": k["type"], "name": shape_name(sp),
                            "geom": geom(sp) or base.get("geom", {}),
                            "font_pt": tx_sz(sp) or base.get("font_pt") or
                                       m_sz.get("title" if k["type"] in ("title", "ctrTitle") else "body"),
                            "color_scheme": scheme_color(sp) or base.get("color_scheme"),
                            "source": "layout" if tx_sz(sp) or geom(sp) else "master"})
            item = {"name": name, "type": typ, "part": path, "placeholders": phs,
                    "master": mi, "master_part": mpath, "master_name": f"slideMaster{mi}"}
            layouts.append(item); master_layouts.append(item)
        masters.append({"order": mi, "part": mpath, "name": f"slideMaster{mi}",
                        "clr_map": m_clr, "placeholders": list(m_ph.values()),
                        "style_sizes": m_sz, "theme": theme, "layouts": master_layouts})

    # slides
    slides = []
    for sld_id in pres.findall(".//p:sldId", NS):
        rid = sld_id.get(f"{{{R}}}id")
        spath = prels[rid][1]
        sroot = pkg.xml(spath)
        srels = pkg.rels(spath)
        lpath = next(p for t, p in srels.values() if t.endswith("/slideLayout"))
        lyt = next((l for l in layouts if l["part"] == lpath), None)
        shapes = []
        for sp in ph_shapes(sroot):
            k = ph_key(sp)
            name = shape_name(sp)
            text = shape_text(sp)
            shp = {"name": name, "ph": k, "geom": geom(sp), "text": text[:40],
                   "descr": shape_descr(sp),
                   "font_pt": tx_sz(sp), "color_scheme": scheme_color(sp)}
            if k is None:
                shp["status"] = "free" if not text else "missing_ph"
                shp["chain"] = f"第 {len(slides) + 1} 页 {name} → 无 ph（自由形状）"
                shapes.append(shp)
                continue
            target = next((p for p in (lyt["placeholders"] if lyt else [])
                           if p["idx"] == k["idx"] and p["type"] == k["type"]), None)
            target_layout = lyt["name"] if lyt else ""
            layer = 0
            if target is None:
                target = next((p for p in (lyt["placeholders"] if lyt else [])
                               if p["type"] == k["type"]), None)
                layer = 1
            if target is None:
                alt = next((l for l in layouts if l["part"] != lpath and
                            any(p["type"] == k["type"] for p in l["placeholders"])), None)
                if alt:
                    target = next(p for p in alt["placeholders"] if p["type"] == k["type"])
                    target_layout = alt["name"]
                    layer = 2
            if target is None and lyt:
                target = next((p for p in lyt["placeholders"] if p["type"] == "body"), None)
                layer = 3 if target else 0
            if target is None:
                layer = 4
            shp["fallback_layer"] = layer
            if target:
                slot = target.get("color_scheme") or "tx1"
                theme = masters[(lyt["master"] - 1)]["theme"] if lyt else masters[0]["theme"]
                cmap = masters[(lyt["master"] - 1)]["clr_map"] if lyt else masters[0]["clr_map"]
                rgb = theme["colors"].get(cmap.get(slot, slot), "")
                shp["resolved_font"] = target.get("font_pt")
                shp["resolved_color"] = f"theme {slot} → #{rgb}" if rgb else f"theme {slot}"
                note = f"（fallback L{layer}）" if layer else ""
                shp["chain"] = (f"第 {len(slides) + 1} 页 {name} → {target_layout} ph idx={target['idx']}"
                                f" → master {lyt['master'] if lyt else '?'} ph idx={target['idx']} "
                                f"→ theme {slot} → #{rgb}{note}")
            else:
                shp["resolved_font"] = None
                shp["resolved_color"] = "created（无占位符可继承）"
                shp["chain"] = f"第 {len(slides) + 1} 页 {name} → 新建文本框（无 layout/master 继承，fallback L4）"
            shapes.append(shp)
        slides.append({"page": len(slides) + 1, "layout": lyt["name"] if lyt else "",
                       "layout_part": lpath, "master": lyt["master"] if lyt else None,
                       "master_part": lyt["master_part"] if lyt else "",
                       "shapes": shapes})

    counts = {str(i): 0 for i in range(5)}
    hard = []
    for s in slides:
        for shp in s["shapes"]:
            if shp.get("ph") is not None:
                counts[str(shp.get("fallback_layer", 0))] += 1
            if shp.get("status") == "missing_ph":
                hard.append({"page": s["page"], "shape": shp["name"], "issue": "有文字但无 ph"})
    content = sum(counts.values())
    created_ratio = round(counts["4"] / content, 3) if content else 0.0
    return {"case_id": case_id, "theme": masters[0]["theme"],
            "master": {"clr_map": masters[0]["clr_map"], "placeholders": masters[0]["placeholders"],
                       "style_sizes": masters[0]["style_sizes"]},
            "masters": masters, "layouts": layouts, "slides": slides,
            "fallback_counts": counts, "created_ratio": created_ratio,
            "template_incomplete": created_ratio > 0.2, "violations": hard}

def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("deck")
    ap.add_argument("--out", default="template_map.json")
    ap.add_argument("--case-id", default="template")
    a = ap.parse_args()
    data = open(a.deck, "rb").read()
    spec = parse(data, a.case_id)
    json.dump(spec, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps({"layouts": len(spec["layouts"]), "slides": len(spec["slides"]),
                      "fallback": spec["fallback_counts"],
                      "created_ratio": spec["created_ratio"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
