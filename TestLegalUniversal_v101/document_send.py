"""Pure predicates shared by all automatic Documents-menu send paths.

The Qt/CDP layer feeds normalized attachment and conversation snapshots into
these functions so that a click alone is never treated as proof of a new turn.
"""
from __future__ import annotations

import re
from pathlib import PurePath


def clean_name(value) -> str:
    """Normalize a chip or transcript filename for stable comparison."""
    text = " ".join(str(value or "").replace("\\", "/").split()).strip()
    text = PurePath(text).name
    low = text.casefold()
    for prefix in ("удалить ", "удалить файл ", "remove ", "remove file ", "delete ", "delete file "):
        if low.startswith(prefix):
            text = text[len(prefix):].strip()
            break
    return text.casefold()


def compare_attachment_sets(actual_names, expected_names) -> dict:
    """Require the current composer to contain exactly this method's kit."""
    actual = {clean_name(name) for name in (actual_names or []) if clean_name(name)}
    expected = {clean_name(name) for name in (expected_names or []) if clean_name(name)}
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    return {"ready": bool(expected) and not missing and not extra,
            "missing": missing, "extra": extra,
            "actual_count": len(actual), "expected_count": len(expected)}


def has_new_user_turn(before, after) -> bool:
    """True only when the visible conversation has advanced to a new user turn."""
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    if not after.get("found"):
        return False
    try:
        before_count = int(before.get("count", 0) or 0)
        after_count = int(after.get("count", 0) or 0)
    except (TypeError, ValueError):
        before_count = after_count = 0
    if after_count > before_count:
        return True
    before_signature = str(before.get("signature") or "")
    after_signature = str(after.get("signature") or "")
    return bool(after_signature and after_signature != before_signature)


_FILE_COUNT_PATTERNS = (
    re.compile(r"(?:на\s+следующие\s+входные\s+данные|вы\s+отправили|вы\s+прикрепили)"
               r"[^\n]{0,100}?\b(\d+)\s*(?:файл(?:а|ов)?|вложени(?:е|я|й))\b", re.I),
    re.compile(r"\b(?:you\s+sent|attached|input\s+files?)\b[^\n]{0,100}?"
               r"\b(\d+)\s*(?:files?|attachments?)\b", re.I),
)


def response_attachment_mismatch(text, expected_names) -> dict:
    """Detect an explicit transcript count that contradicts this request's kit.

    Absence of a count is not treated as a failure: ordinary AI replies need not
    repeat attachment metadata. An explicit incompatible count is a hard stop.
    """
    expected = {clean_name(name) for name in (expected_names or []) if clean_name(name)}
    if not expected:
        return {"mismatch": False, "reported_count": None, "expected_count": 0}
    value = str(text or "")
    for pattern in _FILE_COUNT_PATTERNS:
        match = pattern.search(value)
        if not match:
            continue
        try:
            reported = int(match.group(1))
        except (TypeError, ValueError):
            continue
        return {"mismatch": reported != len(expected),
                "reported_count": reported,
                "expected_count": len(expected)}
    return {"mismatch": False, "reported_count": None,
            "expected_count": len(expected)}


def response_is_new(text, baseline_hash: str, current_hash: str) -> bool:
    """Never accept the same visible assistant response that predated Send."""
    current_hash = str(current_hash or "")
    if not str(text or "").strip() or not current_hash:
        return False
    return current_hash != str(baseline_hash or "")
