#!/usr/bin/env python3
"""Fallback smoke test: layouts without body placeholders still produce a valid deck."""
from __future__ import annotations
import io
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "examples"))
import make_template
import run_case


def remove_roles(template: bytes, roles: tuple[str, ...]) -> bytes:
    with zipfile.ZipFile(io.BytesIO(template)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    pat = "|".join(roles)
    for n, b in list(parts.items()):
        if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n):
            x = b.decode("utf-8")
            x = re.sub(r"<p:sp>(?:(?!</p:sp>).)*?<p:ph type=\"(?:" + pat + r")\"(?:(?!</p:sp>).)*?</p:sp>",
                       "", x, flags=re.S)
            parts[n] = x.encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(parts):
            z.writestr(n, parts[n])
    return buf.getvalue()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="v4-fallback-") as td:
        base = Path(td)
        inp = base / "input"
        inp.mkdir()
        shutil.copy(ROOT / "examples/lab_7min/case.json", inp / "case.json")
        shutil.copy(ROOT / "examples/lab_7min/source.md", inp / "source.md")
        make_template.main(str(inp / "template.pptx"))
        (inp / "template.pptx").write_bytes(remove_roles((inp / "template.pptx").read_bytes(),
                                                         ("body", "subTitle", "obj")))
        r = run_case.run(str(inp), str(base / "output"))
        ok = (r["status"] == "PASS" and r["page_count"] == 6
              and r["layout_fallback"].startswith("no standard title+body layout")
              and len(r["free_placeholders"]) == 6
              and r["font_fidelity"]["violations"] == 0)
        print(json.dumps({"status": r["status"], "pages": r["page_count"],
                          "layout_fallback": r["layout_fallback"],
                          "free_placeholders": len(r["free_placeholders"]),
                          "font_violations": r["font_fidelity"]["violations"],
                          "test": "PASS" if ok else "FAIL"}, ensure_ascii=False))
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
