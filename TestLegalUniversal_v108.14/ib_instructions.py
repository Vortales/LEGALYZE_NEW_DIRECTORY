"""IB-only instruction resource resolution; deliberately separate from ID."""
from __future__ import annotations

from pathlib import Path
import config

IB_COMMON_FILE = "ib_common.txt"
IB_MODE_FILES = {
    "ib_review": "ib_review.txt",
    "ib_situation": "ib_decree.txt",
}


def _roots():
    out = []
    for base in (getattr(config, "BUNDLE_DATA_DIR", None),
                 Path(__file__).resolve().parent / "data",
                 getattr(config, "DATA_DIR", None),
                 getattr(config, "RESOURCE_DIR", None)):
        if base:
            path = Path(base) / "instructions"
            if path not in out:
                out.append(path)
    return out


def _existing(names: tuple[str, ...]) -> list[Path]:
    out = []
    for name in names:
        for folder in _roots():
            candidate = folder / name
            if candidate.is_file():
                if candidate not in out:
                    out.append(candidate)
                break
    return out


def _mode(value: str = "") -> str:
    key = str(value or "").strip().lower()
    if key in IB_MODE_FILES:
        return key
    if key in ("ib_decree", "situation", "decree", "ib_situation"):
        return "ib_situation"
    if key in ("ib_appeal", "appeal", "review", "ib_review",
               "route_clarification", "ogp_referral_request",
               "ogp_transferred", "direct_report"):
        return "ib_review"
    return ""


def paths_for_ib(mode: str = "ib_review") -> list[Path]:
    """Return common IB rules and one mode file; never attach Government/ID rules."""
    selected = _mode(mode)
    own = IB_MODE_FILES.get(selected)
    if not own:
        return []
    return _existing((IB_COMMON_FILE, own))


def paths_for_record(record) -> list[Path]:
    record = record or {}
    if str(record.get("document_kind") or "").lower() != "ib":
        return []
    selected = _mode(record.get("mode") or record.get("action")) or "ib_review"
    return paths_for_ib(selected)


def names_for_ib(mode: str = "ib_review") -> list[str]:
    return [path.name for path in paths_for_ib(mode)]
