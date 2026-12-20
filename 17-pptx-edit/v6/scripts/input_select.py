#!/usr/bin/env python3
"""Resolve real runtime inputs without guessing an arbitrary PPTX.

v5 contract:
- explicit template keys: template, template_path, template_file
- explicit starting-deck keys: starting_deck, old_deck, start_deck, old_pptx
- known names still work (template.pptx / official.pptx, starting_deck.pptx / old_deck.pptx)
- otherwise inspect PPTX structure; never return the first of multiple .pptx files
"""
from __future__ import annotations
import json
import re
import zipfile
from pathlib import Path

TEMPLATE_KEYS = ("template", "template_path", "template_file", "template_pptx",
                 "pptx_template")
DECK_KEYS = ("starting_deck", "old_deck", "start_deck", "old_pptx", "starting_pptx",
             "starting_deck_path", "starting_deck_file", "starting_deck_pptx",
             "draft_deck", "source_deck")
TEMPLATE_NAMES = ("template.pptx", "official.pptx")
DECK_NAMES = ("starting_deck.pptx", "old_deck.pptx", "start_deck.pptx",
              "starting.pptx", "old.pptx")
TEMPLATE_HINTS = ("template", "official", "master", "模板")
DECK_HINTS = ("starting", "start_deck", "old_deck", "existing", "旧", "起始")


def find_case(input_path: Path) -> Path:
    if input_path.is_file():
        return input_path
    c = input_path / "case.json"
    if c.exists():
        return c
    candidates = sorted(input_path.glob("*/case.json"))
    if candidates:
        return candidates[0]
    raise FileNotFoundError(f"case.json not found under {input_path}")


def _resolve(input_dir: Path, value: str) -> Path:
    p = Path(value)
    if p.is_absolute():
        return p
    a = input_dir / p
    if a.exists():
        return a
    # case.json may live in a subdirectory; callers pass its parent as input_dir
    return a


