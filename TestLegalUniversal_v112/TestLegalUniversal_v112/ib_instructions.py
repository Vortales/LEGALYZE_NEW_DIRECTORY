"""IB-only instruction routing; deliberately separate from ID and Government."""
from __future__ import annotations

from pathlib import Path

import instruction_resources as resources

EVIDENCE_COMMON_FILE = "evidence_statuses.txt"
IB_COMMON_FILE = "ib_common.txt"
IB_MODE_FILES = {
    "ib_review": "ib_review.txt",
    "ib_situation": "ib_decree.txt",
}


def normalize_mode(value: str = "") -> str:
    """Normalize IB actions and workflow aliases to the owning IB mode."""
    key = str(value or "").strip().lower()
    if key in IB_MODE_FILES:
        return key
    if key in ("ib_decree", "situation", "decree", "ib_situation"):
        return "ib_situation"
    if key in (
        "ib_appeal",
        "appeal",
        "review",
        "ib_review",
        "route_clarification",
        "ogp_referral_request",
        "ogp_transferred",
        "direct_report",
    ):
        return "ib_review"
    return ""


def files_for_ib(mode: str = "ib_review") -> tuple[str, ...]:
    """Return IB-only filenames for an IB mode or action alias."""
    selected = normalize_mode(mode)
    own = IB_MODE_FILES.get(selected)
    if not own:
        return ()
    return EVIDENCE_COMMON_FILE, IB_COMMON_FILE, own


def paths_for_ib(mode: str = "ib_review") -> list[Path]:
    """Resolve common IB rules and one mode file; never attach Government/ID rules."""
    return resources.existing(files_for_ib(mode))


def paths_for_record(record) -> list[Path]:
    record = record or {}
    if str(record.get("document_kind") or "").lower() != "ib":
        return []
    selected = normalize_mode(record.get("mode") or record.get("action")) or "ib_review"
    return paths_for_ib(selected)


def names_for_ib(mode: str = "ib_review") -> list[str]:
    return [path.name for path in paths_for_ib(mode)]
