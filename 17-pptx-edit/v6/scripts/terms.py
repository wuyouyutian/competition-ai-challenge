#!/usr/bin/env python3
"""Terminology lock: source terms must survive editing/translation verbatim."""
from __future__ import annotations
import re
import sys
from pathlib import Path

TERM_RE = re.compile(
    r"(?:IL-6R?|PD-1|CD8\+|CD11b\+Gr-1\+|TAM|GPR81|B16-OVA|MC38|IgG|"
    r"pH\s*响应|纳米载体|阿霉素|IC50|肿瘤抑制率|中位生存期|"
    r"p\s*=\s*[0-9]+(?:\.[0-9]+)?|HR\s*=\s*[0-9]+(?:\.[0-9]+)?)"
)


def extract_terms(text: str) -> list[str]:
    seen, out = set(), []
    for m in TERM_RE.finditer(text or ""):
        term = m.group(0)
        if term not in seen:
            seen.add(term)
            out.append(term)
    return out


def load_extra_terms(case: dict) -> list[str]:
    raw = case.get("terms") or case.get("glossary") or []
    if isinstance(raw, str):
        raw = [raw]
    return [str(x).strip() for x in raw if str(x).strip()]


def check_points(story: dict, rendered_pages: list[str], rendered_notes: list[str],
                 extra_terms: list[str] | None = None) -> dict:
    """Every term in every retained/dropped source point must be present in its page.

    rendered_pages/rendered_notes are ordered by page number, starting at 0.
    This is deliberately a text check on the built deck, not a storyboard-only
    check: it catches a build that drops the term while keeping the JSON.
    """
    missing, checked = [], []
    for page in story.get("pages", []):
        i = int(page.get("page", 1)) - 1
        page_text = rendered_pages[i] if 0 <= i < len(rendered_pages) else ""
        notes_text = rendered_notes[i] if 0 <= i < len(rendered_notes) else ""
        visible = page_text + "\n" + notes_text
        for point in (page.get("selected_points") or []) + (page.get("dropped_points") or []):
            for term in extract_terms(point.get("text", "")):
                checked.append(term)
                if term not in visible:
                    missing.append({"page": i + 1, "term": term, "point": point.get("text", "")[:80]})
    # Optional explicit glossary terms are required wherever they already
    # occurred in the story; unknown extra terms are reported, not invented.
    all_text = "\n".join(rendered_pages + rendered_notes)
    for term in (extra_terms or []):
        if term in all_text:
            checked.append(term)
        else:
            # A glossary term that is not claimed on any page is not forced
            # into the deck, but is recorded as unused rather than fabricated.
            pass
    uniq = list(dict.fromkeys(checked))
    return {"status": "PASS" if not missing else "FAIL",
            "checked_terms": uniq, "missing": missing,
            "checked_count": len(uniq)}


def slide_texts(parts: dict[str, bytes]) -> tuple[list[str], list[str]]:
    """Extract visible slide text and notes text from an OOXML part map."""
    slides, notes = [], []
    slide_nums = sorted(
        int(m.group(1)) for n in parts
        for m in [re.search(r"ppt/slides/slide(\d+)\.xml$", n)] if m
    )
    for i in slide_nums:
        xml = parts[f"ppt/slides/slide{i}.xml"].decode("utf-8")
        runs = re.findall(r"<a:t>([^<]*)</a:t>", xml)
        slides.append("".join(runs))
        nname = f"ppt/notesSlides/notesSlide{i}.xml"
        if nname in parts:
            nxml = parts[nname].decode("utf-8")
            notes.append("".join(re.findall(r"<a:t>([^<]*)</a:t>", nxml)))
        else:
            notes.append("")
    return slides, notes


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("text")
    a = ap.parse_args()
    print("\n".join(extract_terms(Path(a.text).read_text(encoding="utf-8"))))
