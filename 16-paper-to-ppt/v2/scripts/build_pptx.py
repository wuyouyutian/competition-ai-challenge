#!/usr/bin/env python3
"""Template-filling CLI. A template is required; no default deck is invented."""
from __future__ import annotations
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_from_template import build  # noqa: E402


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyline", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--template", default="")
    ap.add_argument("--case-dir", default="")
    ap.add_argument("--meta", default="")
    a = ap.parse_args()
    template = a.template
    if not template:
        if a.case_dir and os.path.isdir(a.case_dir):
            cands = [os.path.join(a.case_dir, f) for f in sorted(os.listdir(a.case_dir))
                     if f.lower().endswith((".pptx", ".potx"))]
            template = cands[0] if cands else ""
    if not template or not os.path.exists(template):
        raise SystemExit("template_required: pass --template or put a .pptx in --case-dir")
    s = json.loads(Path(a.storyline).read_text(encoding="utf-8"))
    data, meta = build(s, template)
    Path(a.out).write_bytes(data)
    if a.meta:
        Path(a.meta).write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"bytes": len(data), "slides": meta["slide_count"],
                      "template_sha256": meta["template_sha256"],
                      "degrade_count": meta["degrade_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
