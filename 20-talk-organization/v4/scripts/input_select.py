#!/usr/bin/env python3
"""v4 输入角色选择：模板 vs 起始 deck vs 纯 source。

显式字段优先，其次已知文件名和结构探测。候选不唯一时抛
InputSelectionError，不按文件名排序取第一个。
"""
from __future__ import annotations
import json
import os
import re
import zipfile
from dataclasses import dataclass, asdict


TEMPLATE_KEYS = ("template", "template_path", "template_pptx")
DECK_KEYS = ("starting_deck", "old_deck", "base_deck", "existing_pptx",
             "starting_pptx", "existing_deck", "input_deck")
TEMPLATE_NAMES = {"template.pptx", "template.pptm", "template.ppsx"}
DECK_NAMES = {"starting_deck.pptx", "old_deck.pptx", "base_deck.pptx",
              "existing_pptx.pptx", "existing_deck.pptx", "input_deck.pptx",
              "starting_deck.pptm", "old_deck.pptm"}


class InputSelectionError(RuntimeError):
    """输入角色有歧义或冲突。"""


@dataclass
class Probe:
    path: str
    exists: bool
    zip_ok: bool
    has_master_layout: bool
    has_slides: bool
    has_notes: bool
    has_media: bool
    has_table: bool
    has_chart: bool
    slide_count: int
    layout_names: list
    notes_count: int
    media_count: int
    error: str | None = None


def probe_pptx(path: str) -> Probe:
    base = os.path.basename(path)
    p = Probe(path=path, exists=os.path.exists(path), zip_ok=False,
              has_master_layout=False, has_slides=False, has_notes=False,
              has_media=False, has_table=False, has_chart=False,
              slide_count=0, layout_names=[], notes_count=0, media_count=0)
    if not p.exists:
        p.error = "file_missing"
        return p
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            p.zip_ok = True
            p.has_master_layout = any(re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n) for n in names) \
                or any(re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n) for n in names)
            p.has_slides = any(re.match(r"ppt/slides/slide\d+\.xml$", n) for n in names)
            p.has_notes = any(re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n) for n in names) \
                or "ppt/notesMasters/notesMaster1.xml" in names
            p.has_media = any(n.startswith("ppt/media/") and not n.endswith("/") for n in names)
            slide_names = [n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)]
            p.has_table = any(n.startswith("ppt/tables/") for n in names) or any(
                b"<a:tbl" in z.read(n) for n in slide_names)
            p.has_chart = any(n.startswith("ppt/charts/") for n in names) or any(
                b"<c:chart" in z.read(n) for n in slide_names)
            p.slide_count = len(slide_names)
            p.notes_count = sum(1 for n in names if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n))
            p.media_count = sum(1 for n in names if n.startswith("ppt/media/") and not n.endswith("/"))
            for n in sorted(names):
                if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n):
                    xml = z.read(n).decode("utf-8", errors="replace")
                    m = re.search(r'<p:cSld\s+name="([^"]*)"|<p:cSld>', xml)
                    if m and m.group(1):
                        p.layout_names.append(m.group(1))
    except Exception as e:
        p.error = f"zip_error:{e}"
    return p


def _role_from_name(path: str) -> str | None:
    name = os.path.basename(path).lower()
    if name in TEMPLATE_NAMES:
        return "template"
    if name in DECK_NAMES:
        return "starting_deck"
    if "template" in name and name.endswith((".pptx", ".pptm", ".ppsx")):
        return "template"
    if ("starting" in name or "old_deck" in name or "base_deck" in name) and name.endswith((".pptx", ".pptm")):
        return "starting_deck"
    return None


def _role_from_structure(p: Probe) -> str | None:
    if not p.zip_ok:
        return None
    # 内容 deck：有 slides，并有 notes / media / table / chart 之一。
    if p.has_slides and (p.has_notes or p.has_media or p.has_table or p.has_chart):
        return "starting_deck"
    # 模板：有 master/layout；样本 slide 可有可无。
    if p.has_master_layout and not p.has_slides:
        return "template"
    if p.has_master_layout and p.has_slides:
        return "template"
    if p.has_slides:
        return "starting_deck"
    return None


