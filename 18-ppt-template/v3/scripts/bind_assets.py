#!/usr/bin/env python3
"""Bind probed assets to pages: asset_id -> source_locator -> page."""
from __future__ import annotations
import json
from pathlib import Path
import probe_assets


def load(manifest: str | Path, base: Path | None = None) -> dict:
    p = Path(manifest)
    base = base or p.parent
    raw = json.loads(p.read_text(encoding="utf-8"))
    out = {}
    for x in raw.get("assets", []):
        aid = x["asset_id"]
        path = Path(x["path"])
        if not path.is_absolute():
            path = (base / path).resolve()
        table = x.get("table")
        if table is None and x.get("kind") == "table" and path.exists():
            table = probe_assets.read_table(path, x.get("sheet"))
        chart = None
        if x.get("kind") == "chart_data":
            chart = {k: x.get(k) for k in ("labels", "values", "category_column", "value_columns", "title", "ylabel") if x.get(k) is not None}
            if not chart.get("labels") and x.get("columns") and path.exists():
                t = probe_assets.read_table(path, x.get("sheet"))
                if t:
                    chart.update(probe_assets.chart_data(t) or {})
        out[aid] = {"asset_id": aid, "kind": x.get("kind", "image"),
                    "source_locator": x["source_locator"], "path": str(path),
                    "exists": path.exists(), "bytes": path.read_bytes() if path.exists() else b"",
                    "table": table, "chart": chart,
                    "columns": x.get("columns", []), "row_count": x.get("row_count"),
                    "confidence": x.get("confidence"), "basis": x.get("basis", [])}
    return out


def assign(story: dict, assets: dict, roles=("result",)) -> dict:
    """Attach assets in source order. table/chart_data populate page content, image uses pic."""
    cards = list(assets.values())
    pages = [p for p in story["pages"] if p["role"] in roles]
    bindings = []
    for page, asset in zip(pages, cards):
        kind = asset["kind"]
        page["asset_id"] = asset["asset_id"]
        page["asset_kind"] = kind
        if kind == "table" and asset.get("table"):
            page["table"] = asset["table"]
        elif kind == "chart_data" and asset.get("chart"):
            page["chart"] = asset["chart"]
        bindings.append({"page": page["page"], "asset_id": asset["asset_id"],
                         "source_locator": asset["source_locator"], "kind": kind,
                         "exists": asset["exists"], "columns": asset.get("columns", []),
                         "row_count": asset.get("row_count")})
    return {"bindings": bindings, "unassigned": [a["asset_id"] for a in cards[len(pages):]]}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets", required=True); ap.add_argument("--storyboard", required=True)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    assets = load(a.assets)
    story = json.loads(Path(a.storyboard).read_text(encoding="utf-8"))
    b = assign(story, assets)
    if a.out:
        Path(a.out).write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(b, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
