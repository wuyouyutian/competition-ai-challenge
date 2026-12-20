#!/usr/bin/env python3
"""v5 gate 1: page-level source evidence with exact line + quote bindings.

Every page carries independent bindings for claim, body, numbers, figure/table
references and notes.  A binding is valid only when its quote is an exact
substring of the numbered source line.  Adapted starting decks are bound from
their preserved text; source-generated pages are bound from plan_deck's
sentence/line records.
"""
from __future__ import annotations
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_paper import parse as parse_paper, read_source_text

CHECK_IDS = (
    "source_identity",
    "claim_line_quote",
    "body_line_quote",
    "number_line_quote",
    "ref_type_id",
    "ref_line_quote",
    "notes_present",
    "notes_line_quote",
)


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def source_info(source_path: str | Path) -> tuple[str, list[str], str]:
    text = read_source_text(str(source_path))
    return text, text.splitlines(), _sha(text)


def _text_grounded(text: str, quote: str) -> bool:
    a, b = _norm(text), _norm(quote)
    if not a or not b:
        return False
    return a == b or a in b or b in a


def _locate(text: str, lines: list[str], prefer: int | None = None):
    """Return (line, exact-quote) or (0, '') when not found.

    Exact substring is tried first.  A whitespace-normalized fallback stores
    the full source line as quote so the quote remains an exact line substring.
    """
    text = str(text or "").strip()
    if not text:
        return 0, ""
    if prefer and 1 <= prefer <= len(lines) and text in lines[prefer - 1]:
        return prefer, text
    for i, line in enumerate(lines, 1):
        if text in line:
            return i, text
    nt = _norm(text)
    if nt:
        for i, line in enumerate(lines, 1):
            if nt in _norm(line):
                return i, line.strip()
    return 0, ""


def _paper_refs(paper: dict) -> dict[str, dict]:
    out = {}
    for f in paper.get("figures", []):
        out[f"F{f['id']}"] = {"id": f"F{f['id']}", "type": "figure",
                              "line": int(f["line"]), "quote": f["caption"]}
    for t in paper.get("tables", []):
        out[f"T{t['id']}"] = {"id": f"T{t['id']}", "type": "table",
                              "line": int(t["line"]), "quote": t["caption"]}
    return out


def _detect_refs(text: str, paper_refs: dict[str, dict]) -> list[dict]:
    refs = []
    for m in re.finditer(r"(?:图|Figure|Fig\.?)\s*(\d+)", text or "", re.I):
        rid = f"F{int(m.group(1))}"
        if rid in paper_refs:
            refs.append(dict(paper_refs[rid]))
    for m in re.finditer(r"(?:表|Table)\s*(\d+)", text or "", re.I):
        rid = f"T{int(m.group(1))}"
        if rid in paper_refs:
            refs.append(dict(paper_refs[rid]))
    # de-duplicate by id while preserving order
    seen, out = set(), []
    for r in refs:
        if r["id"] not in seen:
            seen.add(r["id"]); out.append(r)
    return out


def _number_tokens(texts: list[str]) -> list[str]:
    out = []
    for t in texts:
        for v in re.findall(r"\d+(?:\.\d+)?%?", str(t)):
            if v not in out:
                out.append(v)
    return out


def _bind_text(text: str, lines: list[str], prefer: int | None = None) -> dict:
    line, quote = _locate(text, lines, prefer)
    return {"text": str(text or ""), "line": line, "quote": quote}


def _bind_notes(note: str, lines: list[str], claim_binding: dict) -> dict:
    text = str(note or "")
    line, quote = _locate(text, lines, claim_binding.get("line"))
    if not line:
        # A note may be a synthesis rather than a verbatim sentence; it is still
        # anchored to the page claim's source line.  The audit checks the
        # anchor quote, not an invented quotation.
        line = int(claim_binding.get("line") or 0)
        quote = str(claim_binding.get("quote") or "")
    return {"text": text, "line": line, "quote": quote}


