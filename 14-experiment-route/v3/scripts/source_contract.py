#!/usr/bin/env python3
"""Strict source contract helpers: full quote, line, source hash."""
from __future__ import annotations

import hashlib
from typing import Any


def sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def attach_source_hash(record: dict[str, Any]) -> dict[str, Any]:
    """Attach source_hash to source_span and the record itself when a quote exists."""
    span = record.get("source_span") or record.get("evidence")
    if isinstance(span, dict):
        quote = span.get("quote")
        if isinstance(quote, str) and quote:
            h = sha256_text(quote)
            span["source_hash"] = h
            record["source_hash"] = h
    return record


def stamp_source_hashes(spec: dict[str, Any]) -> dict[str, Any]:
    """Add missing source hashes across all parsed records, without changing quotes."""
    keys = ("steps", "edges", "stages", "entities", "connections",
            "faults", "symptoms", "causes", "checks", "actions")
    for key in keys:
        for item in spec.get(key, []) or []:
            if isinstance(item, dict):
                attach_source_hash(item)
    return spec


def strict_line_quote(item: dict[str, Any], lines: list[str]) -> tuple[bool, str]:
    """Require valid line, exact in-line quote, and matching source hash."""
    span = item.get("source_span") or item.get("evidence") or {}
    if not isinstance(span, dict):
        return False, "missing source_span"
    raw_line = span.get("line")
    try:
        line_no = int(raw_line)
    except (TypeError, ValueError):
        return False, f"invalid line={raw_line!r}"
    if line_no < 1 or line_no > len(lines):
        return False, f"line {line_no} out of 1..{len(lines)}"
    quote = span.get("quote")
    if not isinstance(quote, str) or not quote:
        return False, f"line {line_no}: empty quote"
    if quote not in lines[line_no - 1]:
        return False, f"line {line_no}: quote not an exact substring of this line"
    stored = span.get("source_hash") or item.get("source_hash")
    if not stored:
        return False, f"line {line_no}: missing source_hash"
    if stored != sha256_text(quote):
        return False, f"line {line_no}: source_hash mismatch"
    return True, "ok"
