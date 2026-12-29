"""Government-only instruction routing.

Government review and situation workflows share only ``gov_common.txt``;
each then receives exactly its own mode-specific instruction.
"""
from __future__ import annotations

from pathlib import Path

import instruction_resources as resources

EVIDENCE_COMMON_FILE = "evidence_statuses.txt"
GOVERNMENT_COMMON_FILE = "gov_common.txt"
GOVERNMENT_MODE_FILES = {
    "review": "gov_review.txt",
    "decree": "gov_decree.txt",
}


def files_for_mode(mode: str = "review") -> tuple[str, ...]:
    """Return Government-only filenames for a supported workflow mode."""
    key = str(mode or "review").strip().lower()
    own = GOVERNMENT_MODE_FILES.get(key)
    if not own:
        return ()
    return EVIDENCE_COMMON_FILE, GOVERNMENT_COMMON_FILE, own


def paths_for_mode(mode: str = "review") -> list[Path]:
    """Resolve shared Government rules plus exactly one mode-specific file."""
    return resources.existing(files_for_mode(mode))