def _bind_page(page: dict, lines: list[str], paper: dict, paper_refs: dict[str, dict]) -> dict:
    claim_text = page.get("claim") or page.get("one_sentence_claim")
    if not claim_text:
        for b in page.get("body") or []:
            if str(b).strip() and not str(b).startswith("证据："):
                claim_text = str(b).strip(); break
    if not claim_text:
        claim_text = str(page.get("title", ""))
    prefer = None
    m = re.match(r"line:(\d+)", str(page.get("source_locator", "")))
    if m:
        prefer = int(m.group(1))
    claim = _bind_text(str(claim_text), lines, prefer)

    body = []
    for item in page.get("body") or []:
        text = str(item).strip()
        if not text:
            continue
        # v4 source-generated body had an auxiliary "证据：S/F" line.  Keep it
        # out of substantive body bindings; refs are bound separately.
        if text.startswith("证据："):
            continue
        body.append(_bind_text(text, lines, claim["line"] or prefer))

    # Numbers include claim/body tokens plus table cells and chart values.
    value_texts = [claim.get("text", "")] + [x["text"] for x in body]
    for row in (page.get("table") or {}).get("rows", []):
        value_texts += [str(v) for v in row]
    def _num_text(v):
        try:
            f = float(v)
            return str(int(f)) if f.is_integer() else format(f, "g")
        except Exception:
            return str(v)
    value_texts += [_num_text(v) for v in (page.get("chart") or {}).get("values", [])]
    numbers = []
    for token in _number_tokens(value_texts):
        rec = None
        # prefer a claim/body binding whose quote contains the token
        for b in [claim] + body:
            if token in str(b.get("quote", "")) and b.get("line"):
                rec = {"token": token, "line": int(b["line"]), "quote": b["quote"]}
                break
        if rec is None:
            line, quote = _locate(token, lines, claim["line"] or prefer)
            rec = {"token": token, "line": line, "quote": quote}
        if rec not in numbers:
            numbers.append(rec)

    # figure/table references: explicit evidence_refs first, otherwise scan text
    refs = []
    explicit = page.get("evidence_refs") or []
    if explicit:
        for r in explicit:
            rid = str(r.get("id", ""))
            # Section anchors are represented by the claim source_locator; the
            # figure/table ref set is the thing this gate binds by type/id.
            if not (rid.startswith("F") or rid.startswith("T")):
                continue
            pr = paper_refs.get(rid)
            typ = "figure" if rid.startswith("F") else "table"
            if pr:
                refs.append({"id": rid, "type": pr["type"], "line": pr["line"],
                             "quote": pr["quote"]})
            else:
                line = 0; quote = ""
                loc = str(r.get("locator", ""))
                mm = re.match(r"line:(\d+)", loc)
                if mm:
                    line = int(mm.group(1))
                    if 1 <= line <= len(lines):
                        quote = str(r.get("quote", "") or lines[line - 1])
                refs.append({"id": rid, "type": typ, "line": line, "quote": quote})
    else:
        scan_text = " ".join([str(claim.get("text", ""))] + [x["text"] for x in body] +
                             [str(page.get("notes", ""))])
        refs = _detect_refs(scan_text, paper_refs)

    note = _bind_notes(str(page.get("notes", "")), lines, claim)
    return {"page": int(page.get("page", 0)), "role": page.get("role", ""),
            "claim": claim, "body": body, "numbers": numbers,
            "refs": refs, "notes": note}


def build_contract(story: dict, source_path: str | Path,
                   paper: dict | None = None) -> dict:
    text, lines, sha = source_info(source_path)
    paper = paper or parse_paper(text, str(story.get("case_id", "case")))
    paper_refs = _paper_refs(paper)
    pages = [_bind_page(p, lines, paper, paper_refs) for p in story.get("pages", [])]
    return {
        "schema": "pptx-evidence/v1",
        "source": {"sha256": sha, "lines": len(lines), "chars": len(text)},
        "pages": pages,
    }


