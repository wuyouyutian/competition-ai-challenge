#!/usr/bin/env python3
"""One-command entry for the platform: read /input/case.json, produce notes + result.json.

做三件事，全部可离线、只用标准库：

1. 找材料：从 case.json 里读出材料路径（PDF/MD/TXT），没有就用目录扫描兜底；
2. 出草稿：抽 blocks → 分块 → 章节骨架 → 候选数值/图表/关系 → 章节覆盖表，
   并渲染一份**标注为草稿**的 Markdown/HTML 笔记；
3. 写信封：/app/output/result.json，含 case_id、output_contract 回填、
   run_status 四态、主结果、证据定位、不确定项与产物清单。

草稿不是最终笔记：语义字段（研究问题、结论表述）必须由模型/人工按
SKILL.md 第 3 步确认后回填，再跑 make_result.py 生成 success 状态的信封。
本脚本因此默认写 `partial`，并在 uncertainty 里写清楚哪些字段是待确认的。

Usage:
    python run_case.py --case /input/case.json --out /app/output --work /app/work
    python run_case.py --case case.json --out out --final work/notes.json   # 已回填
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import doc_extract  # noqa: E402
import draft_fields  # noqa: E402

STATE_LABEL = {"success": "成功", "partial": "部分完成",
               "undetermined": "无法判断", "refused": "拒答"}

# 章节对标：笔记骨架"该有"的要素。标题找不到时再到正文里找关键词，
# 因为「局限」这类要素常写在讨论段里，不一定单独成节。
EXPECTED = [
    ("摘要/问题", r"abstract|摘\s*要|提\s*要", r"研究(?:了|表明)|we\s+(?:investigat|report)|this\s+study|本文"),
    ("引言", r"introduction|引\s*言|前\s*言|绪\s*论|background", r"引言|背景|introduction"),
    ("方法", r"method|材料与方法|实验(?:部分|方法)?|方\s*法|methodology|experimental",
     r"试验|制备|测试|anneal|sample|specimen|measurement"),
    ("结果", r"result|结\s*果|findings", r"提高|降低|increase|decrease|improv"),
    ("讨论", r"discussion|讨\s*论", r"表明|说明|suggest|indicat"),
    ("结论", r"conclusion|结\s*论", r"综上|总之|in\s+summary|we\s+conclude"),
    ("限制", r"limitation|局限|不足|future\s+work",
     r"局限|不足|未来工作|尚未|未开展|有待|未考虑|仍需|仅(?:考虑|针对)|样本量|"
     r"limitation|future\s+work|further\s+work|has\s+not\s+been|did\s+not"),
]
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'<>）)]+", re.I)
YEAR_RE = re.compile(r"(?<!\d)(19[5-9]\d|20[0-4]\d)(?!\d)")


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_case(case_path: Path) -> tuple[str | None, dict, Path | None, dict]:
    case = json.loads(case_path.read_text(encoding="utf-8-sig"))
    base = case_path.parent
    meta = {k: case.get(k) for k in ("title", "year", "doi", "authors", "venue", "domain")
            if isinstance(case.get(k), str)}
    if isinstance(case.get("paper"), dict):
        meta.update({k: v for k, v in case["paper"].items() if isinstance(v, str)})
    material, found_by = None, "未找到"

    def resolve(v):
        if not isinstance(v, str) or not v:
            return None
        p = Path(v) if os.path.isabs(v) else base / v
        return p if p.exists() else None

    def walk(node, hint=""):
        nonlocal material, found_by
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, str(k).lower())
        elif isinstance(node, list):
            for x in node:
                walk(x, hint)
        elif isinstance(node, str):
            p = resolve(node)
            if p and p.suffix.lower() in (".pdf", ".md", ".txt", ".markdown"):
                if material is None:
                    material, found_by = p, f"case.json 的键 {hint!r}"

    walk(case)
    if material is None:
        # 兜底：先看案例目录同级，再看子目录；跳过产物目录与说明文件，
        # 否则上一次运行生成的 结构化笔记.md 会被当成新材料。
        skip_dirs = {"out", "output", "outputs", "work", "result", "__pycache__"}
        skip_names = {"task.md", "skill.md", "readme.md", "notes.json",
                      "结构化笔记.md", "结构化笔记.html"}
        cands = []
        for p in sorted(base.iterdir()) if base.is_dir() else []:
            if p.is_file() and p.suffix.lower() in (".pdf", ".md", ".txt", ".markdown") \
                    and p.name.lower() not in skip_names:
                cands.append(p)
        if not cands and base.is_dir():
            for p in sorted(base.rglob("*")):
                if not p.is_file() or p.suffix.lower() not in (".pdf", ".md", ".txt", ".markdown"):
                    continue
                if p.name.lower() in skip_names:
                    continue
                if skip_dirs & {part.lower() for part in p.relative_to(base).parts[:-1]}:
                    continue
                cands.append(p)
        if cands:
            pdfs = [p for p in cands if p.suffix.lower() == ".pdf"]
            material = (pdfs or cands)[0]
            found_by = "案例目录扫描"
    return (case.get("case_id") or case.get("id"), case.get("output_contract") or {},
            material, {"meta": meta, "found_by": found_by, "case": case})


def pdf_meta(path: Path) -> dict:
    """PDF 内嵌元数据（标题/作者/DOI 常在 Subject）。取不到就返回空字典，不猜。"""
    out = {}
    info = shutil.which("pdfinfo")
    if info:
        try:
            txt = subprocess.run([info, str(path)], capture_output=True, text=True,
                                 timeout=60).stdout
            for line in txt.splitlines():
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                k, v = k.strip().lower(), v.strip()
                if k in ("title", "author", "subject", "keywords") and v:
                    out[k] = v
        except (OSError, subprocess.SubprocessError):
            pass
    if not out:
        try:
            import pymupdf  # type: ignore
            doc = pymupdf.open(str(path))
            md = doc.metadata or {}
            doc.close()
            for k in ("title", "author", "subject", "keywords"):
                if md.get(k):
                    out[k] = str(md[k])
        except Exception:
            pass
    if not out:
        try:
            from pypdf import PdfReader  # type: ignore
            md = PdfReader(str(path)).metadata or {}
            for k in ("title", "author", "subject", "keywords"):
                if md.get("/" + k.capitalize()):
                    out[k] = str(md["/" + k.capitalize()])
        except Exception:
            pass
    blob = " ".join(out.values())
    m = DOI_RE.search(blob)
    return {"title": out.get("title", ""), "authors": out.get("author", ""),
            "doi": m.group(0).rstrip(".,;") if m else ""}


def read_text(path: Path) -> str:
    if path.suffix.lower() != ".pdf":
        return path.read_text(encoding="utf-8-sig", errors="replace")
    return doc_extract.pdf_to_text(path)


def page_of_section(blocks: list[dict]) -> dict:
    out = {}
    for b in blocks:
        out.setdefault(b["section"], b.get("page"))
    return out


def coverage(sections: list[str], blocks: list[dict]) -> list[dict]:
    """章节覆盖表：先看标题，再看正文关键词；标明是标题命中还是正文提及。"""
    rows = []
    low = [s.lower() for s in sections]
    for name, head_pat, body_pat in EXPECTED:
        hit, found_in, snippet = None, None, ""
        for sec, l in zip(sections, low):
            if re.search(head_pat, l):
                hit, found_in = sec, "heading"
                break
        if not hit:
            for b in blocks:
                if b["type"] in ("heading", "table"):
                    continue
                m = re.search(body_pat, b["text"], re.I)
                if m:
                    hit, found_in = b["section"], "body"
                    snippet = b["text"][max(0, m.start() - 30):m.start() + 60]
                    break
        rows.append({"element": name, "present": bool(hit), "section": hit,
                     "found_in": found_in, "snippet": snippet})
    return rows


def metric_name(context: str, value: str) -> str:
    """从数值上下文里取量名：数值前面最近的那段名词短语。

    取不到就返回空串——名字列宁可空着，也不要编一个"指标1"。
    英文里数值前常跟 "decreased by / was about" 这类动词介词，先剥掉再取名词。
    """
    ctx = (context or "").replace("\n", " ")
    pos = ctx.find(value)
    if pos <= 0:
        return ""
    head = ctx[:pos].strip(" ,;:，；：-—")
    # 剥掉紧挨数值的动词/介词尾巴（英文），最多剥三层
    for _ in range(3):
        new = re.sub(r"(?:\b(?:is|was|were|are|be|been|of|to|by|at|in|about|up\s+to|"
                     r"approximately|around|reached|measured|showed|decreased|increased|"
                     r"reduced|improved|dropped|rose|achieved|yielded|investigated|studied|"
                     r"examined|evaluated|reported|found|observed|obtained)\b)[\s,]*$",
                     "", head, flags=re.I).rstrip(" ,;:，；：-—")
        if new == head:
            break
        head = new
    if not head:
        return ""
    if re.search(r"[\u4e00-\u9fff]", head):
        # 中文没有分词：按标点与常见动词/介词切开，取最后一段当量名。
        # "结果显示点蚀电位由" -> "点蚀电位"；"本文研究了" -> "研究"（泛词，丢弃）
        parts = [p.strip() for p in re.split(
            r"[，。；：、（）()\[\]]|(?:显示|表明|说明|发现|可见|结果|本文|本研究|"
            r"由|至|为|在|对|达|约|了|的|和|与|及|是|有|含|提升|降低|下降|升高|增至|"
            r"降至|达到|增加|减少|保持)", head) if p.strip()]
        name = parts[-1] if parts else ""
        generic = {"研究", "结果", "方法", "实验", "测试", "分析", "影响", "含量", "数据"}
        if len(name) < 3 or name in generic or len(name) > 14:
            return ""
        return name[:40]
    stop = {"the", "of", "and", "in", "at", "to", "a", "an", "was", "were", "is", "are",
            "with", "by", "for", "on", "after", "before", "than", "as", "this", "these",
            "that", "it", "its", "we", "our", "here", "there", "study", "paper", "work"}
    tail = []
    for w in reversed(re.split(r"\s+", head)):
        w = re.sub(r"[^\w.%()/-]", "", w)
        if not w or w.lower() in stop:
            break
        tail.insert(0, w)
        if len(tail) >= 4:
            break
    name = " ".join(tail).strip()
    # 只有一个词且是泛词时不如留空，让 condition 说明上下文
    if not name or (len(tail) == 1 and len(name) < 4):
        return ""
    return name[:40]


def attach_candidates(notes: dict, candidates_path: Path) -> None:
    """把 extract_summary 抽到的数值与图表并进笔记。

    这一步原来缺失：candidates.json 被生成却没人用，导致笔记的「数值指标」「图表清单」
    永远是空的。这里把它们接上，并逐条带上块号（locator），保持可回查。
    """
    if not candidates_path.exists():
        return
    try:
        cand = json.loads(candidates_path.read_text(encoding="utf-8"))
    except Exception:
        return
    st = notes.setdefault("structured", {})
    if not st.get("metrics"):
        metrics = []
        for m in (cand.get("metrics") or [])[:20]:
            ctx = m.get("context") or ""
            metrics.append({
                "name": metric_name(ctx, m.get("value", "")),
                "value": m.get("value"),
                "unit": m.get("unit"),
                "condition": " ".join(ctx.split())[:80],
                "locator": {"chunk": (m.get("chunk_ids") or [None])[0]},
                "occurrences": m.get("count"),
                "extraction": "regex+context",
            })
        st["metrics"] = metrics
    if not st.get("figures_tables"):
        seen = set()
        figs = []
        for f in cand.get("figures_tables") or []:
            cap = " ".join((f.get("caption") or "").split())
            num = re.match(r"^(?:Fig(?:ure)?\.?|Table)\s*(\d+[a-z]?)", cap, re.I)
            key = (f.get("kind"), cap[:40])
            if key in seen or not cap:
                continue
            seen.add(key)
            figs.append({"kind": f.get("kind"), "number": num.group(1) if num else "",
                         "caption": cap[:200], "locator": {"chunk": f.get("chunk_id")}})
        st["figures_tables"] = figs[:20]
    notes.setdefault("provenance", {})["metrics"] = {
        "extraction": "regex", "note": "数值由正则从原文抽取，未做换算与四舍五入；量名取数值前最近的词组"}
    notes["provenance"]["figures_tables"] = {
        "extraction": "caption-pattern", "note": "只收 Fig./Table 开头的题注行"}


def draft_notes(blocks, sections, chunks, case_meta, material: Path, raw_text: str) -> dict:
    raw_lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    first_line = next((ln for ln in raw_lines[:6] if 12 <= len(ln) <= 300), "")
    title = case_meta.get("title") or first_line or material.stem
    if not case_meta.get("authors"):
        for ln in raw_lines[:8]:
            if ln == title:
                continue
            if re.search(r"[A-Z][a-z]+\s+[A-Z][a-z]+|，|,", ln) and len(ln) < 200:
                case_meta["authors"] = ln
                break
    text_all = "\n".join(b["text"] for b in blocks)
    doi = case_meta.get("doi") or (DOI_RE.search(text_all).group(0).rstrip(".,;")
                                   if DOI_RE.search(text_all) else "")
    year = case_meta.get("year") or (YEAR_RE.search(text_all).group(0)
                                     if YEAR_RE.search(text_all) else "")
    # 抽取式填写 L2 字段：每格都是论文原句 + 页码，不是生成的句子。
    # 抽不到就留 null 并写 uncertainty —— 空着比编一句强。
    filled = draft_fields.build(chunks)
    cov = draft_fields.coverage_report(filled)
    draft_items = [
        {"kind": "draft",
         "detail": "语义字段由「原文选句」自动填入（extraction=sentence-select），"
                   "未经改写；如需成稿请按 SKILL.md 第 3 步改写，改写时保留 evidence"},
        {"kind": "chunks", "detail": "共 %d 个分块，见 work/chunks.json" % len(chunks)},
        {"kind": "field_coverage",
         "detail": "字段填充 %d/%d：%s" % (
             cov["filled"], cov["total"],
             "、".join(r["label"] + ("✓" if r["quotes"] else "✗") for r in cov["fields"]))},
    ]
    return {
        "meta": {"title": title, "authors": case_meta.get("authors", "unknown"),
                 "venue": case_meta.get("venue", "unknown"), "year": year or "unknown",
                 "doi": doi, "domain": case_meta.get("domain", "unknown"),
                 "source_file": material.name,
                 "source_sha256": sha256(material) if material.exists() else ""},
        "draft": True,
        "sections": [{"name": s, "page": page_of_section(blocks).get(s),
                      "blocks": sum(1 for b in blocks if b["section"] == s)}
                     for s in sections],
        "tldr": filled["tldr"],
        "structured": filled["structured"],
        "provenance": filled["provenance"],
        "field_coverage": cov,
        "relations": [],
        "uncertainty": {"items": draft_items + filled["uncertainty"], "unreported": []},
    }


def write_result(outdir: Path, case_id, contract, ident, status, reason, main, evidence,
                 uncertainty, artifacts, takeover=None):
    envelope = {
        "schema_version": "1.0", "generated_at": now_utc(),
        "skill": "literature-structured-notes",
        "case_id": case_id, "output_contract": contract, "input": ident,
        "run_status": {"state": status, "label": STATE_LABEL[status], "reason": reason,
                       "human_takeover": takeover or [],
                       "legacy_status": status},
        "main_result": main, "evidence": evidence,
        "uncertainty": uncertainty, "artifacts": sorted(artifacts),
        "run": {"status": status, "reason": reason},
        "result": main,
    }
    for key in contract:
        low = key.lower()
        value = None
        if "note" in low or "笔记" in key:
            value = "结构化笔记.md"
        elif "html" in low:
            value = "结构化笔记.html"
        elif "json" in low:
            value = "notes.json"
        elif "section" in low or "章节" in key:
            value = "sections.json"
        elif "count" in low or "数量" in key or "条数" in key:
            value = main.get("finding_count", 0)
        elif "case" in low or "标识" in key:
            value = case_id
        if value is not None:
            envelope[key] = value
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "result.json").write_text(
        json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")
    return envelope


def run_case(case_path: Path, outdir: Path, workdir: Path, final_notes: Path | None = None) -> int:
    case_id, contract, material, ctx = load_case(case_path)
    workdir.mkdir(parents=True, exist_ok=True)
    outdir.mkdir(parents=True, exist_ok=True)
    ident = {"case_json": case_path.name}
    if material is None:
        write_result(outdir, case_id, contract, ident, "undetermined",
                     "case.json 里没有可读的 PDF/MD/TXT 材料", None,
                     {"count": 0, "items": []},
                     {"items": [{"kind": "material_missing",
                                 "detail": "案例目录里没有文档材料"}], "unreported": ["全部笔记字段"]},
                     ["result.json"],
                     ["确认案例材料路径，或用 --case 指向正确的 case.json"])
        print("[run_case] 状态 = undetermined　没有材料")
        return 2

    ident.update({"material": material.name, "material_bytes": material.stat().st_size,
                  "material_sha256": sha256(material)})
    if material.suffix.lower() == ".pdf":
        meta_pdf = pdf_meta(material)
        for k in ("title", "authors", "doi"):
            if meta_pdf.get(k) and not ctx["meta"].get(k):
                ctx["meta"][k] = meta_pdf[k]
    try:
        raw = read_text(material)
    except SystemExit as exc:                      # doc_extract 在没有后端时 SystemExit
        write_result(outdir, case_id, contract, ident, "undetermined",
                     "PDF 解析后端不可用：%s" % exc, None, {"count": 0, "items": []},
                     {"items": [{"kind": "backend_missing",
                                 "detail": "安装 pdftotext 或 pypdf 后重试"}], "unreported": ["全部笔记字段"]},
                     ["result.json"], ["安装 PDF 后端，或提供 MD/TXT"])
        print("[run_case] 状态 = undetermined　无 PDF 后端")
        return 2

    blocks = doc_extract.parse_text(raw)
    if not blocks:
        write_result(outdir, case_id, contract, ident, "undetermined",
                     "材料没有抽出任何文本块（可能是扫描件或加密文档）", None,
                     {"count": 0, "items": []},
                     {"items": [{"kind": "no_text_layer",
                                 "detail": "提取 0 字符；需先 OCR"}], "unreported": ["全部笔记字段"]},
                     ["result.json"], ["对 PDF 做 OCR 后重试"])
        print("[run_case] 状态 = undetermined　无文本层")
        return 2

    (workdir / "blocks.json").write_text(
        json.dumps({"blocks": blocks}, ensure_ascii=False, indent=2), encoding="utf-8")
    subprocess.run([sys.executable, str(HERE / "chunk_text.py"),
                    str(workdir / "blocks.json"), "-o", str(workdir / "chunks.json")],
                   check=False, capture_output=True)
    subprocess.run([sys.executable, str(HERE / "extract_summary.py"),
                    str(workdir / "chunks.json"), "-o", str(workdir / "candidates.json")],
                   check=False, capture_output=True)

    chunks = json.loads((workdir / "chunks.json").read_text(encoding="utf-8"))["chunks"]
    sections = []
    for b in blocks:
        if b["type"] == "heading" and b["section"] not in sections:
            sections.append(b["section"])
    if not sections:
        sections = [b["section"] for b in blocks if b["section"] not in ("Front matter",)]
        sections = list(dict.fromkeys(sections))

    notes = draft_notes(blocks, sections, chunks, ctx["meta"], material, raw)
    attach_candidates(notes, workdir / "candidates.json")
    if final_notes and final_notes.exists():
        notes = json.loads(final_notes.read_text(encoding="utf-8"))
        notes["draft"] = False
    (workdir / "notes_draft.json").write_text(
        json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "notes.json").write_text(
        json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "sections.json").write_text(json.dumps(
        {"sections": notes.get("sections", []), "coverage": coverage(sections, blocks)},
        ensure_ascii=False, indent=2), encoding="utf-8")

    build = subprocess.run([sys.executable, str(HERE / "build_notes.py"),
                            str(workdir / "notes_draft.json"),
                            "-o", str(outdir / "结构化笔记.md"),
                            "--html", str(outdir / "结构化笔记.html")],
                           capture_output=True, text=True)
    artifacts = ["notes.json", "sections.json", "result.json"]
    for name in ("结构化笔记.md", "结构化笔记.html"):
        if (outdir / name).exists():
            artifacts.append(name)

    cov = coverage(sections, blocks)
    # 回填后的笔记本身也算覆盖：有些要素写在字段里而不一定单独成节
    st = notes.get("structured", {}) or {}
    one_liner = str((notes.get("tldr") or {}).get("one_liner") or "")

    def _ok(value) -> bool:
        """字段算不算「有内容」：字符串非空且不是占位符，列表非空。"""
        if isinstance(value, (list, tuple)):
            return bool(value)
        text = str(value or "").strip()
        return bool(text) and "待确认" not in text and "草稿位" not in text

    filled = {
        "摘要/问题": _ok(st.get("research_question")) and _ok(one_liner),
        "引言": _ok(st.get("research_question")),
        "方法": _ok(st.get("method")),
        "结果": _ok(st.get("findings")),
        "讨论": bool(notes.get("relations")) or _ok(st.get("contributions")),
        "结论": _ok(one_liner),
        "限制": _ok(st.get("limitations")),
    }
    for c in cov:
        c["covered_by_notes"] = filled.get(c["element"], False)
        c["covered"] = c["present"] or c["covered_by_notes"]
    missing = [c["element"] for c in cov if not c["covered"]]
    n_find = len(notes.get("structured", {}).get("findings") or [])
    main = {
        "title": notes["meta"].get("title"), "year": notes["meta"].get("year"),
        "doi": notes["meta"].get("doi"), "section_count": len(sections),
        "sections": notes.get("sections", []),
        "coverage": cov, "missing_elements": missing,
        "chunk_count": len(chunks), "block_count": len(blocks),
        "finding_count": n_find, "metric_count": len(notes.get("structured", {}).get("metrics") or []),
        "draft": bool(notes.get("draft")),
        "notes_markdown": "结构化笔记.md", "notes_html": "结构化笔记.html",
        "sections_json": "sections.json",
    }
    evidence = {"count": n_find,
                "items": [{"claim": f.get("claim", "")[:120], "locator": f.get("locator", {})}
                          for f in (notes.get("structured", {}).get("findings") or [])[:20]],
                "note": "locator 的 page 来自 block/page 计数；chunk 见 work/chunks.json"}
    uncertainty = {"items": notes.get("uncertainty", {}).get("items", []) +
                   ([{"kind": "missing_sections", "detail": "论文里未出现：" + "、".join(missing)}]
                    if missing else []),
                   "unreported": notes.get("uncertainty", {}).get("unreported", [])}

    if notes.get("draft"):
        status = "partial"
        reason = ("已按论文实测章节生成骨架与章节覆盖表（%d 节，缺 %s），"
                  "语义字段待确认后回填" % (len(sections), "、".join(missing) or "无"))
        takeover = ["按 SKILL.md 第 3 步确认 research_question/method/findings 后重跑 make_result.py"]
    else:
        status = "success" if n_find and not missing else "partial"
        reason = "笔记已回填：%d 条结论，覆盖 %d 节" % (n_find, len(sections))
        takeover = [] if status == "success" else ["补齐缺失章节或结论"]
    write_result(outdir, case_id, contract, ident, status, reason, main, evidence,
                 uncertainty, artifacts, takeover)
    print("[run_case] case_id=%s 章节=%d 分块=%d 状态=%s" %
          (case_id, len(sections), len(chunks), status))
    if build.returncode != 0 and build.stderr:
        print("[run_case] 渲染告警：%s" % build.stderr.strip()[:200], file=sys.stderr)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--final", default=None, help="已回填的 notes.json")
    args = ap.parse_args()
    case_path = Path(args.case)
    if not case_path.exists():
        outdir = Path(args.out)
        outdir.mkdir(parents=True, exist_ok=True)
        write_result(outdir, None, {}, {"case_json": case_path.name}, "undetermined",
                     "找不到 case.json：%s" % case_path.name, None, {"count": 0, "items": []},
                     {"items": [{"kind": "case_missing", "detail": "把案例放到 /input/case.json"}],
                      "unreported": ["全部笔记字段"]}, ["result.json"],
                     ["确认 /input/case.json 是否存在"])
        print("[run_case] 状态 = undetermined　无 case.json")
        return 2
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    return run_case(case_path, Path(args.out), work,
                    Path(args.final) if args.final else None)


if __name__ == "__main__":
    sys.exit(main())