def pptx_info(path: Path) -> dict:
    """Small structural probe used only for role discrimination."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
    except Exception as exc:
        return {"path": str(path), "valid": False, "error": str(exc),
                "slides": 0, "layouts": 0, "masters": 0, "notes": 0, "media": 0}
    return {
        "path": str(path), "valid": True,
        "slides": sum(1 for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)),
        "layouts": sum(1 for n in names if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n)),
        "masters": sum(1 for n in names if re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n)),
        "notes": sum(1 for n in names if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n)),
        "media": sum(1 for n in names if n.startswith("ppt/media/")),
    }


def _role_candidates(input_dir: Path, case: dict | None, keys: tuple[str, ...],
                     names: tuple[str, ...], hints: tuple[str, ...],
                     role: str) -> tuple[Path | None, list[dict]]:
    case = case or {}
    for key in keys:
        val = case.get(key)
        if val:
            p = _resolve(input_dir, str(val))
            if not p.exists():
                raise FileNotFoundError(f"{role} path from case.{key} not found: {p}")
            if p.suffix.lower() != ".pptx":
                raise ValueError(f"{role} path is not .pptx: {p}")
            return p, []
    for name in names:
        p = input_dir / name
        if p.exists():
            return p, []
    ppts = sorted(p for p in input_dir.glob("*.pptx") if not p.name.startswith("~$"))
    if not ppts:
        return None, []
    infos = [pptx_info(p) for p in ppts]
    roleish = []
    for p, info in zip(ppts, infos):
        if not info["valid"]:
            continue
        low = p.name.lower()
        is_template = (info["layouts"] > 0 and info["masters"] > 0 and
                       (info["slides"] == 0 or any(h in low for h in hints)))
        is_deck = (info["slides"] > 0 and
                   (info["notes"] > 0 or info["media"] > 0 or any(h in low for h in DECK_HINTS)))
        if role == "template":
            if is_template or (info["layouts"] > 0 and info["masters"] > 0 and not is_deck):
                roleish.append(p)
        else:
            if is_deck and not any(h in low for h in TEMPLATE_HINTS):
                roleish.append(p)
    if len(roleish) == 1:
        return roleish[0], infos
    return None, infos


def find_template(input_dir: Path, case: dict | None, explicit: str = "") -> Path:
    """Find the target template. Missing explicit/known template is an error;
    multiple structurally ambiguous .pptx files are never silently resolved by sort order."""
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p
        p = _resolve(input_dir, explicit)
        if p.exists():
            return p
        raise FileNotFoundError(f"template not found: {explicit}")
    case = case or {}
    for key in TEMPLATE_KEYS:
        val = case.get(key)
        if val:
            p = _resolve(input_dir, str(val))
            if not p.exists():
                raise FileNotFoundError(f"template path from case.{key} not found: {p}")
            if p.suffix.lower() != ".pptx":
                raise ValueError(f"template path is not .pptx: {p}")
            return p
    for name in TEMPLATE_NAMES:
        p = input_dir / name
        if p.exists():
            return p
    ppts = sorted(p for p in input_dir.glob("*.pptx") if not p.name.startswith("~$"))
    if not ppts:
        raise FileNotFoundError(f"template .pptx not found under {input_dir}")
    infos = [pptx_info(p) for p in ppts]
    # Structural candidates: a real master/layout package.  Exclude obvious
    # content decks (notes/media or starting-deck names); if multiple remain,
    # ask for an explicit field rather than returning sorted()[0].
    cands = []
    for p, i in zip(ppts, infos):
        low = p.name.lower()
        if not (i["valid"] and i["layouts"] > 0 and i["masters"] > 0):
            continue
        deckish = (i["slides"] > 0 and
                   (i["notes"] > 0 or i["media"] > 0 or any(h in low for h in DECK_HINTS)))
        if deckish and not (i["slides"] == 0 or any(h in low for h in TEMPLATE_HINTS)):
            continue
        cands.append(p)
    if len(cands) == 1:
        return cands[0]
    if cands:
        # prefer a no-slide template or a template-named package, but only if
        # that preference leaves one candidate; never resolve by sort order.
        preferred = [p for p in cands
                     if (pptx_info(p)["slides"] == 0 or
                         any(h in p.name.lower() for h in TEMPLATE_HINTS))]
        if len(preferred) == 1:
            return preferred[0]
    raise RuntimeError(
        "template_not_explicit_or_ambiguous: "
        + ", ".join(f"{p.name}(slides={i['slides']},layouts={i['layouts']},notes={i['notes']})"
                    for p, i in zip(ppts, infos)))


def find_starting_deck(input_dir: Path, case: dict | None, template: Path | None = None) -> Path | None:
    """Find a starting deck only from explicit keys, known names, or a unique
    structural candidate that is not the selected template."""
    case = case or {}
    for key in DECK_KEYS:
        val = case.get(key)
        if val:
            p = _resolve(input_dir, str(val))
            if not p.exists():
                raise FileNotFoundError(f"starting deck path from case.{key} not found: {p}")
            if p.suffix.lower() != ".pptx":
                raise ValueError(f"starting deck path is not .pptx: {p}")
            if template and p.resolve() == template.resolve():
                raise ValueError("starting deck and template resolve to the same .pptx")
            return p
    for name in DECK_NAMES:
        p = input_dir / name
        if p.exists():
            if template and p.resolve() == template.resolve():
                raise ValueError("starting deck and template resolve to the same .pptx")
            return p
    ppts = sorted(p for p in input_dir.glob("*.pptx") if not p.name.startswith("~$"))
    if not ppts:
        return None
    infos = [pptx_info(p) for p in ppts]
    cands = []
    for p, i in zip(ppts, infos):
        if template and p.resolve() == template.resolve():
            continue
        if i["valid"] and i["slides"] > 0:
            cands.append(p)
    if len(cands) == 1:
        return cands[0]
    # If several remain, a unique deck-named/notes/media candidate is enough;
    # anything still ambiguous raises instead of choosing the first.
    deckish = [p for p, i in zip(ppts, infos)
               if p in cands and (i["notes"] > 0 or i["media"] > 0 or
                                  any(h in p.name.lower() for h in DECK_HINTS))]
    if len(deckish) == 1:
        return deckish[0]
    if len(cands) > 1:
        raise RuntimeError("starting_deck_ambiguous: " + ", ".join(p.name for p in cands))
    return None
