#!/usr/bin/env python3
"""Cross-process determinism for the starting-deck fixture.

Compares normalized deck.pptx, PDF, every PNG page, and audit JSON across two
independent subprocesses and two clean output directories.
"""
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

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(HERE))
import export_deck
import fill_template
import fixtures_v5


def canonical_pptx(path: Path) -> str:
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
    return hashlib.sha256(export_deck.canonicalize(path)).hexdigest()


def canonical_png(path: Path) -> str:
    with Image.open(path) as im:
        im = im.convert("RGB")
        return hashlib.sha256(f"{im.size[0]}x{im.size[1]}:".encode() + im.tobytes()).hexdigest()


def _replace_paths(obj, repl: dict[str, str]):
    if isinstance(obj, dict):
        return {k: _replace_paths(v, repl) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_replace_paths(v, repl) for v in obj]
    if isinstance(obj, str):
        s = obj
        for a, b in repl.items():
            s = s.replace(a, b)
        return re.sub(r"/(?:tmp|run|app)/[^\s\"'<>]+", "<ABS>", s)
    return obj


def audit_hash(out: Path, inp: Path, repl: dict[str, str]) -> tuple[str, dict]:
    files = sorted(p for p in out.rglob("*.json"))
    parts = {}
    for p in files:
        rel = str(p.relative_to(out))
        obj = json.loads(p.read_text(encoding="utf-8"))
        obj = _replace_paths(obj, repl)
        b = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        parts[rel] = hashlib.sha256(b).hexdigest()
    combined = hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()
    return combined, parts


def hashes(out: Path, inp: Path, repl: dict[str, str]) -> dict:
    adir = out / "review-5min" / "review"
    pngs = {p.name: canonical_png(p) for p in sorted((adir / "render" / "png").glob("page-*.png"))}
    audit, parts = audit_hash(out, inp, repl)
    return {"deck": canonical_pptx(adir / "deck.pptx"),
            "pdf": canonical_pdf(adir / "render" / "deck.pdf"),
            "pngs": pngs,
            "png_combined": hashlib.sha256(json.dumps(pngs, sort_keys=True).encode()).hexdigest(),
            "audit": audit, "audit_parts": parts}


def run_one(inp: Path, out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_case.py"),
                        "--input", str(inp), "--output", str(out), "--dpi", "100"],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError("run_case failed: " + (r.stderr or r.stdout)[-1000:])


def main() -> int:
    base = Path("/tmp/v5-repro-starting-deck")
    if base.exists():
        shutil.rmtree(base)
    inp = base / "input"
    fixtures_v5.make_input("review_5min", inp, starting_deck=True)
    a, b = base / "a", base / "b"
    run_one(inp, a)
    run_one(inp, b)
    repl = {str(inp): "<INPUT>", str(a): "<OUTPUT>", str(b): "<OUTPUT>"}
    ha, hb = hashes(a, inp, repl), hashes(b, inp, repl)
    checks = {"deck_pptx": ha["deck"] == hb["deck"], "pdf": ha["pdf"] == hb["pdf"],
              "pngs": ha["pngs"] == hb["pngs"], "audit": ha["audit"] == hb["audit"]}
    report = {"schema": "pptx-repro/v5", "branch": "starting_deck",
              "checks": checks, "all_equal": all(checks.values()),
              "a": ha, "b": hb}
    (HERE / "repro_v5_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"status": "PASS" if report["all_equal"] else "FAIL", "checks": checks,
                      "a_deck": ha["deck"], "b_deck": hb["deck"],
                      "a_pdf": ha["pdf"], "b_pdf": hb["pdf"],
                      "a_png_combined": ha["png_combined"], "b_png_combined": hb["png_combined"],
                      "a_audit": ha["audit"], "b_audit": hb["audit"]}, ensure_ascii=False))
    return 0 if report["all_equal"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
