"""Pure validation helpers for the isolated audio-upload path."""
from __future__ import annotations


def normalized_names(names) -> set[str]:
    return {str(name).strip().casefold() for name in (names or []) if str(name).strip()}


def unexpected_attachment_names(names, expected) -> list[str]:
    """Return visible names that are not part of the explicitly allowed set."""
    allowed = normalized_names(expected)
    found = {}
    for raw in names or []:
        display = str(raw or "").strip()
        if display and display.casefold() not in allowed:
            found.setdefault(display.casefold(), display)
    return sorted(found.values(), key=str.casefold)


def attachment_names_match(names, expected) -> bool:
    return normalized_names(names) == normalized_names(expected)


def exact_filename_count(state, filename: str) -> int:
    """Count exact current-composer chips matching filename (not substrings)."""
    wanted = str(filename or "").strip().casefold()
    chips = (state or {}).get("chips", []) or []
    count = sum(1 for chip in chips
                if str((chip or {}).get("name") or "").strip().casefold() == wanted)
    if chips:
        return count
    return sum(1 for name in (state or {}).get("names", []) or []
               if str(name or "").strip().casefold() == wanted)
