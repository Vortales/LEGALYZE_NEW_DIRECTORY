"""Small, pure gate for automatic «Документ» attachment counts."""
from __future__ import annotations


def attachment_count_gate(actual_count, expected_count, probe_ok=True) -> dict:
    """Allow Send only when the visible attachment count matches the method."""
    try:
        actual = max(0, int(actual_count or 0))
        expected = max(0, int(expected_count or 0))
    except (TypeError, ValueError):
        actual = expected = 0
        probe_ok = False
    if not probe_ok:
        reason = "attachment_count_unavailable"
        ready = False
    elif expected < 1:
        reason = "no_expected_attachments"
        ready = False
    elif actual < expected:
        reason = "attachment_count_incomplete"
        ready = False
    elif actual > expected:
        reason = "attachment_count_extra"
        ready = False
    else:
        reason = ""
        ready = True
    return {"ready": ready, "reason": reason,
            "actual_count": actual, "expected_count": expected}
