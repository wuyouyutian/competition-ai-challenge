#!/usr/bin/env python3
"""Small deterministic bilingual helpers shared by planning and build."""
from __future__ import annotations
import re


def normalize_language(value: str | None) -> str:
    v = str(value or "zh").strip().lower().replace("_", "-")
    if v in ("en", "en-us", "english"):
        return "en"
    return "zh"


def has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def is_english_text(text: str) -> bool:
    return len(re.findall(r"[A-Za-z]", text or "")) > len(re.findall(r"[\u4e00-\u9fff]", text or ""))


def role_label(role: str, language: str = "zh") -> str:
    if language == "en":
        return {"question": "Question", "method": "Method", "result": "Key result",
                "boundary": "Boundary", "conclusion": "Conclusion"}.get(role, role)
    return {"question": "问题", "method": "方法", "result": "关键结果",
            "boundary": "边界", "conclusion": "结论"}.get(role, role)


def audience_label(profile: str, language: str = "zh") -> str:
    if language == "en":
        return {"mentor": "Mentor", "reviewer": "Reviewer", "peer": "Peer"}.get(profile, profile)
    return {"mentor": "导师", "reviewer": "评审", "peer": "同行"}.get(profile, profile)


def evidence_label(language: str = "zh") -> str:
    return "Evidence" if language == "en" else "证据"
