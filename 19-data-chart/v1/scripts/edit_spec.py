#!/usr/bin/env python3
"""L5-1：改 figure_spec 重渲染，不手改 SVG。"""
from __future__ import annotations
import copy, json, sys


def set_element_color(spec: dict, element_id: str, color: str) -> dict:
    out = copy.deepcopy(spec)
    out.setdefault("element_styles", {}).setdefault(element_id, {})["color"] = color
    return out


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--element-id", required=True)
    ap.add_argument("--color", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    s = json.load(open(a.spec, encoding="utf-8"))
    json.dump(set_element_color(s, a.element_id, a.color), open(a.out, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps({"element": a.element_id, "color": a.color}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