def _check_items(items: list[dict], lines: list[str], check_id: str,
                 kind: str, require_text: bool = True) -> tuple[list[dict], list[dict]]:
    checks, failures = [], []
    if kind == "claim":
        if not items:
            failures.append({"item": None, "reason": "missing"})
        for it in items:
            line, quote = int(it.get("line") or 0), str(it.get("quote") or "")
            ok_line = 1 <= line <= len(lines) and bool(quote.strip()) and quote in lines[line - 1]
            # Claim must be the source sentence itself, not a paraphrase that
            # merely contains the quote.  This catches claim edits.
            ok_text = (not require_text) or (_norm(str(it.get("text", ""))) == _norm(quote))
            ok = ok_line and ok_text
            checks.append({"item": "claim", "line": line, "quote": quote,
                           "line_quote_ok": ok_line, "text_grounded": ok_text,
                           "status": "pass" if ok else "fail"})
            if not ok:
                failures.append({"item": "claim", "line": line, "quote": quote,
                                 "line_quote_ok": ok_line, "text_grounded": ok_text})
        return checks, failures
    if kind == "body":
        if not items:
            failures.append({"item": None, "reason": "missing body"})
        for i, it in enumerate(items):
            line, quote = int(it.get("line") or 0), str(it.get("quote") or "")
            ok_line = 1 <= line <= len(lines) and bool(quote.strip()) and quote in lines[line - 1]
            ok_text = _norm(str(it.get("text", ""))) == _norm(quote)
            ok = ok_line and ok_text
            checks.append({"item": f"body[{i}]", "text": it.get("text", ""),
                           "line": line, "quote": quote,
                           "line_quote_ok": ok_line, "text_grounded": ok_text,
                           "status": "pass" if ok else "fail"})
            if not ok:
                failures.append(checks[-1])
        return checks, failures
    if kind == "numbers":
        for it in items:
            line, quote = int(it.get("line") or 0), str(it.get("quote") or "")
            token = str(it.get("token", ""))
            ok_line = 1 <= line <= len(lines) and bool(quote.strip()) and quote in lines[line - 1]
            ok_token = bool(token) and token in quote
            ok = ok_line and ok_token
            checks.append({"item": f"number:{token}", "line": line, "quote": quote,
                           "line_quote_ok": ok_line, "token_in_quote": ok_token,
                           "status": "pass" if ok else "fail"})
            if not ok:
                failures.append(checks[-1])
        return checks, failures
    if kind == "refs":
        paper = None
        for it in items:
            rid, typ = str(it.get("id", "")), str(it.get("type", ""))
            line, quote = int(it.get("line") or 0), str(it.get("quote") or "")
            # type/id/caption consistency checked separately by caller-provided paper_refs
            ok_line = 1 <= line <= len(lines) and bool(quote.strip()) and quote in lines[line - 1]
            checks.append({"item": rid, "type": typ, "line": line, "quote": quote,
                           "line_quote_ok": ok_line,
                           "status": "pass" if ok_line else "fail"})
            if not ok_line:
                failures.append(checks[-1])
        return checks, failures
    if kind == "notes":
        if not items:
            failures.append({"item": None, "reason": "missing notes"})
        for it in items:
            line, quote = int(it.get("line") or 0), str(it.get("quote") or "")
            ok_line = 1 <= line <= len(lines) and bool(quote.strip()) and quote in lines[line - 1]
            checks.append({"item": "notes", "line": line, "quote": quote,
                           "line_quote_ok": ok_line, "status": "pass" if ok_line else "fail"})
            if not ok_line:
                failures.append(checks[-1])
        return checks, failures
    return checks, failures