def _value_paths(value, base: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        out = []
        for x in value:
            out.extend(_value_paths(x, base))
        return out
    if isinstance(value, dict):
        for k in ("path", "file", "filename", "pptx", "template", "starting_deck", "old_deck"):
            if value.get(k):
                return [str(value[k])]
    return []


def _resolve(path: str, base: str) -> str:
    return os.path.abspath(path if os.path.isabs(path) else os.path.join(base, path))


def _add_candidate(bucket: dict, role: str, path: str, source: str):
    full = os.path.abspath(path)
    bucket[role].append({"path": full, "source": source})


def select_inputs(case_path: str, cli_template: str = "",
                  cli_starting_deck: str = "") -> dict:
    case_path = os.path.abspath(case_path)
    base = os.path.dirname(case_path)
    case = json.load(open(case_path, encoding="utf-8"))
    candidates = {"template": [], "starting_deck": []}
    skipped = []

    if cli_template:
        _add_candidate(candidates, "template", _resolve(cli_template, base), "cli:--template")
    if cli_starting_deck:
        _add_candidate(candidates, "starting_deck", _resolve(cli_starting_deck, base), "cli:--starting-deck")

    # 显式 case 字段
    for k in TEMPLATE_KEYS:
        for raw in _value_paths(case.get(k), base):
            _add_candidate(candidates, "template", _resolve(raw, base), f"case:{k}")
    for k in DECK_KEYS:
        for raw in _value_paths(case.get(k), base):
            _add_candidate(candidates, "starting_deck", _resolve(raw, base), f"case:{k}")
    for container_key in ("inputs", "files"):
        container = case.get(container_key)
        if isinstance(container, dict):
            for k in TEMPLATE_KEYS:
                for raw in _value_paths(container.get(k), base):
                    _add_candidate(candidates, "template", _resolve(raw, base), f"case:{container_key}.{k}")
            for k in DECK_KEYS:
                for raw in _value_paths(container.get(k), base):
                    _add_candidate(candidates, "starting_deck", _resolve(raw, base), f"case:{container_key}.{k}")

    # 目录中已知文件名与结构探测
    try:
        names = sorted(os.listdir(base))
    except OSError:
        names = []
    for name in names:
        if not name.lower().endswith((".pptx", ".pptm", ".ppsx")):
            continue
        full = _resolve(name, base)
        if any(x["path"] == full for role in candidates for x in candidates[role]):
            continue
        role = _role_from_name(full)
        probe = probe_pptx(full)
        if role is None:
            role = _role_from_structure(probe)
        if role in candidates:
            _add_candidate(candidates, role, full, "dir:filename/structure")
        else:
            skipped.append({"path": full, "probe": asdict(probe), "reason": "unclassified_pptx"})

    # 去重（同角色同路径；同一路径跨角色是冲突）
    for role in candidates:
        uniq, seen = [], set()
        for x in candidates[role]:
            if x["path"] in seen:
                continue
            seen.add(x["path"])
            uniq.append(x)
        candidates[role] = uniq
    template_paths = [x["path"] for x in candidates["template"]]
    deck_paths = [x["path"] for x in candidates["starting_deck"]]
    both = sorted(set(template_paths) & set(deck_paths))
    if both:
        raise InputSelectionError(
            "输入角色冲突：同一文件同时被识别为 template 和 starting_deck: " + ", ".join(both))
    ambiguous = {r: [x["path"] for x in candidates[r]] for r in candidates if len(candidates[r]) > 1}
    if ambiguous:
        detail = "; ".join(f"{r}={paths}" for r, paths in ambiguous.items())
        raise InputSelectionError("输入候选不唯一，拒绝按排序取第一个：" + detail)

    probes = {}
    for role in ("template", "starting_deck"):
        probes[role] = [asdict(probe_pptx(x["path"])) for x in candidates[role]]
    template = template_paths[0] if template_paths else None
    deck = deck_paths[0] if deck_paths else None
    if deck:
        mode = "starting_deck"
    elif template:
        mode = "template"
    else:
        mode = "source_only"
    return {
        "mode": mode,
        "template": template,
        "starting_deck": deck,
        "candidates": candidates,
        "probes": probes,
        "skipped": skipped,
        "ambiguity": None,
        "case_dir": base,
        "case_path": case_path,
    }


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("case_json")
    ap.add_argument("--template", default="")
    ap.add_argument("--starting-deck", default="")
    a = ap.parse_args()
    try:
        r = select_inputs(a.case_json, a.template, a.starting_deck)
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0
    except InputSelectionError as e:
        print(json.dumps({"error": "input_ambiguity", "message": str(e)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
