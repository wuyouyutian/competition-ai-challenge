#!/usr/bin/env python3
"""材料原文的不可变文档对象。

A 层只做一件事：把“第几行、原文哪一段”变成可回查的 SourceSpan。
所有后续语义对象（实体、关系、数值单元格、标题）都从这里取 span，
而不是各自复制一份 line/quote。
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SourceSpan:
    """材料中的一个精确字符区间。line 为 1 基行号，char_start/char_end 为 0 基字符下标。"""

    doc: str
    line: int
    char_start: int
    char_end: int
    quote: str
    sha256: str
    span_id: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "doc": self.doc,
            "line": self.line,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "quote": self.quote,
            "sha256": self.sha256,
            "span_id": self.span_id,
        }


class SourceDocument:
    """原始材料 + 行索引；不修改文本，不做规范化。"""

    def __init__(self, text: str, path: str = "", encoding: str = "utf-8",
                 doc_id: str | None = None) -> None:
        self.text = text
        self.path = path
        self.encoding = encoding
        self.doc_id = doc_id or (os.path.basename(path) if path else "inline")
        self.sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
        self.lines = text.splitlines()
        # 行首字符偏移，便于把行内偏移换算成全文偏移（当前 span 仍以行内下标为准）。
        self._line_starts: list[int] = []
        cursor = 0
        for line in self.lines:
            self._line_starts.append(cursor)
            cursor += len(line) + 1

    @classmethod
    def from_text(cls, text: str, path: str = "", encoding: str = "utf-8") -> "SourceDocument":
        return cls(text=text, path=path, encoding=encoding)

    @property
    def line_count(self) -> int:
        return len(self.lines)

    def line(self, line_no: int) -> str:
        if not 1 <= line_no <= len(self.lines):
            return ""
        return self.lines[line_no - 1]

    def span(self, line_no: int, quote: str, occurrence: int = 0) -> SourceSpan | None:
        """返回 quote 在指定行中的精确区间；找不到时返回 None，绝不近似匹配。"""
        if not quote or not 1 <= line_no <= len(self.lines):
            return None
        line_text = self.lines[line_no - 1]
        start = 0
        found = -1
        for _ in range(max(occurrence, 0) + 1):
            found = line_text.find(quote, start)
            if found < 0:
                return None
            start = found + 1
        end = found + len(quote)
        return SourceSpan(
            doc=self.doc_id,
            line=line_no,
            char_start=found,
            char_end=end,
            quote=quote,
            sha256=self.sha256,
            span_id=f"{self.doc_id}:L{line_no}:{found}-{end}",
        )

    def span_any(self, quote: str, occurrence: int = 0) -> SourceSpan | None:
        """按全文顺序找第 occurrence 次出现的位置；用于标题这类不一定知道行号的字段。"""
        if not quote:
            return None
        seen = 0
        for line_no, line_text in enumerate(self.lines, start=1):
            start = 0
            while True:
                idx = line_text.find(quote, start)
                if idx < 0:
                    break
                if seen == occurrence:
                    return SourceSpan(
                        doc=self.doc_id, line=line_no, char_start=idx,
                        char_end=idx + len(quote), quote=quote, sha256=self.sha256,
                        span_id=f"{self.doc_id}:L{line_no}:{idx}-{idx + len(quote)}")
                seen += 1
                start = idx + 1
        return None

    def span_in_range(self, line_no: int, quote: str, start: int, end: int,
                      occurrence: int = 0) -> SourceSpan | None:
        """只在 [start,end) 字段范围内找 quote，避免把 26.3 的末位 3 当成重复数 3。"""
        if not quote or not 1 <= line_no <= len(self.lines):
            return None
        line_text = self.lines[line_no - 1]
        start = max(0, start)
        end = min(len(line_text), end)
        pos = start
        found = -1
        for _ in range(max(occurrence, 0) + 1):
            found = line_text.find(quote, pos, end)
            if found < 0:
                return None
            pos = found + 1
        return SourceSpan(
            doc=self.doc_id, line=line_no, char_start=found,
            char_end=found + len(quote), quote=quote, sha256=self.sha256,
            span_id=f"{self.doc_id}:L{line_no}:{found}-{found + len(quote)}")

    def line_range(self, start: int, end: int) -> dict[str, Any]:
        """给生成式图注用的行范围；它不是单一 quote，因此不伪造 SourceSpan。"""
        start = max(1, min(start, len(self.lines) or 1))
        end = max(start, min(end, len(self.lines) or start))
        return {
            "doc": self.doc_id,
            "line_start": start,
            "line_end": end,
            "sha256": self.sha256,
            "kind": "generated_from",
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "doc_id": self.doc_id,
            "path": self.path,
            "encoding": self.encoding,
            "sha256": self.sha256,
            "lines": len(self.lines),
        }


def span_dict(doc: SourceDocument, line_no: int, quote: str,
              occurrence: int = 0) -> dict[str, Any] | None:
    span = doc.span(line_no, quote, occurrence=occurrence)
    return span.to_dict() if span else None