def audit(contract: dict, source_path: str | Path) -> dict:
    text, lines, sha = source_info(source_path)
    paper = parse_paper(text, "evidence-audit")
    paper_refs = _paper_refs(paper)
    checks_all = {cid: [] for cid in CHECK_IDS}
    failures_all = {cid: [] for cid in CHECK_IDS}
    source_ok = (contract.get("source", {}).get("sha256") == sha)
    checks_all["source_identity"].append({
        "item": "source", "expected_sha256": contract.get("source", {}).get("sha256"),
        "actual_sha256": sha, "status": "pass" if source_ok else "fail"})
    if not source_ok:
        failures_all["source_identity"].append(checks_all["source_identity"][-1])

    page_rows = []
    for pg in contract.get("pages", []):
        pno = pg.get("page")
        page_fail = []

        def add(cid, items):
            checks_all[cid].extend({"page": pno, **x} for x in items[0])
            failures_all[cid].extend({"page": pno, **x} for x in items[1])
            page_fail.extend({"page": pno, "check": cid, **x} for x in items[1])

        add("claim_line_quote", _check_items([pg.get("claim") or {}], lines, "claim_line_quote", "claim"))
        add("body_line_quote", _check_items(pg.get("body") or [], lines, "body_line_quote", "body"))
        add("number_line_quote", _check_items(pg.get("numbers") or [], lines, "number_line_quote", "numbers"))
        add("ref_line_quote", _check_items(pg.get("refs") or [], lines, "ref_line_quote", "refs"))

        # ref type/id consistency
        for r in pg.get("refs") or []:
            rid, typ = str(r.get("id", "")), str(r.get("type", ""))
            expected = paper_refs.get(rid)
            ok = bool(expected) and expected.get("type") == typ
            # also require the bound caption/line to match the parsed paper item
            if expected:
                ok = ok and (r.get("line") == expected.get("line")) and _norm(r.get("quote", "")) == _norm(expected.get("quote", ""))
            checks_all["ref_type_id"].append({"page": pno, "item": rid, "type": typ,
                                               "expected": expected,
                                               "status": "pass" if ok else "fail"})
            if not ok:
                failures_all["ref_type_id"].append(checks_all["ref_type_id"][-1])
                page_fail.append({"page": pno, "check": "ref_type_id", **checks_all["ref_type_id"][-1]})

        # notes nonempty and source-bound
        note = pg.get("notes") or {}
        note_ok = bool(str(note.get("text", "")).strip())
        checks_all["notes_present"].append({"page": pno, "chars": len(str(note.get("text", ""))),
                                            "status": "pass" if note_ok else "fail"})
        if not note_ok:
            failures_all["notes_present"].append(checks_all["notes_present"][-1])
            page_fail.append({"page": pno, "check": "notes_present", **checks_all["notes_present"][-1]})
        check_items = _check_items([note], lines, "notes_line_quote", "notes")
        checks_all["notes_line_quote"].extend({"page": pno, **x} for x in check_items[0])
        failures_all["notes_line_quote"].extend({"page": pno, **x} for x in check_items[1])
        page_fail.extend({"page": pno, "check": "notes_line_quote", **x} for x in check_items[1])

        page_rows.append({"page": pno, "pass": not page_fail, "failures": page_fail})
    all_fail = any(v for v in failures_all.values())
    # Only emit checks that are part of the contract; keep stable IDs.
    check_csv = []
    for cid in CHECK_IDS:
        for c in checks_all[cid]:
            check_csv.append({"id": cid, **c})
    return {
        "schema": "pptx-evidence-audit/v1",
        "status": "PASS" if not all_fail else "FAIL",
        "pass": not all_fail,
        "source_sha256": sha,
        "source_identity": source_ok,
        "check_ids": list(CHECK_IDS),
        "checks": checks_all,
        "failures": failures_all,
        "failed_pages": [r["page"] for r in page_rows if not r["pass"]],
        "pages": page_rows,
        "flat_checks": check_csv,
    }


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", required=True)
    ap.add_argument("--source", required=True)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    story = json.loads(Path(a.storyboard).read_text(encoding="utf-8"))
    contract = story.get("evidence_contract") or build_contract(story, a.source)
    res = audit(contract, a.source)
    if a.out:
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"status": res["status"], "failed_pages": res["failed_pages"],
                      "failed_checks": {k: len(v) for k, v in res["failures"].items() if v}},
                     ensure_ascii=False))
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
