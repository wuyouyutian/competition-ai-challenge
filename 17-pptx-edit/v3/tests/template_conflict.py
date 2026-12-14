#!/usr/bin/env python3
"""Negative control: a template with no picture placeholder must fail loudly, not create a text box."""
from __future__ import annotations
import io, json, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_v2, plan_deck

def main() -> int:
    tpl = ROOT.parent / "v3-runtime" / "lab-7min" / "template.pptx"
    if not tpl.exists():
        print("SKIP: run e2e_v2.py first")
        return 0
    parts = {}
    with zipfile.ZipFile(tpl) as z:
        for n in z.namelist():
            parts[n] = z.read(n)
    lay = "ppt/slideLayouts/slideLayout2.xml"
    xml = parts[lay].decode("utf-8")
    # remove the required body placeholder; picture is optional and covered by picture_optional.py
    xml = __import__("re").sub(r'<p:sp>(?:(?!</p:sp>).)*?<p:ph type="body" idx="1"/>(?:(?!</p:sp>).)*?</p:sp>', '', xml, flags=__import__("re").S)
    parts[lay] = xml.encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(parts):
            z.writestr(n, parts[n])
    no_pic = buf.getvalue()
    story = plan_deck.plan(str(ROOT / "examples" / "lab_7min" / "case.json"))
    img = (ROOT.parent / "v3-runtime" / "lab-7min" / "chart.png").read_bytes()
    try:
        build_v2.build(story, no_pic, img)
    except RuntimeError as e:
        ok = "template_conflict" in str(e) and "title/body" in str(e)
        print("PASS" if ok else "FAIL", str(e)[:200])
        return 0 if ok else 1
    print("FAIL: missing body placeholder did not raise")
    return 1

if __name__ == "__main__":
    sys.exit(main())
