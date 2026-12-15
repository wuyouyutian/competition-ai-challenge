#!/usr/bin/env python3
"""Audience-specific visible layout presets and template-transform helpers.

The style is applied to the actual layout XML before filling, not just stored
as a tag: title/body font sizes, body box geometry and picture placeholder
geometry all change, so exported pages differ visibly.
"""
from __future__ import annotations
import io
import re
import zipfile


# Coordinates are EMU, same unit used by OOXML.  The body/pic boxes are kept
# inside the 12192000 x 6858000 slide and below the title.
AUDIENCE_STYLES = {
    "mentor": {
        "label": "导师",
        "label_en": "Mentor",
        "density": "dense-method",
        "title_pt": 28.0,
        "body_pt": 18.0,
        "body_geom": (838200, 1825625, 10515600, 3100000),
        "pic_geom": (6800000, 5000000, 4400000, 1300000),
        "leading": 1.20,
        "note": "导师：方法细节与数据密度最高，图表缩小给正文让位。",
    },
    "reviewer": {
        "label": "评审",
        "label_en": "Reviewer",
        "density": "balanced-evidence",
        "title_pt": 32.0,
        "body_pt": 20.0,
        "body_geom": (838200, 1825625, 10515600, 2700000),
        "pic_geom": (838200, 4600000, 5200000, 1600000),
        "leading": 1.25,
        "note": "评审：结论优先，正文和图表都保持中等密度。",
    },
    "peer": {
        "label": "同行",
        "label_en": "Peer",
        "density": "mechanism-wide",
        "title_pt": 30.0,
        "body_pt": 19.0,
        "body_geom": (838200, 1825625, 6800000, 3300000),
        "pic_geom": (7700000, 1900000, 4200000, 3600000),
        "leading": 1.22,
        "note": "同行：左侧机制正文，右侧大图占位，便于复现细节。",
    },
}


def style_for(profile: str) -> dict:
    return dict(AUDIENCE_STYLES.get(profile, AUDIENCE_STYLES["reviewer"]))


def _parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in sorted(z.namelist())}


def _zip(parts: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    date = (1980, 1, 1, 0, 0, 0)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(parts):
            info = zipfile.ZipInfo(n, date_time=date)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, parts[n])
    return buf.getvalue()


def _replace_geom(sp: str, geom: tuple[int, int, int, int]) -> str:
    x, y, cx, cy = geom
    sp = re.sub(r'<a:off x="[^"]*" y="[^"]*"/>',
                f'<a:off x="{x}" y="{y}"/>', sp, count=1)
    sp = re.sub(r'<a:ext cx="[^"]*" cy="[^"]*"/>',
                f'<a:ext cx="{cx}" cy="{cy}"/>', sp, count=1)
    return sp


def _replace_size(sp: str, pt: float) -> str:
    return re.sub(r'(<a:defRPr\b[^>]*\bsz=")\d+(")',
                  lambda m: m.group(1) + str(int(round(pt * 100))) + m.group(2),
                  sp, count=1)


def apply_style(template: bytes, profile: str) -> tuple[bytes, dict]:
    """Transform title/body/pic layout geometry and fonts for one audience."""
    st = style_for(profile)
    parts = _parts(template)
    for name in sorted(parts):
        if not re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", name):
            continue
        xml = parts[name].decode("utf-8")
        is_content = 'name="Content"' in xml
        changed = []
        for m in list(re.finditer(r"<p:sp>.*?</p:sp>", xml, re.S)):
            sp = m.group(0)
            ph = re.search(r'<p:ph\b([^>]*)>', sp)
            if not ph:
                continue
            attrs = dict(re.findall(r'(\w+)="([^"]*)"', ph.group(1)))
            typ = attrs.get("type", "body")
            new = sp
            if typ in ("title", "ctrTitle"):
                new = _replace_size(new, st["title_pt"])
            elif typ in ("body", "subTitle", "obj"):
                new = _replace_size(new, st["body_pt"])
                if is_content:
                    new = _replace_geom(new, st["body_geom"])
            elif typ == "pic" and is_content:
                new = _replace_geom(new, st["pic_geom"])
            if new != sp:
                changed.append((sp, new))
        for old, new in changed:
            xml = xml.replace(old, new, 1)
        parts[name] = xml.encode("utf-8")
    meta = {k: st[k] for k in ("label", "label_en", "density", "title_pt", "body_pt",
                               "body_geom", "pic_geom", "leading", "note")}
    meta["profile"] = profile
    return _zip(parts), meta
