#!/usr/bin/env python3
"""Gate 2: two clean processes, same input, normalized artifact hashes."""
from __future__ import annotations
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import export_deck
import fixtures_v5
import fill_template

AUDIT_JSONS = ("content_audit.json", "evidence_audit.json", "font_audit.json",
               "visual_audit.json", "verify_template.json", "verify_export.json",
               "result.json", "storyboard.json", "build_meta.json")
MODES = ("source_generate", "starting_deck", "missing_layout_fallback")


def canonical_pptx(path: Path) -> str:
    """Hash sorted package parts, normalizing core timestamps if present."""
    parts = fill_template.parts_of(path.read_bytes())
    h = hashlib.sha256()
    for name in sorted(parts):
        b = parts[name]
        if name == "docProps/core.xml":
            x = b.decode("utf-8", "replace")
            x = re.sub(r"(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:(?:created|modified)>)",
                       r"\1<normalized>\2", x)
            x = re.sub(r"(<cp:revision>)[^<]*(</cp:revision>)", r"\1<normalized>\2", x)
            b = x.encode("utf-8")
        h.update(name.encode("utf-8") + b"\0" + hashlib.sha256(b).digest())
    return h.hexdigest()


def canonical_pdf(path: Path) -> str:
    b = export_deck.canonicalize(path)
    return hashlib.sha256(b).hexdigest()


def canonical_png(path: Path) -> str:
    with Image.open(path) as im:
        im = im.convert("RGB")
        return hashlib.sha256(f"{im.size[0]}x{im.size[1]}:".encode() + im.tobytes()).hexdigest()


def _replace_paths(obj, replacements: dict[str, str]):
    if isinstance(obj, dict):
        return {k: _replace_paths(v, replacements) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_replace_paths(v, replacements) for v in obj]
    if isinstance(obj, str):
        s = obj
        for a, b in replacements.items():
            s = s.replace(a, b)
        # residual absolute paths (e.g. temp artifacts) are normalized too
        s = re.sub(r"/(?:tmp|run|app)/[^\s\"'<>]+", "<ABS>", s)
        return s
    return obj


def canonical_audit_hash(out_dir: Path, input_dir: Path, replacements: dict[str, str]) -> tuple[str, dict]:
    hs = {}
    for name in AUDIT_JSONS:
        p = out_dir / name
        if not p.exists():
            continue
        obj = json.loads(p.read_text(encoding="utf-8"))
        obj = _replace_paths(obj, replacements)
        # input/case/source/output absolute paths are replaced; normalize result's
        # own input dictionary keys are still deterministic.
        b = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        hs[name] = hashlib.sha256(b).hexdigest()
    combined = hashlib.sha256(json.dumps(hs, sort_keys=True).encode("utf-8")).hexdigest()
    return combined, hs


def _hash_tree(out: Path, inp: Path, repl: dict[str, str]) -> dict:
    pngs = {}
    for p in sorted((out / "render" / "png").glob("page-*.png")):
        pngs[p.name] = canonical_png(p)
    audit, audit_parts = canonical_audit_hash(out, inp, repl)
    return {
        "deck_pptx": canonical_pptx(out / "deck.pptx"),
        "pdf": canonical_pdf(out / "render" / "deck.pdf"),
        "pngs": pngs,
        "png_combined": hashlib.sha256(json.dumps(pngs, sort_keys=True).encode()).hexdigest(),
        "audit": audit,
        "audit_parts": audit_parts,
    }


def _run(input_dir: Path, out_dir: Path) -> dict:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_case.py"),
                        "--input", str(input_dir), "--output", str(out_dir)],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"run_case failed for {input_dir}: {r.stderr[-1000:]}\n{r.stdout[-1000:]}")
    return json.loads((out_dir / "result.json").read_text(encoding="utf-8"))


def _compare(a: dict, b: dict) -> dict:
    same_png = a["pngs"] == b["pngs"]
    checks = {
        "deck_pptx": a["deck_pptx"] == b["deck_pptx"],
        "pdf": a["pdf"] == b["pdf"],
        "pngs": same_png,
        "audit": a["audit"] == b["audit"],
    }
    return {"checks": checks, "all_equal": all(checks.values())}


def main() -> int:
    base = Path("/tmp/v5-repro")
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True, exist_ok=True)
    report = {"schema": "pptx-repro/v5", "branches": {}, "all_equal": True}
    for mode in MODES:
        inp = base / f"input-{mode}"
        is_adapt = mode == "starting_deck"
        is_fallback = mode == "missing_layout_fallback"
        fixtures_v5.make_input("lab_7min", inp, starting_deck=is_adapt, fallback=is_fallback)
        a_dir, b_dir = base / f"{mode}-a", base / f"{mode}-b"
        _run(inp, a_dir)
        _run(inp, b_dir)
        repl = {str(inp): "<INPUT>", str(a_dir): "<OUTPUT>", str(b_dir): "<OUTPUT>"}
        a = _hash_tree(a_dir, inp, repl)
        b = _hash_tree(b_dir, inp, repl)
        cmp = _compare(a, b)
        report["branches"][mode] = {
            "input_mode": json.loads((a_dir / "result.json").read_text())["input_mode"],
            "a": a, "b": b, **cmp,
        }
        report["all_equal"] = report["all_equal"] and cmp["all_equal"]
        print(mode, json.dumps(cmp, ensure_ascii=False), flush=True)
    out = ROOT / "tests" / "v5_repro_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"all_equal": report["all_equal"]}, ensure_ascii=False))
    return 0 if report["all_equal"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
