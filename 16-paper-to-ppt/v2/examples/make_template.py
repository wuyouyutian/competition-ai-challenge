#!/usr/bin/env python3
"""Generate the demo PPTX template used by the SKILL example.

The package is text-only; this script recreates the same placeholder/theme
fixture with python-pptx so the example commands are runnable without shipping
a binary .pptx. Platform/user templates should still be passed with --template
or --case-dir to build_pptx.py; this file is for demonstration only.
"""
from __future__ import annotations
import argparse
import hashlib
import re
import tempfile
import zipfile
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER


COLORS = {
    "dk2": "1B4332",
    "lt2": "D8F3DC",
    "accent1": "2D6A4F",
    "accent2": "40916C",
    "accent3": "B7791F",
    "accent4": "6B7280",
    "accent5": "0F766E",
    "accent6": "7C3AED",
}
ZIP_DATE = (1980, 1, 1, 0, 0, 0)


def make_template(out: str | Path) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    prs.slide_width = 12192000
    prs.slide_height = 6858000
    for ph in prs.slide_masters[0].placeholders:
        if ph.placeholder_format.type == PP_PLACEHOLDER.FOOTER:
            ph.text_frame.text = "模板页脚｜论文转 PPT"
    with tempfile.TemporaryDirectory(prefix="pptx-template-") as td:
        base = Path(td) / "base.pptx"
        prs.save(str(base))
        with zipfile.ZipFile(base) as z:
            parts = {n: z.read(n) for n in z.namelist()}
    theme = parts["ppt/theme/theme1.xml"].decode("utf-8")
    for tag, value in COLORS.items():
        theme = re.sub(
            rf'(<a:{tag}>(?:(?!</a:{tag}>).)*?<a:srgbClr val=")[0-9A-Fa-f]{{6}}(")',
            rf'\g<1>{value}\g<2>', theme, flags=re.S)
    theme = theme.replace("Calibri", "Noto Sans CJK SC")
    theme = theme.replace('<a:ea typeface=""/>', '<a:ea typeface="Noto Sans CJK SC"/>')
    parts["ppt/theme/theme1.xml"] = theme.encode("utf-8")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(parts):
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, parts[name])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/template.pptx")
    a = ap.parse_args()
    path = make_template(a.out)
    print(path)
    print(hashlib.sha256(path.read_bytes()).hexdigest())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
